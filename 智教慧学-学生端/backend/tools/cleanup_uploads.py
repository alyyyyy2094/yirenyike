r"""上传临时文件保留期清理（默认 dry-run）。

扫描系统临时目录下的视频/KG/试卷上传目录，删除超过保留期的普通文件。
显式配置 EXAM_UPLOAD_DIR 时视为长期原卷目录，不自动清理；需要时手动处理。

  cd backend
  .venv/Scripts/python.exe -B tools/cleanup_uploads.py
  .venv/Scripts/python.exe -B tools/cleanup_uploads.py --apply --older-than-hours 24
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.upload_cleanup import cleanup_uploads  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="清理过期的上传临时文件")
    parser.add_argument("--apply", action="store_true", help="实际删除；默认只预览")
    parser.add_argument("--older-than-hours", type=float, default=24.0,
                        help="保留小时数，默认 24")
    parser.add_argument("--include-exam", action="store_true",
                        help="连同临时 exam_uploads 一起清理；显式 EXAM_UPLOAD_DIR 仍跳过")
    args = parser.parse_args()
    reports = cleanup_uploads(
        older_than_hours=args.older_than_hours, apply=args.apply,
        include_exam=args.include_exam,
    )
    total_files = sum(item["files"] for item in reports)
    total_bytes = sum(item["bytes"] for item in reports)
    for item in reports:
        print(
            f"{item['path']}: {item['files']} 个文件 / {item['bytes']} 字节"
            + (f"，已删除 {item['removed']} 个" if args.apply else "（未删除）")
        )
    print(f"合计 {total_files} 个文件 / {total_bytes} 字节；"
          + ("已执行删除" if args.apply else "dry-run，加 --apply 执行"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
