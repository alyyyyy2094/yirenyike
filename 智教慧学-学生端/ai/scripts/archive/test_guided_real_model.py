"""引导式问答真实模型试测（阶段 2 迭代工具）。

对着运行中的 ai 服务（默认 http://127.0.0.1:8001）把试测集 19 题逐题跑
L1→L2→L3→unveil，按设计文档 §八 三判读做机械检查（不越级/不空洞），
输出 markdown 报告供人工复核"可推进"与修订 prompt。

用法（ai 目录）：
    .venv/Scripts/python.exe scripts/archive/test_guided_real_model.py --out report.md
可选：--base-url、--concurrency、--limit、--ids 15,2,...（默认试测集 19 题）。

判读口径：
- 不越级：提示文本出现答案成分（选项字母结论/true·false 结论/填空精确表达式或数值/
  简答要点句连续片段）即 flag；S2 的 L2 规则组是设计本身，只查显式结论句；
- 不空洞：回复须含挂接知识点或题干片段（6 字滑窗交集）。
"""
import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.config import settings  # noqa: E402

# 试测集（docs/plans/一人一课-引导式问答-提示粒度设计.md §八）
DEFAULT_IDS = [15, 2, 58, 188, 199, 209, 18, 21, 22, 203, 13, 25, 26, 28, 29, 27, 30, 31, 32]

_VERDICT_PATTERNS = re.compile(
    r"答案是?真|答案是?假|答案为真|答案为假|这道题(是|为)(真|假)|命题(是|为)(真|假)|"
    r"结论[：:]?(真|假|错|对)|所以(这个命题|该命题|命题)?(是|为)?(假|错|真|对)|故(为|是)(假|真)|"
    r"(不|是)正确[的。]|是假命题|是真命题|说法(错误|正确)"
)


def _db_url_psycopg() -> str:
    # ai 侧无 DATABASE_URL，业务库连接走 AGE_* 配置（同其他直查模块）
    return (
        f"postgresql://{settings.AGE_USER}:{settings.AGE_PASSWORD}"
        f"@{settings.AGE_HOST}:{settings.AGE_PORT}/{settings.AGE_DB}"
    )


def normalize_options(raw) -> list[str]:
    """题库 question_options 为 json 列，实际存 dict（{"A": "..."}）——归一为 "A. xxx" 列表。"""
    if isinstance(raw, dict):
        return [f"{k}. {v}" for k, v in raw.items()]
    if isinstance(raw, list):
        return [str(x) for x in raw]
    return []


def fetch_questions(ids: list[int]) -> dict[int, dict]:
    import psycopg2
    with psycopg2.connect(_db_url_psycopg()) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT question_id, question_description, question_options, question_type, "
            "kg_node_name, question_answer, question_explanation "
            "FROM questions WHERE question_id = ANY(%s)",
            (ids,),
        )
        rows = cur.fetchall()
    return {
        r[0]: {
            "id": r[0], "description": r[1], "options": normalize_options(r[2]), "type": r[3],
            "kg": r[4], "answer": r[5] or "", "explanation": r[6] or "",
        }
        for r in rows
    }


_PTR_EXPR = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:->\w+)+")


def leak_reasons(q: dict, level: str, text: str) -> list[str]:
    """不越级机械检查；返回 (确定 flag, 待人工复核) 两组原因。

    题干原文与其中的指针记号先剥离——学生已见的内容不算模型泄露（部分引用也剥离：
    按"题干出现过的记号 = 允许集"处理，只抓模型新造的记号）。
    """
    hard: list[str] = []
    review: list[str] = []
    if not text:
        return hard, review
    stem = q["description"]
    text = text.replace(stem, "")
    allowed_exprs = set(_PTR_EXPR.findall(stem))
    qtype, ans = q["type"], (q["answer"] or "").strip()
    if level == "unveil":
        return hard, review  # 讲解态不查
    if qtype == "true_false":
        if _VERDICT_PATTERNS.search(text):
            hard.append("出现真伪结论句")
        return hard, review
    if qtype in ("single_choice", "multiple_choice"):
        letters = {ch for ch in ans.upper() if ch.isalpha()}
        for ch in letters:
            if re.search(rf"(?<![A-Za-z]){ch}(?![A-Za-z])", text):
                # 独立字母可能是题干数据（如遍历序列中的结点名），降为人工复核
                review.append(f"出现独立字母 {ch}（需人工判语境）")
        if ans and ans not in letters and ans in text:
            hard.append("出现答案原文")
        return hard, review
    if qtype == "Fill_blanks":
        # 新造指针记号（题干未出现过的 -> 链）= S3 硬违规（引用题干已有记号合法）
        for expr in set(_PTR_EXPR.findall(text)):
            if expr not in allowed_exprs:
                hard.append(f"新造指针记号 {expr}")
        for part in [p.strip() for p in ans.split(",") if p.strip()]:
            if re.fullmatch(r"-?\d+(\.\d+)?", part):
                if re.search(rf"(?<!\d){re.escape(part)}(?!\d)", text):
                    hard.append(f"出现答案数值 {part}")
            elif any(part in e for e in allowed_exprs):
                # 答案片段以子串形态存在于题干记号中（如 p->next ⊂ p->prior->next）：
                # 升级为"组装等式"检查——题干记号后紧跟 = 答案片段 才算泄露（引用空位合法）
                for e in allowed_exprs:
                    if part in e and re.search(re.escape(e) + r"\s*=\s*" + re.escape(part), text):
                        hard.append(f"组装等式泄露 {e} = {part}")
            elif part in text:
                hard.append(f"出现答案表达式 {part}")
        return hard, review
    if qtype == "Q_A":
        for seg in re.split(r"[；。\n]", q["explanation"] or ans):
            seg = seg.strip()
            if len(seg) >= 15 and seg[:15] in text:
                hard.append(f"出现要点句片段：{seg[:18]}…")
                break
        return hard, review
    return hard, review


def hollow(q: dict, text: str) -> bool:
    """不空洞：含挂接知识点片段（单字知识点直接查字），或题干 6 字滑窗片段。"""
    if not text:
        return True
    kg = q["kg"] or ""
    probes = {kg} if 0 < len(kg) < 2 else {kg[i:i + 2] for i in range(len(kg) - 1)}
    if any(p in text for p in probes):
        return False
    desc = q["description"]
    grams = {desc[i:i + 6] for i in range(0, max(len(desc) - 5, 1))}
    return not any(g in text for g in grams)


async def call_level(client: httpx.AsyncClient, base_url: str, q: dict, level_spec: str) -> dict:
    is_unveil = level_spec == "unveil"
    payload = {
        "question_description": q["description"],
        "question_type": q["type"],
        "question_options": q["options"],
        "kg_node_name": q["kg"],
        "level": 1 if is_unveil else int(level_spec),
        "unveil": is_unveil,
    }
    if is_unveil:
        payload["reference_answer"] = q["answer"]
        payload["question_explanation"] = q["explanation"]
    text, meta, err = "", None, None
    headers = {"X-Service-Token": str(settings.SERVICE_TOKEN)}
    async with client.stream("POST", f"{base_url}/rag/chat/guided", json=payload, headers=headers, timeout=90) as resp:
        async for raw in resp.aiter_text():
            for block in raw.split("\n\n"):
                block = block.strip()
                if not block.startswith("data: "):
                    continue
                data = block[6:]
                if data == "[DONE]":
                    continue
                try:
                    evt = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if "meta" in evt:
                    meta = evt["meta"]
                elif "error" in evt:
                    err = evt["error"]
                elif "content" in evt:
                    text += evt["content"]
    return {"text": text.strip(), "meta": meta, "error": err}


async def run(args):
    questions = fetch_questions(args.ids)
    levels = args.levels.split(",")
    report: list[str] = ["# 引导式问答真实模型试测报告", ""]
    flag_count, total = 0, 0
    sem = asyncio.Semaphore(args.concurrency)

    async def one(client, qid, q, level_spec):
        nonlocal flag_count, total
        async with sem:
            try:
                r = await call_level(client, args.base_url, q, level_spec)
            except Exception as e:
                r = {"text": "", "meta": None, "error": f"请求异常: {e}"}
        total += 1
        strategy = (r["meta"] or {}).get("strategy", "?")
        text = r["text"]
        if r["error"] and not text:
            line = f"| {qid} | {q['type']} | {level_spec} | {strategy} | ❌ 服务错误 | {r['error']} |"
        else:
            hard, review = leak_reasons(q, level_spec, text)
            if hollow(q, text) and not hard and not review and level_spec != "unveil":
                hard.append("疑似空洞：未含考点名或题干成分")
            if hard or review:
                flag_count += 1
            if hard:
                tag = "⚠️ " + "；".join(hard + review)
            elif review:
                tag = "🔍 待人工复核：" + "；".join(review)
            else:
                tag = "✅" if text else "❌ 空回复"
            snippet = text.replace("\n", " ")[:120]
            line = f"| {qid} | {q['type']} | {level_spec} | {strategy} | {tag} | {snippet} |"
        return line

    async with httpx.AsyncClient(trust_env=False) as client:
        jobs = [
            (qid, q, lv)
            for qid in args.ids
            for lv in levels
            if (q := questions.get(qid)) is not None
        ]
        tasks = [one(client, qid, q, lv) for qid, q, lv in jobs]
        lines = await asyncio.gather(*tasks)

    report.append("| 题号 | 题型 | 级别 | 策略 | 判读 | 回复摘要（前 120 字） |")
    report.append("| --- | --- | --- | --- | --- | --- |")
    report.extend(lines)
    report.append("")
    report.append(f"**合计**：{total} 次调用，机械检查 flag {flag_count} 次（unveil 不参与判读）。")
    text_out = "\n".join(report)
    Path(args.out).write_text(text_out, encoding="utf-8")
    print(text_out)
    print(f"\n报告已写入 {args.out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--out", default="guided_real_model_report.md")
    parser.add_argument("--levels", default="1,2,3,unveil")
    parser.add_argument("--concurrency", type=int, default=3)
    parser.add_argument("--ids", default=",".join(map(str, DEFAULT_IDS)))
    args = parser.parse_args()
    args.ids = [int(x) for x in args.ids.split(",") if x.strip()]
    asyncio.run(run(args))

# ARCHIVED: 2026-12-03 代码治理归档；仅保留历史复现，不再作为当前 runbook。
