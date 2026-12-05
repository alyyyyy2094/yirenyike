"""经结构和答案核验的中序遍历资源；仅受控初始化写入，普通请求不自动造资源。"""
from app.core.unit_of_work import commit_or_flush
import hashlib
import json
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from app.models.learning_run import LearningCatalog, LearningResource, LearningTopic, LearningRun
from app.services.course_scope import load_scope

SCOPE = "binary_tree.inorder"
REVIEW_SOURCE = "内置中序遍历资源审核-v1"
LESSON = """中序遍历对每棵非空二叉树执行三个步骤：先遍历左子树，再访问根节点，最后遍历右子树。
遇到空子树直接返回。只要把当前子树当作一棵完整的小树，同样递归即可。

先修补齐：二叉树中的每个节点至多有左、右两个孩子，左右位置不能交换。
以一个节点为根，它及其后代组成一棵子树；叶节点的左右子树都是空树。
递归调用会暂时保存当前执行位置：inorder(node.left) 返回后，从 visit(node.value) 继续，
而不是从头再遍历当前节点。空树直接返回保证递归能够结束。
自查一：叶节点 X 的访问顺序是什么？先处理空左树，访问 X，再处理空右树，所以只有 X。
自查二：根 A 的左孩子为 B，B 的右孩子为 C，A 没有右孩子。
先进入 B，访问 B 后处理其右子树 C，返回 A 后访问 A，所以结果是 B C A。
不要把进入一次递归函数误当成已经访问该节点；真正输出发生在 visit 一行。

伪代码：
inorder(node):
    if node is None: return
    inorder(node.left)
    visit(node.value)
    inorder(node.right)

例：根为 A，左孩子 B，右孩子 C。先访问 B，再访问 A，最后访问 C，结果为 B A C。
注意：普通二叉树的中序结果不一定按数值排序；只有符合二叉搜索树约束时才有相应的排序性质。
练习时可以画箭头跟踪递归返回的位置；独立验证时不要打开本题提示或参考解答。
"""

# 每项为（节点值，左子树，右子树）；形状不同不依赖标签或题号判断。
TREES = [
    ("D", ("B", ("A", None, None), ("C", None, None)), ("F", ("E", None, None), ("G", None, None))),
    ("A", ("B", None, ("C", None, None)), ("D", None, None)),
    ("K", ("H", ("F", ("D", None, None), None), None), ("M", None, None)),
    ("P", ("L", None, None), ("T", None, ("W", None, ("Z", None, None)))),
    ("M", ("J", None, ("K", None, None)), ("R", ("P", None, None), None)),
    ("S", ("N", ("L", None, None), None), ("Y", ("V", None, None), ("Z", None, None))),
    ("H", ("C", None, ("E", ("D", None, None), None)), None),
    ("A", None, ("F", ("C", None, ("E", None, None)), None)),
    ("R", ("L", ("H", None, None), ("N", None, None)), None),
    ("B", None, ("G", ("D", None, None), ("J", None, None))),
    ("U", ("M", None, ("R", ("P", None, None), ("T", None, None))), ("Z", None, None)),
    ("Q", ("F", ("C", None, ("D", None, None)), None), ("X", None, ("Z", None, None))),
]


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def inorder(tree):
    return [] if tree is None else inorder(tree[1]) + [tree[0]] + inorder(tree[2])


def shape(tree):
    return "." if tree is None else "(" + shape(tree[1]) + shape(tree[2]) + ")"


def describe_tree(tree):
    if tree is None:
        return []
    return [f"{tree[0]}：左孩子 {tree[1][0] if tree[1] else '空'}，右孩子 {tree[2][0] if tree[2] else '空'}"] + describe_tree(tree[1]) + describe_tree(tree[2])


def reviewed_pack():
    result = [dict(code="inorder-reading-v1", title="中序遍历：左子树、根、右子树", kind="material",
                   content={"body": LESSON}, modes=["learn"], tree_shape_id=None, difficulty=None, estimated_minutes=4)]
    shapes = set()
    for index, tree in enumerate(TREES):
        signature = shape(tree)
        if signature in shapes:
            raise ValueError("审核资源不能重复树结构")
        shapes.add(signature)
        answer = inorder(tree)
        if len(set(answer)) != len(answer) or len(answer) < 4:
            raise ValueError("审核树的节点必须唯一且足以区分遍历顺序")
        choices = [answer, list(reversed(answer)), answer[1:] + answer[:1], answer[-1:] + answer[:-1]]
        if len({tuple(row) for row in choices}) != 4:
            raise ValueError("审核题的四个选项必须互不重复")
        # 正确选项位置轮换，避免整批总为同一个字母；答案由树递归求出并再校验。
        offset = index % 4
        choices = choices[offset:] + choices[:offset]
        letter = "ABCD"[choices.index(answer)]
        options = [f"{'ABCD'[i]}. {' '.join(values)}" for i, values in enumerate(choices)]
        if options["ABCD".index(letter)].split(". ", 1)[1] != " ".join(inorder(tree)):
            raise ValueError("审核答案与中序遍历结果不一致")
        content = dict(question_description=f"根节点为 {tree[0]} 的二叉树如下。请选择其中序遍历序列。\n" + "\n".join(describe_tree(tree)),
                       question_options=options, question_answer=letter, question_type="single_choice",
                       question_explanation="按左子树、根、右子树递归访问，结果为：" + " ".join(answer),
                       hint="先找到最左边尚未访问的非空节点；每次完成左子树后再访问当前根。", tree=tree)
        result.append(dict(code=f"inorder-tree-{index + 1:02d}", title=f"中序遍历{'练习' if index < 2 else '独立验证'} {index + 1}",
                           kind="question", content=content, modes=["practice"] if index < 2 else ["independent_check"],
                           tree_shape_id="shape:" + digest(signature), difficulty=2 if index < 6 else 3, estimated_minutes=3))
    return result


def resource_version(resource):
    fields = ("course_id", "code", "title", "kind", "scope", "content", "modes", "tree_shape_id", "difficulty", "estimated_minutes", "review_source")
    return "sha256:" + digest({name: getattr(resource, name) for name in fields})


async def verify_catalog(db, course_id, scope=SCOPE):
    try:
        course, data, nodes = await load_scope(db, course_id)
    except (ValueError, RuntimeError, TimeoutError):
        raise HTTPException(503, "课程图事实暂不可读") from None
    catalog = await db.get(LearningTopic, (course_id, scope), populate_existing=True)
    if catalog is None and scope == SCOPE:
        catalog = await db.get(LearningCatalog, course_id, populate_existing=True)
    if catalog is None:
        raise HTTPException(409, "此课程尚未准备该专题的已审核资源")
    node = nodes.get(catalog.node_name)
    uid_count = sum(n.get("uid") == catalog.node_uid for n in data.get("nodes", []))
    if course.kg_id != catalog.kg_id or not node or node.get("uid") != catalog.node_uid or uid_count != 1:
        raise HTTPException(409, "课程图或能力身份已变化，需要重新审核资源")
    return catalog


async def install_catalog(db, course_id, node_uid):
    course, data, nodes = await load_scope(db, course_id, lock=True)
    choices = [(name, node) for name, node in nodes.items() if node.get("uid") == node_uid]
    if len(choices) != 1 or sum(n.get("uid") == node_uid for n in data.get("nodes", [])) != 1:
        raise ValueError("能力 UID 必须在当前图中唯一存在")
    name, _ = choices[0]
    # 名字已由既有图谱出口归一化；CLI 明确指定 UID，不能凭题名猜挂节点。
    catalog = await db.get(LearningCatalog, course_id)
    if catalog and catalog.kg_id != course.kg_id:
        raise ValueError("课程资源容器不允许隐式更换图谱")
    if catalog and catalog.node_uid != node_uid:
        bound = await db.get(LearningTopic, (course_id, SCOPE))
        old_resource = (await db.execute(select(LearningResource.id).where(LearningResource.course_id == course_id, LearningResource.scope == SCOPE).limit(1))).first()
        old_run = (await db.execute(select(LearningRun.id).where(LearningRun.course_id == course_id, LearningRun.scope == SCOPE).limit(1))).first()
        if bound or old_resource or old_run:
            raise ValueError("已有中序资源身份不允许隐式改挂；请先处理旧任务")
        # 允许先装其他专题再首次安装中序；只有旧兼容锚点改变，其他专题身份保留。
        catalog.node_name, catalog.node_uid = name, node_uid
    if catalog is None:
        catalog = LearningCatalog(course_id=course_id, kg_id=course.kg_id, node_name=name, node_uid=node_uid, revision=1)
        db.add(catalog)
        await db.flush()
    changed = 0
    for item in reviewed_pack():
        key = str(uuid5(NAMESPACE_URL, f"learning:{course_id}:{item['code']}"))
        resource = await db.get(LearningResource, key)
        if resource is None:
            resource = LearningResource(id=key, course_id=course_id, scope=SCOPE, review_source=REVIEW_SOURCE, **item)
            resource.version = resource_version(resource)
            resource.reviewed = True
            db.add(resource)
            changed += 1
        else:
            expected = LearningResource(id=key, course_id=course_id, scope=SCOPE, review_source=REVIEW_SOURCE, **item)
            expected_version = resource_version(expected)
            if resource.version != expected_version or resource_version(resource) != resource.version or not resource.reviewed:
                for field, value in item.items():
                    setattr(resource, field, value)
                resource.review_source, resource.scope = REVIEW_SOURCE, SCOPE
                resource.version, resource.reviewed = expected_version, True
                changed += 1
    if changed:
        catalog.revision += 1
    topic_row = await db.get(LearningTopic, (course_id, SCOPE))
    if topic_row is None:
        db.add(LearningTopic(course_id=course_id, scope=SCOPE, kg_id=catalog.kg_id,
                            node_name=catalog.node_name, node_uid=catalog.node_uid, revision=catalog.revision))
    else:
        topic_row.revision = catalog.revision
    await commit_or_flush(db)
    return dict(course_id=course_id, node_uid=node_uid, catalog_version=catalog.revision, resources=13, changed=changed)
