"""从已提交的树、图遍历记录生成小测，核对具体步骤。"""
from random import Random

from app.services.learning_example_algorithms import bfs_trace
from app.services.learning_external_exercises import bfs_exercise_answer
from app.services.learning_goal_focus import METHOD_NAMES
from app.services.learning_section_rules import _BinNode, _inorder, _levelorder, _postorder, _preorder
from app.services.learning_trace_evidence import TreeChildren, inorder_trace


SKILLS = {
    "bfs_queue": ("队列状态", "按顺序取队首，把新发现的邻点接到队尾。"),
    "bfs_discovery": ("发现与入队标记", "顶点首次入队就标记，避免经不同路径反复入队。"),
    "tree_order": ("本次遍历的访问顺序", "区分根、左子树、右子树及它们的访问时机。"),
    "tree_trace": ("在局部树上执行规则", "在新的小树上应用本次遍历规则，追踪访问顺序。"),
}
TREE_ORDERS = {
    "pre": ("preorder", _preorder, "根、左子树、右子树"),
    "in": ("inorder", _inorder, "左子树、根、右子树"),
    "post": ("postorder", _postorder, "左子树、右子树、根"),
    "level": ("levelorder", _levelorder, "从上到下逐层，同层从左到右"),
}


def traversal_family(content):
    source = (content or {}).get("source") or {}
    if source.get("kind") != "verified_variant" or source.get("rule_version") != "v1":
        return None
    instance = source.get("instance") or {}
    rule = source.get("rule_id")
    if rule == "section.6.3.v1" and instance.get("method") == "bfs":
        return "bfs"
    mode = instance.get("mode")
    if mode in TREE_ORDERS and rule in ("section.5.3.v1", f"section.5.3.{TREE_ORDERS[mode][0]}.v1"):
        return "tree"
    return None


def _probe(rng, skill_id, question, expected, alternatives, explanation):
    values = [expected, *alternatives]
    rng.shuffle(values)
    return dict(id=skill_id, skill_id=skill_id, question=question,
                options=[dict(value=key, text=value) for key, value in zip("ABCD", values)],
                expected="ABCD"[values.index(expected)], explanation=explanation)


def _bfs_checks(rng):
    start, left, right, shared = sorted(rng.sample("ABCDEFGHJKLMNP", 4))
    edges = [(start, left), (start, right), (left, shared), (right, shared)]
    _, trace = bfs_trace(edges, start)
    expected = " → ".join(trace[2]["queue"])
    graph = f"无向图的边是 {start}–{left}、{start}–{right}、{left}–{shared}、{right}–{shared}，邻点按字母顺序处理。"
    return [
        _probe(rng, "bfs_queue", graph + f"从 {start} 做 BFS，处理完 {left} 的邻点后，队列从队首到队尾是什么？",
               expected, [f"{shared} → {right}", f"{right}", f"{left} → {right} → {shared}"],
               f"{right} 已在队首，新发现的 {shared} 加到队尾。队列是 {expected}。"),
        _probe(rng, "bfs_discovery", graph + f"{shared} 已经由 {left} 入队。这时处理 {right}，该怎样处理邻点 {shared}？",
               f"跳过 {shared}，它首次入队时已标记",
               [f"再次把 {shared} 加到队尾", f"把 {shared} 提到队首", f"把 {shared} 移出队列"],
               f"{shared} 已在首次入队时标记，仍留在原来的队列位置。"),
    ]


def _tree_checks(rng, mode):
    method, walk, rule = TREE_ORDERS[mode]
    name = METHOD_NAMES[method]
    root, left, right, tip = (_BinNode(value) for value in rng.sample("ABCDEFGHJKLMNP", 4))
    root.left, root.right, left.right = left, right, tip
    expected = " → ".join(walk(root))
    return [
        _probe(rng, "tree_order", f"判断一棵子树的{name}顺序时，应采用哪条规则？", rule,
               [item[2] for key, item in TREE_ORDERS.items() if key != mode], f"{name}的规则是{rule}。"),
        _probe(rng, "tree_trace",
               f"{root.value} 的左、右孩子分别是 {left.value} 和 {right.value}，{left.value} 只有右孩子 {tip.value}。这棵树的{name}序列是什么？",
               expected, [" → ".join(item[1](root)) for key, item in TREE_ORDERS.items() if key != mode],
               f"按{name}规则执行，得到 {expected}。"),
    ]


def traversal_comparison(content, answer, reference_answer):
    """按冻结规则核对已提交的序列，返回首个可观察差异的位置。"""
    family = traversal_family(content)
    instance = content["source"]["instance"]
    if family == "bfs":
        order, steps = bfs_trace([tuple(map(str, edge)) for edge in instance["edges"]], "1")
        exercise = content.get("external_exercise") or {}
        recomputed = bfs_exercise_answer(exercise.get("form", "visit_order"), order, steps,
                                         exercise.get("checkpoint", 2))
    elif instance["mode"] == "in" and (diagram := content.get("diagram")):
        nodes = {node["id"]: {"left": None, "right": None} for node in diagram["nodes"]}
        for edge in diagram["edges"]:
            side = {"0": "left", "1": "right"}[edge["label"]]
            if nodes[edge["from"]][side] is not None or edge["to"] not in nodes:
                raise ValueError("冻结树形含有无效的子树")
            nodes[edge["from"]][side] = edge["to"]
        tree = {node: TreeChildren(**pair) for node, pair in nodes.items()}
        recomputed = " ".join(event["node"] for event in inorder_trace(diagram["root"], tree)
                              if event["action"] == "visit")
    else:
        recomputed = " ".join(map(str, instance[instance["mode"]]))
    expected = recomputed.replace(" → ", " ").split()
    if (content.get("external_exercise") or {}).get("form") == "tree_order":
        reference = reference_answer.split(",")
        selected = answer.split(",")
    else:
        options = content["question_options"]
        reference = options[reference_answer].replace(" → ", " ").split()
        selected = options[answer].replace(" → ", " ").split()
    if expected != reference:
        raise ValueError("遍历记录与参考答案不一致")
    difference = next((i for i, (a, b) in enumerate(zip(selected, expected), 1) if a != b), None)
    if difference is None and len(selected) != len(expected):
        difference = min(len(selected), len(expected)) + 1
    return selected, expected, difference


def traversal_preview(family, receipt_id, *, discovery=False):
    """复用审核过的四节点小测题面，预览只发布题目和选项。"""
    rng = Random(f"workspace-coaching.v1:{receipt_id}")
    if family == "bfs":
        check = _bfs_checks(rng)[int(discovery)]
        hint = SKILLS[check["skill_id"]][1]
    else:
        check = _tree_checks(rng, "in")[1]
        hint = "用同一条中序规则处理左子树。在从左子树返回后，再访问子树的根。"
    return {key: check[key] for key in ("question", "options")}, hint, check["expected"]


def traversal_context(content, evidence):
    family = traversal_family(content)
    focus = evidence[-1]
    selected, expected, difference = traversal_comparison(content, focus["answer"], focus["reference_answer"])
    rng = Random(f"traversal-diagnosis.v1:{focus['evidence_id']}")
    checks = _bfs_checks(rng) if family == "bfs" else _tree_checks(rng, content["source"]["instance"]["mode"])
    observation = f"原题选择 {' → '.join(selected)}，参考答案 {' → '.join(expected)}。"
    if difference:
        observation += f"两者在第 {difference} 个位置首次不同。"
    skills = [dict(skill_id=key, title=SKILLS[key][0], prerequisite=SKILLS[key][1])
              for key in (check["skill_id"] for check in checks)]
    return dict(schema_version=f"{family}-traversal-teaching.v1", observation=observation, skills=skills,
                background=["本次分析使用原题回执和本组小测。"], assessment=None), checks


def assess_traversal_checks(checks, answers):
    skills = []
    for check in checks:
        key = check["skill_id"]
        correct = answers[key] == check["expected"]
        skills.append(dict(skill_id=key, answer=answers[key], correct=correct,
                           feedback=("答对了。" if correct else "这一项需要再看。") + check["explanation"]))
    missed = [item["skill_id"] for item in skills if not item["correct"]]
    summary = ("本轮小测两项都答对。" if not missed else
               f"本轮优先复习{'、'.join(SKILLS[key][0] for key in missed)}。")
    suggestion = SKILLS[missed[0]][1] if missed else "回到原安排，下一题可以先在草稿上写出关键状态。"
    result = dict(summary=summary, suggestion=suggestion, skills=skills)
    if missed and missed[0] in ("bfs_queue", "bfs_discovery"):
        result["followup_practice"] = "queue" if missed[0] == "bfs_queue" else "discovery"
    return result
