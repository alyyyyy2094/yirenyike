"""栈资源审核包：教材原文快照、共享题库练习和程序复算的新操作变式。"""
from app.core.unit_of_work import commit_or_flush
import re
from uuid import NAMESPACE_URL, uuid5
from app.models import Question
from app.models.learning_run import LearningCatalog, LearningResource, LearningTopic
from app.services.course_scope import load_scope
from app.services.learning_catalog import digest, resource_version

SCOPE = "stack.lifo"
REVIEW_SOURCE = "教材3.1与共享题快照及操作模拟复核-v1"
# 1 表示压入下一个元素，0 表示弹出；结构签名不依赖元素标签。
PATTERNS = ("111000", "110100", "101100", "11101000", "11011000", "11100100", "10111000", "11010100", "11110000", "1110101000")


def simulate(pattern):
    stack, output, next_value = [], [], 1
    for step in pattern:
        if step == "1":
            stack.append(next_value)
            next_value += 1
        elif stack:
            output.append(stack.pop())
        else:
            raise ValueError("审核序列不能空栈出栈")
    if stack or not output:
        raise ValueError("审核序列必须最终清空栈")
    return output


def possible(output):
    stack, cursor = [], 0
    for n in range(1, len(output) + 1):
        stack.append(n)
        while stack and cursor < len(output) and stack[-1] == output[cursor]:
            stack.pop()
            cursor += 1
    return cursor == len(output)


def reviewed_stack_pack(lesson, source_question):
    if "后进先出" not in lesson or "栈模拟" not in lesson:
        raise ValueError("教材摘录缺少本专题概念与序列判断方法")
    q = source_question
    if q.question_type != "single_choice" or "不可能" not in q.question_description or "1、2、3、4、5" not in q.question_description:
        raise ValueError("本次审核只支持明确核对过的五元素出栈序列题，不能泛化为任意旧题审核")
    if not isinstance(q.question_options, dict) or set(q.question_options) != set("ABCD"):
        raise ValueError("来源题选项不符合审核结构")
    invalid = []
    for letter, text in q.question_options.items():
        values = [int(v) for v in re.findall(r"\d+", text)]
        if sorted(values) != [1, 2, 3, 4, 5]:
            raise ValueError("来源题不是五元素排列")
        if not possible(values):
            invalid.append(letter)
    if invalid != [q.question_answer]:
        raise ValueError("模拟复核答案与原题不一致，不能准入")
    origin = {key: getattr(q, key) for key in ("question_id", "question_description", "question_options", "question_answer", "question_explanation", "kg_id", "kg_node_uid")}
    result = [dict(code="stack-reading-v1", title="栈：后进先出与序列模拟", kind="material", modes=["learn"],
        content=dict(body=lesson, source=dict(kind="repository_textbook", section="3.1 栈的定义与实现", digest=digest(lesson))),
        tree_shape_id=None, difficulty=None, estimated_minutes=4),
        dict(code="stack-bank-practice-v1", title="题库练习：判断出栈序列是否合法", kind="question", modes=["practice"], tree_shape_id=None,
             difficulty=q.question_difficulty or 3, estimated_minutes=4,
             content=dict(question_description=q.question_description,
                 question_options=[f"{k}. {q.question_options[k]}" for k in "ABCD"], question_answer=q.question_answer,
                 question_type="single_choice", question_explanation="按入栈顺序模拟；每次只能弹出栈顶。B 在弹出3后要求越过2弹出1，因此不可能，其余序列均可模拟完成。",
                 hint="画出当前栈；下一次出栈只能取栈顶，不能跳过上面的元素。",
                 source=dict(kind="reviewed_question_snapshot", question_id=q.question_id, version="sha256:"+digest(origin))))]
    for i, pattern in enumerate(PATTERNS):
        answer = simulate(pattern)
        options = [answer, list(reversed(answer)), answer[1:]+answer[:1], answer[-1:]+answer[:-1]]
        unique = []
        for option in options:
            if option not in unique:
                unique.append(option)
        # 三元素时旋转/反转可能重复，补入不同排列作为明确干扰项。
        from itertools import permutations
        for option in permutations(answer):
            if len(unique) == 4:
                break
            if list(option) not in unique:
                unique.append(list(option))
        offset = i % 4
        unique = unique[offset:] + unique[:offset]
        next_value, instructions = 1, []
        for step in pattern:
            if step == "1":
                instructions.append(f"入栈 {next_value}")
                next_value += 1
            else:
                instructions.append("出栈")
        content = dict(question_description="初始栈为空，依次执行：" + "；".join(instructions) + "。请选择实际出栈顺序。",
            question_options=[f"{'ABCD'[j]}. {' '.join(map(str, option))}" for j, option in enumerate(unique)],
            question_answer="ABCD"[unique.index(answer)], question_type="single_choice",
            question_explanation="每次只弹出当前栈顶，实际出栈顺序为：" + " ".join(map(str, answer)),
            hint="逐步维护栈底到栈顶的列表，入栈加到末尾，出栈取走末尾。",
            variant_id="stack-pattern:" + digest(pattern), source=dict(kind="derived_verified_variant", basis="教材3.1后进先出", pattern=pattern))
        result.append(dict(code=f"stack-check-{i+1:02d}", title=f"栈操作独立验证 {i+1}", kind="question", content=content,
                           modes=["independent_check"], tree_shape_id=None, difficulty=2 if i < 3 else 3, estimated_minutes=3))
    return result


async def install_stack(db, course_id, node_uid, lesson, question_id):
    course, data, nodes = await load_scope(db, course_id, lock=True)
    choices = [(name, n) for name, n in nodes.items() if n.get("uid") == node_uid]
    if len(choices) != 1 or sum(n.get("uid") == node_uid for n in data.get("nodes", [])) != 1:
        raise ValueError("需明确指定当前课程图中唯一的能力 UID")
    q = await db.get(Question, question_id)
    if not q or not q.is_public or (q.course_id, q.kg_id, q.kg_node_uid, q.kg_node_name) != (course_id, course.kg_id, node_uid, choices[0][0]):
        raise ValueError("来源练习题必须共享且精确绑定当前能力")
    pack = reviewed_stack_pack(lesson, q)
    catalog = await db.get(LearningCatalog, course_id)
    if catalog is None:
        # 旧表作为课程资源容器；只有 scope=inorder 的兼容回退才使用它的旧锚点。
        catalog = LearningCatalog(course_id=course_id, kg_id=course.kg_id, node_name=choices[0][0], node_uid=node_uid, revision=1)
        db.add(catalog)
        await db.flush()
    existing = await db.get(LearningTopic, (course_id, SCOPE))
    if existing and (existing.kg_id, existing.node_name, existing.node_uid) != (course.kg_id, choices[0][0], node_uid):
        raise ValueError("已有专题不允许隐式改挂")
    if existing is None:
        existing = LearningTopic(course_id=course_id, scope=SCOPE, kg_id=course.kg_id, node_name=choices[0][0], node_uid=node_uid, revision=1)
        db.add(existing)
    changed = 0
    for item in pack:
        key = str(uuid5(NAMESPACE_URL, f"learning:{course_id}:{item['code']}"))
        expected = LearningResource(id=key, course_id=course_id, scope=SCOPE, review_source=REVIEW_SOURCE, **item)
        version = resource_version(expected)
        row = await db.get(LearningResource, key)
        if row is None:
            expected.version, expected.reviewed = version, True
            db.add(expected)
            changed += 1
        elif not row.reviewed or row.version != version or resource_version(row) != version:
            for field, value in item.items():
                setattr(row, field, value)
            row.version, row.reviewed, row.review_source = version, True, REVIEW_SOURCE
            changed += 1
    if changed:
        existing.revision += 1
    await commit_or_flush(db)
    return dict(course_id=course_id, scope=SCOPE, resources=len(pack), changed=changed, catalog_version=existing.revision)
