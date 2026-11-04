# -*- coding: utf-8 -*-
"""文档自检：链接、索引、核心文档结构、过期措辞。

用法（在 智教慧学-学生端 目录）：
    python tools/check_docs.py

只检查 git 已跟踪的 Markdown，避免把 docs/local/ 或未追踪草案算进来。
仅使用标准库，退出码 0 表示通过，1 表示存在错误。
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

PROJECT = Path(__file__).resolve().parents[1]
DOCS = PROJECT / "docs"

CATEGORY_DIRS = ["interfaces", "verification", "audits", "engineering", "product", "refs"]
CORE_DOCS = ["README.md", "STATUS.md", "技术文档.md", "测试文档.md", "文档规范.md", "需求文档.md"]
CURRENT_DOCS = [
    "README.md",
    "STATUS.md",
    "技术文档.md",
    "测试文档.md",
    "engineering/Agent开发交接-2026-11-03.md",
]
STALE_PATTERNS = [
    "尚未编码",
    "仍只有契约",
    "最新增量",
    "当前增量",
    "034（唯一",
    "PR #52 尚未合并",
    "更新日期：2026-10",
]
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^##\s+(.+?)\s*$", re.M)
DATED_HEADING_RE = re.compile(r"^##\s+20\d{2}-\d{2}-\d{2}", re.M)


def tracked_markdown() -> list[Path]:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(PROJECT), "-c", "core.quotepath=false", "ls-files", "docs"],
            text=True,
            encoding="utf-8",
        )
        return [PROJECT / line.strip() for line in out.splitlines() if line.strip().endswith(".md")]
    except Exception:
        return [p for p in DOCS.rglob("*.md") if "local" not in p.parts]


def strip_code(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    text = re.sub(r"`[^`]*`", "", text)
    return text


def links_of(path: Path) -> set[Path]:
    text = strip_code(path.read_text(encoding="utf-8"))
    out: set[Path] = set()
    for match in LINK_RE.finditer(text):
        target = match.group(1).strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1]
        target = target.split("#", 1)[0]
        if not target or target.startswith(("http://", "https://", "mailto:")):
            continue
        out.add((path.parent / unquote(target)).resolve())
    return out


def rel(path: Path) -> str:
    return path.relative_to(PROJECT).as_posix()


def main() -> int:
    files = tracked_markdown()
    errors: list[str] = []
    warnings: list[str] = []

    # 1. 相对链接
    for path in files:
        text = strip_code(path.read_text(encoding="utf-8"))
        for match in LINK_RE.finditer(text):
            target = match.group(1).strip()
            if target.startswith("<") and target.endswith(">"):
                target = target[1:-1]
            target = target.split("#", 1)[0]
            if not target or target.startswith(("http://", "https://", "mailto:")):
                continue
            resolved = (path.parent / unquote(target)).resolve()
            if not resolved.exists():
                errors.append(f"断链：{rel(path)} -> {match.group(1)}")

    tracked = {p.resolve() for p in files}

    # 2. 分类索引
    readme_links = links_of(DOCS / "README.md")
    for category in CATEGORY_DIRS:
        for path in sorted((DOCS / category).glob("*.md")):
            if path.resolve() not in tracked:
                continue
            if path.resolve() not in readme_links:
                errors.append(f"未进文档导航：{rel(path)}")

    # 3. plans 主题索引
    plans_index = DOCS / "plans" / "README.md"
    if plans_index.exists():
        plan_links = links_of(plans_index)
        for path in sorted((DOCS / "plans").glob("*.md")):
            if path.name == "README.md" or path.resolve() not in tracked:
                continue
            if path.resolve() not in plan_links:
                errors.append(f"未进计划索引：{rel(path)}")

    # 4. 核心文档重复 H2
    for name in CORE_DOCS:
        path = DOCS / name
        if not path.exists():
            continue
        text = strip_code(path.read_text(encoding="utf-8"))
        headings = [h.strip() for h in HEADING_RE.findall(text)]
        dup = sorted({h for h in headings if headings.count(h) > 1})
        for h in dup:
            errors.append(f"核心文档重复 H2：{name} -> {h}")

    # 5. 技术/测试文档不得再有日期 H2
    for name in ["技术文档.md", "测试文档.md"]:
        path = DOCS / name
        if path.exists():
            text = strip_code(path.read_text(encoding="utf-8"))
            if DATED_HEADING_RE.search(text):
                errors.append(f"当前文档仍含日期 H2：{name}（历史增量应移入 engineering/）")

    # 6. STATUS 行数
    status = DOCS / "STATUS.md"
    if status.exists():
        lines = len(status.read_text(encoding="utf-8").splitlines())
        if lines > 100:
            errors.append(f"STATUS 行数 {lines} > 100，请把完成内容移入历史快照")

    # 7. 当前文档过期措辞
    for name in CURRENT_DOCS:
        path = DOCS / name
        if not path.exists():
            continue
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for pattern in STALE_PATTERNS:
                if pattern in line:
                    errors.append(f"过期措辞：{name}:{i} -> {pattern}")

    # 8. 代码块闭合
    for path in files:
        fences = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip().startswith("```"))
        if fences % 2:
            errors.append(f"未闭合代码块：{rel(path)}")

    print(f"文档自检：{len(files)} 篇（git 已跟踪）")
    if warnings:
        print(f"\n警告 {len(warnings)} 条：")
        for item in warnings:
            print("  [WARN]", item)
    if errors:
        print(f"\n错误 {len(errors)} 条：")
        for item in errors:
            print("  [ERROR]", item)
        return 1
    print("通过：链接、索引、核心文档结构、过期措辞、代码块均正常。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
