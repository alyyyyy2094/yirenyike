"""外部题型目录及经本站规则复算的练习适配。"""
from random import Random
import re

from app.services.learning_example_algorithms import bfs_trace, circular_queue_trace
from app.services.learning_exercise_features import bfs_duplicate_checkpoint, queue_boundaries
from app.services.learning_checkpoint_coaching import hash_checkpoint_fields
from app.services.learning_reviewed_questions import by_section
from app.services.learning_source_review import reviewed_link, source_use_allowed
from app.services.learning_verification_rules import VerificationInstance, _optionize


_BFS_EXERCISE = {
    "id": "opendsa.bfs-trace.v1",
    "title": "BFS 读图推演",
    "section_code": "6.3",
    "method": "bfs",
    "publisher": "OpenDSA",
    "url": "https://opendsa-server.cs.vt.edu/OpenDSA/AV/Graph/BFSPE.html",
    "catalog_url": "https://splice.cs.vt.edu/catalog/item/13485",
    "license": "MIT",
    "license_url": "https://github.com/OpenDSA/OpenDSA/blob/master/MIT-license.txt",
}

_QUEUE_EXERCISE = {
    **_BFS_EXERCISE,
    "id": "opendsa.circular-queue-trace.v1",
    "title": "循环队列操作推演",
    "section_code": "3.3",
    "method": "circular_counter",
    "url": "https://splice.cs.vt.edu/catalog/item/13274",
    "catalog_url": "https://splice.cs.vt.edu/catalog/item/13274",
}
_MIT_BFS = {
    "id": "mit-6006.bfs-ps5.v1",
    "title": "MIT 6.006 作业 5 · 第 5-1(c) 题 BFS/DFS 访问顺序",
    "section_code": "6.3",
    "method": "bfs",
    "publisher": "MIT OpenCourseWare",
    "url": "https://ocw.mit.edu/courses/6-006-introduction-to-algorithms-spring-2020/resources/mit6_006s20_ps5_questions/",
    "guide": "第 5-1(c) 题要求按指定邻接顺序做广度优先遍历并记录访问顺序。",
}
_CHALMERS_BFS = {
    "id": "chalmers.bfs-a1d.v1",
    "title": "Chalmers 图练习 A1(d) · BFS 读图",
    "section_code": "6.3",
    "method": "bfs",
    "publisher": "Chalmers University of Technology",
    "url": "https://chalmersgu-data-structure-courses.github.io/general-course-information/exercises/6-graphs.html#undirected-graphs-a",
    "guide": "在无向图练习 A1(d) 中按给定起点和字母顺序逐步选择下一个访问点。",
}
_TORONTO_QUEUE = {
    "id": "toronto-esc190.circular-queue-q5.v1",
    "title": "多伦多大学 ESC190 期末第 5 题 · 循环队列",
    "section_code": "3.3",
    "method": "circular_counter",
    "publisher": "University of Toronto",
    "url": "https://www.cs.toronto.edu/~guerzhoy/190/exam/2024/paper.pdf#page=6",
    "guide": "第 5 题展示环形数组的入队、出队和回绕。站内作答请按题面定义的下标口径。",
}
_LEETCODE_QUEUE = {
    "id": "leetcode.circular-queue-622.v1",
    "title": "LeetCode 622 · 设计循环队列",
    "section_code": "3.3",
    "method": "circular_counter",
    "publisher": "LeetCode",
    "url": "https://leetcode.com/problems/design-circular-queue/description/",
    "guide": "固定容量循环队列编程题，可对照入队、出队和队头读值练习。",
}
_ODS_BFS = {
    "id": "ods.graph-connectivity-12-4.v1",
    "title": "Open Data Structures · 练习 12.4",
    "section_code": "6.3", "method": "bfs", "publisher": "Pat Morin",
    "url": "https://opendatastructures.org/ods-python/12_4_Discussion_Exercises.html",
    "guide": "据伪代码版的连通性练习改编成单选题，许可 CC BY 2.5 CA。",
}
_ODS_QUEUE = {
    "id": "ods.arrayqueue-2-3.v1",
    "title": "Open Data Structures · 2.3 ArrayQueue",
    "section_code": "3.3", "method": "circular_counter", "publisher": "Pat Morin",
    "url": "https://opendatastructures.org/ods-python/2_3_ArrayQueue_Array_Based_.html",
    "guide": "据伪代码版的环形数组入队规则改编成单选题，许可 CC BY 2.5 CA。",
}
_TREE_EXERCISES = {
    mode: {
        **_BFS_EXERCISE, "id": f"opendsa.tree-{method}.v1", "title": f"二叉树{label}点选",
        "section_code": "5.3", "method": method,
        "url": f"https://opendsa-server.cs.vt.edu/OpenDSA/AV/Binary/{exercise}",
        "catalog_url": "https://opendsa-server.cs.vt.edu/ODSA/Books/Catalog/html/BinaryTreeTraversal.html",
    }
    for mode, method, label, exercise in (
        ("pre", "preorder", "先序", "btTravPreorderPRO.html"),
        ("in", "inorder", "中序", "btTravInorderPRO.html"),
        ("post", "postorder", "后序", "btTravPostorderPRO.html"),
    )
}


EXTERNAL_EXERCISES = (
    _BFS_EXERCISE, _ODS_BFS, _MIT_BFS, _CHALMERS_BFS,
    _QUEUE_EXERCISE, _ODS_QUEUE, _TORONTO_QUEUE, _LEETCODE_QUEUE,
    *_TREE_EXERCISES.values(),
)
_PILOT_REFERENCES = {
    "bfs": (_BFS_EXERCISE, {"visit_order": _MIT_BFS, "next_vertex": _CHALMERS_BFS}),
    "circular_queue": (_QUEUE_EXERCISE, {"queue_trace": _TORONTO_QUEUE, "queue_result": _LEETCODE_QUEUE}),
}


def publish_exercise(exercise: dict, *, include_links: bool = True) -> dict:
    entry = exercise["source"]
    reviewed = reviewed_link(entry)
    attribution = reviewed or entry
    if not include_links or reviewed is None:
        attribution = {**attribution, "url": "", "catalog_url": "", "license_url": "", "alternate_url": ""}
    return {**exercise, "source": attribution}


def exercise_references(section_code: str, method: str = "") -> list[dict]:
    method = "circular_counter" if method == "circular_queue" else method
    return [link for entry in EXTERNAL_EXERCISES
            if entry["section_code"] == section_code and method in ("", entry["method"])
            and (link := reviewed_link({"kind": "exercise", "language": "英文", **entry})) is not None]


def exercise_candidates(section_code: str, method: str = "") -> list[dict]:
    result = exercise_references(section_code, method)
    for row in by_section().get(section_code, ()):
        if method and row.method and row.method != method:
            continue
        result.append({
            "id": row.question_id,
            "title": f"{row.knowledge_id} · {row.item_kind}",
            "section_code": row.section_code,
            "method": row.method,
            "publisher": "一人一课 P6 审核题库",
            "url": "",
            "catalog_url": "",
            "license": "internal",
            "question_type": row.question_type,
            "difficulty": row.difficulty,
            "review_status": row.review_status,
            "teacher_review": row.teacher_review,
            "structure_signature": row.structure_signature,
        })
    return result


QUEUE_FIELDS = ("front", "rear", "count")


def adapt_queue_exercise(content: dict, *, targeted: bool = False) -> None:
    problem = content["source"]["instance"]
    operations = [value for _, value in problem["operations"]]
    steps = circular_queue_trace(problem["capacity"], operations)
    if targeted:
        # 优先核对回绕或被拒绝的操作，再核对终态。
        boundary = queue_boundaries(problem["capacity"], operations, steps)
        checkpoint = next((boundary[key] + 1 for key in ("full_rejection", "wraparound", "empty_rejection")
                           if key in boundary and boundary[key] < len(steps) - 1), None)
        if checkpoint is None:
            checkpoint = 2 + int(content["variant_id"][-8:], 16) % (len(steps) - 2)
        numbers = (checkpoint, len(steps))
    else:
        numbers = (len(steps) // 3, len(steps) * 2 // 3, len(steps))
    checkpoints = [step for step in steps if step["number"] in numbers]
    labels = [f"第 {step['number']} 步 {field}" for step in checkpoints for field in QUEUE_FIELDS]
    values = [str(step[field]) for step in checkpoints for field in QUEUE_FIELDS]
    moves = "、".join(f"{i}) " + ("出队" if value is None else f"入队 {value}")
                      for i, value in enumerate(operations, 1))
    content.update(
        question_type="Fill_blanks", answer_fields=labels, question_options={},
        question_answer=",".join(values),
        question_description=f"容量 {problem['capacity']}，从空队列开始。队满跳过入队，队空跳过出队。"
                             "front 指向队头，rear 指向下一写入位置，下标从 0 开始并按容量取模。"
                             "请预测各检查点的三个值。",
        question_explanation="\n\n".join(
            f"第 {step['number']} 步：{step['text']} front={step['front']}，rear={step['rear']}，count={step['count']}。"
            for step in steps
        ),
        external_exercise=dict(source=_QUEUE_EXERCISE.copy(), form="circular_trace", capacity=problem["capacity"],
                               operations=operations, checkpoints=[step["number"] for step in checkpoints]),
    )
    # 普通练习记录也保留完整的题面，活动页已用结构化操作列表显示。
    content["question_description"] += f" 操作顺序：{moves}。"


def queue_deviation(question: dict, answer: str) -> tuple[str, str, str] | None:
    for label, expected, chosen in zip(question["answer_fields"], question["question_answer"].split(","), answer.split(",")):
        if expected != chosen:
            return label, expected, chosen
    return None


def adapt_hash_exercise(content: dict) -> None:
    instance = content["source"]["instance"]
    size, keys = instance["size"], instance["keys"]
    labels, values, paths = hash_checkpoint_fields(size, keys)
    content.update(
        question_type="Fill_blanks", answer_fields=labels, field_input="integer", question_options={},
        question_answer=",".join(map(str, values)),
        question_description=f"哈希表长度 {size}，从空表开始，H(key)=key mod {size}。"
                             f"依次插入 {', '.join(map(str, keys))}，填写每个关键字最终写入的下标。",
        question_explanation="\n\n".join(
            f"插入 {key} 时依次探测 {' → '.join(map(str, path))}，写入下标 {path[-1]}。"
            for key, path in zip(keys, paths)
        ),
    )


def adapt_tree_exercise(content: dict) -> None:
    problem = content["source"]["instance"]
    mode = problem["mode"]
    tokens = iter(re.findall(r"\d+|空|[(),]", problem["tree"]))
    root = next(tokens)
    nodes, edges = [], []

    def walk(node, following):
        nodes.append(dict(id=node, label=node))
        if following != "(":
            return following
        for bit in ("0", "1"):
            child = next(tokens)
            following = next(tokens, None)
            if child != "空":
                edges.append(dict(**{"from": node, "to": child}, label=bit))
                walk(child, following)
        return next(tokens, None)

    walk(root, next(tokens, None))
    correct = [str(value) for value in problem[mode]]
    content.update(
        question_type="Fill_blanks", question_options={}, question_answer=",".join(correct),
        answer_fields=[f"第 {i} 个节点" for i in range(1, len(correct) + 1)],
        diagram=dict(root=root, nodes=nodes, edges=edges),
        external_exercise=dict(source=_TREE_EXERCISES[mode].copy(), form="tree_order"),
    )
    content["question_description"] = content["question_description"].replace("序列是（ ）。", "序列是什么？请按顺序点选节点。")


def bfs_exercise_answer(form: str, order: list[str], steps: list[dict], checkpoint: int = 2) -> str:
    if form == "next_vertex":
        return steps[checkpoint]["queue"][0]
    if form == "queue_state":
        return " → ".join(steps[checkpoint]["queue"])
    return " ".join(order)


def adapt_bfs_exercise(instance: VerificationInstance, content: dict, form: str, *, targeted: bool = False) -> None:
    """保留审核规则和图的曝光签名，只改变同一实例的提问方式。"""
    graph = instance.source["instance"]
    edges = [(str(a), str(b)) for a, b in graph["edges"]]
    vertices = [str(node) for node in range(1, graph["size"] + 1)]
    order, steps = bfs_trace(edges, "1")
    checkpoint_index = 2
    if targeted and form != "visit_order":
        candidates = [index for index in range(2, len(steps) - 1) if len(steps[index]["queue"]) >= 2]
        duplicate = bfs_duplicate_checkpoint(edges, "1") if form == "queue_state" else None
        if duplicate is not None:
            checkpoint_index = duplicate
        elif candidates:
            checkpoint_index = candidates[int(instance.signature[-8:], 16) % len(candidates)]
    introduction = (
        "从顶点 1 开始做 BFS。取队首进行访问，把尚未标记的邻点按编号升序入队，入队时标记。"
        f"无向边为 {'、'.join(f'{a}–{b}' for a, b in edges)}。"
    )
    visited = []
    answer = bfs_exercise_answer(form, order, steps, checkpoint_index)
    if form == "visit_order":
        question = "完整访问顺序是什么？"
        distractors = sorted(instance.options.values())
    else:
        checkpoint = steps[checkpoint_index]
        visited = checkpoint["order"]
        queue = checkpoint["queue"]
        prefix = "、".join(visited)
        if form == "next_vertex":
            question = f"已依次访问 {prefix}，并处理了它们的邻点。下一步应访问哪个顶点？"
            distractors = [*queue[1:], *(vertex for vertex in vertices if vertex not in visited), *visited]
        else:
            question = f"访问 {prefix} 并处理完它们的邻点后，队列从队首到队尾是什么？"
            distractors = [
                " → ".join(queue[::-1]), " → ".join([*queue, visited[-1]]),
                " → ".join(queue[1:]) or "空队列", " → ".join([visited[-1], *queue]),
            ]
            if targeted and duplicate is not None:
                _, late = bfs_trace(edges, "1", late_marking=True)
                distractors.insert(0, " → ".join(late[checkpoint_index]["queue"]))

    options, key = _optionize(answer, distractors, Random(f"{_BFS_EXERCISE['id']}:{form}:{instance.signature}"))
    explanation = "\n\n".join(
        f"访问 {step['active']} 后，队列是 {' → '.join(step['queue']) or '空队列'}。"
        for step in steps[1:]
    )
    content.update(
        question_description=introduction + question,
        question_options=options,
        question_answer=key,
        question_explanation=f"**{answer}**\n\n{explanation}",
        external_exercise={
            "source": _BFS_EXERCISE.copy(),
            "form": form,
            "graph": {"vertices": vertices, "edges": edges},
            "visited": visited,
            **({"checkpoint": checkpoint_index} if targeted and form != "visit_order" else {}),
        },
    )


def exercise_reference(method: str, *, form: str = "", reference_id: str | None = None) -> dict | None:
    if method not in _PILOT_REFERENCES:
        return None
    primary, related = _PILOT_REFERENCES[method]
    if reference_id is not None:
        # 恢复题面须匹配原出处，避免撤回时被替换成另一出版社。
        entry = next((row for row in (primary, *related.values()) if row["id"] == reference_id), None)
        return reviewed_link(entry) if entry else None
    return reviewed_link(related.get(form, primary)) or reviewed_link(primary)


def inline_exercise_reference(reference_id: str) -> dict | None:
    if not source_use_allowed(reference_id, "inline_practice"):
        return None
    entry = next((row for row in EXTERNAL_EXERCISES if row["id"] == reference_id), None)
    return reviewed_link(entry) if entry else None
