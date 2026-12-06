"""OCR 网关 — 代理转发到 ai/ 服务的 OCR 模块"""

import httpx
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response

from app.core.config import settings
from app.schemas.learning_gateway_out import DynamicJSON, OcrLimits

router = APIRouter()


from app.services.ai_client import ai_headers as _ai_headers


@router.get("/limits", response_model=OcrLimits)
async def get_ocr_limits():
    """前端读取同一上传策略，避免硬编码与服务端配置不一致。"""
    return {
        "max_file_mb": settings.DOCUMENT_UPLOAD_MAX_MB,
        "max_files": settings.OCR_UPLOAD_MAX_FILES,
        "max_total_mb": settings.OCR_UPLOAD_TOTAL_MB,
        "pdf_batch_pages": settings.OCR_PDF_BATCH_PAGES,
    }


def _check_response(response: httpx.Response):
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise HTTPException(status_code=response.status_code, detail=detail)


@router.post("/tasks")
async def create_ocr_task(
    files: list[UploadFile] = File(..., description="PDF 或图片文件"),
    lang: str = Form(default="ch", description="语言 (ch/en/japan/korean)"),
    formula_enable: bool = Form(default=True, description="启用公式解析"),
    table_enable: bool = Form(default=True, description="启用表格解析"),
    start_page_id: int = Form(default=0, description="起始页 (从 0 开始)"),
    end_page_id: int = Form(default=-1, description="结束页 (-1 表示全部)"),
):
    """提交 OCR 解析任务 — 转发到 AI 引擎"""
    if start_page_id < 0 or end_page_id < -1 or (end_page_id >= 0 and end_page_id < start_page_id):
        raise HTTPException(status_code=422, detail="页码范围无效")
    if len(files) > settings.OCR_UPLOAD_MAX_FILES:
        raise HTTPException(status_code=413, detail=f"单次最多上传 {settings.OCR_UPLOAD_MAX_FILES} 个文件")
    sizes = []
    for f in files:
        if f.size is None:
            f.file.seek(0, 2)
            size = f.file.tell()
        else:
            size = f.size
        await f.seek(0)
        if size > settings.DOCUMENT_UPLOAD_MAX_MB * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"单文件超过 {settings.DOCUMENT_UPLOAD_MAX_MB}MB 上限")
        sizes.append(size)
    if sum(sizes) > settings.OCR_UPLOAD_TOTAL_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"本次上传总大小超过 {settings.OCR_UPLOAD_TOTAL_MB}MB 上限")
    async with httpx.AsyncClient(trust_env=False, timeout=300.0) as client:
        # 构造 multipart/form-data
        form_data = {
            "lang": lang,
            "formula_enable": str(formula_enable),
            "table_enable": str(table_enable),
            "start_page_id": str(start_page_id),
            "end_page_id": str(end_page_id),
        }
        file_parts = []
        for f in files:
            file_parts.append(("files", (f.filename, f.file, f.content_type)))

        response = await client.post(
            f"{settings.AI_SERVICE_URL}/ocr/tasks",
            headers=_ai_headers(),
            data=form_data,
            files=file_parts,
        )
        _check_response(response)
        result = response.json()
        from app.services.account_access import remember_task
        await remember_task('ocr', result.get('task_id'))
        return result


@router.get("/tasks/{task_id}", response_model=DynamicJSON)
async def get_ocr_task_status(task_id: str):
    """查询 OCR 任务状态 — 转发到 AI 引擎"""
    from app.services.account_access import require_task
    await require_task('ocr', task_id)
    async with httpx.AsyncClient(trust_env=False, timeout=30.0) as client:
        response = await client.get(
            f"{settings.AI_SERVICE_URL}/ocr/tasks/{task_id}",
            headers=_ai_headers(),
        )
        _check_response(response)
        return response.json()


@router.get("/tasks/{task_id}/result")
async def get_ocr_task_result(task_id: str):
    """获取 OCR 解析结果 ZIP — 转发到 AI 引擎"""
    from app.services.account_access import require_task
    await require_task('ocr', task_id)
    async with httpx.AsyncClient(trust_env=False, timeout=120.0) as client:
        response = await client.get(
            f"{settings.AI_SERVICE_URL}/ocr/tasks/{task_id}/result",
            headers=_ai_headers(),
        )
        return Response(
            content=response.content,
            status_code=response.status_code,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{task_id}.zip"'
            },
        )
