"""验证大 PDF OCR 不截页、范围有效、图片不串批及进度不虚报。"""

from dataclasses import replace
from pathlib import Path
import zipfile

import pytest
from pypdf import PdfReader, PdfWriter
from starlette.datastructures import UploadFile
import io

from app.ocr.batching import pdf_ranges, write_pdf_batch
from app.ocr.schemas import OcrParseParams, StoredUpload
from app.ocr import service


def make_pdf(path, count):
    writer = PdfWriter()
    for i in range(count):
        writer.add_blank_page(width=100 + i, height=200)
    writer.write(path)


def test_ranges_cover_all_pages_and_inclusive_selection(tmp_path):
    path = tmp_path / "large.pdf"
    make_pdf(path, 45)
    assert pdf_ranges(str(path), 0, -1, 20) == [(0, 20), (20, 40), (40, 45)]
    assert pdf_ranges(str(path), 19, 41, 20) == [(19, 39), (39, 42)]
    assert pdf_ranges(str(path), 44, 100, 20) == [(44, 45)]
    for start, end in [(45, -1), (-1, -1), (5, 4), (0, -2)]:
        with pytest.raises(ValueError):
            pdf_ranges(str(path), start, end, 20)


@pytest.mark.asyncio
async def test_batched_parse_keeps_order_assets_and_progress(tmp_path, monkeypatch):
    path = tmp_path / "large.pdf"
    make_pdf(path, 45)
    upload = StoredUpload("教材.pdf", "textbook", str(path))
    seen = []
    progress = []

    async def fake_parse(output_dir, uploads, params, server_url):
        reader = PdfReader(uploads[0].path)
        seen.extend(int(p.mediabox.width) - 100 for p in reader.pages)
        assert len(reader.pages) <= 20
        assert params.start_page_id == 0
        assert params.end_page_id == len(reader.pages) - 1
        dest = Path(output_dir, uploads[0].stem, "auto")
        (dest / "images").mkdir(parents=True)
        (dest / "images/identical.jpg").write_bytes(str(len(seen)).encode())
        (dest / f"{uploads[0].stem}.md").write_text(f"batch {len(seen)} ![](images/identical.jpg)", encoding="utf-8")
        (dest / f"{uploads[0].stem}_content_list.json").write_text('[{"page_idx":0}]')

    async def on_progress(current, total):
        progress.append((current, total))

    monkeypatch.setattr(service, "_parse_once", fake_parse)
    monkeypatch.setattr(service.settings, "OCR_PDF_BATCH_PAGES", 20)
    out = tmp_path / "out"
    assert await service.run_ocr_parse(str(out), [upload], OcrParseParams(), "", on_progress) == ["textbook"]
    assert seen == list(range(45))
    assert progress == [(0, 3), (1, 3), (2, 3), (3, 3)]
    md = (out / "textbook/auto/textbook.md").read_text(encoding="utf-8")
    assert md.index("batch 20") < md.index("batch 40") < md.index("batch 45")
    assert "batches/pages_41_45/images/identical.jpg" in md
    zipped = service.create_result_zip(str(out), ["textbook"])
    try:
        with zipfile.ZipFile(zipped) as zf:
            assert next(name for name in zf.namelist() if name.endswith('.md')) == "textbook/textbook.md"
            assert zf.read("textbook/batches/pages_1_20/images/identical.jpg") == b"20"
            assert zf.read("textbook/batches/pages_41_45/images/identical.jpg") == b"45"
            assert "textbook/batches/pages_41_45/batch_content_list.json" in zf.namelist()
            assert "textbook/batches/pages_41_45/page_range.json" in zf.namelist()
    finally:
        service.cleanup_file(zipped)


@pytest.mark.asyncio
async def test_batch_failure_is_not_marked_complete(tmp_path, monkeypatch):
    path = tmp_path / "large.pdf"
    make_pdf(path, 21)
    monkeypatch.setattr(service.settings, "OCR_PDF_BATCH_PAGES", 20)
    async def broken(*args):
        raise RuntimeError("模型不可用")
    monkeypatch.setattr(service, "_parse_once", broken)
    with pytest.raises(RuntimeError, match="第 1–20 页 OCR 失败"):
        await service.run_ocr_parse(str(tmp_path / "out"), [StoredUpload("a.pdf", "a", str(path))], OcrParseParams(), "")
    assert not (tmp_path / "out/a/auto/a.md").exists()


@pytest.mark.asyncio
async def test_upload_checks_actual_bytes_and_total(tmp_path, monkeypatch):
    # 上传入口复用 MinerU 的文件名规范化；轻量 CI 不安装 mineru 时跳过该用例。
    pytest.importorskip("mineru")
    monkeypatch.setattr(service.settings, "DOCUMENT_UPLOAD_MAX_MB", 1)
    monkeypatch.setattr(service.settings, "OCR_UPLOAD_TOTAL_MB", 1)
    for sizes in [(1024 * 1024 + 1,), (600000, 600000)]:
        files = [UploadFile(io.BytesIO(b'x' * size), filename=f"{i}.png") for i, size in enumerate(sizes)]
        with pytest.raises(ValueError, match="上限"):
            await service.save_upload_files(str(tmp_path), files)
        for f in files:
            await f.close()


def test_write_pdf_batch_output_containment(tmp_path):
    """Mimosa 门禁治理（2026-10-14）：写出路径必须落在 base_dir 内——
    现行调用方路径均为服务端 mkstemp/join 生成（误报场景），此处钉住防御性契约防回归。"""
    src = tmp_path / "src.pdf"
    make_pdf(src, 2)
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "escape.pdf"
    with pytest.raises(ValueError, match="越出基目录"):
        write_pdf_batch(str(src), str(outside), 0, 2, base_dir=str(base))
    assert not outside.exists()
    inside = base / "ok.pdf"
    write_pdf_batch(str(src), str(inside), 0, 2, base_dir=str(base))
    assert len(PdfReader(str(inside)).pages) == 2
