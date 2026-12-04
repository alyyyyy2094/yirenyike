#!/usr/bin/env python3
"""仓库卫生只读盘点与显式清理。

默认只读：列出 worktree、本地/备份分支、合并状态、`.git` 体积和松散对象。
--apply 才执行 `git worktree prune` 与 `git gc --prune=now`；
--delete-merged-backup-branches 还需与 --apply 同时使用，且只删除已合入 main
的 backup 分支，不会强删未合并分支或任何 worktree 目录。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _git_output(*args: str, start: Path = PROJECT_ROOT) -> str:
    result = subprocess.run(
        ["git", "-C", str(start), *args], text=True, encoding="utf-8",
        capture_output=True, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失败：{result.stderr.strip()}")
    return result.stdout


ROOT = Path(_git_output("rev-parse", "--show-toplevel").strip())
GIT_COMMON_DIR = Path(
    _git_output("rev-parse", "--git-common-dir", start=ROOT).strip()
)
if not GIT_COMMON_DIR.is_absolute():
    GIT_COMMON_DIR = (ROOT / GIT_COMMON_DIR).resolve()


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, text=True, encoding="utf-8",
        capture_output=True, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 失败：{result.stderr.strip()}")
    return result.stdout


def git_optional(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, text=True, encoding="utf-8",
        capture_output=True, check=False,
    )
    return result.stdout if result.returncode == 0 else ""


def human_size(num: int) -> str:
    value = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def directory_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return total
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def parse_worktrees() -> list[dict[str, str]]:
    blocks = [block for block in git("worktree", "list", "--porcelain").split("\n\n")
              if block.strip()]
    worktrees = []
    for block in blocks:
        item: dict[str, str] = {}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            item[key] = value
        worktrees.append(item)
    return worktrees


def parse_count_objects() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in git("count-objects", "-v").splitlines():
        key, _, value = line.partition(": ")
        values[key] = value
    return values


def backup_branch_names(branches: list[str]) -> list[str]:
    return [name for name in branches if "backup" in name.lower()]


def merged_branches(base: str = "main") -> set[str]:
    output = git_optional("branch", "--merged", base, "--format=%(refname:short)")
    return {line.strip() for line in output.splitlines() if line.strip()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true",
                        help="执行 git worktree prune 与 git gc --prune=now")
    parser.add_argument("--delete-merged-backup-branches", action="store_true",
                        help="删除已合入 main 的 backup 分支（必须同时 --apply）")
    args = parser.parse_args()
    if args.delete_merged_backup_branches and not args.apply:
        print("拒绝执行：删除分支必须同时加 --apply，先看清盘点结果。", file=sys.stderr)
        return 2

    try:
        worktrees = parse_worktrees()
        branches = [line.strip() for line in git(
            "for-each-ref", "refs/heads", "--format=%(refname:short)").splitlines()
            if line.strip()]
        merged = merged_branches()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    backups = backup_branch_names(branches)
    deletable = [name for name in backups if name in merged]
    sizes = parse_count_objects()

    print(f"仓库根目录：{ROOT}")
    print(f"worktree：{len(worktrees)} 个")
    for item in worktrees:
        path = item.get("worktree", "")
        where = item.get("branch", "detached").removeprefix("refs/heads/")
        missing = "" if Path(path).exists() else "（目录不存在）"
        print(f"  - {path} [{where}]{missing}")

    print(f"本地分支：{len(branches)} 个；backup 命名：{len(backups)} 个")
    for name in backups:
        state = "已合入 main" if name in merged else "未合入 main，保留"
        print(f"  - {name}（{state}）")

    print("对象统计（git count-objects -v）：")
    for key in ("count", "size", "in-pack", "size-pack", "prune-packable",
                "garbage", "size-garbage"):
        if key in sizes:
            suffix = " KB" if key.startswith("size") else ""
            print(f"  - {key}: {sizes[key]}{suffix}")
    print(f"对象目录：{human_size(directory_size(GIT_COMMON_DIR))}")

    if not args.apply:
        print("\n当前为只读盘点。清理命令：")
        print("  python tools/repo_hygiene.py --apply")
        if deletable:
            print("  python tools/repo_hygiene.py --apply --delete-merged-backup-branches")
        else:
            print("  没有已合入 main 的 backup 分支可删除。")
        return 0

    print("\n执行 git worktree prune ...")
    prune = git_optional("worktree", "prune", "-v")
    print(prune.rstrip() or "  没有需要清理的 worktree 记录。")

    if args.delete_merged_backup_branches:
        if not deletable:
            print("没有已合入 main 的 backup 分支可删除。")
        for name in deletable:
            print(f"删除已合并 backup 分支：{name}")
            result = subprocess.run(
                ["git", "branch", "-d", name], cwd=ROOT, text=True,
                encoding="utf-8", capture_output=True, check=False,
            )
            if result.returncode != 0:
                print(f"  跳过：{result.stderr.strip()}", file=sys.stderr)
            else:
                print(f"  {result.stdout.strip()}")

    print("执行 git gc --prune=now ...")
    result = subprocess.run(
        ["git", "gc", "--prune=now"], cwd=ROOT, text=True,
        encoding="utf-8", capture_output=True, check=False,
    )
    if result.returncode != 0:
        print(result.stderr.strip(), file=sys.stderr)
        return 2
    print(f"完成。对象目录：{human_size(directory_size(GIT_COMMON_DIR))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
