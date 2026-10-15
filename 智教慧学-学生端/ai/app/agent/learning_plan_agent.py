"""学习规划 Agent — 基于 ReAct + Observation 循环，为每门学科分别制定学习规划

===== 核心设计 =====

学习规划必须**按学科分别制定**，当前内容范围为数据结构单科，不做跨科目总体规划。

规划依据三个维度（等权，动态调整）：
1. 学生端 AI 分析内容   (evaluation_analysis 中 publisher_name='AI')
2. 学生自身知识图谱     (student_knowledge_mastery，按学科 kg_id 过滤)
3. 习题情况             (exercise_records + questions，按学科 course_id 过滤：题库题目总数 + 已做题目数 → 各科进度)

===== 兜底机制（确定性计算，不交给 LLM）=====

每个维度查询结果分三种状态：
- 有数据（success=True, error_type=None）
- 无数据（success=False, error_type="no_data"）→ 前端提示"可能用户还没有开展学习哦~"
- 数据库异常（success=False, error_type="db_error"）→ 前端显示用户友好错误

权重动态计算：
- 3 个维度可用 → 各 1/3
- ≤2 个维度可用 → 无法准确规划，前端提示"缺失哪一方面的维度，导致无法准确地进行学习规划！"

（历史注记：原第四维"老师意见与评估"依赖教师端写入，教师端移除后恒为空，
2026-10-09 剥离；三维全齐才规划与剥离前实际行为一致——彼时教师维恒缺，
可用维度的上限本就是 3。）

===== 输出格式（与前端兼容）=====

{
    "stu_id": int,
    "subjects": [
        {
            "course_id": int,
            "course_name": str,
            "status": "ok" | "insufficient" | "db_error",
            "dimensions_available": int,
            "weights": {...},
            "dimensions_detail": {...},
            "missing_dimensions": [str],
            "error": str | None,
            "plan": {...} | None
        },
        ...
    ],
    "error": str | None
}

plan.plan_items 为结构化计划项（方向五核销）：agent 生成后经 _normalize_plan_items
按掌握度数据服务端校验——节点名必须来自知识图谱维度数据（防臆造），
current_mastery 以账本实际值覆盖 LLM 输出；backend 落库后由做题钩子按掌握度阈值
自动核销。
"""
import json
import logging
from typing import Any

from app.agent.tools.learning_plan_db import (
    execute_learning_plan_tool,
    get_learning_plan_tool_definitions,
)
from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import deepseek_profile
from app.schemas.preferences import PlanPreferences
from app.agent.preference_prompt import PLAN_PREFERENCE_GUARD, plan_preference_data, planning_days

logger = logging.getLogger(__name__)

# ── Agent 配置 ─────────────────────────────────────────────────
MAX_TURNS = 10  # 最大推理轮次（4 个工具 + 缓冲）

# 三个维度的固定标识（用于权重计算与缺失判定）
DIMENSION_KEYS = ["ai_analysis", "knowledge_mastery", "exercise"]
DIMENSION_LABELS = {
    "ai_analysis": "学生端 AI 分析内容",
    "knowledge_mastery": "学生自身知识图谱",
    "exercise": "习题情况",
}

# 工具名 → 维度 key 的映射
_TOOL_TO_DIMENSION = {
    "query_ai_analysis": "ai_analysis",
    "query_knowledge_mastery": "knowledge_mastery",
    "query_exercise_progress": "exercise",
}


# ── 数据采集系统提示词（ReAct 循环用）──────────────────────────
DATA_COLLECTION_SYSTEM_PROMPT = """你是一位学习规划数据采集助手。你的任务是为指定学科收集制定学习规划所需的三个维度数据。

## 三个维度

| 维度 | 工具 | 说明 |
|------|------|------|
| 学生端 AI 分析内容 | query_ai_analysis | 学生已有的 AI 学习分析 |
| 学生自身知识图谱 | query_knowledge_mastery | 各知识点掌握度（需 course_id） |
| 习题情况 | query_exercise_progress | 做题进度（题库题目总数 + 已做题目数，需 course_id） |

## 工作方式

1. **必须调用全部三个维度工具**，为当前学科收集完整数据
2. 观察每个工具返回的结果，判断数据是否充足
3. 如果某个工具返回"暂无数据"或"数据库异常"，如实记录，不要臆造数据
4. 收集完三个维度后，输出一行纯 JSON 表示"数据收集完成"

## 输出格式

当你收集完三个维度数据后，只输出一行纯 JSON：
{"status":"collected","collected":["ai_analysis","knowledge_mastery","exercise"]}

不要输出任何其他内容、解释或 markdown 标记。"""


# ── 规划生成系统提示词（权重约束）──────────────────────────────
def build_plan_system_prompt() -> str:
    """构建规划生成阶段的系统提示词（约束三维度权重 + 结构化计划项）"""
    return """你是一位专业的数据结构学习规划师。你的任务是为指定学科制定**具体、细粒度、可执行**的学习规划。

## 规划原则

1. **按学科分别规划**：你只负责当前这一门学科，不要混入其他学科内容。
2. **三维度等权约束**：规划必须综合三个维度（学生端 AI 分析、知识图谱、习题情况），各维度权重相等，**不得偏向任何一方的片面结论**。若某个维度缺失，其余维度权重相应提高，但必须明确标注缺失维度。
3. **细粒度**：规划要具体到知识点、章节、时间安排、练习量，而不是泛泛而谈。
4. **实事求是**：只能基于给定的数据制定规划，数据中没有的信息不得臆造。

## 输出格式

只输出一行纯 JSON，不要包含任何其他内容、解释或 markdown 标记：
{"overall_goal":"本学科总体学习目标（100字以内）","weak_points":["薄弱知识点1","薄弱知识点2"],"weekly_plan":[{"week":1,"theme":"本周主题","tasks":["具体任务1","具体任务2"],"exercises":"练习量建议"}],"priority_focus":["优先突破点1","优先突破点2","优先突破点3"],"plan_items":[{"node":"知识点名","target_mastery":0.7,"actions":[{"type":"practice","note":"具体动作（30字内）"}]}]}

plan_items 是结构化计划项（系统将落库并在掌握度达标后自动核销），硬性规则：
- 最多 5 条；node 必须原样取自输入中「知识图谱候选知识点」清单里给出的名字，**不得臆造或改写**；
- target_mastery 取 0.5~0.9 之间的一位小数；
- actions 每条 1~3 个，note 是具体可执行的短动作（做题/复习某个具体内容），不得空泛；
- 上期未完成的知识点若仍薄弱应优先纳入，已明显掌握的不再列入。"""


# ── 达到最大轮次时的强制输出提示 ───────────────────────────────
FORCE_OUTPUT_PROMPT = (
    "你已达到最大工具调用轮次。请基于已有数据立即输出数据收集完成标记。"
    "只输出一行纯 JSON：{\"status\":\"collected\",\"collected\":[...]}"
)


class LearningPlanAgent:
    """学习规划 Agent — ReAct 循环 + 确定性兜底

    核心流程：
    1. 确定性查询学科列表（courses 表全部学科）
    2. 对每门学科：ReAct 循环收集三维度数据
    3. 确定性后处理：计算权重、判定兜底
    4. 对可用维度 ≥3 的学科：用权重约束提示词生成细粒度规划
    """

    def __init__(self, llm_client: LLMClient):
        self.llm = llm_client

    # ── 公开接口 ─────────────────────────────────────────────

    async def generate(self, stu_id: int, pending_nodes: list[str] | None = None,
                       preferences: PlanPreferences | None = None) -> dict[str, Any]:
        """为某学生生成各学科学习规划（ReAct Agent 循环）

        Args:
            stu_id: 学生 ID
            pending_nodes: 上期计划未完成知识点（规划连续性输入，backend 注入）

        Returns:
            学习规划结果字典（含 subjects 列表与全局 error）
        """
        # ── Phase 1: 确定性查询学科列表 ──
        subjects_result = execute_learning_plan_tool("query_subjects", {})
        if subjects_result.get("error_type") == "db_error":
            return {
                "stu_id": stu_id,
                "subjects": [],
                "error": "db_error",
                "error_message": "数据库连接异常，暂时无法获取学科列表，请稍后重试。",
            }
        if subjects_result.get("error_type") == "no_data":
            return {
                "stu_id": stu_id,
                "subjects": [],
                "error": "no_subjects",
                "error_message": "系统中暂无任何学科，无法制定学习规划。",
            }

        subjects = subjects_result.get("data", {}).get("subjects", [])
        if not subjects:
            return {
                "stu_id": stu_id,
                "subjects": [],
                "error": "no_subjects",
                "error_message": "系统中暂无任何学科，无法制定学习规划。",
            }

        # ── Phase 2: 对每门学科分别处理 ──
        subject_plans: list[dict[str, Any]] = []
        for subject in subjects:
            plan = await self._process_subject(stu_id, subject, pending_nodes, preferences=preferences)
            subject_plans.append(plan)

        return {
            "stu_id": stu_id,
            "subjects": subject_plans,
            "error": None,
        }

    # ── 单学科处理 ───────────────────────────────────────────

    async def _process_subject(
        self,
        stu_id: int,
        subject: dict[str, Any],
        pending_nodes: list[str] | None = None,
        preferences: PlanPreferences | None = None,
    ) -> dict[str, Any]:
        """处理单门学科：收集数据 → 计算权重 → 兜底判定 → 生成规划"""
        course_id = subject.get("course_id")
        course_name = subject.get("course_name", f"学科{course_id}")

        # 1. ReAct 循环收集三维度数据
        tool_results = await self._collect_dimensions(stu_id, course_id)

        # 知识图谱维度的全部节点掌握度（0~5）——plan_items 服务端校验的依据
        kg_nodes: dict[str, float] = {}
        for n in tool_results.get("query_knowledge_mastery", {}).get("data", {}).get("nodes", []):
            name = n.get("kg_node_name")
            if not name:
                continue
            try:
                kg_nodes[name] = float(n.get("kg_degree") or 0)
            except (TypeError, ValueError):
                continue

        # 2. 确定性后处理：构建维度详情
        dimensions_detail = self._build_dimensions_detail(tool_results)

        # 3. 兜底判定：数据库异常
        db_error_dims = [
            DIMENSION_LABELS[k]
            for k in DIMENSION_KEYS
            if dimensions_detail[k].get("error_type") == "db_error"
        ]
        if db_error_dims:
            return {
                "course_id": course_id,
                "course_name": course_name,
                "status": "db_error",
                "dimensions_available": 0,
                "weights": self._zero_weights(),
                "dimensions_detail": dimensions_detail,
                "missing_dimensions": db_error_dims,
                "error": "db_error",
                "error_message": "数据库连接异常，暂时无法获取学习数据，请稍后重试。",
                "plan": None,
            }

        # 4. 计算可用维度与权重
        available_count = sum(
            1 for k in DIMENSION_KEYS if dimensions_detail[k].get("available", False)
        )
        weights = self._compute_weights(dimensions_detail, available_count)

        # 5. 兜底判定：可用维度 ≤2 → 无法准确规划
        if available_count <= 2:
            missing = [
                DIMENSION_LABELS[k]
                for k in DIMENSION_KEYS
                if not dimensions_detail[k].get("available", False)
            ]
            return {
                "course_id": course_id,
                "course_name": course_name,
                "status": "insufficient",
                "dimensions_available": available_count,
                "weights": weights,
                "dimensions_detail": dimensions_detail,
                "missing_dimensions": missing,
                "error": "insufficient",
                "error_message": (
                    f"缺失{'、'.join(missing)}维度，导致无法准确地进行学习规划！"
                ),
                "plan": None,
            }

        # 6. 可用维度 ≥3 → 生成细粒度规划
        plan = await self._generate_plan(
            stu_id, subject, dimensions_detail, weights, available_count,
            kg_nodes=kg_nodes, pending_nodes=pending_nodes,
            preferences=preferences,
        )

        return {
            "course_id": course_id,
            "course_name": course_name,
            "status": "ok",
            "dimensions_available": available_count,
            "weights": weights,
            "dimensions_detail": dimensions_detail,
            "missing_dimensions": [],
            "error": None,
            "plan": plan,
        }

    # ── ReAct 数据采集循环 ───────────────────────────────────

    async def _collect_dimensions(
        self,
        stu_id: int,
        course_id: int,
    ) -> dict[str, dict[str, Any]]:
        """通过 ReAct 循环收集某学科的三维度数据

        返回 {工具名: 工具结果} 字典。循环结束后，确定性补齐
        未被 LLM 调用的维度工具，确保兜底判定有完整信息。
        """
        tools = get_learning_plan_tool_definitions()
        tool_results: dict[str, dict[str, Any]] = {}

        messages: list[dict] = [
            {"role": "system", "content": DATA_COLLECTION_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"请为学科 course_id={course_id} 收集三个维度的数据。"
                    f"学生 ID={stu_id}。请依次调用三个维度工具。"
                ),
            },
        ]

        try:
            for turn in range(MAX_TURNS):
                response = await self.llm.chat(
                    messages,
                    tools=tools,
                    temperature=0.3,
                )

                if response.tool_calls:
                    messages.append(self._build_assistant_message(response))
                    for tc in response.tool_calls:
                        logger.info(
                            f"[LearningPlanAgent] LLM 调用工具: {tc.name}, "
                            f"stu_id={stu_id}, course_id={course_id}"
                        )
                        args = dict(tc.arguments or {})
                        args.setdefault("stu_id", stu_id)
                        args.setdefault("course_id", course_id)
                        result = execute_learning_plan_tool(tc.name, args)
                        tool_results[tc.name] = result
                        messages.append({
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": json.dumps(result, ensure_ascii=False, default=str),
                        })
                    continue

                if response.content:
                    # LLM 认为数据收集完成，结束循环
                    break

                break
            else:
                # 达到最大轮次
                logger.warning(
                    f"[LearningPlanAgent] 达到最大轮次 {MAX_TURNS}, "
                    f"stu_id={stu_id}, course_id={course_id}"
                )
        except Exception as e:
            logger.error(
                f"[LearningPlanAgent] 数据采集循环异常 stu_id={stu_id}, "
                f"course_id={course_id}: {e}",
                exc_info=True,
            )

        # ── 确定性补齐：确保三个维度工具都被调用 ──
        # 若 LLM 漏调了某个维度工具，直接调用补齐，保证兜底判定完整
        for tool_name, dim_key in _TOOL_TO_DIMENSION.items():
            if tool_name not in tool_results:
                logger.info(
                    f"[LearningPlanAgent] 补齐未调用工具: {tool_name}, "
                    f"stu_id={stu_id}, course_id={course_id}"
                )
                result = execute_learning_plan_tool(
                    tool_name,
                    {"stu_id": stu_id, "course_id": course_id},
                )
                tool_results[tool_name] = result

        return tool_results

    # ── 确定性后处理 ─────────────────────────────────────────

    @staticmethod
    def _build_dimensions_detail(
        tool_results: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """从工具结果构建三维度详情（确定性计算）"""
        detail: dict[str, Any] = {
            "ai_analysis": {"available": False, "error_type": None, "value": None},
            "knowledge_mastery": {
                "available": False,
                "error_type": None,
                "node_count": 0,
                "weakest_nodes": [],
            },
            "exercise": {
                "available": False,
                "error_type": None,
                "total_questions": 0,
                "done_count": 0,
                "progress_rate": 0.0,
            },
        }

        # ── 维度 1: 学生端 AI 分析 ──
        ai_result = tool_results.get("query_ai_analysis", {})
        if ai_result.get("error_type") == "db_error":
            detail["ai_analysis"]["error_type"] = "db_error"
        elif ai_result.get("success") and ai_result.get("data", {}).get("ai_analysis"):
            detail["ai_analysis"] = {
                "available": True,
                "error_type": None,
                "value": ai_result["data"]["ai_analysis"],
            }

        # ── 维度 2: 知识图谱 ──
        kg_result = tool_results.get("query_knowledge_mastery", {})
        if kg_result.get("error_type") == "db_error":
            detail["knowledge_mastery"]["error_type"] = "db_error"
        else:
            nodes = kg_result.get("data", {}).get("nodes", [])
            if nodes:
                detail["knowledge_mastery"] = {
                    "available": True,
                    "error_type": None,
                    "node_count": len(nodes),
                    "weakest_nodes": [
                        {"name": n.get("kg_node_name", "未知"), "degree": n.get("kg_degree", 0)}
                        for n in sorted(nodes, key=lambda x: x.get("kg_degree", 5))[:5]
                    ],
                }

        # ── 维度 3: 习题情况 ──
        ex_result = tool_results.get("query_exercise_progress", {})
        if ex_result.get("error_type") == "db_error":
            detail["exercise"]["error_type"] = "db_error"
        else:
            progress = ex_result.get("data", {}).get("progress", {})
            done_count = progress.get("done_count") or 0
            if done_count > 0:
                detail["exercise"] = {
                    "available": True,
                    "error_type": None,
                    "total_questions": progress.get("total_questions") or 0,
                    "done_count": done_count,
                    "progress_rate": progress.get("progress_rate") or 0.0,
                }

        return detail

    @staticmethod
    def _compute_weights(
        dimensions_detail: dict[str, Any],
        available_count: int,
    ) -> dict[str, float]:
        """根据可用维度计算权重（等权分配，确定性计算）"""
        if available_count == 0:
            return LearningPlanAgent._zero_weights()

        weight = round(1.0 / available_count, 4)
        return {
            k: (weight if dimensions_detail[k].get("available", False) else 0.0)
            for k in DIMENSION_KEYS
        }

    @staticmethod
    def _zero_weights() -> dict[str, float]:
        """返回全零权重"""
        return {k: 0.0 for k in DIMENSION_KEYS}

    # ── 规划生成 ─────────────────────────────────────────────

    async def _generate_plan(
        self,
        stu_id: int,
        subject: dict[str, Any],
        dimensions_detail: dict[str, Any],
        weights: dict[str, float],
        available_count: int,
        kg_nodes: dict[str, float] | None = None,
        pending_nodes: list[str] | None = None,
        preferences: PlanPreferences | None = None,
    ) -> dict[str, Any] | None:
        """用权重约束提示词生成某学科的细粒度学习规划（含结构化计划项）"""
        course_id = subject.get("course_id")
        course_name = subject.get("course_name", f"学科{course_id}")

        # 构建三维度描述文本
        dimension_texts = self._build_dimension_texts(dimensions_detail)

        # 权重说明（等权，动态调整）
        weight_text = "、".join(
            f"{DIMENSION_LABELS[k]} {weights[k] * 100:.0f}%"
            for k in DIMENSION_KEYS
            if weights[k] > 0
        )
        missing_text = "、".join(
            DIMENSION_LABELS[k]
            for k in DIMENSION_KEYS
            if not dimensions_detail[k].get("available", False)
        )

        user_prompt = f"""请为学科「{course_name}」(course_id={course_id}) 制定学习规划。

## 三维度数据（各维度权重相等，综合考量，不得偏向任何一方）

{chr(10).join(dimension_texts)}

## 权重分配

本次规划综合以下维度，各维度权重相等：{weight_text}
{('缺失维度：' + missing_text + '（该维度无数据，其余维度权重相应提高）') if missing_text else '三个维度数据齐全，各占 33%。'}
{self._plan_candidates_text(kg_nodes)}{self._pending_text(pending_nodes)}
请基于以上数据，为「{course_name}」制定具体、细粒度、可执行的学习规划。"""

        preference_data = plan_preference_data(preferences)
        messages: list[dict] = [
            {"role": "system", "content": build_plan_system_prompt() + (PLAN_PREFERENCE_GUARD if preference_data else '')},
            {"role": "user", "content": user_prompt + preference_data},
        ]

        try:
            response = await self.llm.chat(
                messages,
                temperature=0.8,
                response_format={"type": "json_object"},
            )
            if response.content:
                plan = self._parse_plan_json(response.content)
                if isinstance(plan, dict):
                    # 考期是日历边界，不能只靠模型软提示：按剩余窗口保留周计划。
                    # 仅校正展示周期，不动结构化掌握度目标与入账规则。
                    days = planning_days(preferences)
                    if days is not None and isinstance(plan.get('weekly_plan'), list):
                        weeks = (days + 6) // 7
                        plan['weekly_plan'] = [{**week, 'week': i + 1}
                            for i, week in enumerate(plan['weekly_plan'][:weeks]) if isinstance(week, dict)]
                    # 结构化计划项服务端校验（防臆造节点、current 以账本实际值覆盖）
                    plan["plan_items"] = self._normalize_plan_items(
                        plan.get("plan_items"), kg_nodes or {},
                    )
                return plan
        except Exception as e:
            logger.error(
                f"[LearningPlanAgent] 规划生成异常 stu_id={stu_id}, "
                f"course_id={course_id}: {e}",
                exc_info=True,
            )

        return None

    @staticmethod
    def _build_dimension_texts(
        dimensions_detail: dict[str, Any],
    ) -> list[str]:
        """将三维度详情转换为可读文本（供规划提示词使用）"""
        texts: list[str] = []

        # 维度 1: AI 分析
        ai = dimensions_detail.get("ai_analysis", {})
        if ai.get("available"):
            texts.append(f"【学生端 AI 分析内容】{ai.get('value', '')}")
        else:
            texts.append("【学生端 AI 分析内容】暂无数据（可能用户还没有开展学习哦~）")

        # 维度 2: 知识图谱
        kg = dimensions_detail.get("knowledge_mastery", {})
        if kg.get("available"):
            weakest = "、".join(
                f"{n['name']}({n['degree']}/5)" for n in kg.get("weakest_nodes", [])
            )
            texts.append(
                f"【学生自身知识图谱】共 {kg.get('node_count', 0)} 个知识点，"
                f"最薄弱知识点：{weakest}"
            )
        else:
            texts.append("【学生自身知识图谱】暂无数据（可能用户还没有开展学习哦~）")

        # 维度 3: 习题情况
        ex = dimensions_detail.get("exercise", {})
        if ex.get("available"):
            texts.append(
                f"【习题情况】该学科题库共 {ex.get('total_questions', 0)} 题，"
                f"已做 {ex.get('done_count', 0)} 题，"
                f"做题进度 {ex.get('progress_rate', 0) * 100:.1f}%"
            )
        else:
            texts.append("【习题情况】暂无数据（可能用户还没有开展学习哦~）")

        return texts

    @staticmethod
    def _plan_candidates_text(kg_nodes: dict[str, float] | None) -> str:
        """plan_items 候选知识点清单（掌握度升序前 10，约束 LLM 只能从中选）"""
        if not kg_nodes:
            return ""
        weakest = sorted(kg_nodes.items(), key=lambda kv: kv[1])[:10]
        lines = "\n".join(f"  - {name}：掌握度 {degree}/5" for name, degree in weakest)
        return f"\n## 知识图谱候选知识点（plan_items 的 node 只能从下列名字中选取）\n\n{lines}\n"

    @staticmethod
    def _pending_text(pending_nodes: list[str] | None) -> str:
        """上期计划未完成知识点（规划连续性输入）"""
        if not pending_nodes:
            return ""
        lines = "\n".join(f"  - {n}" for n in pending_nodes[:20])
        return f"\n## 上期计划未完成知识点（仍薄弱优先纳入，已明显掌握不再列入）\n\n{lines}\n"

    @staticmethod
    def _normalize_plan_items(raw_items, kg_nodes: dict[str, float]) -> list[dict[str, Any]]:
        """plan_items 服务端校验（方向五）：宁缺毋滥，非法条目静默剔除。

        - node 必须命中知识图谱维度的真实节点名（防臆造），名字原样保留不归一化
          （红线 6：名字来自掌握度账本出口，不引入第二套归一化）；
        - current_mastery 以账本实际值（kg_degree/5）覆盖 LLM 输出；
        - target_mastery 截到 [0.5, 0.9]；actions 上限 3 条、note 截断 60 字符；
        - 上限 5 条。
        """
        if not isinstance(raw_items, list):
            return []
        out: list[dict[str, Any]] = []
        for raw in raw_items[:5]:
            if not isinstance(raw, dict):
                continue
            node = str(raw.get("node") or "").strip()
            if not node or node not in kg_nodes:
                continue
            target = raw.get("target_mastery")
            try:
                target = float(target)
            except (TypeError, ValueError):
                target = 0.7
            target = round(min(0.9, max(0.5, target)), 2)
            actions: list[dict[str, str]] = []
            for a in (raw.get("actions") or [])[:3]:
                if isinstance(a, dict):
                    note = str(a.get("note") or "").strip()[:60]
                    if note:
                        actions.append({"type": str(a.get("type") or "practice")[:16], "note": note})
                elif isinstance(a, str) and a.strip():
                    actions.append({"type": "practice", "note": a.strip()[:60]})
            out.append({
                "node": node,
                "current_mastery": round(kg_nodes[node] / 5.0, 4),
                "target_mastery": target,
                "actions": actions,
            })
        return out

    @staticmethod
    def _build_assistant_message(response) -> dict:
        """将 LLM 响应中的 tool_calls 构建为 OpenAI 格式的 assistant 消息"""
        return {
            "role": "assistant",
            "content": response.content or None,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                    },
                }
                for tc in response.tool_calls
            ],
        }

    @staticmethod
    def _parse_plan_json(text: str) -> dict[str, Any]:
        """解析 LLM 输出的规划 JSON，带多层容错处理"""
        text = text.strip()

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        if "```json" in text:
            try:
                return json.loads(text.split("```json")[1].split("```")[0].strip())
            except (json.JSONDecodeError, IndexError):
                pass

        if "```" in text:
            try:
                return json.loads(text.split("```")[1].split("```")[0].strip())
            except (json.JSONDecodeError, IndexError):
                pass

        first_brace = text.find("{")
        last_brace = text.rfind("}")
        if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
            try:
                return json.loads(text[first_brace:last_brace + 1])
            except json.JSONDecodeError:
                pass

        logger.warning(
            f"[LearningPlanAgent] 无法解析 LLM 输出为 JSON: {text[:200]}..."
        )
        return {"raw_response": text}


# 便捷函数（保持与 stu_analysis_agent 一致的调用方式）
async def generate_learning_plan(
    stu_id: int, pending_nodes: list[str] | None = None,
    preferences: PlanPreferences | None = None,
) -> dict[str, Any]:
    """为某学生生成各学科学习规划（便捷函数）

    Args:
        stu_id: 学生 ID
        pending_nodes: 上期计划未完成知识点（规划连续性输入）

    Returns:
        学习规划结果字典
    """
    llm = LLMClient(default_profile=deepseek_profile())
    agent = LearningPlanAgent(llm_client=llm)
    return await agent.generate(stu_id, pending_nodes=pending_nodes, preferences=preferences)
