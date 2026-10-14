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


def _ensure_within(base: Path, target: Path) -> Path:
    """解析后校验 target 必须落在 base 目录内，越界 ValueError（防御性包含校验：
    现行调用方路径均为服务端生成，此处防未来调用方回归，与 Mimosa 门禁治理记录对应）。"""
    base_resolved = base.resolve()
    target_resolved = target.resolve()
    if not target_resolved.is_relative_to(base_resolved):
        raise ValueError(f"输出路径越出基目录：{target}")
    return target_resolved


def write_pdf_batch(path: str, output: str, start: int, stop: int, base_dir: str | None = None) -> None:
    reader = PdfReader(path)
    if reader.is_encrypted:
        reader.decrypt("")
    writer = PdfWriter()
    for page in range(start, stop):
        writer.add_page(reader.pages[page])
    out = Path(output)
    if base_dir is not None:
        out = _ensure_within(Path(base_dir), out)
    # PdfWriter.write 直接接受 Path（pypdf 内部打开文件），行为与 open(...,"wb") 等价
    writer.write(out)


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
