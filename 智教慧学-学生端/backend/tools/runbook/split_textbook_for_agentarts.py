# -*- coding: utf-8 -*-
"""把数据结构教材拆成 AgentArts 知识库可直接上传的分节 Markdown。

只读 `corpus/数据结构教材.md`，输出到 `agentarts/kb/data_structures/`：
- 每节一个 Markdown，带 course/chapter/section_code/section_title/source 元数据；
- 章节目录与 manifest.json，便于核对 8 章 47 节；
- 可选复制专题笔记到 `agentarts/kb/notes/`。

用法（在 backend 目录）：
    python tools/runbook/split_textbook_for_agentarts.py
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

CHAPTER_RE = re.compile(r"^##\s+第(\d+)章\s+(.+?)\s*$", re.M)
SECTION_RE = re.compile(r"^###\s+(\d+)\.(\d+)\s+(.+?)\s*$", re.M)
NOTE_GLOB = "*笔记-测试.md"


def _front_matter(meta: dict[str, object]) -> str:
    lines = ["---"]
    for key, value in meta.items():
        lines.append(f"{key}: {value}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def _chapter_starts(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), int(m.group(1)), m.group(2).strip()) for m in CHAPTER_RE.finditer(text)]


def _section_bounds(text: str, start: int, end: int) -> list[tuple[int, int, int, int, str]]:
    matches = [m for m in SECTION_RE.finditer(text, start, end)]
    rows: list[tuple[int, int, int, int, str]] = []
    for index, match in enumerate(matches):
        section_start = match.start()
        section_end = matches[index + 1].start() if index + 1 < len(matches) else end
        rows.append((match.start(), section_end, int(match.group(1)), int(match.group(2)), match.group(3).strip()))
    return rows


def split_textbook(input_path: Path, output_dir: Path, notes_dir: Path, clean: bool) -> dict[str, object]:
    text = input_path.read_text(encoding="utf-8")
    chapters = _chapter_starts(text)
    if len(chapters) != 8:
        raise ValueError(f"教材应有 8 章，实际 {len(chapters)} 章")

    if clean and output_dir.exists():
        for path in sorted(output_dir.rglob("*.md"), reverse=True):
            path.unlink()
        for path in sorted(output_dir.rglob("*"), reverse=True):
            if path.is_dir():
                try:
                    path.rmdir()
                except OSError:
                    pass

    sections: list[dict[str, object]] = []
    for chapter_index, (chapter_start, chapter_no, chapter_title) in enumerate(chapters):
        chapter_end = chapters[chapter_index + 1][0] if chapter_index + 1 < len(chapters) else len(text)
        rows = _section_bounds(text, chapter_start, chapter_end)
        if not rows:
            raise ValueError(f"第{chapter_no}章没有解析到小节")
        chapter_dir = output_dir / f"ch{chapter_no:02d}"
        chapter_dir.mkdir(parents=True, exist_ok=True)
        for section_start, section_end, code_chapter, code_section, section_title in rows:
            code = f"{code_chapter}.{code_section}"
            body = text[section_start:section_end].strip()
            # 去掉原小节标题，正文从标题下一行开始；保留完整内容便于检索。
            body_lines = body.splitlines()
            if body_lines and body_lines[0].lstrip().startswith("###"):
                body_lines = body_lines[1:]
            content = "\n".join(body_lines).strip()
            meta = {
                "course": "数据结构",
                "chapter": f"第{chapter_no}章 {chapter_title}",
                "chapter_no": chapter_no,
                "section_code": code,
                "section_title": section_title,
                "source": input_path.name,
            }
            file_path = chapter_dir / f"{code}.md"
            file_path.write_text(
                _front_matter(meta) + f"# {code} {section_title}\n\n{content}\n",
                encoding="utf-8",
            )
            sections.append({
                "chapter_no": chapter_no,
                "chapter": f"第{chapter_no}章 {chapter_title}",
                "section_code": code,
                "section_title": section_title,
                "path": str(file_path.relative_to(output_dir.parent.parent)).replace("\\", "/"),
            })

    if len(sections) != 47:
        raise ValueError(f"教材应有 47 节，实际 {len(sections)} 节")

    notes_output = output_dir.parent / "notes"
    notes: list[dict[str, str]] = []
    if notes_dir.exists():
        notes_output.mkdir(parents=True, exist_ok=True)
        for note_path in sorted(notes_dir.glob(NOTE_GLOB)):
            note_text = note_path.read_text(encoding="utf-8")
            note_meta = {
                "course": "数据结构",
                "type": "note",
                "source": note_path.name,
            }
            target = notes_output / note_path.name
            target.write_text(_front_matter(note_meta) + note_text, encoding="utf-8")
            notes.append({"name": note_path.name, "path": str(target.relative_to(output_dir.parent.parent)).replace("\\", "/")})

    manifest = {
        "course": "数据结构",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": input_path.name,
        "chapter_count": 8,
        "section_count": len(sections),
        "sections": sections,
        "notes": notes,
    }
    manifest_path = output_dir.parent / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="拆分数据结构教材为 AgentArts 知识库 Markdown")
    repo_root = Path(__file__).resolve().parents[3]
    parser.add_argument("--input", type=Path, default=repo_root / "corpus" / "数据结构教材.md")
    parser.add_argument("--output", type=Path, default=repo_root / "agentarts" / "kb" / "data_structures")
    parser.add_argument("--notes-dir", type=Path, default=repo_root / "corpus")
    parser.add_argument("--clean", action="store_true", help="先清理输出目录中的旧 Markdown")
    args = parser.parse_args()

    manifest = split_textbook(args.input, args.output, args.notes_dir, args.clean)
    print(f"已生成 {manifest['section_count']} 节 / {manifest['chapter_count']} 章")
    print(f"输出目录：{args.output}")
    print(f"清单：{args.output.parent / 'manifest.json'}")
    print(f"专题笔记：{len(manifest['notes'])} 份")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
