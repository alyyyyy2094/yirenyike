"""PDF 页范围与分批产物汇总；不依赖 OCR 模型，便于验证页码与文件完整性。"""

import json
import shutil
from pathlib import Path

from pypdf import PdfReader, PdfWriter


def pdf_ranges(path: str, start: int, end: int, batch_pages: int) -> list[tuple[int, int]]:
    """返回零基、右端不含的批次；-1 表示全文，非法范围明确失败。"""
    if start < 0 or end < -1 or (end >= 0 and end < start) or batch_pages < 1:
        raise ValueError("PDF 页码范围或每批页数无效")
    reader = PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(""):
        raise ValueError("PDF 已加密，请先解除密码保护")
    total = len(reader.pages)
    if not total or start >= total:
        raise ValueError(f"PDF 共 {total} 页，起始页 {start} 超出可处理范围（从 0 开始）")
    stop = total if end == -1 else min(total, end + 1)
    return [(i, min(i + batch_pages, stop)) for i in range(start, stop, batch_pages)]


def write_pdf_batch(path: str, output: str, start: int, stop: int) -> None:
    reader = PdfReader(path)
    if reader.is_encrypted:
        reader.decrypt("")
    writer = PdfWriter()
    for page in range(start, stop):
        writer.add_page(reader.pages[page])
    with open(output, "wb") as handle:
        writer.write(handle)


def collect_batch(parse_dir: str, batch_stem: str, destination: str, start: int, stop: int) -> str:
    """保留每批 JSON/图片并重写 Markdown 图片路径，不把缺失产物当成成功。"""
    src = Path(parse_dir)
    md = src / f"{batch_stem}.md"
    if not md.is_file():
        raise RuntimeError(f"第 {start + 1}–{stop} 页未生成 OCR 文本，请检查模型日志")
    relative = f"batches/pages_{start + 1}_{stop}"
    target = Path(destination) / relative
    shutil.copytree(src, target, dirs_exist_ok=True)
    (target / "page_range.json").write_text(json.dumps({
        "source_start_page": start + 1, "source_end_page": stop,
        "note": "批次 JSON 内页码为批次局部页码，源文件页序从 1 开始",
    }, ensure_ascii=False), encoding="utf-8")
    text = md.read_text(encoding="utf-8")
    # MinerU 使用 images/ 相对路径；批次目录隔离避免同名图片互相覆盖。
    text = text.replace("images/", f"{relative}/images/")
    return f"## 来源文件第 {start + 1}–{stop} 页\n\n{text}"
