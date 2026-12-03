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
    current = current_student.get()
    if current is None:
        raise HTTPException(403, "缺少当前学生上下文")
    # 只信任服务上下文；客户端传入的 stu_id 仅用于一致性校验，不能指定他人。
    if stu_id:
        try:
            requested = int(stu_id)
        except (TypeError, ValueError):
            raise HTTPException(422, "stu_id 必须是整数") from None
        if requested != current:
            raise HTTPException(403, "只能读取本人作答")

    result = await analyze_question(
        question_id,
        do_stu_answer=do_stu_answer,
        stu_id=current,
    )
    return result
