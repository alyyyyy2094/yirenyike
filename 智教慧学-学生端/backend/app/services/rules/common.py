"""小节规则公共工具：确定性取样、干扰项与题面构造。"""
from __future__ import annotations

import hashlib
import random

from app.services.learning_verification_rules import VerificationInstance, _optionize, _sig


def _index(seed: str, size: int) -> int:
    if size <= 0:
        return 0
    return int(hashlib.sha256(seed.encode("utf-8")).hexdigest(), 16) % size


def _seed_variant(seed: str, size: int = 2) -> int:
    """优先用生成器种子末尾的序号轮流选择问法，避免同批变式全落一种形状。

    非 `...:<序号>` 形式的种子仍回退到稳定哈希，保证可复现。
    """
    if size <= 0:
        return 0
    try:
        return int(seed.rsplit(":", 1)[-1]) % size
    except (TypeError, ValueError):
        return _index(seed, size)


def _seq(values) -> str:
    return " ".join(str(value) for value in values)


def _distinct(correct, candidates, count=3) -> list[str]:
    """从候选干扰项中取 count 个与正确答案不同的文本。"""
    result: list[str] = []
    correct_text = str(correct)
    for value in candidates:
        text = str(value)
        if text != correct_text and text not in result:
            result.append(text)
        if len(result) >= count:
            break
    fill = [str(index) for index in range(0, 60)]
    while len(result) < count:
        for value in fill:
            if value != correct_text and value not in result:
                result.append(value)
                break
    return result


def _make(rule_id: str, capability_id: str, question: str, correct, distractors,
          explanation: str, hint: str, instance: dict, difficulty: int = 2,
          seed: str = "") -> VerificationInstance:
    rng = random.Random(f"{rule_id}:{seed}:options")
    options, answer = _optionize(str(correct), [str(item) for item in distractors], rng)
    signature = _sig({"rule": rule_id, "instance": instance})
    return VerificationInstance(
        rule_id=rule_id,
        rule_version="v1",
        capability_id=capability_id,
        signature=signature,
        description=question,
        options=options,
        answer=answer,
        explanation=explanation,
        hint=hint,
        difficulty=difficulty,
        source={
            "kind": "verified_variant",
            "rule_id": rule_id,
            "rule_version": "v1",
            "instance": instance,
        },
    )


def _concept(seed: str, capability_id: str, rule_id: str, topic: str,
             facts: list[tuple[str, bool]], difficulty: int = 2, method: str = "") -> VerificationInstance:
    """审核事实卡：随机问“正确/错误”的一项，其余三项取相反真假值。"""
    rng = random.Random(f"{rule_id}:{seed}:concept")
    ask_correct = rng.random() < 0.5
    target_pool = [item for item in facts if item[1] == ask_correct]
    other_pool = [item for item in facts if item[1] != ask_correct]
    if not target_pool or len(other_pool) < 3:
        raise ValueError(f"{rule_id} 事实卡真假项不足")
    target = target_pool[_index(seed, len(target_pool))][0]
    rng.shuffle(other_pool)
    distractors = _distinct(target, [text for text, _ in other_pool], 3)
    question = f"以下关于{topic}的说法中，{'正确' if ask_correct else '错误'}的是（ ）。"
    instance = {"topic": topic, "ask": "correct" if ask_correct else "wrong", "target": target}
    if method:
        instance["method"] = method
    return _make(
        rule_id, capability_id, question, target, distractors,
        f"教材口径：{target}",
        "回到教材定义逐项判断，注意绝对化表述。",
        instance,
        difficulty, seed,
    )
