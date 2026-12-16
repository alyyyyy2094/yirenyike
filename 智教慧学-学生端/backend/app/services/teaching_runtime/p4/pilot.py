"""BFS 与快排试点的题面、独立核验和有界选题规则。"""
from __future__ import annotations

from collections import Counter, deque
from datetime import datetime, timezone
from functools import lru_cache
import random
import re
from typing import Annotated, Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.services.learning_example_algorithms import bfs_trace, quick_partition_trace
from app.services.learning_verification_rules import generate_variants
from app.services.teaching_runtime.p4.bfs_coaching import bfs_shape
from app.services.teaching_runtime.p4.course_checkpoints import RuleQuestion, course_registry, select_question


Method = Literal["bfs", "quick_partition"]
Mode = Literal["fixed", "shadow", "active"]
FieldName = Literal[
    "queue", "added", "high_stop", "high_value", "left_fill",
    "left_stop", "left_value", "pivot_index", "partition",
]
Stage = Literal["probe", "practice", "contrast", "transfer", "recall"]
Vertex = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{1,8}$")]
Number = Annotated[int, Field(strict=True, ge=-99, le=99)]

TOPICS = {"bfs": "BFS", "quick_partition": "快速排序"}
SECTIONS = {"bfs": "section.6.3", "quick_partition": "section.8.3"}
ENTRY = re.compile(r"^\s*(?:请\s*)?(?P<topic>BFS|广度优先(?:遍历)?|快排|快速排序)\s*(?P<kind>隔日复验|带练|核对|诊断)", re.I)
QUICK_PRACTICE = re.compile(r"^(?:请)?(?:带我(?:做|练)|给我|出|来|做|练)?(?:一?道)?\s*(?:快排|快速排序)(?:的)?(?:练习|题|小测)\s*[。！!？?]*$")
EDGE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9]{1,8})\s*[-–—－]\s*([A-Za-z0-9]{1,8})(?![A-Za-z0-9])")
START = re.compile(r"(?:起点\s*(?:是|为|[:：=])?|从)\s*([A-Za-z0-9]{1,8})(?![A-Za-z0-9])")
ORDER = re.compile(r"([A-Za-z0-9]{1,8})\s*(?:的)?(?:邻接|邻点)(?:访问)?顺序\s*(?:为|是|[:：=])?\s*"
                   r"(\[[^\]]*\]|[A-Za-z0-9]{1,8}(?:\s*[,、，→]\s*[A-Za-z0-9]{1,8})+)")
QUEUED = re.compile(r"(?:处理完|扩展完)\s*([A-Za-z0-9]{1,8})\s*(?:后)?[，,：:\s]*队列\s*[:：=]\s*(\[[^\]]*\])")
NUMBER_LIST = re.compile(r"\[\s*-?\d{1,2}(?:\s*[,、，]\s*-?\d{1,2}){1,11}\s*\]")
BARE_NUMBER_LIST = re.compile(
    r"(?:对|数组|序列|待排(?:数组)?)\s*(-?\d{1,2}(?:\s*[、,，]\s*-?\d{1,2}){1,11})"
)
PIVOT = re.compile(r"(?:枢轴|基准)(?:的)?下标\s*[:：=为是]?\s*(\d{1,2})")
PIVOT_VALUE = re.compile(r"(?:枢轴|基准(?:值|数)?)(?:选|取|为|是|\s*[:：=])\s*(-?\d{1,2})(?!\d)")
QUICK_OBSERVATIONS = {
    "high_stop": re.compile(r"high\s*(?:第一次|首次)?\s*(?:停在(?:下标)?|停位|=|：|:)\s*(\d{1,2})", re.I),
    "left_fill": re.compile(r"(?:首次|第一次)\s*(?:填左坑|写回(?:的值)?)\s*[:：=为是]\s*(-?\d{1,2})"),
    "pivot_index": re.compile(r"(?:枢轴|基准)(?:最终)?归位(?:下标)?\s*[:：=为是]\s*(\d{1,2})"),
}


class Graph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["bfs"] = "bfs"
    edges: list[tuple[Vertex, Vertex]] = Field(min_length=1, max_length=12)
    start: Vertex
    neighbor_order: dict[Vertex, list[Vertex]] = Field(default_factory=dict, max_length=6)

    @model_validator(mode="after")
    def validate_graph(self):
        vertices = {vertex for edge in self.edges for vertex in edge}
        if len(vertices) > 6 or self.start not in vertices or any(a == b for a, b in self.edges):
            raise ValueError("请使用最多六个顶点的无向图，并给出图中的起点。")
        bfs_trace(self.edges, self.start, neighbor_order=self.neighbor_order)
        return self

    @property
    def shape(self) -> str:
        return bfs_shape(self.edges, self.start)

    def describe(self) -> str:
        edges = "、".join(f"{a}–{b}" for a, b in self.edges)
        overrides = "；".join(f"{vertex} 按 {'、'.join(order)}" for vertex, order in self.neighbor_order.items())
        remaining = "其余邻点按标签升序" if overrides else "邻点按标签升序"
        return f"无向边 {edges}，从 {self.start} 出发。{overrides + '；' if overrides else ''}{remaining}。"


class Partition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    method: Literal["quick_partition"] = "quick_partition"
    values: list[Number] = Field(min_length=2, max_length=12)
    pivot_index: int = Field(default=0, ge=0, le=11)

    @model_validator(mode="after")
    def validate_pivot(self):
        if self.pivot_index >= len(self.values):
            raise ValueError("枢轴下标超出数组范围。")
        return self

    @property
    def shape(self) -> str:
        return partition_shape(self.values, self.pivot_index)

    def describe(self) -> str:
        return (f"数组 {self.values}，枢轴原下标 {self.pivot_index}，下标从 0 开始。"
                "按教材挖坑法，先把枢轴换到左端并保存，high 从右向左先扫。")


Problem = Annotated[Graph | Partition, Field(discriminator="method")]


def partition_shape(values: list[int], pivot_index: int = 0) -> str:
    """先对齐枢轴归位前的工作数组，再比较数值相对关系。"""
    working = values.copy()
    working[0], working[pivot_index] = working[pivot_index], working[0]
    ranks = {value: index for index, value in enumerate(sorted(set(values)))}
    return "pilot-quick:" + ".".join(str(ranks[value]) for value in working)


def source_shape(instance: dict, method: str) -> str:
    """正式变式与对话试点共用的结构签名。"""
    if method == "bfs" and type(instance.get("size")) is int and 2 <= instance["size"] <= 7:
        edges = instance.get("edges")
        if isinstance(edges, list) and edges and all(
            isinstance(edge, (list, tuple)) and len(edge) == 2
            and all(type(value) is int and 1 <= value <= instance["size"] for value in edge)
            for edge in edges
        ):
            return bfs_shape([tuple(chr(64 + value) for value in edge) for edge in edges], "A")
    if method == "quick_partition":
        values = instance.get("values")
        index = instance.get("pivot_index", 0)
        if isinstance(values, list) and len(values) >= 2 and all(type(value) is int for value in values):
            if type(index) is int and 0 <= index < len(values):
                return partition_shape(values, index)
    return ""


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    problem: Problem
    field: FieldName
    vertex: Vertex | None = None

    @property
    def topic(self) -> Method:
        return self.problem.method

    @property
    def shape(self) -> str:
        return self.problem.shape

    @model_validator(mode="after")
    def validate_field(self):
        graph_field = self.field in ("queue", "added")
        if graph_field != isinstance(self.problem, Graph) or graph_field != (self.vertex is not None):
            raise ValueError("检查点字段与当前题面不匹配。")
        return self

    def prompt(self) -> str:
        if isinstance(self.problem, Graph):
            field = ("哪些节点在这一步新入队？按入队顺序写，如没有请写 []。"
                     if self.field == "added" else "从队首到队尾写出队列，如为空请写 []。")
            ask = f"第一次处理完 {self.vertex} 的全部邻点后，{field}"
        else:
            ask = {
                "high_stop": "high 首次停在哪个下标？如果直接相遇，填相遇下标。",
                "high_value": "high 首次遇到的小于枢轴的值是多少？如果一直没遇到，请写「无」。",
                "left_fill": "最初的左坑第一次写回什么值？如果直接相遇，填写写回的枢轴。",
                "left_stop": "low 首次停在哪个下标？如果两指针直接相遇，填相遇下标。",
                "left_value": "low 首次停在哪个大于枢轴的值？如果两指针直接相遇，请写「无」。",
                "pivot_index": "这一趟结束后，枢轴归位的下标是什么？",
                "partition": "写出首次划分后的完整数组，按下标顺序用逗号分隔。",
            }[self.field]
        return f"{self.problem.describe()}\n\n{ask}"


class PilotWait(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    case_id: str
    mode: Mode
    question: Question | RuleQuestion
    stage: Stage
    focus: str
    # 不同错因候选：只累计学生独立作答的支持/反证，不作为掌握度结论。
    causes: dict[str, int] = Field(default_factory=dict)
    seen: list[str] = Field(default_factory=list, max_length=12)
    probes: int = Field(default=0, ge=0, le=2)
    format_retry: bool = False
    assisted: bool = False
    prior_focus: str | None = None
    recall_origin: str | None = None
    standalone: bool = False
    # 契约版本：旧快照缺省为空，恢复时按冻结题面重新校验。
    contract_version: str = Field(default="teaching-contract/1.0.0", max_length=40)
    contract_id: str = Field(default="", max_length=64)
    problem_version: str = Field(default="", max_length=40)
    strategy_version: str = Field(default="", max_length=40)
    bank_version: str = Field(default="", max_length=60)
    action: str = Field(default="", max_length=40)
    issued_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"),
        max_length=40,
    )


def response_elapsed_ms(record: PilotWait) -> int:
    """学生作答等待时长；只作观测，不参与判分或教学决策。"""
    if not record.issued_at:
        return 0
    try:
        issued = datetime.fromisoformat(record.issued_at)
        if issued.tzinfo is None:
            issued = issued.replace(tzinfo=timezone.utc)
        elapsed = (datetime.now(timezone.utc) - issued).total_seconds() * 1000
        return max(0, min(int(elapsed), 7 * 24 * 3600 * 1000))
    except ValueError:
        return 0


def parse_prompt(method: Method, message: str) -> Problem | None:
    text = unicodedata.normalize("NFKC", message)
    if method == "bfs":
        edges = [tuple(value.upper() for value in edge) for edge in EDGE.findall(text)]
        root = START.search(text)
        if not (edges and root):
            if edges or root or "邻接顺序" in text:
                raise ValueError("请同时给无向边和起点，例如「无向边 A-B、A-C，从 A 开始」。")
            return None
        orders = {entry.upper(): re.findall(r"[A-Za-z0-9]+", order.upper()) for entry, order in ORDER.findall(text)}
        prefix = text.split("队列")[0]
        if re.search(r"(?<!无)有向|(?:->|→)\s*[A-Za-z0-9]+", ORDER.sub("", prefix)):
            raise ValueError("BFS 试点核对无向图，请明确标注无向边。")
        if len(orders) != len(re.findall(r"(?:邻接|邻点)(?:访问)?顺序", prefix)):
            raise ValueError("请写出指定顶点的完整邻接顺序，如「A 的邻接顺序为 [C,B]」。")
        return Graph(edges=edges, start=root[1].upper(), neighbor_order=orders)
    if re.search(r"Lomuto|Hoare|交换法|下标(?:从|自)\s*1\s*开", text, re.I):
        raise ValueError("快排试点按教材挖坑法、下标从 0 开始。请确认后再核对。")
    numbers = NUMBER_LIST.search(text) or BARE_NUMBER_LIST.search(text)
    if numbers is None:
        if "[" in text or "数组" in text:
            raise ValueError("请用 [5,3,7,5] 格式给出 2～12 个整数。")
        return None
    pivot = PIVOT.search(text)
    values = [int(value) for value in re.findall(r"-?\d+", numbers[0])]
    index = int(pivot[1]) if pivot else 0
    if value := PIVOT_VALUE.search(text):
        if pivot is None:
            matches = [position for position, item in enumerate(values) if item == int(value[1])]
            if len(matches) != 1:
                raise ValueError("请用从 0 开始的下标指明原数组中的枢轴位置。")
            index = matches[0]
        elif index >= len(values) or values[index] != int(value[1]):
            raise ValueError("枢轴的数值和下标不一致，请确认题面。")
    return Partition(values=values, pivot_index=index)


def supplied_observation(problem: Problem, message: str) -> tuple[Question, str] | None:
    text = unicodedata.normalize("NFKC", message)
    if isinstance(problem, Graph):
        match = QUEUED.search(text)
        if match:
            return Question(problem=problem, field="queue", vertex=match[1].upper()), match[2]
        match = re.search(r"第\s*(\d+)\s*步\s*队列\s*[:：=]\s*(\[[^\]]*\])", text)
        if match:
            order, _ = bfs_trace(problem.edges, problem.start, neighbor_order=problem.neighbor_order)
            index = int(match[1]) - 2
            if not 0 <= index < len(order):
                raise ValueError("请指定「处理完哪个顶点」后的队列。第 1 步仅是起点入队，首次扩展为第 2 步。")
            return Question(problem=problem, field="queue", vertex=order[index]), match[2]
        return None
    for field, pattern in QUICK_OBSERVATIONS.items():
        if match := pattern.search(text):
            return Question(problem=problem, field=field), match[1]
    return None


def parse_answer(question: Question | RuleQuestion, message: str) -> tuple[str, ...] | None:
    if isinstance(question, RuleQuestion):
        return question.answer(message)
    text = unicodedata.normalize("NFKC", message).strip().rstrip("。！!").strip()
    if isinstance(question.problem, Graph):
        if text in {"[]", "空", "无", "空队列", "没有"}:
            return ()
        body = text[1:-1].strip() if text.startswith("[") and text.endswith("]") else text
        if not re.fullmatch(r"[A-Za-z0-9]{1,8}(?:[\s,、→]+[A-Za-z0-9]{1,8})*", body):
            return None
        labels = {value.upper(): value for edge in question.problem.edges for value in edge}
        tokens = re.split(r"[\s,、→]+", body.upper())
        if len(tokens) == 1 and tokens[0] not in labels and all(len(label) == 1 for label in labels):
            tokens = list(tokens[0])
        return tuple(labels[token] for token in tokens) if all(token in labels for token in tokens) else None
    if question.field in {"high_value", "left_value"} and text in {"无", "没有"}:
        return ("无",)
    if question.field == "partition":
        body = text.strip("[]").strip()
        if not re.fullmatch(r"-?\d{1,2}(?:[\s,、]+-?\d{1,2})+", body):
            return None
        values = tuple(str(int(value)) for value in re.findall(r"-?\d+", body))
        return values if len(values) == len(question.problem.values) else None
    match = re.fullmatch(r"(?:下标\s*)?(-?\d{1,2})", text)
    return (str(int(match[1])),) if match else None


def expected(question: Question | RuleQuestion) -> tuple[str, ...]:
    if isinstance(question, RuleQuestion):
        return tuple(question.key.split(","))
    problem = question.problem
    if isinstance(problem, Graph):
        _, steps = bfs_trace(problem.edges, problem.start, neighbor_order=problem.neighbor_order)
        for before, after in zip(steps, steps[1:]):
            if after.get("active") == question.vertex:
                queue = tuple(after["queue"])
                return queue[len(before["queue"]) - 1:] if question.field == "added" else queue
        raise ValueError("这个顶点不在当前起点可达的演算中。")
    trace = quick_partition_trace(problem.values, pivot_index=problem.pivot_index, detailed=True)
    final = trace[-1]
    right = next((frame for frame in trace if frame.get("label") == "右指针停位"), None)
    left = next((frame for frame in trace if frame.get("label") == "左指针停位"), None)
    if question.field == "high_stop":
        return (str(right["high"] if right else 0),)
    if question.field == "high_value":
        return (str(right["array"][right["high"]]) if right else "无",)
    if question.field == "left_fill":
        return (str(right["array"][right["high"]] if right else problem.values[problem.pivot_index]),)
    if question.field == "left_stop":
        return (str(left["low"] if left else final["pivot_position"]),)
    if question.field == "left_value":
        return (str(left["array"][left["low"]]) if left else "无",)
    if question.field == "partition":
        return tuple(str(value) for value in final["array"])
    return (str(final["pivot_position"]),)


def focus_for(question: Question | RuleQuestion, answer: tuple[str, ...]) -> str:
    if isinstance(question, RuleQuestion):
        return question.field
    if isinstance(question.problem, Graph):
        return "discovery" if len(set(answer)) < len(answer) else "fifo"
    if question.field in {"high_stop", "high_value", "left_stop", "left_value"}:
        return "scan"
    if question.field == "left_fill":
        return "hole"
    return "pivot"


def checkpoint_options(question: Question) -> list[dict[str, str]]:
    """为快排检查点生成可点选选项；正确答案由 expected 复算，不写入选项文本以外的位置。"""
    if isinstance(question.problem, Graph):
        return []
    problem = question.problem
    correct = expected(question)[0]
    trace = quick_partition_trace(problem.values, pivot_index=problem.pivot_index, detailed=True)
    if question.field in {"left_value", "high_value", "left_fill"}:
        pool = [correct, *(str(value) for value in problem.values), "无"]
    elif question.field in {"left_stop", "high_stop", "pivot_index"}:
        pool = [correct, *(str(index) for index in range(len(problem.values)))]
    else:
        return []
    for frame in trace:
        if frame.get("low") is not None:
            pool.append(str(frame["low"]))
        if frame.get("high") is not None:
            pool.append(str(frame["high"]))
        if frame.get("pivot") is not None:
            pool.append(str(frame["pivot"]))
    values: list[str] = []
    for value in pool:
        if value not in values:
            values.append(value)
    for index in range(len(problem.values)):
        if len(values) >= 4:
            break
        if str(index) not in values:
            values.append(str(index))
    values = values[:4]
    random.Random(f"{question.shape}:{question.field}").shuffle(values)
    return [{"id": value, "label": value} for value in values]


def initial_causes(method: Method) -> dict[str, int]:
    """一道题开始前的错因候选；得分只表示支持次数，不是诊断结论。"""
    names = {
        "bfs": ("fifo", "discovery", "orientation"),
        "quick_partition": ("scan", "hole", "pivot"),
    }.get(method, ())
    return {name: 0 for name in names}


def update_causes(causes: dict[str, int], focus: str, correct: bool) -> dict[str, int]:
    result = {str(key): int(value or 0) for key, value in (causes or {}).items()}
    if focus and focus in result and not correct:
        result[focus] += 1
    return result


def preferred_focus(causes: dict[str, int], fallback: str) -> str:
    """已有两次以上独立作答支持且明显领先时，才改用它继续核验。"""
    if not causes:
        return fallback
    ranked = sorted(causes.values(), reverse=True)
    best = max(causes, key=lambda key: causes[key])
    if ranked[0] >= 2 and (len(ranked) == 1 or ranked[0] > ranked[1]):
        return best
    return fallback


def teaching_hint(method: Method, focus: str, contrast: bool = False) -> str:
    if method == "bfs":
        if focus == "discovery":
            return ("对照两条支路都指向同一个点的情形：只跟踪它第一次进入队列的时刻。"
                    if contrast else "遇到一个已经在队列里的邻点，先想它是否已经被发现。")
        return ("把「原来等着的点」和「新发现的点」写成两列，再把两列接起来。"
                if contrast else "先划掉出队的队首；新点接到还在等待的点后面。")
    if focus == "hole":
        return ("把空位用方框画出来；先从右侧找一个能填左坑的值。"
                if contrast else "首元素已作为枢轴单独保存。只追踪第一次拿来填坑的值。")
    if focus == "pivot":
        return ("先跟踪空位，不追踪整张数组。两个指针相遇后再放回枢轴。"
                if contrast else "一趟划分结束时，保存的枢轴应写到左右指针相遇的位置。")
    return ("只从右向左看，逐个比较当前值和枢轴，分别记下「等于」和「小于」。"
            if contrast else "右扫遇到大于或等于枢轴的值继续向左，遇到小于才停。")


@lru_cache(maxsize=2)
def catalog(method: Method) -> tuple[Problem, ...]:
    variants = generate_variants(SECTIONS[method], 30, f"teaching-pilot-v1:{method}", method=method,
                                 suitable=lambda item: method != "bfs" or item.source["instance"]["size"] <= 6,
                                 minimum=1)
    if method == "bfs":
        return tuple(Graph(edges=[tuple(chr(64 + value) for value in edge)
                                 for edge in item.source["instance"]["edges"]], start="A") for item in variants)
    from app.services.learning_quick_partition_checks import boundary_instance

    values = [boundary_instance(item).source["instance"]["values"] for item in variants]
    return tuple(Partition(values=items) for items in values)


def _graph_predictions(graph: Graph) -> dict[str, tuple[tuple[str, ...], ...]]:
    """规则用于选题和保留歧义，不以相容的行为标签确诊学生。"""
    _, normal = bfs_trace(graph.edges, graph.start, neighbor_order=graph.neighbor_order)
    _, late = bfs_trace(graph.edges, graph.start, neighbor_order=graph.neighbor_order, late_marking=True)
    normal_rows = {row["active"]: tuple(row["queue"]) for row in normal if "active" in row}
    late_rows = {row["active"]: tuple(row["queue"]) for row in late if "active" in row}
    adjacency = {vertex: set() for vertex in normal_rows}
    for left, right in graph.edges:
        if left in adjacency:
            adjacency[left].add(right)
            adjacency[right].add(left)
    queue, seen, front_rows = deque([graph.start]), {graph.start}, {}
    while queue:
        vertex = queue.popleft()
        new = [item for item in graph.neighbor_order.get(vertex, sorted(adjacency[vertex])) if item not in seen]
        seen.update(new)
        queue.extendleft(reversed(new))
        front_rows[vertex] = tuple(queue)
    return {vertex: (value, late_rows[vertex], front_rows[vertex], value[::-1])
            for vertex, value in normal_rows.items()}


def needs_direction_check(question: Question | RuleQuestion, answer: tuple[str, ...]) -> bool:
    if not isinstance(question, Question) or not isinstance(question.problem, Graph) or question.vertex is None:
        return False
    normal, _, front, reversed_queue = _graph_predictions(question.problem)[question.vertex]
    return answer != normal and answer == front == reversed_queue


def direction_feedback(question: Question | RuleQuestion, answer: tuple[str, ...]) -> str:
    if not isinstance(question, Question) or not isinstance(question.problem, Graph) or question.vertex is None:
        return ""
    normal, _, front, reversed_queue = _graph_predictions(question.problem)[question.vertex]
    if answer == normal:
        return ""
    if answer == reversed_queue and answer != front:
        return "这次写出的顺序和从队尾往队首读一致。先标出队首，按下一步出队方向重写。"
    if answer == front and answer != reversed_queue:
        return "看一下原来在等的节点。新发现的节点接在它们后面，再从队首写出整个队列。"
    return ""


@lru_cache(maxsize=32)
def _candidate_rows(method: Method, focus: str, stage: Stage):
    rows = []
    problems = catalog(method)
    if method == "quick_partition" and stage == "contrast":
        # 等值边界、首填坑和枢轴归位都可在 3～4 个数上演示。
        short = ([5, 3, 5], [5, 5, 3], [4, 6, 2, 4], [4, 2, 4, 6], [4, 4, 6, 2])
        problems = tuple(Partition(values=list(values)) for values in short) + problems
    for problem in problems:
        shape = problem.shape
        if isinstance(problem, Graph):
            predictions = _graph_predictions(problem)
            for cost, (vertex, values) in enumerate(predictions.items(), 1):
                if focus == "discovery":
                    relevant = values[:2]
                elif focus == "orientation":
                    relevant = values[2:]
                else:
                    relevant = (values[0], *values[2:])
                if len(set(relevant)) <= 1:
                    continue
                field = "added" if stage == "recall" and focus == "discovery" else "queue"
                # 复测增加不同问法，同时保留确实发生新入队的观察点。
                question = Question(problem=problem, field=field, vertex=vertex)
                if field == "added" and not expected(question):
                    continue
                rows.append((shape, question, len(set(values)), len(set(relevant)), cost))
        else:
            field = {"scan": "high_value" if stage == "recall" else "high_stop", "hole": "left_fill",
                     "pivot": "partition" if stage == "recall" else "pivot_index"}.get(focus, "high_stop")
            question = Question(problem=problem, field=field)
            if focus != "scan" or stage == "recall":
                rows.append((shape, question, 1, 1, len(problem.values)))
                continue
            stop = int(expected(question)[0])
            pivot = problem.values[0]
            # 比较「遇到等值即停」和「只检查最右一项」两种可执行的错误规则。
            equal_stops = next((index for index in range(len(problem.values) - 1, 0, -1)
                                if problem.values[index] <= pivot), 0)
            rightmost = len(problem.values) - 1
            if stop != equal_stops:
                rows.append((shape, question, len({stop, equal_stops, rightmost}), 2, len(problem.values) - stop))
    return tuple(rows)


def candidates(method: Method, focus: str, stage: Stage, seen: set[str]):
    return (row[1:] for row in _candidate_rows(method, focus, stage) if row[0] not in seen)


def shadow_decision(method: str, focus: str, stage: Stage, seen: set[str]) -> dict | None:
    """影子模式只计算并审计主动推荐，不改变学生看到的题。"""
    if method not in TOPICS or stage != "probe":
        return None
    items = list(candidates(method, focus, stage, seen))
    if not items:
        return None
    fixed = min(items, key=lambda item: (-item[1], item[3]))
    active = min(items, key=lambda item: (-item[2], item[3]))
    improves = (active[2] > fixed[2] or (active[2] == fixed[2] and active[3] < fixed[3]))
    return {
        "changed": improves,
        "fixed_field": fixed[0].field,
        "active_field": active[0].field,
        "fixed_distinction": fixed[2],
        "active_distinction": active[2],
        "steps_saved": max(0, fixed[3] - active[3]),
        "better_distinction": active[2] > fixed[2],
    }


def choose_question(method: str, focus: str, stage: Stage, seen: set[str], mode: Mode):
    if method not in TOPICS:
        return select_question(method, focus, stage, seen), False
    items = list(candidates(method, focus, stage, seen))
    if not items:
        return None, False
    if stage == "contrast" and method == "quick_partition":
        return min(items, key=lambda item: (len(item[0].problem.values), -item[1], item[3]))[0], False
    fixed = min(items, key=lambda item: (-item[1], item[3]))
    if mode == "fixed" or stage != "probe":
        return fixed[0], False
    active = min(items, key=lambda item: (-item[2], item[3]))
    improves = (active[2] > fixed[2] or (active[2] == fixed[2] and active[3] < fixed[3]))
    # 诊断以外的练习和复测共用题序，便于归因。
    selected = active if mode == "active" and improves else fixed
    return selected[0], improves


def topic_label(key: str) -> str:
    if key in TOPICS:
        return TOPICS[key]
    return course_registry()[0][key].label


def display_answer(question: Question | RuleQuestion, value: tuple[str, ...]) -> str:
    if isinstance(question, RuleQuestion):
        return question.choices[value[0]] if question.choices else "、".join(value)
    if question.field in {"queue", "added", "partition"}:
        return "[" + "、".join(value) + "]"
    return "、".join(value)
