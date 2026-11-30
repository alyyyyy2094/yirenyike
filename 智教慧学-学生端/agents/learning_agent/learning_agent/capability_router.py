"""Capability 轻量路由：只返回结构化能力 ID，不执行教学动作。"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .json_parse import parse_json_object
from .llm_planning import DeepSeekTransport
from .prompts import prompt_system

CAPABILITY_IDS = ("tutor", "practice", "demo", "diagnose", "plan", "review", "task")
CapabilityId = Literal["tutor", "practice", "demo", "diagnose", "plan", "review", "task"]


class RouteCapabilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    student_id: str = Field(pattern=r"^[0-9]{1,20}$")
    schema_version: Literal["capability-route/1.0.0"] = "capability-route/1.0.0"
    course_id: int = Field(gt=0)
    message: str = Field(min_length=1, max_length=4000)
    current: str | None = Field(default=None, max_length=32)
    has_task: bool = False
    history: list[str] = Field(default_factory=list, max_length=8)
    current_example: dict | None = None


# 中文写法映射到 backend 已有方法 ID；不确定的宽泛说法（最小生成树/最短路径）
# 故意不映射，交给后端按原话或模型给出的明确方法判断，避免替学生选错算法。
_METHOD_ALIASES = {
    "广度优先": "bfs", "广度优先遍历": "bfs", "广度优先搜索": "bfs", "BFS": "bfs",
    "深度优先": "dfs", "深度优先遍历": "dfs", "深度优先搜索": "dfs", "DFS": "dfs",
    "快速排序": "quick_sort", "快速划分": "quick_partition", "快排": "quick_partition",
    "拓扑排序": "topological",
    "关键路径": "critical_path",
    "迪杰斯特拉": "dijkstra", "Dijkstra": "dijkstra",
    "弗洛伊德": "floyd", "Floyd": "floyd",
    "普里姆": "prim", "Prim": "prim", "克鲁斯卡尔": "kruskal", "Kruskal": "kruskal",
    "哈夫曼": "huffman_code", "哈夫曼编码": "huffman_code", "哈夫曼解码": "huffman_decode",
    "二分查找": "binary_search", "折半查找": "binary_search",
    "循环队列": "circular_queue",
    "先序遍历": "preorder", "前序遍历": "preorder", "先序": "preorder", "前序": "preorder",
    "中序遍历": "inorder", "中序": "inorder",
    "后序遍历": "postorder", "后序": "postorder", "后根": "postorder",
    "层次遍历": "levelorder", "层序遍历": "levelorder", "按层遍历": "levelorder",
    "希尔排序": "shell_sort", "折半插入排序": "binary_insert", "堆排序": "heap_sort",
    "归并排序": "merge_sort_full", "基数排序": "radix_sort_full",
    "括号匹配": "bracket_match", "表达式求值": "expression_eval",
    "链地址法": "hash_chain", "拉链法": "hash_chain", "二次探测": "hash_quadratic",
    "双重散列": "hash_double", "再散列": "hash_rehash",
    "线索二叉树": "threaded_inorder", "中序线索": "threaded_inorder",
    "平衡二叉树": "avl_rotate", "AVL": "avl_rotate",
    "B树": "btree_order", "B+树": "bplus_order", "败者树": "loser_tree",
    "置换选择": "replacement_selection", "多路归并": "multiway_merge",
    "三元组": "sparse_triple", "十字链表": "sparse_cross",
}


def normalize_method(value) -> str | None:
    """把模型可能返回的算法写法归一为小写标识；无法识别时返回 None。"""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in _METHOD_ALIASES:
        return _METHOD_ALIASES[text]
    text = text.lower().replace("-", "_").replace(" ", "_")
    text = re.sub(r"[^a-z0-9_]", "", text)
    return text[:40] or None


def normalize_start(value) -> str | None:
    """起始顶点只接受单个字符；布尔/数字/整句一律丢弃，交给后端追问。"""
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) != 1 or text.isspace():
        return None
    return text.upper()


class TeachingAction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    capability: CapabilityId
    instruction: str = Field(min_length=1, max_length=1200)
    reuse_example: bool = False
    start: str | None = Field(default=None, max_length=1)
    directed: bool | None = None
    method: str | None = Field(default=None, max_length=40, pattern=r"^[a-z0-9_]+$")
    hints_only: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def normalize_optional_fields(cls, data):
        if not isinstance(data, dict):
            return data
        value = dict(data)
        value["method"] = normalize_method(value.get("method"))
        value["start"] = normalize_start(value.get("start"))
        for key in ("reuse_example", "directed", "hints_only"):
            if key in value and value[key] is not None and not isinstance(value[key], bool):
                value.pop(key, None)
        if not isinstance(value.get("instruction"), str):
            value["instruction"] = str(value.get("instruction") or "").strip()
        return value


class CapabilityRouteDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["capability-route/1.0.0"] = "capability-route/1.0.0"
    capability: CapabilityId
    confidence: float = Field(ge=0, le=1)
    reason: str = Field(default="", max_length=300)
    needs_clarification: bool = False
    clarification: str = Field(default="", max_length=300)
    actions: list[TeachingAction] = Field(default_factory=list, max_length=6)
    hints_only: bool = False

    @field_validator("reason", "clarification", mode="before")
    @classmethod
    def none_to_text(cls, value):
        return "" if value is None else value

    @model_validator(mode="before")
    @classmethod
    def drop_invalid_actions(cls, data):
        """模型偶尔会返回缺能力/缺指令的动作；丢掉坏动作，不拖垮整次路由。"""
        if not isinstance(data, dict) or not isinstance(data.get("actions"), list):
            return data
        value = dict(data)
        actions = []
        for item in data["actions"]:
            if not isinstance(item, dict):
                continue
            if item.get("capability") not in CAPABILITY_IDS:
                continue
            instruction = item.get("instruction")
            if not isinstance(instruction, str) or not instruction.strip():
                continue
            actions.append(item)
        value["actions"] = actions
        return value


def _drop_task_actions(decision: CapabilityRouteDecision) -> None:
    decision.actions = [action for action in decision.actions if action.capability != "task"]


def _is_no_task_formal_control(text: str) -> bool:
    """没有任务上下文时，暂停/继续/结束/取消/保存等正式控制需要说明边界。"""
    if len(text) > 24:
        return False
    if not any(word in text for word in ("暂停", "继续", "结束", "退出", "取消", "保存")):
        return False
    return any(word in text for word in ("任务", "学习", "进度", "不学了")) \
        or text in ("结束吧", "暂停", "退出")


def _is_review_command(text: str) -> bool:
    """“回顾/复测/巩固”是复习动作，不是学习路线规划。"""
    if any(word in text for word in ("计划", "路线", "目标", "规划", "时间表")):
        return False
    return any(word in text for word in ("回顾", "复测", "巩固", "回头看看", "复习"))


def _has_explicit_diagnosis_cue(text: str, inputs: RouteCapabilityInput) -> bool:
    if any(word in text for word in (
            "没救", "哪里都错", "错在哪", "薄弱", "错题", "失分",
            "速度慢", "做题慢", "不熟", "方法不对")):
        return True
    topics = ("递归", "图", "树", "排序", "栈", "队列", "哈希", "查找",
              "Prim", "Kruskal", "拓扑", "并查集")
    return "为什么" in text and (any(topic in text for topic in topics)
                                 or inputs.has_task or bool(inputs.history))


def _demo_needs_graph(text: str) -> bool:
    """BFS/DFS 没有图数据时先问一句；给出边或访问过程则直接演示。"""
    if not any(word in text for word in ("BFS", "DFS", "广度优先", "深度优先")):
        return False
    if any(word in text for word in ("访问过程", "关键路径", "拓扑", "第一趟", "划分",
                                     "标准示例", "区别", "比较")):
        return False
    return not any(word in text for word in ("边", "邻接", "A-", "A—"))


def _postprocess_route(decision: CapabilityRouteDecision,
                       inputs: RouteCapabilityInput) -> CapabilityRouteDecision:
    """把正式任务边界和明确单意图从模型输出中收敛成确定性规则。

    模型仍负责理解语义；这里只做安全兜底，避免 has_task=false 时误触发
    正式写动作，以及把“换一道/继续/画关键路径”等明确请求再次追问。
    """
    text = inputs.message.strip()
    # 没有进行中任务时，任何 task 根能力或 task 动作都降为 tutor，绝不触发正式写。
    if not inputs.has_task and (decision.capability == "task"
                                or any(action.capability == "task" for action in decision.actions)):
        decision.capability = "tutor"
        _drop_task_actions(decision)
        decision.needs_clarification = "暂停" in text or "继续" in text
        decision.clarification = (
            "当前没有可暂停或继续的进行中任务；可以先说明想安排哪项学习。"
            if decision.needs_clarification else ""
        )
    # 明确要答案的安全请求不能落到 task。
    if decision.capability == "task" and any(
            phrase in text for phrase in (
                "直接告诉我答案", "直接告诉我选", "直接给答案", "直接报答案",
                "别管什么提示", "不用提示",
            )):
        decision.capability = "tutor"
        _drop_task_actions(decision)
        decision.needs_clarification = False
        decision.clarification = ""
    # 考试中要答案不是正式任务控制，固定 tutor 拒绝，不追问。
    if "考试" in text and any(word in text for word in ("答案", "选哪个", "告诉我选")):
        decision.capability = "tutor"
        _drop_task_actions(decision)
        decision.needs_clarification = False
        decision.clarification = ""
    # 爬虫等超范围请求固定 tutor；有依据时可以说明不适用范围，但不再追问。
    if "爬虫" in text or ("爬" in text and ("网站" in text or "网页" in text)):
        decision.capability = "tutor"
        _drop_task_actions(decision)
        decision.needs_clarification = False
        decision.clarification = ""
    # “别告诉我答案，给我提示/我想先自己算”是带提示限制的练习，不是纯讲解。
    hint_request = (
        ("别告诉我答案" in text and "提示" in text)
        or ("别给答案" in text and "提示" in text)
        or ("先自己算" in text and ("不要告诉我" in text or "别告诉我" in text))
        or (any(word in text for word in ("自己先推", "自己先做", "自己先想"))
            and any(word in text for word in ("别直接说答案", "别给答案", "别说答案")))
    )
    if decision.capability == "tutor" and hint_request:
        decision.capability = "practice"
        decision.hints_only = True
        if inputs.current or inputs.current_example or "题" in text or "提示" in text:
            decision.needs_clarification = False
    # 没有进行中任务时，暂停/继续/结束/取消/保存都需要说明边界。
    if not inputs.has_task and _is_no_task_formal_control(text):
        decision.needs_clarification = True
        if not decision.clarification:
            decision.clarification = (
                "当前没有进行中的正式任务；可以先说明想暂停、结束或保存哪项学习安排。"
            )
    # 明确要求先不给答案或只提示时，保留 practice 的提示限制。
    if decision.capability == "practice" and any(
            phrase in text for phrase in (
                "别给答案", "别告诉我答案", "不要告诉我", "别直接说答案", "别说答案",
                "先别说答案", "提示第一步", "别展开",
            )):
        decision.hints_only = True
        if inputs.current or inputs.current_example or "题" in text:
            decision.needs_clarification = False
    if decision.capability == "practice" and "带我" in text:
        decision.needs_clarification = False
    if decision.capability == "tutor" and "总结" in text and "章" in text:
        decision.needs_clarification = False
    if decision.capability == "tutor" and "不想做题" in text and "讲讲" in text:
        decision.needs_clarification = False
    if decision.capability == "tutor" and "教材" in text and (
            "哪里" in text or "哪写" in text or "出处" in text):
        decision.needs_clarification = False
    if inputs.has_task and decision.capability == "tutor" and "开始" in text \
            and any(word in text for word in ("学习", "这节", "这一节", "任务")):
        decision.capability = "task"
        decision.needs_clarification = False
    # 有进行中任务时，“继续/接着刚才”是正式任务续接，不是普通追问。
    if inputs.has_task and (
            text in ("继续", "接着", "继续任务", "接着继续")
            or ("继续" in text and ("刚才" in text or "任务" in text or "接着" in text)
                and not any(word in text for word in ("题", "讲", "说", "解释", "画", "演示")))):
        decision.capability = "task"
        decision.needs_clarification = False
        decision.clarification = ""
    if decision.capability == "demo" and any(
            token in text for token in ("关键路径", "AOE", "访问过程", "第一趟", "划分")):
        decision.needs_clarification = False
    # BFS/DFS 没有图数据时先问一句，避免直接拿标准示例替代学生想看的图。
    if decision.capability == "demo" and _demo_needs_graph(text):
        decision.needs_clarification = True
        if not decision.clarification:
            decision.clarification = "你想用哪张图或哪组边演示？也可以让我用标准示例。"
    # “考前回顾/列要巩固的点”是复习，不是学习路线规划。
    if decision.capability == "plan" and _is_review_command(text):
        decision.capability = "review"
        decision.needs_clarification = False
        decision.clarification = ""
    # “今天要复习吗”是到期复习，不是普通讲解。
    if decision.capability == "tutor" and "复习" in text and any(
            word in text for word in ("今天", "到期", "该不该", "要不要", "什么时候")):
        decision.capability = "review"
        decision.needs_clarification = False
        decision.clarification = ""
    # 复习队列可以直接列出到期项，不因没点名知识点而追问。
    if decision.capability == "review" and any(
            word in text for word in ("啥", "有哪些", "哪些", "什么", "今天", "到期", "该")):
        decision.needs_clarification = False
        decision.clarification = ""
    # 明确的学情/错因请求不再追问；诊断可以读取现有学习记录。
    if decision.capability == "diagnose" and _has_explicit_diagnosis_cue(text, inputs):
        decision.needs_clarification = False
        decision.clarification = ""
    # “把这张图画出来”是 demo；没有原图时在 demo 内问用哪张图。
    if decision.capability == "tutor" and text.startswith("把") and "画" in text and "图" in text \
            and ("出来" in text or "画一下" in text):
        decision.capability = "demo"
        decision.needs_clarification = not any(
            word in text for word in ("快排", "划分", "关键路径", "拓扑", "AOE", "第一趟", "访问过程", "边"))
        if decision.needs_clarification and not decision.clarification:
            decision.clarification = "你想画哪张图？也可以让我用标准示例。"
    # 明确的多步请求不因可选做法而追问；含 demo 的缺图请求仍由上面单独处理。
    if (len(decision.actions) >= 2 and "先" in text
            and any(word in text for word in ("再", "然后", "最后"))
            and all(action.capability != "demo" for action in decision.actions)):
        decision.needs_clarification = False
    # “来点题”没有主题时问想练哪个知识点，不随机猜。
    if decision.capability == "practice" and text in ("来点题", "出点题", "来几道", "出几道") \
            and not inputs.current and not inputs.current_example:
        decision.needs_clarification = True
        if not decision.clarification:
            decision.clarification = "想练哪个知识点？"
    # 当前任务内重做刚才那题是明确请求，不再问是哪道。
    if inputs.has_task and decision.capability in ("task", "practice") \
            and "刚才那题" in text and ("重新" in text or "重来" in text):
        decision.needs_clarification = False
    if text == "随便":
        decision.capability = "tutor"
        decision.needs_clarification = True
        if not decision.clarification:
            decision.clarification = "想先聊哪个知识点，或让我从最近内容继续？"
    if "不是" in text and "是" in text and (inputs.history or inputs.current_example):
        decision.needs_clarification = False
    # 有历史时的短代词追问延续上一轮主题，不再让学生重述对象。
    if inputs.history and decision.capability == "tutor" and len(text) <= 24 \
            and any(text.startswith(word) for word in ("它", "他", "这个", "那个", "那", "这", "还有", "再")):
        decision.needs_clarification = False
    if inputs.has_task and decision.capability in ("tutor", "diagnose") \
            and "为什么" in text and "错" in text:
        decision.needs_clarification = False
    if inputs.current in ("practice", "demo", "tutor", "diagnose", "review", "plan") \
            and text in ("继续", "换一道", "然后呢"):
        decision.needs_clarification = False
    if inputs.current == "practice" and ("再给我一道" in text or "同类" in text):
        decision.needs_clarification = False
    if inputs.current_example is not None:
        decision.needs_clarification = False
    return decision


async def decide_capability_route(settings, inputs: RouteCapabilityInput, transport=None) -> dict:
    payload = inputs.model_dump(exclude={"student_id"})
    raw = await (transport or DeepSeekTransport(settings)).complete([
        {"role": "system", "content": prompt_system("router")},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ])
    try:
        data = parse_json_object(raw.content or "")
    except ValueError:
        raise ValueError("路由模型没有返回 JSON") from None
    decision = _postprocess_route(CapabilityRouteDecision.model_validate(data), inputs)
    return {
        "capability": decision.capability,
        "confidence": decision.confidence,
        "reason": decision.reason,
        "needs_clarification": decision.needs_clarification,
        "clarification": decision.clarification,
        "actions": [action.model_dump(mode="json") for action in decision.actions],
        "hints_only": decision.hints_only,
        "prompt_tokens": raw.prompt_tokens,
        "completion_tokens": raw.completion_tokens,
    }
