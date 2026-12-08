"""把已登记的课程规则接入对话练习。题面与判分密钥仅在服务端冻结。"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.learning_capabilities import CAPABILITIES, SECTION_GOAL_ALIASES
from app.services.learning_example_algorithms import circular_queue_trace
from app.services.learning_exercise_features import partition_case, queue_boundaries
from app.services.learning_external_exercises import (
    adapt_bfs_exercise, adapt_queue_exercise, exercise_reference, inline_exercise_reference,
)
from app.services.learning_goal_capabilities import FOCUS_BY_ID
from app.services.learning_goal_focus import METHOD_CAPABILITIES, METHOD_NAMES
from app.services.learning_two_evidence import evidence_family, form_key
from app.services.learning_verification_rules import (
    VerificationInstance, checkpoint_structure, generate_variants, instance_content,
)


EXERCISE_TOPICS = {"bfs": "BFS", "circular_queue": "循环队列"}
EXERCISE_FORMS = {"bfs": ("queue_state", "visit_order", "next_vertex"),
                  "circular_queue": ("queue_trace", "queue_result")}


@dataclass(frozen=True)
class CourseTopic:
    key: str
    label: str
    capability: str
    method: str = ""


def _text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()).casefold()


@lru_cache(maxsize=1)
def course_registry() -> tuple[dict[str, CourseTopic], dict[str, tuple[str, ...]], dict[str, tuple[str, ...]]]:
    topics: dict[str, CourseTopic] = {}
    aliases: dict[str, set[str]] = defaultdict(set)
    related: dict[str, set[str]] = defaultdict(set)

    def register(topic: CourseTopic, names: tuple[str, ...]):
        topics[topic.key] = topic
        for name in (topic.label, *names):
            aliases[_text(name)].add(topic.key)

    for capability in CAPABILITIES:
        title = capability.section_names[0]
        code, name = title.split(" ", 1)
        key = f"section:{code}"
        register(CourseTopic(key, title, capability.capability_id),
                 (code, name, f"第{code}节", f"{code}节", *SECTION_GOAL_ALIASES.get(title, ())))
        for alias in (*capability.node_names, *capability.practice_node_names):
            related[_text(alias)].add(key)
    for method, capability in METHOD_CAPABILITIES.items():
        key = method if method in ("bfs", "quick_partition") else f"method:{method}"
        register(CourseTopic(key, METHOD_NAMES[method], capability, method), (method,))
    for focus in FOCUS_BY_ID.values():
        register(CourseTopic(focus.capability_id, focus.label, focus.capability_id), ())
    # 对话可练已有确定性题面。两项正式任务的准入仍由原规则维护。
    register(CourseTopic("method:dfs", "DFS", "section.6.3", "dfs"), ("深度优先搜索", "深度优先遍历"))
    register(CourseTopic("method:dijkstra", "Dijkstra", "section.6.5", "dijkstra"),
             ("迪杰斯特拉", "Dijkstra算法"))
    for name, exact in {
        "BFS": "bfs", "快速排序": "quick_partition", "快排": "quick_partition",
        "广度优先搜索": "bfs", "广度优先遍历": "bfs",
        "循环队列": "section:3.3", "KMP": "section:4.1", "KMP算法": "section:4.1",
        "哈希": "section:7.4", "哈希线性探测": "section:7.4",
        "拓扑排序": "section:6.6", "数据项": "section:1.1",
        "Floyd算法": "method:floyd", "Prim算法": "method:prim", "链地址法": "method:hash_chain",
    }.items():
        aliases[_text(name)] = {exact}
    return (topics, {name: tuple(sorted(keys)) for name, keys in aliases.items()},
            {name: tuple(sorted(keys)) for name, keys in related.items()})


_ENTRY = re.compile(r"^(?:请\s*)?(?:(?P<suffix>.+?)\s*(?P<action>隔日复验|带练|小测)|"
                    r"(?:带我练习|带我练|练习一下)\s*(?P<prefix>.+))\s*[。！!？?]*$")


def request(message: str) -> tuple[str, tuple[str, ...], bool] | None:
    match = _ENTRY.fullmatch(unicodedata.normalize("NFKC", message).strip())
    if match is None:
        return None
    target = _text((match["suffix"] or match["prefix"]).rstrip("。！!？?"))
    _, exact, related = course_registry()
    action = match["action"] or "带练"
    if keys := exact.get(target):
        return action, keys, False
    if keys := related.get(target):
        return action, keys, True
    return None


def exercise_topic(scope: dict[str, str], message: str) -> str:
    topics, aliases, _ = course_registry()
    variant = scope.get("tree_variant", "")
    if variant in {"preorder", "postorder", "levelorder"}:
        return f"method:{variant}"
    if scope.get("floyd_view") == "matrix":
        return "method:floyd_each"
    method, section = scope.get("method", ""), scope.get("section_code", "")
    text = _text(message)
    # 完整登记名优先，避免把「拓扑排序与关键路径」压成单一方法。
    names = [(name, keys[0]) for name, keys in aliases.items()
             if len(name) >= 3 and len(keys) == 1 and name in text
             and (not name.isascii() or re.search(rf"(?<![a-z0-9_.]){re.escape(name)}(?![a-z0-9_.])", text))]
    if names:
        key = max(names, key=lambda item: len(item[0]))[1]
        return "circular_queue" if key == "section:3.3" else key
    if method in EXERCISE_TOPICS:
        return method
    if method == "btree_insert":
        return "method:btree_order"
    if method == "bplus_insert":
        return "method:bplus_order"
    if method == "forest_traversal":
        return "tree.forest.traversal"
    if method == "bfs_shortest":
        return "graph.bfs.unweighted_shortest_path"
    if f"method:{method}" in topics:
        return f"method:{method}"
    if method in topics:
        return method
    if section == "3.3":
        return "circular_queue"
    if f"section:{section}" in topics:
        return f"section:{section}"
    return ""


def exercise_scope(key: str) -> tuple[str, str]:
    if key == "circular_queue":
        return EXERCISE_TOPICS[key], "3.3"
    if focus := FOCUS_BY_ID.get(key):
        return focus.label, focus.sources[0][0]
    topic = course_registry()[0][key]
    section = topic.key.removeprefix("section:") if topic.key.startswith("section:") else next(
        (cap.section_names[0].split()[0] for cap in CAPABILITIES if cap.capability_id == topic.capability), "",
    )
    return topic.label, section


def related_exercise_topics(message: str) -> tuple[str, ...]:
    _, _, related = course_registry()
    text = _text(message)
    matches = [key for key in related if len(key) >= 3 and key in text]
    return related[max(matches, key=len)] if matches else ()


class RuleQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: str
    shape: str
    field: str
    rule_id: str
    rule_version: str
    description: str
    choices: dict[str, str] = Field(default_factory=dict, max_length=4)
    answer_fields: list[str] = Field(default_factory=list)
    key: str
    hint: str
    explanation: str
    reference_id: str | None = None
    inline_source: bool = False
    practice_case: str = ""
    misconception_answers: list[str] = Field(default_factory=list)
    candidate_answers: dict[str, str] = Field(default_factory=dict)
    checkpoint_content: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_question(self):
        if self.answer_fields:
            if self.choices or len(self.key.split(",")) != len(self.answer_fields):
                raise ValueError("填空字段与规则答案不匹配")
        elif self.key not in self.choices or len(self.choices) < 2:
            raise ValueError("选项与规则答案不匹配")
        return self

    def prompt(self) -> str:
        if self.choices:
            options = "\n".join(f"{label}. {text}" for label, text in self.choices.items())
            return f"{self.description}\n\n{options}"
        fields = "、".join(self.answer_fields)
        return f"{self.description}\n\n按以下顺序用逗号分隔作答：{fields}。"

    def answer(self, message: str) -> tuple[str, ...] | None:
        text = unicodedata.normalize("NFKC", message).strip().rstrip("。！!").strip()
        if self.choices:
            if text.upper() in self.choices:
                return (text.upper(),)
            matches = [key for key, value in self.choices.items() if _text(value) == _text(text)]
            return tuple(matches) if len(matches) == 1 else None
        parts = tuple(part.strip() for part in re.split(r"[,、]", text))
        if self.practice_case:
            pattern = r"-?[0-9]{1,3}"
        else:
            pattern = r"[0-9]" if self.field == "queue_trace" else r"[01]{1,16}"
        if len(parts) == len(self.answer_fields) and all(re.fullmatch(pattern, part) for part in parts):
            return parts
        return None

    def help(self) -> str:
        value = self.choices.get(self.key, self.key)
        if self.hint and (len(value) < 4 or _text(value) not in _text(self.hint)):
            return self.hint
        return "先圈出题面给的条件，按题目指定的规则推一步。"


def _supports_question(instance: VerificationInstance, topic: CourseTopic) -> bool:
    facts = instance.source.get("instance") or {}
    if topic.method == "dfs" and facts.get("method") != "dfs":
        return False
    if topic.capability == "section.6.5" and facts.get("ask") == "path":
        # 旧题只给一条标准路径。若最短路径并列，换另一个实例，避免错判。
        distances = {int(vertex): distance for vertex, distance in facts["distance"].items()}
        ways = {vertex: int(vertex == 1) for vertex in distances}
        for vertex in sorted(distances, key=distances.__getitem__):
            for a, b, weight in facts["edges"]:
                if vertex == b:
                    a, b = b, a
                if vertex == a and distances[a] + weight == distances[b]:
                    ways[b] += ways[a]
        if ways[facts["target"]] != 1:
            return False
    if topic.capability == "section.6.6" and not topic.method and facts.get("ask") == "ends":
        # 首尾无指定破平规则时，必须各自唯一。
        size = facts["size"]
        edges = facts["edges"]
        if any(len({edge[end] for edge in edges}) != size - 1 for end in (0, 1)):
            return False
    if instance.answer_fields:
        return all(re.fullmatch(r"[01]{1,16}", field) for field in instance.answer.split(","))
    return len(instance.options) == 4 and len(set(instance.options.values())) == 4


def select_question(topic_key: str, focus: str, stage: str, seen: set[str], *,
                    strict_form: bool = False) -> RuleQuestion | None:
    topic = course_registry()[0].get(topic_key)
    if topic is None:
        return None
    method = None if topic.method in ("dfs", "dijkstra") else topic.method or None
    family = evidence_family(topic.capability, topic.method)
    def suitable(item):
        if not _supports_question(item, topic):
            return False
        if not strict_form:
            return True
        form = form_key(item, family)
        return bool(form and (form != focus if stage == "contrast" else form == focus))

    instances = generate_variants(
        topic.capability, 12, f"course-checkpoint-v1:{topic.key}:{stage}", method=method,
        excluded=seen, minimum=0, suitable=suitable,
    )
    if not instances:
        return None
    if stage in ("contrast", "transfer", "recall"):
        # 换问法优先。对照阶段在可用组中挑题面更短的一题。
        instance = min(instances, key=lambda item: (
            form_key(item, family) in (None, focus),
            len(item.description) if stage == "contrast" else 0,
        ))
    else:
        instance = min(instances, key=lambda item: form_key(item, family) != focus)
    facts = instance.source["instance"]
    case = partition_case(facts["values"]) if facts.get("method") == "quick_partition" else ""
    from app.services.learning_skill_diagnostics import misconception_answers, skill_for

    form = form_key(instance, family) or "result"
    skill = skill_for(topic.key, form)
    from app.services.learning_checkpoint_coaching import checkpoint_method

    content = instance_content(instance)
    alternatives = misconception_answers(skill, content) if skill and skill.hypothesis else []
    candidate_answers = (
        {item: skill.all_candidates[0].id for item in alternatives}
        if alternatives and skill and skill.all_candidates else {}
    )
    return RuleQuestion(topic=topic.key, shape=f"rule:{instance.signature}", field=form,
                        rule_id=instance.rule_id, rule_version=instance.rule_version, description=instance.description,
                        choices=instance.options if not instance.answer_fields else {}, answer_fields=list(instance.answer_fields),
                        key=instance.answer, hint=instance.hint, explanation=instance.explanation, practice_case=case,
                        misconception_answers=alternatives, candidate_answers=candidate_answers,
                        checkpoint_content=content if checkpoint_method(content) else {})


def exercise_focus(method: str, message: str) -> str:
    if method == "bfs":
        if re.search(r"下一(?:步|个)|单步", message):
            return "next_vertex"
        if re.search(r"访问顺序|遍历序列|完整遍历", message):
            return "visit_order"
        if re.search(r"队列状态|队首|入队顺序", message):
            return "queue_state"
    elif method == "circular_queue":
        if re.search(r"队头|元素|最终结果", message):
            return "queue_result"
        if re.search(r"回绕|指针|front|rear|count|操作状态", message, re.I):
            return "queue_trace"
    return ""


_INLINE_QUESTIONS = {
    "bfs": RuleQuestion(
        topic="bfs", shape="external:ods.graph-connectivity-12-4.v1", field="connectivity",
        rule_id="ods.graph-connectivity-12-4", rule_version="v1", reference_id="ods.graph-connectivity-12-4.v1",
        inline_source=True,
        description="给定用邻接表存储的非空无向图，共 n 个顶点、m 条边。下面哪种操作能在 O(n+m) 时间判定图是否连通？",
        choices={"A": "只检查每个顶点是否至少有一个邻点。",
                 "B": "只检查边数是否至少为 n−1。",
                 "C": "任选一个顶点做 BFS，检查访问到的顶点数是否等于 n。",
                 "D": "任选一个顶点，只沿着编号递增的方向搜索。"},
        key="C", hint="想想从固定起点做一次 BFS 会覆盖哪些顶点。",
        explanation="一次 BFS 恰好覆盖起点所在的连通分量。它只扫描已访问顶点及其邻接表，时间上界为 O(n+m)。",
    ),
    "circular_queue": RuleQuestion(
        topic="circular_queue", shape="external:ods.arrayqueue-2-3.v1", field="insert_slot",
        rule_id="ods.arrayqueue-2-3", rule_version="v1", reference_id="ods.arrayqueue-2-3.v1",
        inline_source=True,
        description="一个环形数组队列的数组长度为 8，下标从 0 开始。队头在下标 6，目前有 4 个元素。此次入队无需扩容，新元素写入哪个下标？",
        choices={"A": "0", "B": "1", "C": "2", "D": "6"},
        key="C", hint="从队头往后数，已占用的位置和新位置都要按数组长度取模。",
        explanation="已占用的下标依次为 6、7、0、1。新元素写入 (6+4) mod 8，即下标 2。",
    ),
}


def inline_question(method: str, seen: set[str], *, form: str = "",
                    reference_ids: set[str] | None = None) -> RuleQuestion | None:
    key = "bfs" if method == "section:6.3" else method
    question = _INLINE_QUESTIONS.get(key)
    if (question and (not form or question.field == form) and question.shape not in seen
            and (reference_ids is None or question.reference_id in reference_ids)
            and inline_exercise_reference(question.reference_id)):
        return question if question.topic == method else question.model_copy(update={"topic": method})
    return None


def _bfs_candidate_answers(form: str, content: dict) -> dict[str, str]:
    """从 BFS 题面的错误选项生成可观察候选；不据此断言学生思路。"""
    options = content.get("question_options") or {}
    answer = content.get("question_answer")
    wrong = [key for key in options if key != answer]
    if form == "visit_order":
        return {
            key: ("bfs.order_marks_late" if len(str(options[key]).split()) != len(set(str(options[key]).split()))
                  else "bfs.ignores_neighbor_order")
            for key in wrong
        }
    if form != "next_vertex" or not wrong:
        return {}
    description = str(content.get("question_description") or "")
    explanation = str(content.get("question_explanation") or "")
    visited = re.search(r"已依次访问\s*([0-9、\s]+)", description)
    last = visited[1].split("、")[-1].strip() if visited else ""
    match = re.search(rf"访问\s*{re.escape(last)}\s*后，队列是\s*([^。\n]+)", explanation) if last else None
    if match is None:
        queues = re.findall(r"队列是\s*([^。\n]+)", explanation)
        match = queues[-1] if queues else None
    queue = [item.strip() for item in (match if isinstance(match, str) else match[1]).split("→")
             if item.strip() and item.strip() != "空队列"] if match else []
    if not queue:
        return {}
    result = {}
    for key in wrong:
        value = str(options[key]).strip()
        result[key] = "bfs.skip_front" if value in queue[1:] else "bfs.front_confusion"
    return result


def select_external_question(method: str, focus: str, previous: str, seen: set[str], *,
                             prefer_inline: bool = False) -> RuleQuestion | None:
    """优先分配可站内作答的授权练习，其余复用课程规则与曝光去重。"""
    if prefer_inline and not focus and (inline := inline_question(method, seen)):
        return inline
    if method not in EXERCISE_FORMS:
        return select_question(method, previous, "contrast" if previous else "probe", seen)
    forms = EXERCISE_FORMS[method]
    next_index = (forms.index(previous) + 1) % len(forms) if previous in forms else 0
    form = focus or forms[next_index]
    reference = exercise_reference(method, form=form)
    capability = "section.6.3" if method == "bfs" else "queue.circular_counter"
    instances = generate_variants(
        capability, 1, f"external-practice-v1:{method}:{form}",
        method="bfs" if method == "bfs" else None, excluded=seen, minimum=0,
        suitable=(lambda item: item.source["instance"]["ask"] in {"front", "contents"})
        if form == "queue_result" else None,
    )
    if not instances:
        return None
    instance = instances[0]
    content = instance_content(instance)
    case = ""
    if reference and method == "bfs":
        adapt_bfs_exercise(instance, content, form, targeted=True)
    elif reference and form == "queue_trace":
        adapt_queue_exercise(content, targeted=True)
        exercise = content["external_exercise"]
        size, operations = exercise["capacity"], exercise["operations"]
        cases = queue_boundaries(size, operations, circular_queue_trace(size, operations))
        case = next((key for key, index in cases.items() if index + 1 == exercise["checkpoints"][0]), "")
    elif not reference:
        form = "result"
    candidate_answers = _bfs_candidate_answers(form, content) if method == "bfs" else {}
    return RuleQuestion(
        topic=method, shape=checkpoint_structure(instance.source) or content["variant_id"], field=form,
        rule_id=instance.rule_id, rule_version=instance.rule_version, description=content["question_description"],
        choices=content["question_options"], answer_fields=content.get("answer_fields", []),
        key=content["question_answer"], hint=content["hint"], explanation=content["question_explanation"],
        reference_id=reference["id"] if reference else None, practice_case=case,
        misconception_answers=list(candidate_answers) if candidate_answers else [],
        candidate_answers=candidate_answers,
    )
