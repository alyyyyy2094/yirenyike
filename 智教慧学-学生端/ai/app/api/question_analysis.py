"""AI 题目分析与解惑路由"""

import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.account_scope import current_student
from app.agent.question_analysis_agent import analyze_question

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/question")
async def question_analysis(
    question_id: int = Query(..., description="题目 ID", ge=1),
    do_stu_answer: Optional[str] = Query(None, description="学生提交的答案（do_stu_answer），用于个性化作答剖析"),
    stu_id: Optional[str] = Query(None, description="学生 ID，可选，用于兜底查询该学生最近一次作答"),
):
    """对指定题目进行 AI 分析与解惑

    双维度：题目答案深度剖析 + 知识图谱局部网络视角；
    并结合学生提交的答案（do_stu_answer）进行个性化作答剖析。
    """
    trusted = current_student.get()
    if trusted is None:
        raise HTTPException(403, "缺少受信任学生上下文")
    # 前端可能将 undefined 序列化为空字符串；来源只认服务令牌注入的账号。
    stu_id_int = trusted
    if stu_id:
        try:
            claimed = int(stu_id)
        except (TypeError, ValueError):
            raise HTTPException(422, "stu_id 必须是正整数") from None
        if claimed != trusted:
            raise HTTPException(403, "不能查询其他学生的作答")

    result = await analyze_question(
        question_id,
        do_stu_answer=do_stu_answer,
        stu_id=stu_id_int,
    )
    return result
