"""P4 教学策略注册表。

策略声明“为什么此刻这样做”，不是固定流程；协调者仍按证据和观测选择。
这里只做允许动作/最低证据的静态校验，不产生第二个决策循环。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.teaching_runtime.p4.decisions import TeachingDecision


@dataclass(frozen=True)
class StrategySpec:
    intent: str
    label: str
    allowed_kinds: tuple[str, ...]
    requires_evidence: bool = False
    allowed_tools: tuple[str, ...] = ()
    allowed_experts: tuple[str, ...] = ()
    note: str = ""


STRATEGIES: dict[str, StrategySpec] = {
    "clarify": StrategySpec(
        "clarify", "澄清", ("wait", "respond", "refuse"), False, (), (),
        "目标、条件或题目信息不足时先问清楚；越权/无法执行的请求可明确拒绝。",
    ),
    "explain": StrategySpec(
        "explain", "解释", ("respond", "tool", "expert", "propose", "finish"), False,
        ("read_visible_source", "read_fact_card", "find_reference", "read_learning_evidence",
         "read_learning_history", "verify_material_quotes", "review_open_answer", "demonstrate_process"), ("tutoring",),
        "用可见来源解释概念；没有小节或来源时仍可做通用概念解释，但不得伪造掌握或来源。",
    ),
    "predict": StrategySpec(
        "predict", "预测", ("wait", "tool", "expert", "respond", "finish"), True,
        ("read_learning_evidence", "simulate_example", "compare_trace"), (),
        "先让学生预测下一步/状态，再根据回答调整。",
    ),
    "contrast": StrategySpec(
        "contrast", "对照", ("respond", "tool", "expert", "propose", "finish"), True,
        ("read_visible_source", "read_fact_card", "find_reference", "simulate_example", "compare_trace"), ("tutoring",),
        "对照两种方法或两个条件，暴露差异。",
    ),
    "recalculate": StrategySpec(
        "recalculate", "复算", ("tool", "respond", "propose", "finish", "wait"), False,
        ("simulate_example", "compare_trace", "analyze_quantitative"), (),
        "有完整输入时用确定性演算；缺输入时先追问，不凭模型口算。",
    ),
    "prerequisite": StrategySpec(
        "prerequisite", "补先修", ("tool", "expert", "propose", "wait", "finish"), True,
        ("read_learning_evidence", "read_visible_source", "read_fact_card", "find_reference",
         "read_learning_history", "read_study_plan"), ("diagnosis", "planning"),
        "证据指向先修缺口时，先补先修而不是继续当前难点。",
    ),
    "practice": StrategySpec(
        "practice", "练习", ("tool", "propose", "wait", "finish"), True,
        ("find_exercise", "simulate_example", "read_review_due"), (),
        "只提供不计分检查，不冒充独立验证。",
    ),
    "reflect": StrategySpec(
        "reflect", "反思", ("wait", "respond", "finish"), True, (), (),
        "让学生用自己的话解释，不代替学生作答。",
    ),
    "verify": StrategySpec(
        "verify", "验证建议", ("propose", "respond", "finish", "tool"), True,
        ("read_learning_evidence", "find_exercise", "list_resumable_runs",
         "read_learning_history", "read_review_due", "read_study_plan"), ("planning",),
        "P4 只提出验证建议，不创建任务、不判分。",
    ),
    "finish": StrategySpec(
        "finish", "收尾", ("finish", "respond"), False, (), (),
        "当前可做的只读步骤完成，给出已核实结果与缺口。",
    ),
}

ACTION_CATALOG: dict[str, dict[str, str]] = {
    "demonstrate_process": {
        "description": "当专用演算没有覆盖且学生要演示时，用 explain 策略生成算法过程。保留学生指定的算法变体和输入，未给输入可自选一个小例子并明确说明。给出初态、各关键操作和终态。每个状态列表可表达数组、队列、指针、边、集合或矩阵行，按算法选择，值全部用短字符串。只放展示数据，禁止 HTML、代码和外链。无法确定约定时具体追问。",
        "arguments": '{"title":"具体算法和变体","example":"输入及约定","steps":[{"title":"初始化","detail":"本步做了什么","state":[{"label":"数组","items":["5","3","8"],"highlight":[0]}]},{"title":"下一步","detail":"解释为什么状态改变","state":[]}]}。2–12 步，每步至多 5 个状态列表，每个列表至多 14 项，位置从 0 开始。',
    },
    "review_open_answer": {
        "description": "以学生的原话给概念、推理、证明、复杂度、程序或写作的逐项反馈，保存待复核记录。",
        "arguments": '{"profile":"proof","response":"完整作答原话","findings":[{"criterion":"answer","quote":"逐字引文","suggestion":"具体修改建议"}]}。三项 ID 是 answer、evidence、limits。',
    },
    "verify_material_quotes": {
        "description": "逐字核对同会话附件摘录中的引文，返回摘录行号与出现次数。",
        "arguments": '{"quotes":["想引用的原句"]}',
    },
    "analyze_quantitative": {
        "description": "复算数字、核对单变量有理式及定义域、统计同一物理量并按指定单位换算。",
        "arguments": '{"expression":"(x^2-1)/(x-1)","comparison":"x+1","variable":"x","excluded":["1"]} 或 {"observations":["1.2","800"],"observation_units":["m","mm"],"unit":"m"}',
    },
    "read_learning_evidence": {
        "description": "读取本人当前小节证据、错题和卡点；输出不含题面/选项/答案/解析。",
        "arguments": '{"section_uid":"由服务端注入当前小节 UID"}',
    },
    "read_visible_source": {
        "description": "读取本人当前小节可见教材摘录。",
        "arguments": '{"section_uid":"由服务端注入当前小节 UID"}',
    },
    "read_fact_card": {
        "description": "按课程规范概念名读取教材事实卡（前提/复杂度/步骤/不变量/常见错误）和逐字教材证据；只读，不替代教材原文。",
        "arguments": '{"concept":"快速排序"}',
    },
    "find_reference": {
        "description": "按主题和可选小节查公开原站入口。引用可见教材正文请用 read_visible_source。",
        "arguments": '{"query":"中文 B+ 树","section_code":"7.3","online":"fallback","kind":"reading"}',
    },
    "find_exercise": {
        "description": "查找已核对的题型和外部练习入口。外站题不计分。",
        "arguments": '{"section_code":"6.3","method":"bfs"}',
    },
    "simulate_example": {
        "description": "确定性演算 BFS、循环队列、哈夫曼、栈、快速排序划分、二叉树中序/先序对照、折半查找或最短路径；不判分。",
        "arguments": '{"algorithm":"bfs","edges":[["A","B"]],"start":"A"}；栈用 {"algorithm":"stack","stack_operations":["push:A","push:B","pop"]}；快排划分用 {"algorithm":"quick_partition","values":[5,3,8,4,2],"pivot_index":0,"partition_scheme":"pit"}；折半用 {"algorithm":"binary_search","values":[1,3,5,7,9,11],"target":7}；最短路径用 {"algorithm":"shortest_path","weighted_edges":[["A","B",2],["B","D",4]],"start":"A","target_vertex":"D","path_method":"dijkstra"}',
    },
    "compare_trace": {
        "description": "按学生已记录的步号核对 BFS 队列（起点入队=第1步、每次扩展=下一步）、循环队列 front/rear/count 或二叉树中序 node/stack/visited；只核对已记录步骤。",
        "arguments": '{"algorithm":"bfs","edges":[["A","B"],["A","C"]],"start":"A","checkpoints":[{"step":3,"queue":["D"]}]}；中序用 {"algorithm":"tree_inorder","root":"A","children":{"A":{"left":"B","right":"C"},"B":{"left":"D","right":null}},"checkpoints":[{"step":2,"node":"B","stack":["A","B"],"visited":[]}]}',
    },
    "list_resumable_runs": {
        "description": "查询本人可续接任务。",
        "arguments": '{}',
    },
    "read_learning_history": {
        "description": "读取本人最近会话摘要、薄弱概念和教学备注；只读，不跨账号。",
        "arguments": '{"course_id":"由服务端注入","limit":8}',
    },
    "read_review_due": {
        "description": "读取本人到期复习项；复用现有 SM-2 队列。",
        "arguments": '{"course_id":"由服务端注入","limit":10}',
    },
    "read_study_plan": {
        "description": "读取本人当前学习路线草案/确认状态；只读，不创建任务。",
        "arguments": '{"course_id":"由服务端注入"}',
    },
}

EXPERT_CATALOG: dict[str, dict[str, object]] = {
    "planning": {
        "description": "目标/范围不清时提出资源与下一步建议；不创建任务。",
        "purposes": ["resolve_target", "propose_next_step"],
    },
    "diagnosis": {
        "description": "有已提交错答焦点时提出暂定错因与待核验能力；不写掌握度。",
        "purposes": ["explain_recent_error", "propose_verification"],
        "requires_focus_attempt": True,
    },
    "tutoring": {
        "description": "基于当前小节可见来源解释、提示或补充讲解；受答案权限约束。",
        "purposes": ["explain_concept", "hint_current_activity", "explain_submitted_attempt"],
    },
}


def validate_strategy(decision: TeachingDecision, *, evidence_count: int) -> None:
    spec = STRATEGIES.get(decision.strategy)
    if spec is None:
        raise ValueError("未知教学策略")
    if decision.kind not in spec.allowed_kinds:
        raise ValueError(f"策略 {decision.strategy} 不允许动作 {decision.kind}")
    evidence_tools = {"read_learning_evidence", "read_visible_source", "read_fact_card", "find_reference"}
    collecting = (decision.kind == "tool" and decision.action is not None
                  and decision.action.name in evidence_tools)
    if spec.requires_evidence and evidence_count <= 0 and not decision.evidence_refs and not collecting:
        raise ValueError(f"策略 {decision.strategy} 需要至少一条证据；可先用只读取证工具")
    if decision.kind == "tool" and decision.action is not None:
        if spec.allowed_tools and decision.action.name not in spec.allowed_tools:
            raise ValueError(f"策略 {decision.strategy} 不允许工具 {decision.action.name}")
    if decision.kind == "expert" and decision.expert is not None:
        if spec.allowed_experts and decision.expert.role not in spec.allowed_experts:
            raise ValueError(f"策略 {decision.strategy} 不允许专家 {decision.expert.role}")


def available_actions() -> list[dict[str, str]]:
    return [
        {"name": name, "description": item["description"], "arguments": item["arguments"]}
        for name, item in ACTION_CATALOG.items()
    ]


def available_experts() -> list[dict[str, object]]:
    return [
        {"role": role, "description": item["description"], "purposes": item["purposes"]}
        for role, item in EXPERT_CATALOG.items()
    ]


def recommend_scaffold(*, current_strategy: str, hint_rung: int, independent_check: bool,
                       learner_card: dict[str, Any] | None = None) -> dict[str, Any]:
    """给协调者的支架建议；只建议上限，不能替代独立验证。

    规则保持可解释：独立验证封顶；薄弱节点优先对照/示例；提示已经较高时
    才升级到讲解；受助比例偏高时减少提示、增加独立尝试。
    """
    rung = max(0, min(5, int(hint_rung or 0)))
    if independent_check:
        return {
            "recommended_strategy": "verify",
            "scaffold_level": rung,
            "hint_rung": rung,
            "max_hint_rung": 2,
            "answer_policy": "hints_only",
            "fade_rule": "独立验证期间不升级到完整解；学生独立通过后结束。",
            "rationale": "当前有未提交的独立验证，优先守住独立完成。",
        }
    card = learner_card or {}
    weak_nodes = card.get("weak_nodes") or []
    weak = weak_nodes[0] if weak_nodes and isinstance(weak_nodes[0], dict) else None
    if weak is not None and float(weak.get("mastery_degree") or 0) < 1.5:
        recommended = "contrast"
        max_rung = 3
        rationale = f"最近薄弱点是 {weak.get('node_name', '当前知识点')}，先用对照/例子建立区别。"
    elif rung >= 3:
        recommended = "explain"
        max_rung = 5
        rationale = "同一难点已连续给出较高提示，先用完整讲解加迁移题收口。"
    elif rung == 0:
        recommended = "predict" if current_strategy in ("clarify", "explain") else current_strategy
        max_rung = 3
        rationale = "先让学生尝试或预测，避免一上来就替学生做。"
    else:
        recommended = "explain"
        max_rung = 4
        rationale = "学生已有尝试，给最小必要提示并观察是否接住。"
    assisted = card.get("hint_assisted_rate")
    if isinstance(assisted, (int, float)) and assisted >= 0.5:
        max_rung = max(1, max_rung - 1)
        recommended = "practice"
        rationale += " 受助作答比例偏高，优先独立尝试并减少提示。"
    prefs = card.get("preferences") if isinstance(card.get("preferences"), dict) else {}
    answer_policy = "full"
    if prefs.get("answer_policy") == "hints_only":
        answer_policy = "hints_only"
        max_rung = min(max_rung, 2)
        rationale += " 学生选择只看提示，不给完整解。"
    if prefs.get("examples_first") and recommended in ("explain", "predict"):
        recommended = "contrast"
        rationale += " 学生偏好例子优先，先用对照/示例。"
    if prefs.get("strictness") == "socratic" and recommended == "explain" and max_rung < 3:
        recommended = "predict"
        rationale += " 学生偏好引导式，先让其预测。"
    if prefs.get("pace") == "fast":
        max_rung = max(1, max_rung - 1)
    reflection = card.get("last_reflection") if isinstance(card.get("last_reflection"), dict) else None
    if reflection and reflection.get("phase") in ("during", "after") and int(reflection.get("score") or 0) < 2:
        recommended = "reflect"
        rationale += " 上次反思缺少可执行信息，先用一句复述/卡点把学习过程说清楚。"
    return {
        "recommended_strategy": recommended,
        "scaffold_level": rung,
        "hint_rung": rung,
        "max_hint_rung": max_rung,
        "answer_policy": answer_policy,
        "fade_rule": "学生接住提示（独立说出关键区别或做对下一步）后回到 rung 0；没有新尝试不升级。",
        "rationale": rationale,
    }
