"""快排首次划分的两项独立证据与隔日复验。"""
from dataclasses import replace
from random import Random

from app.services.learning_example_algorithms import quick_partition_trace
from app.services.learning_verification_rules import _optionize, _sig, instance_content


METHOD = "quick_partition"
FORMS = {"partition": "完整推演一次划分", "bounds": "相等元素的扫描停位"}
_REASON = "当前位置的值小于枢轴"
_OTHER_REASONS = ("当前位置的值等于枢轴", "当前位置的值大于枢轴")


def boundary_instance(base):
    """用同一教材口径生成含相等元素的题，右扫至少越过一个等值。"""
    original = base.source["instance"]
    values = list(original["values"])
    pivot = values[0]
    if min(values[1:-1]) >= pivot:
        pivot = max(values[1:-1])
        index = values.index(pivot)
        values[0], values[index] = values[index], values[0]
    values[-1] = pivot
    trace = quick_partition_trace(values)
    high = trace[0]["high"]
    facts = {**original, "values": values, "pivot": pivot, "result": trace[-1]["array"]}
    signature = _sig({"rule": base.rule_id, "instance": facts})
    question = (f"用首元素作枢轴，按教材挖坑法对 {values} 做一趟划分（下标从 0 开始）。"
                "从右往左首次扫描时，high 第一次停在哪个下标？为什么停？")
    explanation = (
        f"从最右边开始，等于枢轴 {pivot} 时继续左移。"
        f"在下标 {high} 遇到 {values[high]} < {pivot}，因此首次停在下标 {high}。"
    )
    correct = f"下标 {high}，{_REASON}"
    distractors = [f"下标 {len(values) - 1}，{_OTHER_REASONS[0]}",
                   f"下标 {high}，{_OTHER_REASONS[1]}",
                   f"下标 {high - 1}，{_REASON}"]
    options, answer = _optionize(correct, distractors, Random(signature))
    return replace(base, source={**base.source, "instance": facts}, signature=signature,
                   description=question, options=options, answer=answer, explanation=explanation,
                   hint="回忆在 high 左移时，什么大小关系才满足停位条件。")


def verification_content(instance, form):
    content = instance_content(instance)
    values = instance.source["instance"]["values"]
    trace = quick_partition_trace(values)
    info = {"form": form, "values": values, "label": FORMS[form]}
    if form == "partition":
        final = trace[-1]
        labels = [f"划分后下标 {index} 的值" for index in range(len(values))]
        labels.append("枢轴归位下标")
        answers = [*final["array"], final["pivot_position"]]
        instructions = ("以首元素作为枢轴，按教材挖坑法做第一次划分。"
                        "请填写划分后每个下标处的值和枢轴归位下标。下标从 0 开始。")
        explanation = "\n\n".join(step["text"] for step in trace)
    else:
        rng = Random(instance.signature)
        reasons = [_REASON, *_OTHER_REASONS]
        rng.shuffle(reasons)
        options = {str(index): reason for index, reason in enumerate(reasons, 1)}
        info["reasons"] = options
        labels = ["首次停位下标", "停位依据"]
        answers = [trace[0]["high"], next(key for key, value in options.items() if value == _REASON)]
        instructions = "以首元素作为枢轴，按教材挖坑法划分。填写 high 第一次停下的下标，并选择停下的原因。"
        explanation = instance.explanation
    info["instructions"] = instructions
    content.update(
        question_description=f"初始数组 {values}。{instructions}",
        question_explanation=explanation, question_type="Fill_blanks", question_options={},
        field_input="integer", answer_fields=labels, question_answer=",".join(map(str, answers)),
        quick_partition_verification=info,
    )
    return content


def review_after_miss(content, answer):
    verification = content["quick_partition_verification"]
    expected = content["question_answer"].split(",")
    submitted = (answer or "").split(",")
    difference = next((index for index, (actual, target) in enumerate(zip(submitted, expected))
                       if actual != target), 0)
    if verification["form"] == "partition":
        if difference == len(expected) - 1:
            question = "如果此时 low 和 high 都停在下标 2，保存的枢轴应该写到哪里？"
            tip = "左右指针相遇时，那个位置就是最后的空位。"
            correct, distractor = "下标 2", "原来的下标 0"
        else:
            question = "在 [4, 2, 7, 1, 6] 第一次划分时，high 停在值 1 后，先把 1 写到哪个下标？"
            tip = "保存首元素后，下标 0 是最初的空位，1 应先写到这里。"
            correct, distractor = "下标 0", "下标 3"
    else:
        question = "对 [5, 8, 3, 6, 5] 做同一种划分，high 从右向左第一次在哪里停？"
        tip = "先越过与枢轴相等的 5，再越过较大的 6，遇到下标 2 的 3 才停。"
        correct, distractor = "下标 2", "下标 4"
    return {
        "missing": content["answer_fields"][difference],
        "practice": {"question": question, "options": sorted((correct, distractor)),
                     "correct": correct, "explanation": tip},
    }
