"""课程学情解释：只把已生成的确定性证据交给模型解释，不写回评级。

边界：
- 输入只包含后端已聚合的结论、指标和小节摘要，不含作答正文；
- 模型只做“解释已有证据”，必须点名小节，不得推断未提供的记录；
- 返回纯文本；模型失败时由调用方降级到规则结论，不影响学情页。
"""
import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.engines.llm.client import LLMClient
from app.engines.llm.profiles import deepseek_profile

logger = logging.getLogger(__name__)

router = APIRouter()

SYSTEM_PROMPT = (
    "你是一人一课的数据结构学习诊断解释助手。你只能解释用户提供的学情证据，"
    "不能新增证据、不能猜测未提供的作答、不能给学生贴“聪明/差生”等标签，"
    "也不能改写掌握度、评级或计划。请用 3-5 句中文说明：当前证据能支持什么结论、"
    "哪些问题最值得先处理、哪些地方证据不足。必须点名具体章节或小节；"
    "如果证据不足，要明确说“证据不足，暂不能判断”。不要输出 Markdown 表格。"
)


class ExplainRequest(BaseModel):
    course_name: str = Field(max_length=120)
    window_days: int = Field(default=30, ge=1, le=365)
    conclusions: list[str] = Field(default_factory=list, max_length=8)
    learner: dict = Field(default_factory=dict)
    chapters: list[dict] = Field(default_factory=list, max_length=8)


@router.post("/study-status/explain")
async def explain_study_status(req: ExplainRequest):
    """解释已聚合的课程学情；模型不可用时返回 503，由前端保留规则结论。"""
    llm = LLMClient(default_profile=deepseek_profile())
    user_content = (
        f"课程：{req.course_name}\n"
        f"统计窗口：最近 {req.window_days} 天\n"
        f"整课规则结论：\n- " + "\n- ".join(req.conclusions) + "\n"
        f"整课指标：{req.learner}\n"
        f"章节与小节证据：{req.chapters}\n"
        "请只依据以上内容解释，不要补充未提供的记录。"
    )
    try:
        result = await llm.chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            temperature=0.2,
        )
    except Exception as error:  # 模型失败必须明牌，不能伪装成学情结论
        logger.warning("课程学情解释失败: %s", error)
        raise HTTPException(503, "AI 解释暂不可用，请保留规则结论") from None
    explanation = (result.content or "").strip()
    if not explanation:
        raise HTTPException(503, "AI 解释暂不可用，请稍后重试")
    return {"explanation": explanation[:4000], "model": "deepseek", "read_only": True}
