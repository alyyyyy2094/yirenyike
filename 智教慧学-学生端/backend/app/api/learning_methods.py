# -*- coding: utf-8 -*-
"""P6/A602 方法演示只读接口：返回结构化步骤与图示，不写学习账本。"""
from pydantic import BaseModel, ConfigDict, Field
from fastapi import APIRouter, Depends, HTTPException

from app.core.deps import get_current_user
from app.schemas.learning_method_out import (EvaluationCatalog, MethodDetail, MethodList)
from app.services.learning_evaluation_methods import METHODS, RUBRICS, evaluate
from app.services.learning_method_visuals import build_visualization, list_methods

router = APIRouter()


class EvaluationCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    response: str = Field(default="", max_length=4000)
    rubric_id: str | None = Field(default=None, max_length=80)
    correct_answer: str | None = Field(default=None, max_length=8)


@router.get("/learning/methods", response_model=MethodList)
async def read_methods(user=Depends(get_current_user)):
    """方法目录；只返回名称、章节、图示类型和限制说明。"""
    return {"methods": list_methods()}


@router.get("/learning/methods/{method}", response_model=MethodDetail)
async def read_method(method: str, user=Depends(get_current_user)):
    """单个方法的完整复算步骤与图示；方法不存在时 404。"""
    try:
        return build_visualization(method)
    except KeyError:
        raise HTTPException(404, "没有这个方法演示") from None


@router.get("/learning/evaluation-methods", response_model=EvaluationCatalog)
async def read_evaluation_methods(user=Depends(get_current_user)):
    """A604 评价方式与量表目录；只读。"""
    return {
        "methods": [
            {
                "mode": item.mode,
                "label": item.label,
                "executor": item.executor,
                "executor_version": item.executor_version,
                "auto_judgement": item.auto_judgement,
                "requires_manual_review": item.requires_manual_review,
                "accepted_response": item.accepted_response,
                "boundaries": list(item.boundaries),
            }
            for item in METHODS.values()
        ],
        "rubrics": [
            {
                "rubric_id": item.rubric_id,
                "section_code": item.section_code,
                "method": item.method,
                "mode": item.mode,
                "min_matched": item.min_matched,
                "note": item.note,
            }
            for item in RUBRICS.values()
        ],
    }


@router.post("/learning/evaluation-methods/{mode}/check")
async def check_evaluation(mode: str, data: EvaluationCheck, user=Depends(get_current_user)):
    """A604 机器预检；需要人工审阅的结果保持 pending/needs_review。"""
    try:
        return evaluate(mode, data.response, rubric_id=data.rubric_id,
                        correct_answer=data.correct_answer)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
