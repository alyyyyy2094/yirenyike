# -*- coding: utf-8 -*-
"""文档自检：链接、索引、核心文档结构、过期措辞、元信息与轮次索引。

用法（在 智教慧学-学生端 目录）：
    python tools/check_docs.py

只检查 git 已跟踪的 Markdown，另对 AGENTS.md 与 Agent README 做链接检查，
避免把 docs/local/ 或未追踪草案算进来。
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

# 规范里已写明、此前未被脚本覆盖的规则。
# 新规则只对生效日之后的文档强制执行，历史债务按《文档规范》第 7 节保留例外。
LINK_EXTRA_FILES = ["AGENTS.md", "agents/learning_agent/README.md"]
METADATA_SINCE = "2026-11-03"
BOUNDARY_SINCE = "2026-11-03"
FILENAME_TYPES = ("计划", "决策", "接口", "验收", "审计", "交接", "调研", "规范")
DATED_NAME_RE = re.compile(r"-(\d{4}-\d{2}-\d{2})\.md$")
BOUNDARY_HEADING_RE = re.compile(r"^##\s+.*(?:未覆盖|边界|限制|未验证)", re.M)
ROUND_INDEX_DOC = "engineering/Agent开发交接-2026-11-03.md"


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

    # 1. 相对链接（含 AGENTS.md 与 Agent README，二者同样受文档规范约束）
    link_targets = list(files)
    known = {p.resolve() for p in link_targets}
    for extra in LINK_EXTRA_FILES:
        candidate = PROJECT / extra
        if candidate.exists() and candidate.resolve() not in known:
            link_targets.append(candidate)

    for path in link_targets:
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
                # 历史 plans 是只读决策记录（《文档规范》第 5/7 节）。其中的代码路径
                # 可能因后续重构被移动/删除（如 AM-08 退场删除 P4/P5），属于归档引用，
                # 降级为警告而不阻断，避免为了过闸改写历史正文。
                is_plan_code_ref = (
                    "/docs/plans/" in path.as_posix()
                    and re.match(r"\.\./\.\./(backend|ai|frontend|agents|local-run)/", match.group(1)) is not None
                )
                if is_plan_code_ref:
                    warnings.append(f"历史计划代码链接已失效：{rel(path)} -> {match.group(1)}")
                else:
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

    # 9. 新增文档元信息与文件名类型（2026-11-04 起生效）
    for path in files:
        match = DATED_NAME_RE.search(path.name)
        if not match or match.group(1) < METADATA_SINCE or "截至" in path.name:
            continue
        if not any(kind in path.name for kind in FILENAME_TYPES) and not any(
            category in path.parent.parts for category in CATEGORY_DIRS
        ):
            errors.append(f"文件名缺类型：{rel(path)}（分类目录已表达类型，仅根目录文档必须带类型词）")
        head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:15])
        for field in ("类型", "创建", "更新", "负责人"):
            if f"{field}：" not in head and f"{field}:" not in head:
                errors.append(f"缺元信息 {field}：{rel(path)}")

    # 10. 交接页轮次索引：必须有“状态”列且每行列数一致
    round_index = DOCS / ROUND_INDEX_DOC
    if round_index.exists():
        text = round_index.read_text(encoding="utf-8")
        section = re.search(r"^##\s+Agent 文档轮次索引\s*$(.*?)(?=^##\s|\Z)", text, re.M | re.S)
        if not section:
            errors.append("交接页缺少“Agent 文档轮次索引”章节")
        else:
            rows = [line.strip() for line in section.group(1).splitlines() if line.strip().startswith("|")]
            if not rows:
                errors.append("轮次索引为空")
            else:
                columns = [cell.strip() for cell in rows[0].strip("|").split("|")]
                if "状态" not in columns:
                    errors.append("轮次索引缺“状态”列")
                for row in rows[2:]:
                    cells = row.strip("|").split("|")
                    if len(cells) != len(columns):
                        errors.append(
                            f"轮次索引行列数不一致（{len(cells)} != {len(columns)}）：{row[:40]}"
                        )

    # 11. 验收记录必须有明确的未覆盖/边界章节（2026-11-03 起生效）
    for path in sorted((DOCS / "verification").glob("*.md")):
        match = DATED_NAME_RE.search(path.name)
        if not match or match.group(1) < BOUNDARY_SINCE:
            continue
        if path.resolve() not in tracked:
            continue
        text = strip_code(path.read_text(encoding="utf-8"))
        if not BOUNDARY_HEADING_RE.search(text):
            errors.append(f"验收缺边界章节：{rel(path)}")

    print(f"文档自检：{len(files)} 篇（git 已跟踪）；另检查 AGENTS.md 与 Agent README 链接")
    if warnings:
        print(f"\n警告 {len(warnings)} 条：")
        for item in warnings:
            print("  [WARN]", item)
    if errors:
        print(f"\n错误 {len(errors)} 条：")
        for item in errors:
            print("  [ERROR]", item)
        return 1
    print("通过：链接、索引、核心文档结构、过期措辞、元信息、轮次索引、验收边界、代码块均正常。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
