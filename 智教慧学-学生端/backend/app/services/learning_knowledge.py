"""受控的教学资料检索：本人可见存档与固定公开教材，不读取题库或发送私人问题。"""
import asyncio
from datetime import datetime, timezone
from html.parser import HTMLParser
import re
import ssl

import httpx
from sqlalchemy import select, func
from app.core.account_scope import visible
from app.models.document_chunk import DocumentChunkRow
from app.models.source_document import SourceDocument
from app.services.learning_capabilities import capability_for_node
from app.services.learning_catalog import digest
from app.services.learning_reference_search import bfs_reading_topic, published_bfs_reading
from app.services.learning_source_review import LEGACY_SOURCE_URLS, source_use_allowed

TEXTBOOK_SOURCE = '%数据结构教材.md'
SECTION_RE = re.compile(r'^\d+\.\d+\s+')


PUBLIC_SOURCES = {
    'stack.lifo': ('princeton-stacks', '普林斯顿 Algorithms：栈与栈可生成排列', LEGACY_SOURCE_URLS["princeton-stacks"]),
    'binary_tree.inorder': ('princeton-bst', '普林斯顿 Algorithms：二叉搜索树与中序遍历', LEGACY_SOURCE_URLS["princeton-bst"]),
}


def verified_supplementary_choices(scope, sources):
    """公开教材的关键数学结论使用审核讲解，模型只选择方向，避免把充要条件说反。"""
    source = next((s for s in sources if s['source_kind']=='public'), None)
    if not source:
        return []
    if scope == 'stack.lifo':
        if 'a < b < c with c first, a second, and b third' not in source['body'] or 'stack is empty upon termination' not in source['body']:
            return []
        choices = (
            ('alternative','模拟之外的判据',
             '输入元素互异且按递增顺序入栈时，可以换一个视角：出栈排列合法，当且仅当不存在 a<b<c 而输出先出现 c、再出现 a、最后出现 b 的三元组（不要求相邻，也称312模式）。例如先输出3再输出1最后输出2不合法：要先弹出3，1和2已经依次入栈，1被2压住，不能先于2弹出。这个判据来自补充教材的练习1.3.46。它提供另一种解释，并不自动更快：枚举所有三元组是 O(n³)，逐个栈模拟已经是 O(n) 时间、O(n) 辅助空间。每个元素最多入栈、出栈各一次；完整读取长度为n的排列本身需要线性时间。复杂度说明是据这些操作次数作出的分析。'),
            ('linear','模拟的复杂度',
             '补充教材练习1.3.45给出栈可生成排列的判定：若下一个目标等于栈顶，就弹出；否则按原输入顺序继续入栈，输入用尽仍无法匹配就失败。每个元素最多入栈、出栈各一次，维护输入和目标下标即可，时间 O(n)、辅助空间 O(n)。这里不需要每一步扫描整个栈。换成禁三元组判据并不保证更快，朴素枚举三元组反而需要 O(n³)。'),
            ('state','从状态更新补起',
             '先确认两项前置：能按栈底到栈顶读取序列；知道出栈必须删除栈顶，入栈必须把新元素接在当前栈顶。若栈顶识别没问题而操作前后总混写，先练“每一步只修改一次状态”。例如［1，2］先出栈2，操作后是［1］；随后入栈6，操作后是［1，6］。不能把已弹出的2留到下一步。再把更新后的栈顶用于比较下一个出栈目标。这是依据补充教材栈顶弹出/顺序入栈规则设计的教学例子，不是对你本次错因的确定判断。'),
        )
    elif scope == 'binary_tree.inorder':
        if 'then print the key at the root, then print all the keys in the right subtree' not in source['body'] or 'if (x == null) return;' not in source['body']:
            return []
        choices = (
            ('ordering','中序有序的适用条件',
             '中序遍历的访问次序是左子树、当前节点、右子树；任意二叉树并不保证升序。补充教材讨论的是二叉搜索树（BST）：每个节点的左子树键都小于该节点，右子树键都大于该节点，这一约束在各子树也成立，因此中序输出有序。理解前置是区分“节点在左边”与“键值更小”：普通二叉树只有位置关系。反例：根为2、左孩子为3、右孩子为1，其中序是3、2、1。这个反例用于说明普通树没有BST的大小约束，不来自某道未提交试题。'),
            ('recursion','空子树返回与父节点继续',
             '补充教材的递归代码先判断当前节点是否为空：为空就结束这一层调用；不为空则依次递归左子树、访问当前节点、递归右子树。需要先区分“一个递归调用返回”与“整个遍历结束”。实际节点没有左孩子时，只是其左子树调用立即返回，随后仍要访问这个实际节点，再处理右子树。完成左子树返回时父节点尚未访问；完成右子树返回时父节点已经访问，不应重复访问。可在纸上为每一层记住“当前节点”和“下一步做什么”，而不是把返回与访问合并。'),
        )
    else:
        return []
    return [dict(choice_id=key,title=title,text=text,citation_resource_ids=[source['resource_id']]) for key,title,text in choices]


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.hidden += 1
        elif tag in ('p', 'li', 'br', 'h1', 'h2', 'h3'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def public_excerpt(scope, html):
    parser = PageText()
    parser.feed(html)
    text = re.sub(r'\s+', ' ', ''.join(parser.parts))
    if scope == 'stack.lifo':
        # 固定章节定位，页面结构改变时诚实返回缺失，不能截取不相干内容。
        sections = []
        for start, end in (('If a given permutation can be generated, it is uniquely generated', 'Forbidden triple for stack generability.'),
                           ('Forbidden triple for stack generability.', 'Partial solution.')):
            left = text.find(start)
            right = text.find(end, left + len(start)) if left >= 0 else -1
            if left >= 0 and right > left:
                sections.append(text[left:right].strip())
        excerpt = '\n'.join(sections)
    else:
        start = text.find('To implement the keys()')
        end = text.find('To implement the two-argument', start)
        excerpt = text[start:end].strip() if start >= 0 and end > start else ''
    if not 80 <= len(excerpt) <= 1400:
        raise ValueError('公开教材章节未定位')
    return excerpt


def terms(question, scope):
    words = re.findall(r'[a-zA-Z]{2,}|[\u4e00-\u9fff]{2}', question.lower())
    words += ['栈', 'stack'] if scope == 'stack.lifo' else ['中序', 'inorder', '递归']
    return list(dict.fromkeys(words))[:24]


def document_version(row):
    return digest(dict(id=row.id, title=row.filename, content=row.content))


def section_name_for_run(run) -> str | None:
    """通用 node 任务的当前小节；旧双专题返回 None。"""
    name = str(getattr(run, 'node_name', '') or '').strip()
    if SECTION_RE.match(name):
        return name
    capability = capability_for_node(name)
    if capability and capability.section_names:
        return capability.section_names[0]
    return None


def curated_bfs_source(run, topic):
    name = section_name_for_run(run) or ''
    method = (getattr(run, 'planning_input', None) or {}).get('general_method')
    if (not str(getattr(run, 'scope', '')).startswith('node:') or not name.startswith('6.3 ')
            or method not in (None, 'bfs')):
        return None
    if not (reading := published_bfs_reading(topic)):
        return None
    title, url, body = reading
    return dict(resource_id=f'public:bfs-{topic}', resource_version=digest([title, url, body]),
                title=title, url=url, body=body, options=[], source_kind='public')


def curated_bfs_topic(run, question):
    # 整节任务也可提问 BFS；明确切到其他算法时不套用 BFS 的队列规则。
    if re.search(r'深度优先|\bDFS\b|迪杰斯特拉|弗洛伊德|二叉树|循环队列|优先队列|\bdijkstra\b|\bfloyd\b', question, re.I):
        return None
    topic = bfs_reading_topic(question)
    return topic if curated_bfs_source(run, topic) else None


def textbook_chunk_title(row) -> str:
    metadata = row.chunk_metadata or {}
    heading = metadata.get('heading_path') or metadata.get('chapter_path')
    if isinstance(heading, (list, tuple)):
        return ' / '.join(str(item) for item in heading if str(item).strip())
    return str(heading or '教材片段')


def document_excerpt(content, keywords):
    paragraphs = [s.strip() for s in re.split(r'\n\s*\n|\n(?=#)', content) if s.strip()]
    ranked = sorted(enumerate(paragraphs), key=lambda p: (-sum(k in p[1].lower() for k in keywords), p[0]))
    if not ranked or not any(k in ranked[0][1].lower() for k in keywords):
        return ''
    paragraph = ranked[0][1]
    position = min((paragraph.lower().find(k) for k in keywords if k in paragraph.lower()), default=0)
    return paragraph[max(0, position - 150):max(0, position - 150) + 1000]


class LearningKnowledgeService:
    async def _public(self, scope):
        key, title, url = PUBLIC_SOURCES[scope]
        if not source_use_allowed(key, "read_excerpt"):
            raise ValueError("该来源尚未获准由工作台读取正文")
        # 固定URL、HTTPS校验、零重试、禁止重定向；不携带服务令牌、问题或账号。
        async with httpx.AsyncClient(verify=ssl.create_default_context(), trust_env=False, follow_redirects=False,
                                     timeout=4.0) as client:
            async with client.stream('GET', url) as response:
                if response.status_code != 200 or 'text/html' not in response.headers.get('content-type', ''):
                    raise ValueError('公开教材不可用')
                data = bytearray()
                async for block in response.aiter_bytes():
                    data.extend(block)
                    if len(data) > 250_000:
                        raise ValueError('公开教材响应过大')
        body = public_excerpt(scope, data.decode('utf-8', errors='replace'))
        source = dict(resource_id='public:' + key, resource_version=digest(body), title=title,
                      body=body, options=[], source_kind='public', url=url)
        if not verified_supplementary_choices(scope, [source]):
            raise ValueError('公开教材关键条件已变化，暂不采用')
        return source

    async def collect(self, db, run, question):
        retrieved_at = datetime.now(timezone.utc).isoformat()
        if str(getattr(run, 'scope', '')).startswith('node:'):
            # 精选导读离线可用；其他通用任务沿用当前小节可见教材。
            section_name = section_name_for_run(run)
            if not section_name:
                return dict(sources=[], public_status='not_available', retrieved_at=retrieved_at)
            rows = (await db.execute(select(DocumentChunkRow).where(
                DocumentChunkRow.kg_graph_id == run.kg_id,
                DocumentChunkRow.chunk_metadata['source'].astext.like(TEXTBOOK_SOURCE),
                DocumentChunkRow.chunk_metadata['chapter_path'].astext.like(f'%{section_name}%'),
                visible(DocumentChunkRow, run.stu_id),
            ).order_by(DocumentChunkRow.id).limit(2))).scalars().all()
            sources = [dict(
                resource_id=f'textbook:{row.id}',
                resource_version=digest(row.chunk_text or ''),
                title=textbook_chunk_title(row),
                body=str(row.chunk_text or ''),
                options=[], source_kind='document', url=None,
            ) for row in rows if (row.chunk_text or '').strip()]
            curated = curated_bfs_source(run, curated_bfs_topic(run, question))
            if curated:
                sources.append(curated)
            return dict(sources=sources, public_status='retrieved' if curated else 'not_available',
                        retrieved_at=retrieved_at)
        keywords = terms(question, run.scope)
        rows = (await db.execute(select(SourceDocument).where(SourceDocument.kg_graph_id == run.kg_id,
            visible(SourceDocument, run.stu_id), SourceDocument.content.is_not(None),
            func.length(SourceDocument.content) <= 200_000).order_by(SourceDocument.id.desc()).limit(20))).scalars().all()
        sources = []
        for row in rows:
            if re.search(r'试卷|真题|exam|测验', row.filename, re.I):
                continue
            excerpt = document_excerpt(row.content, keywords)
            if excerpt:
                sources.append(dict(resource_id=f'document:{row.id}', resource_version=document_version(row),
                    title=row.filename, body=excerpt, options=[], source_kind='document', url=None))
            if len(sources) == 2:
                break
        public_status = 'not_available'
        if run.scope in PUBLIC_SOURCES:
            try:
                sources.append(await asyncio.wait_for(self._public(run.scope), 5.0))
                public_status = 'retrieved'
            except (httpx.HTTPError, ValueError, TimeoutError):
                public_status = 'unavailable'
        return dict(sources=sources, public_status=public_status,
                    retrieved_at=datetime.now(timezone.utc).isoformat())

    async def validate(self, db, run, snapshot):
        """只复核本地可见性和内容；不再联网，不改变已冻结公开片段。"""
        for source in snapshot.get('sources', []):
            if source['source_kind'] == 'document':
                if str(source['resource_id']).startswith('textbook:'):
                    identifier = int(str(source['resource_id']).removeprefix('textbook:'))
                    row = (await db.execute(select(DocumentChunkRow).where(
                        DocumentChunkRow.id == identifier,
                        DocumentChunkRow.kg_graph_id == run.kg_id,
                        visible(DocumentChunkRow, run.stu_id),
                    ).execution_options(populate_existing=True))).scalars().first()
                    if not row or digest(row.chunk_text or '') != source['resource_version']:
                        raise ValueError('教材片段内容或可见性已变化')
                    continue
                identifier = int(source['resource_id'].removeprefix('document:'))
                row = (await db.execute(select(SourceDocument).where(SourceDocument.id == identifier,
                    SourceDocument.kg_graph_id == run.kg_id, visible(SourceDocument, run.stu_id))
                    .execution_options(populate_existing=True))).scalars().first()
                if not row or document_version(row) != source['resource_version']:
                    raise ValueError('补充资料内容或可见性已变化')
            elif source['resource_id'].startswith('public:bfs-'):
                topic = source['resource_id'].removeprefix('public:bfs-')
                if source != curated_bfs_source(run, topic):
                    raise ValueError('精选资料已变化或不属于本小节')
            else:
                entry = PUBLIC_SOURCES.get(run.scope)
                if not entry:
                    raise ValueError('公开教材来源不属于本专题')
                key, _, url = entry
                if (not source_use_allowed(key, 'read_excerpt') or
                    source['resource_id'] != 'public:' + key or source['url'] != url or
                    source['resource_version'] != digest(source['body'])):
                    raise ValueError('公开教材来源不属于本专题')
