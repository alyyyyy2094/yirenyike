"""题库答案体检（只读）：L0 结构自洽 + L1 可复算自检 + 可选 L2 大模型盲测。

只读：不写库、不改答案、不拦截。用于：
  - 新增题目入库后跑一遍，抓结构性/可复算类错误；
  - 定期全库体检（替代"靠解析自证偶然发现"）。

用法（backend 目录，Git Bash / PowerShell）：
  .venv/Scripts/python.exe tools/audits/audit_question_answers.py                 # L0+L1
  .venv/Scripts/python.exe tools/audits/audit_question_answers.py --with-llm      # 追加 L2 盲测（需 ai :8001）
  .venv/Scripts/python.exe tools/audits/audit_question_answers.py --only 161,73 --with-llm
  .venv/Scripts/python.exe tools/audits/audit_question_answers.py --out report.md

L2 为**盲测**：只把题干+选项交给大模型独立作答，绝不发送库内答案（否则被锚定、校验失效）。
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import httpx  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import async_session  # noqa: E402
from app.models.question import Question  # noqa: E402
from app.services.answer_verify import verify_question  # noqa: E402

_AI_TYPE = {
    "single_choice": "single_choice", "choice": "single_choice",
    "multiple_choice": "multiple_choice", "true_false": "true_false",
    "Fill_blanks": "fill_blank", "fill_Blanks": "fill_blank", "fill_blanks": "fill_blank",
    "Q_A": "Q_A", "q_a": "Q_A",
}


async def fetch_questions(limit: int | None, only: list[int] | None):
    async with async_session() as db:
        stmt = select(Question).order_by(Question.question_id)
        if only:
            stmt = stmt.where(Question.question_id.in_(only))
        rows = (await db.execute(stmt)).scalars().all()
    return rows[:limit] if limit else rows


def _options_text(options) -> list[str]:
    if isinstance(options, dict):
        return [f"{k}. {v}" for k, v in options.items()]
    if isinstance(options, list):
        return [str(x) for x in options]
    return []


async def blind_solve(questions) -> dict[str, str]:
    """把题干+选项交给 ai /exam/answers 独立作答（不含库内答案）。失败安静降级空字典。"""
    items = [{
        "no": str(q.question_id),
        "type": _AI_TYPE.get(q.question_type, q.question_type),
        "content": q.question_description,
        "options": _options_text(q.question_options),
    } for q in questions]
    answers: dict[str, str] = {}
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=300.0) as client:
            for i in range(0, len(items), 20):
                resp = await client.post(
                    f"{settings.AI_SERVICE_URL}/exam/answers",
                    headers={"X-Service-Token": settings.AI_SERVICE_TOKEN},
                    json={"items": items[i:i + 20]},
                )
                resp.raise_for_status()
                answers.update(resp.json().get("answers", {}))
    except Exception as exc:  # 盲测不可用不影响 L0/L1
        print(f"[warn] L2 盲测调用失败（仅输出 L0/L1）：{exc}", file=sys.stderr)
    return answers


async def main() -> int:
    parser = argparse.ArgumentParser(description="题库答案体检（只读）")
    parser.add_argument("--with-llm", action="store_true", help="追加 L2 大模型盲测（需 ai 服务）")
    parser.add_argument("--limit", type=int, default=None, help="仅检查前 N 题")
    parser.add_argument("--only", type=str, default=None, help="仅检查指定题号（逗号分隔）")
    parser.add_argument("--out", type=str, default=None, help="把报告写入文件（同时打印摘要）")
    args = parser.parse_args()

    only = [int(x) for x in args.only.split(",")] if args.only else None
    questions = await fetch_questions(args.limit, only)
    print(f"共 {len(questions)} 题；L0+L1{' + L2 盲测' if args.with_llm else ''}")

    answers: dict[str, str] = {}
    if args.with_llm and questions:
        answers = await blind_solve(questions)
        print(f"L2 盲测已作答 {len(answers)} 题")

    lines = [f"# 题库答案体检报告（{len(questions)} 题）", ""]
    flagged: list[tuple] = []
    counts = {"error": 0, "suspect": 0, "info": 0, "ok": 0}
    for q in questions:
        llm = answers.get(str(q.question_id)) if args.with_llm else None
        result = verify_question(q, llm_answer=llm)
        counts[result.verdict] = counts.get(result.verdict, 0) + 1
        if result.issues:
            flagged.append((q, result))

    lines.append(f"- 判定：error {counts['error']} / suspect {counts['suspect']} / ok {counts['ok']}")
    lines.append(f"- 有问题的题：{len(flagged)}")
    lines.append("")
    for q, result in flagged:
        lines.append(f"## Q{q.question_id} [{q.question_type}] 判定={result.verdict}  {q.question_description[:40]}")
        for issue in result.issues:
            lines.append(f"  - [{issue.level}/{issue.severity}] {issue.message}")
        if args.with_llm and answers.get(str(q.question_id)):
            lines.append(f"  - (L2 盲测作答：{answers[str(q.question_id)][:120]})")
        lines.append("")

    report = "\n".join(lines)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"报告已写入 {args.out}")
    print(f"结果：error {counts['error']} / suspect {counts['suspect']} / ok {counts['ok']}；有问题 {len(flagged)} 题")
    for q, result in flagged:
        codes = ", ".join(f"{i.level}:{i.code}" for i in result.issues)
        print(f"  Q{q.question_id} [{q.question_type}] {result.verdict}  {codes}")
    if not args.out:
        print("\n" + report)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
