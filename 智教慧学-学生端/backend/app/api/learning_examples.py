"""随机示例与可视化输入校验；只读，不写学习账本。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import TypeAdapter, ValidationError

from app.core.deps import get_current_user
from app.schemas.learning_example_out import ExampleDetail, ExampleList
from app.schemas.visual_spec import (
    ArraySpec,
    GraphSpec,
    LinearSpec,
    StringSpec,
    TreeSpec,
    VisualValidationRequest,
    WeightSpec,
    validate_visual_spec,
)
from app.services.learning_examples.catalog import (
    all_examples,
    example_payload,
    get_example,
    random_example_payload,
    select_example,
)

router = APIRouter()


@router.get("/learning/examples", response_model=ExampleList)
async def list_examples(
    section_code: str | None = Query(default=None, max_length=8),
    method: str | None = Query(default=None, max_length=32),
    user=Depends(get_current_user),
):
    """列出可用示例元数据；不返回练习预期答案。"""
    items = [
        item.public()
        for item in all_examples()
        if (not section_code or section_code in item.section_codes)
        and (not method or method in item.methods or method == item.algorithm)
    ]
    return {"examples": items, "count": len(items)}


@router.get("/learning/examples/random", response_model=ExampleDetail)
async def random_example(
    section_code: str | None = Query(default=None, max_length=8),
    method: str | None = Query(default=None, max_length=32),
    algorithm: str | None = Query(default=None, max_length=32),
    capability: str = Query(default="demo", pattern=r"^(practice|demo)$"),
    exclude: str | None = Query(default=None, max_length=500,
                                description="逗号分隔的最近 example_id"),
    seed: int | None = Query(default=None, ge=0, le=2**31 - 1),
    user=Depends(get_current_user),
):
    """随机示例（含 example_id、参数与图示）；选择不调用模型。"""
    exclude_ids = [item.strip() for item in (exclude or "").split(",") if item.strip()]
    payload = random_example_payload(
        section_code=section_code, method=method, algorithm=algorithm,
        capability=capability, exclude=exclude_ids, seed=seed,
    )
    if payload is None:
        raise HTTPException(404, {"code": "EXAMPLE_NOT_FOUND", "message": "没有匹配的预置示例"})
    return payload


@router.get("/learning/examples/{example_id}", response_model=ExampleDetail)
async def read_example(example_id: str, user=Depends(get_current_user)):
    if get_example(example_id) is None:
        raise HTTPException(404, {"code": "EXAMPLE_NOT_FOUND", "message": "示例不存在"})
    return example_payload(example_id)


@router.post("/learning/examples/validate")
async def validate_example(data: VisualValidationRequest, user=Depends(get_current_user)):
    """只校验 VisualSpec 并返回工具参数，不执行演算、不写账本。"""
    adapter = TypeAdapter(GraphSpec | TreeSpec | LinearSpec | ArraySpec | WeightSpec | StringSpec)
    try:
        spec = adapter.validate_python(data.spec)
    except ValidationError as exc:
        return {
            "ok": False, "kind": str(data.spec.get("kind") or "unknown"),
            "algorithm": "", "arguments": {}, "preview": {},
            "errors": [f"{'.'.join(str(part) for part in item.get('loc', ()))}: {item.get('msg')}"
                       for item in exc.errors()[:8]],
        }
    return validate_visual_spec(spec)
