"""结构操作题 AI 生成器 — LLM 产草稿 + 轻量形态过滤（防幻觉纪律）

与 question_gen 同族（共用出题组件），判定全在 backend 校验器：
- ai 只负责 LLM 提示词与 JSON 解析容错（_parse_llm_json_response 三级容错），
  "期望序列可走通/树遍历序一致"等硬校验由 backend validate_question_payload
  逐题把关，不合格草稿在 backend 明牌淘汰（skipped + invalid_reasons）；
- 复用 KG flash 档（与卷题拆题/普通出题同先例，不新增配置组）；
- LLM 失败/解析失败安静降级空列表（调用方明牌"生成失败可重试"）。
"""
import logging

from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import ModelProfile
from app.kg_pipeline.extraction import _kg_extraction_profile, _parse_llm_json_response

logger = logging.getLogger(__name__)

MAX_DRAFTS = 5

_LIST_PROMPT = """你是数据结构单科的出题老师，出「单链表按位插入/删除」的结构操作题。

结构操作题让学生在画布上逐步执行操作。链表用节点值序列表示（head 在首位），操作词表：
- {"op": "insert_at", "pos": 整数, "value": "字母"} 在第 pos 位插入（1 基，有效范围 1~长度+1）
- {"op": "delete_at", "pos": 整数} 删除第 pos 位（1 基）
- {"op": "delete_value", "value": "字母"} 删除第一个值为该字母的节点

要求：
1. **description（题面陈述）必须完整明示操作序列**——学生照题面精确执行（如
   "空栈依次执行：push A → push B → pop → push D，观察栈顶变化"），expected_ops
   必须与题面一一对应，绝不让猜下一步（2026-10-11 拍板：不可推导的期望=猜谜）。
2. initial_state 为 {"type": "linked_list", "slots": [...]}：2~5 个节点，值为单个大写字母且互不相同。
3. expected_ops 4~7 步，必须能在状态机上完整走通（插入位置不越界、删除的值必须存在）；
   插入与删除混合出，优先考查「插入后位号后移」的推理（如在第 2 位插入后，原第 2 位变第 3 位）。
4. values_pool 覆盖全部 insert_at 用到的字母，另加 1~2 个干扰字母。
5. title 一句话短标题；difficulty 取 1~3；kg_node_name 只能选
   真实术语：单链表 / 链表 / 头结点 / 指针域 / 前驱后继。

只输出一个 JSON 对象，不要任何解释或 markdown 标记，格式：
{"drafts": [{"title": "...", "description": "依次执行：...", "structure_type": "linked_list", "initial_state": {"type": "linked_list", "slots": ["A", "B"]}, "expected_ops": [{"op": "insert_at", "pos": 2, "value": "X"}], "values_pool": ["X", "Y"], "hint": "...", "difficulty": 2, "kg_node_name": "单链表"}]}"""

_TREE_PROMPT = """你是数据结构单科的出题老师，出「二叉树遍历」的结构操作题（学生按遍历序逐个点选节点）。

要求：
1. **description（题面陈述）必须点明遍历类型与任务**——如"对这棵二叉树执行中序遍历
   （左 → 根 → 右）：按访问顺序依次点击节点"，与 traversal 字段一致。
2. initial_state 为 {"type": "tree_traversal", "traversal": "preorder|inorder|postorder", "tree": ...}；
   tree 用嵌套节点 {"value": "字母", "left": 节点或null, "right": 节点或null}；
   4~7 个节点，值用单个大写字母且全树唯一。
3. expected_ops 是按 traversal 遍历序访问全部节点的 [{"op": "pick", "value": "..."}] 序列，
   必须与树本身算出的遍历序完全一致（逐题校验，不一致整题作废）。
4. title 一句话短标题；hint 一句遍历口诀；difficulty 取 1~3；kg_node_name 只能选
   真实术语：二叉树 / 二叉树的遍历 / 前序遍历 / 中序遍历 / 后序遍历。

只输出一个 JSON 对象，不要任何解释或 markdown 标记，格式：
{"drafts": [{"title": "...", "description": "对这棵二叉树执行中序遍历（左 → 根 → 右）：按访问顺序依次点击节点。", "structure_type": "tree_traversal", "initial_state": {"type": "tree_traversal", "traversal": "inorder", "tree": {"value": "A", "left": null, "right": null}}, "expected_ops": [{"op": "pick", "value": "A"}], "values_pool": null, "hint": "...", "difficulty": 2, "kg_node_name": "二叉树"}]}"""

_PROMPTS = {"linked_list": _LIST_PROMPT, "tree_traversal": _TREE_PROMPT}


def _sanitize(raw_drafts, count: int, structure_type: str) -> list[dict]:
    """轻量形态过滤：dict + 类型匹配 + 非空题面；硬校验（可走通/遍历序）在 backend。"""
    if not isinstance(raw_drafts, list):
        return []
    drafts: list[dict] = []
    for raw in raw_drafts[: count * 3]:
        if not isinstance(raw, dict):
            continue
        if str(raw.get("structure_type") or "").strip() != structure_type:
            continue
        if not str(raw.get("title") or "").strip():
            continue
        if not isinstance(raw.get("initial_state"), dict) or not isinstance(raw.get("expected_ops"), list):
            continue
        drafts.append(raw)
        if len(drafts) >= count:
            break
    return drafts


async def generate_operation_questions(structure_type: str, count: int = 3) -> list[dict]:
    """模块级便捷函数（路由层只 import 这个）；失败安静降级空列表。"""
    prompt = _PROMPTS.get(structure_type)
    if prompt is None:
        return []
    count = max(1, min(count, MAX_DRAFTS))
    llm = LLMClient(default_profile=_kg_extraction_profile())
    profile: ModelProfile = _kg_extraction_profile()
    messages = [
        {"role": "system", "content": prompt},
        {"role": "user", "content": f"请出 {count} 道高质量的结构操作题，直接给 JSON。"},
    ]
    try:
        response = await llm.chat(
            messages, temperature=0.4, profile=profile,
            response_format={"type": "json_object"},
        )
        data = _parse_llm_json_response(response.content)
    except Exception as exc:
        logger.warning("[OperationGen] 生成失败，安静降级空草稿: %s", exc)
        return []
    return _sanitize(data.get("drafts") if isinstance(data, dict) else None, count, structure_type)
