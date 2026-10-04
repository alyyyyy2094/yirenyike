"""GraphRAG 黄金证据命中质量离线评估。

最小输入示例（两个文件均可使用 ``samples``、``data``、``items`` 或直接使用
列表；也兼容旧评测中以样本 ID 为 key 的字典）：

黄金集::

    {"samples": [{"id": "q-001", "query": "什么是哈希冲突？",
      "gold_evidence": [{"evidence_id": "kb-42", "text": "..."}]}]}

系统输出::

    {"samples": [{"id": "q-001", "retrieved": [
      {"evidence_id": "kb-42", "text": "...", "score": 0.93}]}]}

推荐运行方式：

    python eval/graphrag_evidence_eval.py \
      --gold data/graphrag_gold_dbx.json \
      --predictions data/graphrag_predictions_dbx.json \
      --output eval/results/graphrag_evidence_eval.json

没有输入文件时，脚本会给出清晰提示并返回非零状态。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


DEFAULT_GOLD = Path(__file__).resolve().parent / "data" / "graphrag_gold.json"
DEFAULT_PRED = Path(__file__).resolve().parent / "data" / "graphrag_predictions.json"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "results" / "graphrag_evidence.json"


def _json_load(path: Path) -> Any:
    """读取 UTF-8 JSON，并把常见错误转成可操作的提示。"""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"找不到输入文件：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 格式错误：{path}（第 {exc.lineno} 行，第 {exc.colno} 列）") from exc


def _records(payload: Any) -> list[dict[str, Any]]:
    """将新旧评估文件形态规整成记录列表。"""
    if isinstance(payload, list):
        raw = payload
    elif isinstance(payload, dict):
        raw = None
        for key in ("samples", "data", "items", "records", "results"):
            if isinstance(payload.get(key), list):
                raw = payload[key]
                break
        if raw is None:
            # 兼容 datiao 评估模块的 {"用户/题号": {...}} 结构。
            raw = []
            for key, value in payload.items():
                if isinstance(value, dict):
                    item = dict(value)
                    item.setdefault("id", str(key))
                    raw.append(item)
    else:
        raw = []

    result: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict):
            result.append(dict(item))
        elif isinstance(item, str):
            result.append({"text": item})
    return result


def _sample_id(item: dict[str, Any], index: int) -> str:
    for key in ("id", "sample_id", "query_id", "question_id", "题号", "编号"):
        value = item.get(key)
        if value not in (None, ""):
            return str(value)
    return f"sample-{index + 1:03d}"


def _text(item: Any) -> str:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("text", "content", "snippet", "原文片段", "document_text", "source_text"):
            value = item.get(key)
            if value not in (None, ""):
                return str(value)
    return ""


def _evidence_id(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in ("evidence_id", "chunk_id", "source_id", "node_id", "document_id", "id", "证据编号"):
            value = item.get(key)
            if value not in (None, ""):
                return str(value).strip()
    return ""


def _evidence_list(item: dict[str, Any], *, gold: bool) -> list[dict[str, Any]]:
    keys = (
        ("gold_evidence", "gold_sources", "relevant_evidence", "reference_evidence", "retrieval_targets", "evidence")
        if gold
        else ("retrieved", "retrieved_evidence", "contexts", "sources", "citations", "top_k", "evidence")
    )
    value: Any = None
    for key in keys:
        if isinstance(item.get(key), (list, tuple, dict)):
            value = item[key]
            break
    if value is None:
        ids_key = "gold_evidence_ids" if gold else "retrieved_ids"
        value = item.get(ids_key, [])
    if isinstance(value, dict):
        # 一个证据对象本身，或 {evidence_id: snippet} 的快捷映射。
        object_keys = {"evidence_id", "chunk_id", "source_id", "node_id", "document_id", "id", "text", "content", "snippet"}
        if object_keys.intersection(value):
            value = [value]
        else:
            value = [{"evidence_id": key, "text": item} for key, item in value.items()]
    if not isinstance(value, (list, tuple)):
        value = [value] if value not in (None, "") else []

    result: list[dict[str, Any]] = []
    for position, raw in enumerate(value, start=1):
        if isinstance(raw, dict):
            evidence = dict(raw)
        else:
            evidence = {"text": str(raw)}
        evidence.setdefault("rank", position)
        evidence["evidence_id"] = _evidence_id(evidence)
        evidence["text"] = _text(evidence)
        result.append(evidence)
    return result


def _normal_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").lower()
    # 与知识库片段比较时忽略空白和常见标点，保留中文字符、英文单词和数字。
    return "".join(re.findall(r"[\u4e00-\u9fff]|[a-z0-9_]+", value))


def _tokens(value: str) -> list[str]:
    value = unicodedata.normalize("NFKC", value or "").lower()
    return re.findall(r"[\u4e00-\u9fff]|[a-z0-9_]+", value)


def _text_similarity(left: str, right: str) -> float:
    a = _normal_text(left)
    b = _normal_text(right)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    left_tokens, right_tokens = _tokens(left), _tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    overlap = len(set(left_tokens) & set(right_tokens))
    if overlap == 0:
        return 0.0
    precision = overlap / len(set(left_tokens))
    recall = overlap / len(set(right_tokens))
    return 2 * precision * recall / (precision + recall)


def _match(predicted: dict[str, Any], gold: dict[str, Any], span_threshold: float) -> tuple[bool, float, str, bool]:
    predicted_id = predicted.get("evidence_id", "").strip().lower()
    gold_id = gold.get("evidence_id", "").strip().lower()
    similarity = _text_similarity(predicted.get("text", ""), gold.get("text", ""))
    if predicted_id and gold_id and predicted_id == gold_id:
        # ID 命中代表知识库实体一致；若同时返回了片段，另外记录片段相似度。
        span_valid = not predicted.get("text") or not gold.get("text") or similarity >= span_threshold
        return True, similarity, "id", span_valid
    if similarity >= span_threshold:
        return True, similarity, "span", True
    return False, similarity, "none", False


def evaluate(gold_payload: Any, prediction_payload: Any, *, top_k: int = 5, span_threshold: float = 0.8) -> dict[str, Any]:
    """计算 Precision@k 与 Recall@k；逐条明细保留证据对齐审计信息。"""
    gold_items = _records(gold_payload)
    prediction_items = _records(prediction_payload)
    pred_by_id = {_sample_id(item, index): item for index, item in enumerate(prediction_items)}

    per_sample: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    for index, gold_item in enumerate(gold_items):
        sample_id = _sample_id(gold_item, index)
        prediction = pred_by_id.get(sample_id, {})
        gold_evidence = _evidence_list(gold_item, gold=True)
        retrieved = _evidence_list(prediction, gold=False)[:top_k]
        if not gold_evidence:
            skipped.append({"sample_id": sample_id, "reason": "黄金集缺少 gold_evidence"})
            continue

        matched_pred: list[dict[str, Any]] = []
        matched_gold: list[dict[str, Any]] = []
        match_details: list[dict[str, Any]] = []
        for pred_rank, pred in enumerate(retrieved, start=1):
            candidates = [(_match(pred, gold, span_threshold), gold) for gold in gold_evidence]
            # Prefer an exact evidence ID over a merely similar span.  Adjacent
            # chunks often share long prefixes, so using similarity alone can
            # incorrectly assign several predictions to the same gold chunk.
            (is_match, similarity, match_type, span_valid), best_gold = (
                max(
                    candidates,
                    key=lambda pair: (pair[0][2] == "id", pair[0][1]),
                )
                if candidates
                else ((False, 0.0, "none", False), {})
            )
            if is_match:
                matched_pred.append(pred)
                if best_gold not in matched_gold:
                    matched_gold.append(best_gold)
            match_details.append({
                "rank": pred_rank,
                "evidence_id": pred.get("evidence_id", ""),
                "matched": is_match,
                "match_type": match_type,
                "span_similarity": round(similarity, 4),
                "span_match": span_valid,
            })

        hit_count = len(matched_pred)
        precision = hit_count / len(retrieved) if retrieved else 0.0
        recall = len(matched_gold) / len(gold_evidence) if gold_evidence else 0.0
        first_rank = next((detail["rank"] for detail in match_details if detail["matched"]), None)
        sample_metrics = {
            f"precision_at_{top_k}": round(precision, 6),
            f"recall_at_{top_k}": round(recall, 6),
        }
        per_sample.append({
            "sample_id": sample_id,
            "query": gold_item.get("query", gold_item.get("question", "")),
            "gold_evidence": gold_evidence,
            "retrieved_evidence_at_k": retrieved,
            "gold_evidence_ids": [entry.get("evidence_id", "") for entry in gold_evidence],
            "retrieved_evidence_ids_at_k": [entry.get("evidence_id", "") for entry in retrieved],
            "first_relevant_rank": first_rank,
            "metrics": sample_metrics,
            "match_details": match_details,
            "status": "ok" if prediction else "missing_prediction",
        })

    metric_names = [f"precision_at_{top_k}", f"recall_at_{top_k}"]
    summary = {name: round(sum(row["metrics"][name] for row in per_sample) / len(per_sample), 6) if per_sample else 0.0 for name in metric_names}
    return {
        "eval_name": "GraphRAG 黄金证据命中质量",
        "metric_definition": {
            "precision_at_k": "单题 Top-k 返回片段中命中黄金证据的比例",
            "recall_at_k": "单题黄金证据片段中被 Top-k 命中的比例；分母是该题自己的黄金片段数",
            "aggregation": "对各题 precision@k 与 recall@k 做宏平均",
            "span_match_threshold": span_threshold,
        },
        "run": {
            "status": "computed",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "top_k": top_k,
            "implementation_reference": [
                "ai/app/engines/graphrag/retriever.py::GraphRetriever.retrieve",
                "ai/app/engines/graphrag/generator.py::RAGGenerator.generate",
            ],
        },
        "dataset": {
            "gold_samples": len(gold_items),
            "prediction_samples": len(prediction_items),
            "evaluated_samples": len(per_sample),
            "skipped_samples": len(skipped),
        },
        "summary": summary,
        "per_sample": per_sample,
        "skipped": skipped,
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="离线计算 GraphRAG 黄金证据命中质量")
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD, help="黄金集 JSON 路径")
    parser.add_argument("--predictions", "--pred", dest="predictions", type=Path, default=DEFAULT_PRED, help="系统检索结果 JSON 路径")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="评估结果 JSON 路径")
    parser.add_argument("--top-k", type=int, default=5, help="截取前 k 个检索结果，默认 5")
    parser.add_argument("--span-threshold", type=float, default=0.8, help="原文片段 token-F1 匹配阈值，默认 0.8")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.top_k <= 0:
        parser.error("--top-k 必须为正整数")
    if not 0 <= args.span_threshold <= 1:
        parser.error("--span-threshold 必须位于 [0, 1]")

    try:
        if not args.gold.exists() or not args.predictions.exists():
            missing = [str(path) for path in (args.gold, args.predictions) if not path.exists()]
            print("未找到评估输入文件：" + ", ".join(missing), file=sys.stderr)
            print("请提供 --gold 与 --predictions。", file=sys.stderr)
            return 2
        result = evaluate(_json_load(args.gold), _json_load(args.predictions), top_k=args.top_k, span_threshold=args.span_threshold)
        _write_json(args.output, result)
    except (OSError, ValueError, FileNotFoundError) as exc:
        print(f"评估失败：{exc}", file=sys.stderr)
        return 1

    summary = result["summary"]
    k = result["run"]["top_k"]
    precision_key = f"precision_at_{k}"
    recall_key = f"recall_at_{k}"
    print(f"评估结果已写入：{args.output}")
    print(f"Precision@{k}: {summary[precision_key]:.4f}")
    print(f"Recall@{k}: {summary[recall_key]:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
