"""逐小节硬过滤回归：只读调用问答准备，核对来源全部属于当前小节。

不创建问答行、不调用模型、不写学习账本。输出 JSON 供教师审校抽样与回归记录。
"""
import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

os.environ["DEBUG"] = "false"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.database import async_session, engine
from app.models import Student
from app.models.document_chunk import DocumentChunkRow
from app.models.learning_run import LearningResource
from app.schemas.learning_section import AskSectionRequest
from app.services.course_scope import load_scope
from app.services.learning_chapter_service import LEGACY_TOPIC_SECTIONS
from app.services.learning_section_ask_service import LearningSectionAskService
from app.services.learning_target_service import build_index, direct_sections


def _chunk_path(row) -> str:
    value = (row.chunk_metadata or {}).get('chapter_path') or ''
    return ' / '.join(str(item) for item in value) if isinstance(value, (list, tuple)) else str(value)


def _rule_local(resource, section_uid: str, section_name: str, index) -> bool:
    scope = str(resource.scope or '')
    if scope == f'node:{section_uid}' or scope == f'node:{section_name}':
        return True
    if scope.startswith('node:'):
        node = index.nodes_by_uid.get(scope[5:].strip())
        rows = direct_sections(index, node) if node else []
        return len(rows) == 1 and str(rows[0].get('uid') or '') == section_uid
    return LEGACY_TOPIC_SECTIONS.get(scope) == section_name


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--student-id', type=int, default=None)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[3] / '_dbbackup' / 'section-ask-regression-20261109.json')
    args = parser.parse_args()
    async with async_session() as db:
        student = args.student_id or await db.scalar(select(Student.stu_id).order_by(Student.stu_id).limit(1))
        if not student:
            raise SystemExit('没有可用学生')
        course, graph_data, _ = await load_scope(db, 1)
        index = build_index(graph_data)
        sections = sorted(
            index.sections.values(),
            key=lambda node: [int(item) for item in re.match(r'^(\d+)\.(\d+)', node.get('name', '')).groups()],
        )
        service = LearningSectionAskService()
        rows, failures, no_sources = [], [], []
        for section in sections:
            uid, name = str(section.get('uid') or ''), str(section.get('name') or '')
            question = f'请只根据本节教材解释 {name} 的核心规则，并指出一个常见易错点。'
            body = AskSectionRequest(request_id=f'regression-{uid}', course_id=1, section_uid=uid, question=question)
            try:
                _, diagnosis, sources, errors, _ = await service.prepare(db, student, body)
            except Exception as error:
                failures.append({'section': name, 'reason': f'{type(error).__name__}: {error}'})
                continue
            isolated, reasons = True, []
            for source in sources:
                if source['kind'] == 'textbook':
                    chunk = await db.get(DocumentChunkRow, int(source['source_id']))
                    if chunk is None or chunk.kg_graph_id != course.kg_id or name not in _chunk_path(chunk):
                        isolated = False
                        reasons.append(f"教材来源不在本节: {source['source_id']}")
                else:
                    resource = await db.get(LearningResource, source['source_id'])
                    if resource is None or not _rule_local(resource, uid, name, index):
                        isolated = False
                        reasons.append(f"规则来源不在本节: {source['source_id']}")
            if not sources:
                no_sources.append(name)
            if not isolated:
                failures.append({'section': name, 'reason': '; '.join(reasons), 'sources': sources})
            rows.append({
                'section_uid': uid, 'section_name': name, 'source_count': len(sources),
                'isolated': isolated, 'sources': sources, 'recent_errors': len(errors),
                'example_question': question,
            })
    await engine.dispose()
    result = {
        'student_id': student, 'course_id': 1, 'section_count': len(sections),
        'isolated_count': sum(1 for row in rows if row['isolated']),
        'no_sources': no_sources, 'failures': failures, 'sections': rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: result[key] for key in ('student_id', 'section_count', 'isolated_count', 'no_sources', 'failures')},
                     ensure_ascii=False, indent=2))
    print(f'已写入 {args.output}')
    if failures:
        raise SystemExit(1)


if __name__ == '__main__':
    asyncio.run(main())
