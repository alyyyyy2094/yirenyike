"""为知识图谱节点批量生成事实卡 JSON 草稿（只写 JSON，不写 AGE）。

用法（ai 目录下）：
    .venv/Scripts/python.exe scripts/archive/generate_fact_cards.py --node 先进先出 --node "第3章 栈和队列"
    .venv/Scripts/python.exe scripts/archive/generate_fact_cards.py --out ../docs/.../fact-cards-all-2026-12-17.json
    .venv/Scripts/python.exe scripts/archive/generate_fact_cards.py --resume --concurrency 4
    .venv/Scripts/python.exe scripts/archive/generate_fact_cards.py --resume --merge-existing

默认处理 inventory 中 ``has_card=false`` 的节点，``--upgrade-existing`` 才重新生成已有卡节点。
每个节点一次模型调用，失败最多重试 1 次；引文必须逐字来自候选 ``document_chunks``。
输出合并 JSON（version=3，全部 unreviewed），失败/跳过写入 failures.json。
``--merge-existing`` 把图中已有事实卡原样并入输出（只补 card_tier 与统一来源元信息），用于
产出覆盖全部节点的数据文件。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.config import settings  # noqa: E402
from app.engines.llm.client import LLMClient  # noqa: E402
from app.engines.llm.profiles import ModelProfile  # noqa: E402
from app.kg_pipeline.age_client import connect_age  # noqa: E402
from app.kg_pipeline.fact_card_contract import (  # noqa: E402
    CARD_TIERS,
    MAX_SUMMARY_FULL,
    MAX_SUMMARY_LIGHT,
    REVIEW_STATUS,
    SOURCE_KIND,
    SOURCE_NOTE,
    validate_card_shape,
    validate_evidence,
)
from app.kg_pipeline.queries import GraphQueryError, get_full_graph  # noqa: E402
from app.kg_pipeline.storage import AgeStorage  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INVENTORY = REPO_ROOT / "docs/audits/fact-cards-full-2026-12-17/inventory.json"
DEFAULT_OUT = REPO_ROOT / "docs/audits/fact-cards-full-2026-12-17/fact-cards-all-2026-12-17.json"
DEFAULT_FAILURES = DEFAULT_OUT.parent / "failures.json"
MAX_RESPONSE_CHARS = 12000

SYSTEM_PROMPT = f"""你是数据结构课程知识图谱的“事实卡”起草助手。事实卡只是学习要点导航，不是教材原文。

硬规则：
1. 只依据用户给出的候选讲义切片写作，严格输出一个 JSON 对象；不要输出 Markdown 代码块、解释或任何多余文字。
2. evidence 的 quote 必须从对应候选切片的 text 中逐字原样复制（包括标点、空格、编号和 Markdown 标记），不得改写、省略、拼接或跨切片；chunk_id 必须是候选列表里的整数。
3. evidence 需要 1～3 条，优先选最能直接支撑该节点的原句；如果候选切片中确实找不到依据，只输出 {{"skip": true, "reason": "no_evidence"}}，禁止编造引文或改写原文。
4. summary/conditions/steps/invariants/common_errors/exam_tips 是与原文不矛盾的归纳要点，不是讲义原句；没有把握就写 []，不要为填空硬造。
5. 不得出现“已审校、教师已审、教师确认、已通过审核”等措辞；review_status 固定为 "{REVIEW_STATUS}"。
6. source_kind 固定为 "{SOURCE_KIND}"，source_note 固定为：“{SOURCE_NOTE}”。"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def build_model_profile() -> ModelProfile:
    api_key = settings.DEEPSEEK_API_KEY or settings.REMOTE_MODEL_API_KEY
    base_url = settings.DEEPSEEK_BASE_URL or settings.REMOTE_MODEL_BASE_URL
    model_name = settings.DEEPSEEK_MODEL_NAME or settings.REMOTE_MODEL_NAME
    if not api_key or not base_url or not model_name:
        raise RuntimeError("缺少 DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL / DEEPSEEK_MODEL_NAME 配置")
    return ModelProfile(
        base_url=base_url.rstrip("/"),
        model_name=model_name,
        api_key=api_key,
        timeout=120.0,
        max_retries=2,
    )


def _parse_metadata(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        try:
            parsed = json.loads(value)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def load_chunks_by_ids(conn, chunk_ids: list[int]) -> dict[int, dict[str, Any]]:
    ids = sorted({int(cid) for cid in chunk_ids if isinstance(cid, int)})
    if not ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, chunk_text, metadata FROM document_chunks WHERE id = ANY(%s)",
            (ids,),
        )
        rows = cur.fetchall()
    result: dict[int, dict[str, Any]] = {}
    for chunk_id, text, metadata in rows:
        meta = _parse_metadata(metadata)
        headings = meta.get("heading_path") or []
        if not isinstance(headings, list):
            headings = []
        result[int(chunk_id)] = {
            "id": int(chunk_id),
            "text": str(text or ""),
            "chapter_path": str(meta.get("chapter_path") or ""),
            "heading_path": [str(item).strip() for item in headings if str(item).strip()],
        }
    return result


def _candidate_blocks(candidates: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for chunk in candidates:
        heading = " > ".join(chunk.get("heading_path") or [])
        blocks.append(
            f"--- chunk_id={chunk['id']} | chapter_path={chunk.get('chapter_path') or ''} "
            f"| heading_path={heading} ---\n{chunk.get('text') or ''}"
        )
    return "\n\n".join(blocks)


def build_messages(
    entry: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    allow_background: bool = False,
) -> list[dict[str, str]]:
    tier = entry.get("tier")
    if tier == "light":
        shape = (
            "轻卡（章节/小节/别名/备注/外部类）只允许输出这些键：node、chapter、card_tier(\"light\")、"
            f"summary（≤{MAX_SUMMARY_LIGHT} 字的一句话导读）、evidence（1～3 条）；"
            "conditions/steps/invariants/common_errors/exam_tips 固定为 []，complexity 固定为 {}，"
            "不要为章节/别名硬凑步骤、易错点或考试提示。"
        )
    else:
        shape = (
            "完整卡（知识点类）输出键：node、chapter、card_tier(\"full\")、"
            f"summary（≤{MAX_SUMMARY_FULL} 字的一句话结论）、conditions、complexity({{time,space}})、"
            "steps、invariants、common_errors、exam_tips、evidence（1～3 条）、"
            "source_kind、source_note、review_status。"
            "conditions/steps/invariants/common_errors/exam_tips 均为字符串数组，无则 []；"
            "review_status 固定 \"unreviewed\"。"
        )
    prompt = (
        "请为下列知识图谱节点起草一张事实卡，只输出单个 JSON 对象。\n"
        f"节点名：{entry.get('name')}\n"
        f"节点类型：{entry.get('type')}\n"
        f"节点角色：{entry.get('node_role') or '无'}\n"
        f"层级：{tier}\n"
        f"所属章：{entry.get('chapter')}\n"
        f"所属小节：{entry.get('primary_section_name') or '无'}\n"
        f"一句话简介：{entry.get('description') or '无'}\n"
        f"输出形状：{shape}\n\n"
        "候选讲义切片（quote 只能从这里逐字复制，chunk_id 只能取下列整数）：\n"
        f"{_candidate_blocks(candidates)}"
    )
    if allow_background:
        prompt += (
            "\n补充口径：该节点可能是别名、外部或扩展概念，候选切片不一定直接出现节点名称。"
            "只要候选切片与节点主题相关，仍应选取其中最相关的原句作为背景证据（quote 必须逐字），"
            "并在 summary 中明确这是扩展/补充概念或与原文的关系，不要因为未出现节点名就输出 skip；"
            "只有候选切片与节点主题完全无关时才输出 skip。"
        )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": prompt},
    ]


def parse_model_card(content: str) -> dict[str, Any]:
    if not isinstance(content, str) or not content.strip():
        raise ValueError("模型返回空内容")
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", text)
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3].rstrip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start < 0:
            raise ValueError("模型输出不是 JSON 对象")
        try:
            data, _ = json.JSONDecoder().raw_decode(text[start:])
        except json.JSONDecodeError as exc:
            raise ValueError(f"模型输出 JSON 解析失败: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("模型输出 JSON 必须是对象")
    return data


def _normalize_evidence(value: Any) -> Any:
    if not isinstance(value, list):
        return value
    normalized: list[Any] = []
    for item in value:
        if not isinstance(item, dict):
            normalized.append(item)
            continue
        chunk_id = item.get("chunk_id")
        if isinstance(chunk_id, str) and chunk_id.strip().isdigit():
            chunk_id = int(chunk_id.strip())
        normalized.append({
            "chunk_id": chunk_id,
            "quote": item.get("quote"),
        })
    return normalized


def normalize_model_card(entry: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    tier = entry.get("tier")
    node = str(entry.get("name") or "")
    chapter = str(entry.get("chapter") or "")
    evidence = _normalize_evidence(raw.get("evidence"))
    if tier == "light":
        return {
            "node": node,
            "chapter": chapter,
            "card_tier": "light",
            "summary": raw.get("summary"),
            "conditions": [],
            "complexity": {},
            "steps": [],
            "invariants": [],
            "common_errors": [],
            "exam_tips": [],
            "evidence": evidence,
            "source_kind": SOURCE_KIND,
            "source_note": SOURCE_NOTE,
            "review_status": REVIEW_STATUS,
        }
    return {
        "node": node,
        "chapter": chapter,
        "card_tier": "full",
        "summary": raw.get("summary"),
        "conditions": raw.get("conditions"),
        "complexity": raw.get("complexity"),
        "steps": raw.get("steps"),
        "invariants": raw.get("invariants"),
        "common_errors": raw.get("common_errors"),
        "exam_tips": raw.get("exam_tips"),
        "evidence": evidence,
        "source_kind": SOURCE_KIND,
        "source_note": SOURCE_NOTE,
        "review_status": REVIEW_STATUS,
    }


def normalize_existing_card(card: dict[str, Any], tier: str) -> dict[str, Any]:
    """保留已有卡内容，只补 card_tier 与统一来源元信息。"""
    updated = dict(card)
    if updated.get("card_tier") not in CARD_TIERS:
        updated["card_tier"] = tier if tier in CARD_TIERS else "full"
    updated["source_kind"] = SOURCE_KIND
    updated["source_note"] = SOURCE_NOTE
    updated["review_status"] = REVIEW_STATUS
    return updated


async def process_node(
    entry: dict[str, Any],
    candidates: list[dict[str, Any]],
    *,
    call_model: Callable[[list[dict[str, str]]], Awaitable[str]],
    validate_card_evidence: Callable[[dict[str, Any]], Awaitable[list[dict[str, Any]]]],
    max_attempts: int = 2,
    allow_background: bool = False,
) -> dict[str, Any]:
    tier = entry.get("tier")
    base = {
        "node": entry.get("name"),
        "tier": tier,
        "chapter": entry.get("chapter"),
        "primary_section_name": entry.get("primary_section_name"),
    }
    if not candidates:
        return {**base, "status": "skipped", "reason": "no_candidate_chunks", "attempts": 0}
    allowed_ids = {candidate["id"] for candidate in candidates}
    messages = build_messages(entry, candidates, allow_background=allow_background)
    last_error = "未知错误"
    for attempt in range(1, max_attempts + 1):
        content = ""
        try:
            content = await call_model(messages)
            raw = parse_model_card(content)
            if raw.get("skip") is True:
                return {
                    **base,
                    "status": "skipped",
                    "reason": str(raw.get("reason") or "no_evidence"),
                    "attempts": attempt,
                }
            card = normalize_model_card(entry, raw)
            errors = validate_card_shape(card, tier=str(tier))
            if errors:
                raise ValueError("；".join(errors))
            evidence = card.get("evidence")
            if not isinstance(evidence, list):
                raise ValueError("evidence 必须是数组")
            for item in evidence:
                if not isinstance(item, dict) or item.get("chunk_id") not in allowed_ids:
                    raise ValueError("evidence.chunk_id 不在候选切片中")
            enriched = await validate_card_evidence(card)
            card = {**card, "evidence": enriched}
            errors = validate_card_shape(card, tier=str(tier))
            if errors:
                raise ValueError("；".join(errors))
            return {**base, "status": "card", "card": card, "attempts": attempt}
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc) or exc.__class__.__name__
            if attempt >= max_attempts:
                break
            if content:
                messages = messages + [
                    {"role": "assistant", "content": content[:4000]},
                    {
                        "role": "user",
                        "content": (
                            f"上一次输出未通过校验：{last_error}\n"
                            "请只输出修正后的单个 JSON 对象；evidence 必须使用候选切片里的 chunk_id，"
                            "quote 必须逐字复制原文；若确实没有依据就输出 "
                            '{"skip": true, "reason": "no_evidence"}。'
                        ),
                    },
                ]
    return {
        **base,
        "status": "failure",
        "reason": last_error,
        "attempts": max_attempts,
    }


def _load_resume_output(path: Path) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    cards: dict[str, dict[str, Any]] = {}
    for card in payload.get("cards") or []:
        if isinstance(card, dict) and card.get("node"):
            cards[str(card["node"])] = card
    return cards


def _load_resume_failures(path: Path) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    if not path.exists():
        return {}, {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}, {}
    failures: dict[str, dict[str, Any]] = {}
    skipped: dict[str, dict[str, Any]] = {}
    if isinstance(payload, dict):
        source_failures = payload.get("failures") or []
        source_skipped = payload.get("skipped") or []
    elif isinstance(payload, list):
        source_failures = payload
        source_skipped = []
    else:
        source_failures = []
        source_skipped = []
    for item in source_failures:
        if isinstance(item, dict) and item.get("node"):
            failures[str(item["node"])] = item
    for item in source_skipped:
        if isinstance(item, dict) and item.get("node"):
            skipped[str(item["node"])] = item
    return failures, skipped


async def run_generation(
    entries: list[dict[str, Any]],
    chunks_by_id: dict[int, dict[str, Any]],
    *,
    out_path: Path,
    failures_path: Path,
    call_model: Callable[[list[dict[str, str]]], Awaitable[str]],
    validate_card_evidence: Callable[[dict[str, Any]], Awaitable[list[dict[str, Any]]]],
    preserved_cards: dict[str, list[dict[str, Any]]] | None = None,
    order: list[str] | None = None,
    resume: bool = False,
    max_attempts: int = 2,
    concurrency: int = 4,
    temperature: float = 0.2,
    allow_background: bool = False,
) -> dict[str, Any]:
    cards_by_node: dict[str, dict[str, Any]] = {}
    failures: dict[str, dict[str, Any]] = {}
    skipped: dict[str, dict[str, Any]] = {}
    if resume:
        cards_by_node.update(_load_resume_output(out_path))
        loaded_failures, loaded_skipped = _load_resume_failures(failures_path)
        failures.update(loaded_failures)
        skipped.update(loaded_skipped)
    order_index = {name: index for index, name in enumerate(order or [])}
    for index, entry in enumerate(entries):
        order_index.setdefault(str(entry.get("name")), len(order_index) + index)

    for node_name, node_cards in (preserved_cards or {}).items():
        for card in node_cards:
            if isinstance(card, dict) and node_name not in cards_by_node:
                cards_by_node[node_name] = card

    for node_name in list(cards_by_node):
        failures.pop(node_name, None)
        skipped.pop(node_name, None)

    pending = [
        entry for entry in entries
        if str(entry.get("name")) not in cards_by_node
    ]
    for entry in entries:
        if str(entry.get("name")) in cards_by_node:
            failures.pop(str(entry.get("name")), None)
            skipped.pop(str(entry.get("name")), None)

    def sort_key(item: dict[str, Any]) -> tuple[int, str]:
        name = str(item.get("node") or "")
        return (order_index.get(name, 10**9), name)

    def output_payload() -> dict[str, Any]:
        cards = sorted(cards_by_node.values(), key=sort_key)
        return {
            "version": "3",
            "review_status": REVIEW_STATUS,
            "source_kind": SOURCE_KIND,
            "source_note": SOURCE_NOTE,
            "cards": cards,
        }

    def failures_payload() -> dict[str, Any]:
        return {
            "updated_at": _now_iso(),
            "failures": sorted(failures.values(), key=sort_key),
            "skipped": sorted(skipped.values(), key=sort_key),
        }

    write_lock = asyncio.Lock()

    async def persist() -> None:
        _atomic_write_json(out_path, output_payload())
        _atomic_write_json(failures_path, failures_payload())

    semaphore = asyncio.Semaphore(max(1, concurrency))
    attempted = 0

    async def worker(entry: dict[str, Any]) -> None:
        nonlocal attempted
        name = str(entry.get("name"))
        candidate_ids = entry.get("candidate_chunk_ids") or []
        candidates = [chunks_by_id[cid] for cid in candidate_ids if cid in chunks_by_id]
        async with semaphore:
            result = await process_node(
                entry,
                candidates,
                call_model=call_model,
                validate_card_evidence=validate_card_evidence,
                max_attempts=max_attempts,
                allow_background=allow_background,
            )
        status = result.get("status")
        async with write_lock:
            attempted += 1
            if status == "card":
                cards_by_node[name] = result["card"]
                failures.pop(name, None)
                skipped.pop(name, None)
            elif status == "skipped":
                skipped[name] = {
                    "node": name,
                    "tier": entry.get("tier"),
                    "chapter": entry.get("chapter"),
                    "primary_section_name": entry.get("primary_section_name"),
                    "reason": result.get("reason"),
                    "attempts": result.get("attempts", 0),
                    "updated_at": _now_iso(),
                }
                failures.pop(name, None)
            else:
                failures[name] = {
                    "node": name,
                    "tier": entry.get("tier"),
                    "chapter": entry.get("chapter"),
                    "primary_section_name": entry.get("primary_section_name"),
                    "reason": result.get("reason"),
                    "attempts": result.get("attempts", 0),
                    "updated_at": _now_iso(),
                }
                skipped.pop(name, None)
            await persist()
        print(
            f"{str(status).upper():8} {name} tier={entry.get('tier')} "
            f"attempts={result.get('attempts', 0)}"
            + (f" reason={result.get('reason')}" if status != "card" else "")
        )

    if pending:
        await asyncio.gather(*(worker(entry) for entry in pending))
    else:
        await persist()

    return {
        "attempted": attempted,
        "cards": len(cards_by_node),
        "failures": len(failures),
        "skipped": len(skipped),
        "out": str(out_path),
        "failures_out": str(failures_path),
    }


def _select_entries(
    inventory: dict[str, Any],
    *,
    node_names: list[str],
    tier: str | None,
    upgrade_existing: bool,
    limit: int | None,
) -> list[dict[str, Any]]:
    all_nodes = inventory.get("nodes") or []
    by_name = {str(node.get("name")): node for node in all_nodes}
    if node_names:
        wanted = list(dict.fromkeys(node_names))
        missing = [name for name in wanted if name not in by_name]
        if missing:
            raise ValueError(f"inventory 中找不到节点: {missing}")
        selected = [by_name[name] for name in wanted]
    else:
        selected = list(all_nodes)
    if tier:
        selected = [node for node in selected if node.get("tier") == tier]
    if not upgrade_existing:
        selected = [node for node in selected if not node.get("has_card")]
    index = {str(node.get("name")): pos for pos, node in enumerate(all_nodes)}
    selected.sort(key=lambda node: index.get(str(node.get("name")), 10**9))
    if limit is not None:
        selected = selected[:max(0, limit)]
    return selected


def _load_preserved_cards(graph_name: str, tier_by_name: dict[str, str]) -> dict[str, list[dict[str, Any]]]:
    try:
        data = get_full_graph(graph_name)
    except GraphQueryError as exc:
        raise RuntimeError(f"读取图谱已有事实卡失败: {exc}") from exc
    preserved: dict[str, list[dict[str, Any]]] = {}
    for node in data.get("nodes") or []:
        cards = node.get("fact_cards") or []
        if not cards:
            continue
        name = str(node.get("name") or "")
        tier = tier_by_name.get(name, "full")
        normalized: list[dict[str, Any]] = []
        for card in cards:
            if not isinstance(card, dict):
                continue
            item = normalize_existing_card(card, tier)
            errors = validate_card_shape(item, tier=tier)
            if errors:
                raise RuntimeError(f"已有事实卡 {name} 形状不合规: {'；'.join(errors)}")
            normalized.append(item)
        if normalized:
            preserved[name] = normalized
    return preserved


def _make_db_validator():
    def validate_sync(card: dict[str, Any]) -> list[dict[str, Any]]:
        conn = connect_age()
        try:
            with conn.cursor() as cur:
                return validate_evidence(cur, card)
        finally:
            conn.close()

    async def validate_async(card: dict[str, Any]) -> list[dict[str, Any]]:
        return await asyncio.to_thread(validate_sync, card)

    return validate_async


async def async_main(args: argparse.Namespace) -> int:
    inventory_path = args.inventory
    if not inventory_path.exists():
        print(f"inventory 不存在: {inventory_path}")
        return 1
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    graph_name = args.graph_name or inventory.get("graph_name") or ""
    if not graph_name:
        graph_name = AgeStorage()._graph_name or ""
    if not graph_name:
        print("没有可用的知识图谱")
        return 1

    try:
        selected = _select_entries(
            inventory,
            node_names=args.node or [],
            tier=args.tier,
            upgrade_existing=args.upgrade_existing,
            limit=args.limit,
        )
    except ValueError as exc:
        print(str(exc))
        return 1

    preserved: dict[str, list[dict[str, Any]]] = {}
    if args.merge_existing:
        tier_by_name = {str(n.get("name")): str(n.get("tier")) for n in inventory.get("nodes") or []}
        try:
            preserved = _load_preserved_cards(graph_name, tier_by_name)
        except RuntimeError as exc:
            print(str(exc))
            return 1

    candidate_ids: list[int] = []
    for entry in selected:
        for cid in entry.get("candidate_chunk_ids") or []:
            if isinstance(cid, int):
                candidate_ids.append(cid)
    conn = connect_age()
    try:
        chunks_by_id = load_chunks_by_ids(conn, candidate_ids)
    finally:
        conn.close()

    failures_path = args.failures_out or args.out.parent / "failures.json"

    async def call_model(messages: list[dict[str, str]]) -> str:
        if args.dry_model:
            raise RuntimeError("dry-model 模式不调用模型")
        response = await client.chat(
            messages,
            temperature=args.temperature,
            response_format={"type": "json_object"},
        )
        return response.content or ""

    client = None
    if not args.dry_model:
        try:
            profile = build_model_profile()
        except RuntimeError as exc:
            print(str(exc))
            return 1
        client = LLMClient(default_profile=profile)
        print(f"model={profile.model_name} base_url={profile.base_url}")

    result = await run_generation(
        selected,
        chunks_by_id,
        out_path=args.out,
        failures_path=failures_path,
        call_model=call_model,
        validate_card_evidence=_make_db_validator(),
        preserved_cards=preserved,
        order=[str(n.get("name")) for n in inventory.get("nodes") or []],
        resume=args.resume,
        max_attempts=args.max_attempts,
        concurrency=args.concurrency,
        temperature=args.temperature,
        allow_background=args.allow_background,
    )
    print(
        f"done attempted={result['attempted']} cards={result['cards']} "
        f"failures={result['failures']} skipped={result['skipped']} out={result['out']}"
    )
    if result["failures"] or result["skipped"]:
        print(f"failures_out={result['failures_out']}")
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="生成知识图谱事实卡 JSON 草稿（不写 AGE）")
    parser.add_argument("--graph-name", "--graph", dest="graph_name", help="AGE 图名；省略时用 inventory/default")
    parser.add_argument("--inventory", type=Path, default=DEFAULT_INVENTORY)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--failures-out", type=Path, help="失败/跳过清单路径，默认 out 同目录 failures.json")
    parser.add_argument("--limit", type=int, help="最多处理多少个节点")
    parser.add_argument("--node", action="append", default=[], help="只处理指定节点（可重复）")
    parser.add_argument("--tier", choices=CARD_TIERS, help="只处理某一层级")
    parser.add_argument("--resume", action="store_true", help="读取已有输出跳过已完成节点")
    parser.add_argument("--upgrade-existing", action="store_true", help="允许重新生成已有卡节点")
    parser.add_argument("--merge-existing", action="store_true", help="把图中已有事实卡并入输出（保留原内容、补 card_tier）")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--max-attempts", type=int, default=2, help="单节点最多尝试次数（默认 2 = 首次 + 重试 1 次）")
    parser.add_argument("--temperature", type=float, default=0.2)
    parser.add_argument(
        "--allow-background",
        action="store_true",
        help="允许外部/扩展概念使用候选切片中最相关的原句作为背景证据",
    )
    parser.add_argument("--dry-model", action="store_true", help="测试用：不调用模型，仅验证输入/输出管线")
    return parser


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    args = build_parser().parse_args()
    return asyncio.run(async_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
