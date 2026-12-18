"""只读工具的唯一元数据表：名称、说明、权限、可见面和超时。

执行统一走 `teaching_runtime.executor.ToolExecutor` 核心；助手和 P4 仍各自
提供输入 Schema 与适配器，但不再各自维护工具名称、权限、超时和错误分型。
`policy`、`ACTION_CATALOG`、助手 manifest 和 P4 `ToolDefinition` 都从这里派生；
`tool_registry.py` 提供三者的唯一聚合索引。
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ToolSpec:
    name: str
    catalog_description: str
    purpose: str
    scope: str = "public_catalog"
    allow_during_independent_check: bool = True
    requires_personalization: bool = False
    requires_course: bool = False
    requires_section: bool = False
    timeout_seconds: float = 10.0
    surfaces: frozenset[str] = field(default_factory=frozenset)
    version: str = "1.0.0"
    # 学科适用性由 SubjectAdapter.tool_allowlist 唯一声明；这里登记运行状态与合同边界。
    status: str = "active"
    side_effects: str = "read_only"
    retryable: bool = True
    budget: str = "single_call"
    acceptance: str = "工具合同、权限与输出 Schema 回归"
    action_description: str = ""
    assistant_description: str = ""
    arguments: str = ""


PUBLIC = "public_catalog"
COURSE = "current_student_course"


def _spec(name, catalog_description, purpose, *, scope=PUBLIC, allow=True,
          personalization=False, course=False, section=False, timeout=10.0,
          surfaces=(), action="", assistant="", arguments=""):
    return ToolSpec(
        name=name, catalog_description=catalog_description, purpose=purpose,
        scope=scope, allow_during_independent_check=allow,
        requires_personalization=personalization, requires_course=course,
        requires_section=section, timeout_seconds=timeout,
        surfaces=frozenset(surfaces), action_description=action,
        assistant_description=assistant, arguments=arguments,
    )


TOOL_SPECS: dict[str, ToolSpec] = {
    "find_reference": _spec(
        "find_reference",
        "优先查数据结构资料目录，也可以在线发现教材和练习的原站入口。",
        "查来源或不计分演算", timeout=8.0, surfaces=("assistant", "p4", "p3"),
        action="按主题和可选小节查公开原站入口。引用可见教材正文请用 read_visible_source。",
        assistant="在数据结构公开资料目录中按主题与小节检索原站入口。",
        arguments='{"query":"中文 B+ 树","section_code":"7.3","online":"fallback","kind":"reading"}',
    ),
    "find_exercise": _spec(
        "find_exercise",
        "按小节和方法读取已核对来源的外部练习题型；只读。",
        "查来源或不计分演算", allow=False, timeout=5.0, surfaces=("assistant", "p4"),
        action="查找已核对的题型和外部练习入口。外站题不计分。",
        assistant="按小节和方法查找已核对来源的外部练习题型。",
        arguments='{"section_code":"6.3","method":"bfs"}',
    ),
    "simulate_example": _spec(
        "simulate_example",
        "确定性演算图、二叉树、栈、普通队列、循环队列、单链表、数组、哈夫曼和 KMP 匹配；只读、不计分。",
        "查来源或不计分演算", allow=False, timeout=8.0, surfaces=("assistant", "p4"),
        action="确定性演算 BFS、循环队列、哈夫曼、栈、快速排序划分、二叉树中序/先序对照、折半查找或最短路径；不判分。",
        assistant="分步演算图、树、栈、队列、链表、数组、哈夫曼和 KMP 匹配。",
        arguments=('{"algorithm":"bfs","edges":[["A","B"]],"start":"A"}；'
                   '栈用 {"algorithm":"stack","stack_operations":["push:A","push:B","pop"]}；'
                   '快排划分用 {"algorithm":"quick_partition","values":[5,3,8,4,2],"pivot_index":0,"partition_scheme":"pit"}；'
                   '折半用 {"algorithm":"binary_search","values":[1,3,5,7,9,11],"target":7}；'
                   '最短路径用 {"algorithm":"shortest_path","weighted_edges":[["A","B",2],["B","D",4]],"start":"A","target_vertex":"D","path_method":"dijkstra"}'),
    ),
    "demonstrate_method": _spec(
        "demonstrate_method",
        "按已登记的课程方法演示可复算的固定例子。",
        "方法演示", allow=False, timeout=8.0, surfaces=("p3",),
    ),
    "demonstrate_process": _spec(
        "demonstrate_process",
        "将结构化算法步骤和状态渲染成可逐步浏览的生成示意。",
        "算法过程演示", allow=False, timeout=3.0, surfaces=("p4",),
        action="当专用演算没有覆盖且学生要演示时，用 explain 策略生成算法过程。保留学生指定的算法变体和输入，未给输入可自选一个小例子并明确说明。给出初态、各关键操作和终态。每个状态列表可表达数组、队列、指针、边、集合或矩阵行，按算法选择，值全部用短字符串。只放展示数据，禁止 HTML、代码和外链。无法确定约定时具体追问。",
        arguments='{"title":"具体算法和变体","example":"输入及约定","steps":[{"title":"初始化","detail":"本步做了什么","state":[{"label":"数组","items":["5","3","8"],"highlight":[0]}]},{"title":"下一步","detail":"解释为什么状态改变","state":[]}]}。2–12 步，每步至多 5 个状态列表，每个列表至多 14 项，位置从 0 开始。',
    ),
    "analyze_quantitative": _spec(
        "analyze_quantitative",
        "精确复算算式、核对有限单变量有理式和定义域，或换算同一物理量的单位并统计观测值。",
        "数值复算", allow=False, timeout=5.0, surfaces=("p4",),
        action="复算数字、核对单变量有理式及定义域、统计同一物理量并按指定单位换算。",
        arguments='{"expression":"(x^2-1)/(x-1)","comparison":"x+1","variable":"x","excluded":["1"]} 或 {"observations":["1.2","800"],"observation_units":["m","mm"],"unit":"m"}',
    ),
    "verify_material_quotes": _spec(
        "verify_material_quotes",
        "逐字核对同会话附件摘录的引文，返回摘录行号和出现次数。",
        "附件引文核对", scope=COURSE, allow=False, course=True, timeout=5.0, surfaces=("p4",),
        action="逐字核对同会话附件摘录中的引文，返回摘录行号与出现次数。",
        arguments='{"quotes":["想引用的原句"]}',
    ),
    "review_open_answer": _spec(
        "review_open_answer",
        "根据学生作答原话保存开放题的逐项反馈和待复核记录。",
        "开放题反馈", scope=COURSE, allow=False, course=True, timeout=5.0, surfaces=("p4",),
        action="以学生的原话给概念、推理、证明、复杂度、程序或写作的逐项反馈，保存待复核记录。",
        arguments='{"profile":"proof","response":"完整作答原话","findings":[{"criterion":"answer","quote":"逐字引文","suggestion":"具体修改建议"}]}。三项 ID 是 answer、evidence、limits。',
    ),
    "compare_trace": _spec(
        "compare_trace",
        "按学生已记录的步号/队列/队列下标/栈/已访问核对 BFS、循环队列或二叉树中序；只核对已记录步骤，不补造过程。",
        "步骤核对", allow=False, timeout=8.0, surfaces=("p4",),
        action="按学生已记录的步号核对 BFS 队列（起点入队=第1步、每次扩展=下一步）、循环队列 front/rear/count 或二叉树中序 node/stack/visited；只核对已记录步骤。",
        arguments='{"algorithm":"bfs","edges":[["A","B"],["A","C"]],"start":"A","checkpoints":[{"step":3,"queue":["D"]}]}；中序用 {"algorithm":"tree_inorder","root":"A","children":{"A":{"left":"B","right":"C"},"B":{"left":"D","right":null}},"checkpoints":[{"step":2,"node":"B","stack":["A","B"],"visited":[]}]}',
    ),
    "trace_prerequisite_gap": _spec(
        "trace_prerequisite_gap",
        "沿可信先修边回溯当前知识点的前置缺口，返回掌握度、why/where 和是否建议检查；只读，不写掌握度。",
        "先修诊断", scope=COURSE, allow=False, personalization=True, course=True, timeout=8.0,
        surfaces=("assistant", "p4"),
        action="沿可信先修边回溯当前节点的 2–3 层先修，join 本人掌握度；只读，不写掌握度、不发题。",
        assistant="沿可信先修边回溯指定知识点的上游先修候选与本人掌握度，返回 why/where 与是否建议检查；只读。",
        arguments='{"course_id":"由服务端注入","node_uid":"当前知识节点 UID","section_uid":"可选小节 UID","focus":"fifo","step":3,"field":"next_vertex","chosen":"D","expected":"C","max_depth":2}',
    ),
    "read_learning_evidence": _spec(
        "read_learning_evidence",
        "读取本人指定课程小节的错答证据、卡点与学习进度；不返回题面或标准答案。",
        "读取本人证据，不注入标准答案", scope=COURSE, personalization=True, course=True,
        section=True, surfaces=("assistant", "p4", "p3"),
        action="读取本人当前小节证据、错题和卡点；输出不含题面/选项/答案/解析。",
        assistant="读取当前学生指定课程小节的错答证据、卡点和学习进度。",
        arguments='{"section_uid":"由服务端注入当前小节 UID"}',
    ),
    "read_visible_source": _spec(
        "read_visible_source",
        "读取本人当前课程小节的可见教材摘录；不返回题面、答案或未授权资料。",
        "读取可见教材", scope=COURSE, course=True, section=True, surfaces=("p4", "p3"),
        action="读取本人当前小节可见教材摘录。",
        arguments='{"section_uid":"由服务端注入当前小节 UID"}',
    ),
    "read_fact_card": _spec(
        "read_fact_card",
        "按课程规范概念名读取课程事实卡（前提、复杂度、步骤、不变量、常见错误）和逐字课程讲义证据；只读，不替代课程讲义原文，也不代表出版教材。",
        "读取课程事实卡", scope=COURSE, allow=False, course=True, timeout=10.0,
        surfaces=("p4", "p3"),
        action="按课程规范概念名读取教材事实卡（前提/复杂度/步骤/不变量/常见错误）和逐字教材证据；只读，不替代教材原文。",
        arguments='{"concept":"快速排序"}',
    ),
    "list_resumable_runs": _spec(
        "list_resumable_runs",
        "查询本人课程可续接的任务；只读，不返回题目或答案。",
        "读取本人证据，不注入标准答案", scope=COURSE, personalization=True, course=True,
        surfaces=("assistant", "p4", "p3"),
        action="查询本人可续接任务。",
        assistant="查询当前学生指定课程可续接的任务，可按任务目标节点 UID 精确过滤。",
        arguments='{}',
    ),
    "read_learning_history": _spec(
        "read_learning_history",
        "读取本人最近会话摘要、薄弱概念和教学备注；只读，不跨账号。",
        "读取学情历史", scope=COURSE, personalization=True, course=True, surfaces=("p4",),
        action="读取本人最近会话摘要、薄弱概念和教学备注；只读，不跨账号。",
        arguments='{"course_id":"由服务端注入","limit":8}',
    ),
    "read_learning_memory": _spec(
        "read_learning_memory",
        "按小节、方法和检查点读取本人的细节学习记忆；只读，无记录不代表学生不会。",
        "读取本人细节记忆", scope=COURSE, personalization=True, course=True,
        section=True, surfaces=("assistant", "p4", "p3"),
        action="按当前小节、方法和检查点读取本人已有记忆；只读，没有记录时不推断学生不会。",
        assistant="按小节、方法和检查点读取本人的细节学习记忆；只读，无记录时不代表学生不会。",
        arguments='{"course_id":"由服务端注入","section_uid":"当前小节 UID","method":"quick_partition","detail_key":"quick_partition.full_trace"}',
    ),
    "read_review_due": _spec(
        "read_review_due",
        "读取本人到期复习项；只读，复用现有 SM-2 队列，不建第二套队列。",
        "读取到期复习", scope=COURSE, allow=False, personalization=True, course=True,
        surfaces=("p4",),
        action="读取本人到期复习项；复用现有 SM-2 队列。",
        arguments='{"course_id":"由服务端注入","limit":10}',
    ),
    "read_study_plan": _spec(
        "read_study_plan",
        "读取本人当前学习路线草案/确认状态；只读，不创建任务。",
        "读取学习路线", scope=COURSE, personalization=True, course=True, surfaces=("p4",),
        action="读取本人当前学习路线草案/确认状态；只读，不创建任务。",
        arguments='{"course_id":"由服务端注入"}',
    ),
    "resolve_learning_target": _spec(
        "resolve_learning_target",
        "核验学习目标的已有资源与可执行范围；不创建任务。",
        "提供经服务端核验的任务入口", scope=COURSE, allow=False, personalization=True,
        course=True, surfaces=("assistant",),
    ),
}


def spec_for(name: str) -> ToolSpec:
    return TOOL_SPECS[name]
