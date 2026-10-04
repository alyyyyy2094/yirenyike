"""个性化推荐业务规则一致率评估。

本脚本把规则系统输出的「黄金可接受集合」与智教慧学系统的 Top-K 推荐进行对齐，
并计算：

* ``top1_rule_consistency_rate``：Top-1 是否落在 Oracle 可接受集合；
* ``hit_at_3``：Top-3 是否至少命中一个可接受项；
* ``ndcg_at_3``：以可接受集合为二值相关性标签的 NDCG@3；
* ``auc`` / ``average_precision``：当预测文件提供候选项分数时才计算。

输入可以是本项目 ``TGNNInference`` 的结果（``recommendations`` 数组），
也兼容前述项目的 ``rule_based_recommendation`` / ``ai_recommendation``
结构。

最小输入示例（gold.json）：

    {"u001": {"oracle_acceptable": ["q-12", "q-18"]}}

最小输入示例（predictions.json）：

    {"u001": {"recommendations": [
        {"question_id": "q-18", "rrf_score": 0.91},
        {"question_id": "q-12", "rrf_score": 0.84},
        {"question_id": "q-20", "rrf_score": 0.42}
    ]}}

运行：

    python eval/recommendation_rule_consistency.py \
      --gold eval/data/recommendation_gold.json \
      --predictions eval/data/recommendation_predictions.json \
      --output eval/results/recommendation_rule_consistency.json

``--gold`` 和 ``--predictions`` 都可以是「case_id -> record」映射、记录数组，
或包含 ``cases`` / ``records`` 数组的对象。每个 case 至少需要一个非空
Oracle 可接受集合；缺失或空集合会进入 ``invalid_cases``，不会被静默计分。
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any, Iterable


_MISSING = object()


def _first(record: dict[str, Any], keys: Iterable[str], default: Any = None) -> Any:
    """按优先级从字典中取第一个存在且非空的字段。"""

    for key in keys:
        value = record.get(key, _MISSING)
        if value is not _MISSING and value not in (None, ""):
            return value
    return default


def _item_id(value: Any) -> str | None:
    """把 question/knowledge-point/target 的不同表示归一化为字符串 ID。"""

    if value is None:
        return None
    if isinstance(value, dict):
        nested = _first(
            value,
            (
                "item_id",
                "question_id",
                "candidate_id",
                "knowledge_point",
                "kg_node_name",
                "node_name",
                "id",
                "name",
                "target",
            ),
        )
        return _item_id(nested)
    if isinstance(value, (list, tuple, set)):
        return None
    text = str(value).strip()
    return text or None


def _item_ids(value: Any) -> list[str]:
    """提取列表或单值中的 item ID，并保持原顺序去重。"""

    values = value if isinstance(value, (list, tuple, set)) else [value]
    result: list[str] = []
    seen: set[str] = set()
    for candidate in values:
        normalized = _item_id(candidate)
        if normalized and normalized not in seen:
            result.append(normalized)
            seen.add(normalized)
    return result


def _records(payload: Any) -> dict[str, dict[str, Any]]:
    """兼容 datiao 的 ID 映射与常见 cases/records 数组格式。"""

    if isinstance(payload, dict):
        for container_key in ("cases", "records", "samples", "results", "data"):
            container = payload.get(container_key)
            if isinstance(container, list):
                payload = container
                break
        else:
            output: dict[str, dict[str, Any]] = {}
            for key, value in payload.items():
                if isinstance(value, dict):
                    output[str(key)] = value
            return output

    if isinstance(payload, list):
        output = {}
        for index, value in enumerate(payload):
            if not isinstance(value, dict):
                continue
            case_id = _first(value, ("case_id", "user_id", "student_id", "id"), default=index)
            output[str(case_id)] = value
        return output
    raise ValueError("输入 JSON 必须是对象映射或记录数组")


def _target_from_legacy(record: dict[str, Any], branch: str) -> list[str]:
    branch_data = record.get(branch)
    if not isinstance(branch_data, dict):
        return []
    strategic = branch_data.get("strategic_decision")
    if not isinstance(strategic, dict):
        return []
    return _item_ids(strategic.get("target"))


def extract_oracle_acceptable(record: dict[str, Any]) -> list[str]:
    """提取 Oracle 可接受集合，兼容新格式和 datiao 黄金测试集。"""

    explicit = _first(
        record,
        (
            "oracle_acceptable",
            "acceptable_items",
            "acceptable_item_ids",
            "gold_items",
            "gold_item_ids",
            "oracle_items",
        ),
    )
    if explicit is not None:
        values = _item_ids(explicit)
        if values:
            return values

    ranked = _first(record, ("oracle_ranked", "gold_ranked", "relevance_ranking"))
    if ranked is not None:
        values = _item_ids(ranked)
        if values:
            return values

    # 前述项目的“黄金测试集-推荐.json”：规则结果只有一个 target 时，
    # 将其视为单元素 Oracle 集合，仍可计算 Top1/Hit@3/NDCG@3。
    return _target_from_legacy(record, "rule_based_recommendation")


def _recommendation_items(record: dict[str, Any]) -> list[Any]:
    value = _first(record, ("recommendations", "top_k", "system_top_k", "predictions"))
    if isinstance(value, list):
        return value
    if value is not None:
        return [value]

    # 兼容 datiao 的 ai_recommendation.strategic_decision.target。
    legacy = _target_from_legacy(record, "ai_recommendation")
    return legacy


def extract_system_top_k(record: dict[str, Any], k: int) -> list[str]:
    """提取并归一化系统排名前 k 项。"""

    result: list[str] = []
    seen: set[str] = set()
    for item in _recommendation_items(record)[: max(1, k)]:
        normalized = _item_id(item)
        if normalized and normalized not in seen:
            result.append(normalized)
            seen.add(normalized)
    return result


def _candidate_records(record: dict[str, Any]) -> list[dict[str, Any]]:
    """提取带分数的候选列表，用于可选 AUC/AP。"""

    value = _first(record, ("candidates", "ranked_candidates", "scored_candidates"))
    if not isinstance(value, list):
        # recommendations 也允许包含 score/utility/rrf_score。
        value = record.get("recommendations")
    return [item for item in value or [] if isinstance(item, dict)]


def _score(candidate: dict[str, Any]) -> float | None:
    value = _first(
        candidate,
        (
            "score",
            "predicted_score",
            "utility",
            "rrf_score",
            "predicted_correct_probability",
            "probability",
        ),
    )
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _explicit_label(candidate: dict[str, Any]) -> int | None:
    value = _first(candidate, ("label", "relevant", "is_relevant", "ground_truth"))
    if value is None:
        return None
    if isinstance(value, bool):
        return int(value)
    try:
        return int(float(value) > 0)
    except (TypeError, ValueError):
        return None


def _auc(labels_scores: list[tuple[int, float]]) -> float | None:
    positives = [score for label, score in labels_scores if label == 1]
    negatives = [score for label, score in labels_scores if label == 0]
    if not positives or not negatives:
        return None
    wins = 0.0
    for positive in positives:
        for negative in negatives:
            if positive > negative:
                wins += 1.0
            elif positive == negative:
                wins += 0.5
    return wins / (len(positives) * len(negatives))


def _average_precision(labels_scores: list[tuple[int, float]]) -> float | None:
    positives = sum(label for label, _ in labels_scores)
    if positives == 0:
        return None
    ranked = sorted(enumerate(labels_scores), key=lambda pair: (-pair[1][1], pair[0]))
    hit_count = 0
    precision_sum = 0.0
    for rank, (_, (label, _)) in enumerate(ranked, start=1):
        if label:
            hit_count += 1
            precision_sum += hit_count / rank
    return precision_sum / positives


def _optional_auc_ap(record: dict[str, Any], oracle: set[str]) -> tuple[float | None, float | None]:
    pairs: list[tuple[int, float]] = []
    for candidate in _candidate_records(record):
        item = _item_id(candidate)
        score = _score(candidate)
        if item is None or score is None:
            continue
        label = _explicit_label(candidate)
        if label is None:
            label = int(item in oracle)
        pairs.append((label, score))
    return _auc(pairs), _average_precision(pairs)


def _ndcg_at_k(ranked: list[str], oracle: set[str], k: int) -> float:
    observed = ranked[:k]
    dcg = sum((1.0 / math.log2(index + 2)) for index, item in enumerate(observed) if item in oracle)
    ideal_hits = min(k, len(oracle))
    idcg = sum(1.0 / math.log2(index + 2) for index in range(ideal_hits))
    return dcg / idcg if idcg else 0.0


def evaluate(
    gold_payload: Any,
    prediction_payload: Any,
    *,
    k: int = 3,
    source_gold: str | None = None,
    source_predictions: str | None = None,
) -> dict[str, Any]:
    """离线计算三项推荐指标，返回可直接 json.dump 的结果对象。"""

    gold = _records(gold_payload)
    predictions = _records(prediction_payload)
    case_ids = sorted(set(gold) & set(predictions), key=str)
    per_case: list[dict[str, Any]] = []
    invalid_cases: list[dict[str, Any]] = []

    top1_values: list[float] = []
    hit_values: list[float] = []
    ndcg_values: list[float] = []
    auc_values: list[float] = []
    ap_values: list[float] = []

    for case_id in case_ids:
        oracle = set(extract_oracle_acceptable(gold[case_id]))
        ranked = extract_system_top_k(predictions[case_id], k)
        if not oracle:
            invalid_cases.append({"case_id": case_id, "reason": "empty_oracle_acceptable_set"})
            continue
        top1 = float(bool(ranked and ranked[0] in oracle))
        hit3 = float(bool(set(ranked[:k]) & oracle))
        ndcg = _ndcg_at_k(ranked, oracle, k)
        auc, ap = _optional_auc_ap(predictions[case_id], oracle)
        top1_values.append(top1)
        hit_values.append(hit3)
        ndcg_values.append(ndcg)
        if auc is not None:
            auc_values.append(auc)
        if ap is not None:
            ap_values.append(ap)
        per_case.append(
            {
                "case_id": case_id,
                "oracle_acceptable": sorted(oracle),
                "system_top_k": ranked,
                "top1_rule_consistent": bool(top1),
                "hit_at_3": bool(hit3),
                "ndcg_at_3": round(ndcg, 6),
                "auc": round(auc, 6) if auc is not None else None,
                "average_precision": round(ap, 6) if ap is not None else None,
            }
        )

    valid_count = len(per_case)
    summary_metrics = {
        "top1_rule_consistency_rate": round(mean(top1_values), 6) if top1_values else None,
        "hit_at_3": round(mean(hit_values), 6) if hit_values else None,
        "ndcg_at_3": round(mean(ndcg_values), 6) if ndcg_values else None,
        "auc": round(mean(auc_values), 6) if auc_values else None,
        "average_precision": round(mean(ap_values), 6) if ap_values else None,
    }
    return {
        "schema_version": "recommendation-rule-consistency/v1",
        "metric": "个性化推荐业务规则一致率",
        "data_status": "measured",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "configuration": {
            "top_k": k,
            "oracle": "规则引擎给出的可接受推荐集合",
            "top1_rule_consistency": "1[system_top_1 ∈ oracle_acceptable]",
            "hit_at_3": "1[system_top_3 ∩ oracle_acceptable ≠ ∅]",
            "ndcg_at_3": "binary relevance against oracle_acceptable",
            "auc_ap": "仅对提供候选 score 的 case 计算；无 score 时为 null",
        },
        "sources": {
            "gold_file": source_gold,
            "prediction_file": source_predictions,
            "reference_module": "datiao2025/初赛/程序运行包/eval/src/eval_re/compare_recommendations.py",
            "project_implementation": "ai/app/engines/gnn/inference.py::TGNNInference.rank_snapshot",
        },
        "summary": {
            "case_count_intersection": len(case_ids),
            "valid_case_count": valid_count,
            "invalid_case_count": len(invalid_cases),
            "missing_in_predictions": sorted(set(gold) - set(predictions), key=str),
            "missing_in_gold": sorted(set(predictions) - set(gold), key=str),
            "top1_consistent_cases": int(sum(top1_values)),
            "hit_at_3_cases": int(sum(hit_values)),
            "metrics": summary_metrics,
        },
        "per_case": per_case,
        "invalid_cases": invalid_cases,
    }


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def main() -> int:
    parser = argparse.ArgumentParser(description="评估个性化推荐业务规则一致率")
    parser.add_argument("--gold", required=True, type=Path, help="Oracle/黄金评估集 JSON")
    parser.add_argument("--predictions", required=True, type=Path, help="系统推荐结果 JSON")
    parser.add_argument("--output", required=True, type=Path, help="评估结果输出 JSON")
    parser.add_argument("--top-k", type=int, default=3, help="截取系统排名前 K 项，默认 3")
    args = parser.parse_args()
    if args.top_k < 1:
        parser.error("--top-k 必须大于 0")
    result = evaluate(
        _load_json(args.gold),
        _load_json(args.predictions),
        k=args.top_k,
        source_gold=str(args.gold),
        source_predictions=str(args.predictions),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    metrics = result["summary"]["metrics"]
    print(json.dumps({"output": str(args.output), "metrics": metrics}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
