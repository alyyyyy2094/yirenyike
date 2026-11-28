"""正式活动基于已核验资源生成公开算例和可引用的阅读位置。"""

from hashlib import sha256
import json
import re

from app.services.learning_example_algorithms import quick_partition_trace
from app.services.learning_goal_focus import METHOD_NAMES
from app.services.learning_method_support import support_for
from app.services.learning_method_visuals import build_visualization
from app.services.learning_reading_examples import FOCUS_EXAMPLES, METHOD_EXAMPLES, SECTION_EXAMPLES
from app.services.learning_reference_search import search_references


def reading_body(run, resource) -> str:
    body = resource.content["body"]
    if (run.planning_input or {}).get("general_method") == "quick_partition":
        # 正文展示裁去冒泡排序的残句，资源版本仍按任务绑定时的原摘录验证。
        start = body.find("**快速排序**")
        if start >= 0:
            return body[start:]
    return body


def reading_guide(run, resource) -> dict:
    """示例沿用任务方法和教材小节，补充教材按自身小节展示。"""
    planning = run.planning_input or {}
    target = planning.get("target") or {}
    source = resource.content.get("source") or {}
    anchor = source.get("anchor") or {}
    section = (anchor.get("section_name") or target.get("section_name") or resource.title).split(maxsplit=1)[0]
    primary = anchor.get("role", "primary") == "primary"
    method = planning.get("general_method") if primary else None
    focus_id = (planning.get("goal_capability") or {}).get("capability_id") if primary else None
    guide = {"title": "", "intro": "", "steps": [], "paragraphs": []}
    if method == "quick_partition":
        prediction_steps = quick_partition_trace([6, 4, 8, 6, 9], detailed=True)
        stop = next(index for index, step in enumerate(prediction_steps) if step["label"] == "右指针停位")
        guide.update(
            title="看一趟划分如何完成",
            intro="一趟让枢轴归位。左侧都不大于它，右侧都不小于它，两侧内部仍可能乱序。",
            example={"algorithm": "quick_partition", "data": {
                "steps": quick_partition_trace([5, 3, 8, 4, 7], detailed=True),
            }},
            prediction={
                "question": "换成 [6, 4, 8, 6, 9]，保存首元素 6 后，high 第一次停在哪个下标？",
                "options": ["1", "3", "4"], "correct": str(prediction_steps[stop]["high"]),
                "explanation": "从下标 4 开始。9、6、8 都不小于 6，继续向左，直到下标 1 的 4。",
                "example": {"algorithm": "quick_partition", "data": {"steps": prediction_steps[:stop + 1]}},
            },
        )
    elif method and support_for(method):
        visual = build_visualization(method)
        guide.update(title=visual["label"], intro=visual["description"], method_visual=visual)
    else:
        example = (METHOD_EXAMPLES.get(method) if method else
                   FOCUS_EXAMPLES.get(focus_id) or SECTION_EXAMPLES.get(section))
        if example:
            title, intro, steps = example
            guide.update(title=title, intro=intro, steps=[{"body": body} for body in steps])
        elif method:
            guide["title"] = METHOD_NAMES.get(method, method)

    paragraphs = []
    for part in re.split(r"\n\s*\n", reading_body(run, resource)):
        part = part.strip()
        if not part or re.fullmatch(r"#+\s*[^\n]+", part):
            continue
        paragraphs.append({"body": part[:1400]})
    guide["paragraphs"] = paragraphs
    payload = json.dumps(guide, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    stamp = sha256(f"{resource.version}\n{payload}".encode()).hexdigest()[:20]
    for name in ("steps", "paragraphs"):
        for index, item in enumerate(guide[name]):
            item["id"] = f"{stamp}:{name}:{index}"
    if data := guide.get("example"):
        for index, step in enumerate(data["data"]["steps"]):
            step["focus_id"] = f"{stamp}:example:{index}"
    if visual := guide.get("method_visual"):
        guide["method_focus_ids"] = [f"{stamp}:method:{index}" for index, _ in enumerate(visual["steps"])]
    # 外部链接随目录更新，教材和演示的已有定位标识仍按原版本解析。
    if re.fullmatch(r"\d{1,2}\.\d{1,2}", section):
        section_name = anchor.get("section_name") or target.get("section_name") or resource.title
        topic = METHOD_NAMES.get(method) or section_name
        guide["reference_query"] = {"topic": topic, "section": section}
        guide["references"] = search_references(topic, section)["sources"][:3]
    return guide


def reading_focus(guide: dict, focus_id: str) -> tuple[str, str] | None:
    """只解析当前教材响应签发的定位标识。"""
    for index, paragraph in enumerate(guide["paragraphs"], 1):
        if paragraph["id"] == focus_id:
            return f"教材第 {index} 段", paragraph["body"]
    for index, step in enumerate(guide["steps"], 1):
        if step["id"] == focus_id:
            return f"{guide['title']} · 第 {index} 步", f"{guide['intro']}\n{step['body']}"
    for step in (guide.get("example") or {}).get("data", {}).get("steps", []):
        if step["focus_id"] == focus_id:
            array = ["空位" if index == step["hole"] else str(value) for index, value in enumerate(step["array"])]
            return step["label"], (
                f"{step['text']} 当前数组 [{', '.join(array)}]（下标从 0 起）。"
                f"枢轴={step['pivot']}，low={step['low']}，high={step['high']}。"
                "挖坑法中 high 跳过大于或等于枢轴的值，low 跳过小于或等于枢轴的值。"
            )
    if focus_id in guide.get("method_focus_ids", []):
        index = guide["method_focus_ids"].index(focus_id)
        visual = guide["method_visual"]
        state = {key: value for key, value in visual["steps"][index].items() if key != "diagram"}
        return f"{guide['title']} · 第 {index + 1} 步", (
            f"{visual['description']}\n{json.dumps(state, ensure_ascii=False)[:1200]}"
        )
    return None


def repair_reading_focus(guide: dict, method: str, skill: str, point: str = "") -> str | None:
    """按已核对的操作找相符的教材段落或演示。没有可靠映射时回看整节。"""
    quick_labels = {"high_stop": "右指针停位", "left_fill": "写回左侧", "pivot_index": "枢轴归位"}
    for step in (guide.get("example") or {}).get("data", {}).get("steps", []):
        if method == "quick_partition" and step.get("label") == quick_labels.get(skill):
            return step["focus_id"]

    terms = {
        "discovery": ("入队时标记", "首次发现"), "queue": ("队尾", "先进先出"),
        "circular_count": ("count", "元素个数"), "circular_index": ("取模", "回绕"),
        "kmp_index": ("next[1]", "下标从 1"), "kmp_border": ("真前后缀", "最长相等"),
        "tree_order": ("左根右", "根左右", "左右根"), "tree_trace": ("空子树", "回到父"),
        "huffman_edges": ("左边记 0", "右边记 1"), "huffman_leaf": ("叶子", "叶结点"),
        "bracket_close": ("栈空", "右括号多余"), "bracket_end": ("栈非空", "栈中还有"),
    }.get(point)
    if not terms:
        terms = {
            "hash_probe": ("回绕", "取模", "线性探测"), "circular_queue": ("回绕", "取模"),
            "kmp_next": ("前后缀", "next"), "tree_order": ("遍历", "访问"),
            "floyd": ("松弛", "中间点"), "prim": ("最小边", "未选集合"),
        }.get(method, ())
        if method == "circular_queue" and skill in ("front", "rear", "count"):
            terms = (skill,)
        if method == "kmp_next" and skill == "offset":
            terms = ("next[1]", "下标从 1")
        if method == "hash_probe" and skill == "collisions":
            terms = ("冲突次数", "记一次冲突")
    if not terms:
        return None
    visual_ids = guide.get("method_focus_ids") or []
    visual_steps = (guide.get("method_visual") or {}).get("steps") or []
    anchors = [(focus, " ".join(str(step.get(key, "")) for key in ("title", "label", "text", "description")))
               for focus, step in zip(visual_ids, visual_steps)]
    anchors.extend((item["id"], item["body"]) for name in ("steps", "paragraphs") for item in guide.get(name, []))
    return next((focus for term in terms for focus, body in anchors if term.casefold() in body.casefold()), None)


def quick_reading_answer(focus: dict, question: str) -> str | None:
    if ":example:" not in focus["focus_id"]:
        return None
    phrase = re.sub(r"[\s？?。！!]", "", question)
    if phrase in {"为什么", "为什么停这里", "为什么停在这里", "为什么停下", "这里为什么停下",
                  "为什么跳过它", "为什么是这一步", "这里为什么这样"}:
        return focus["excerpt"]
    if phrase in {"那相等呢", "相等呢", "等于枢轴呢", "那等于5呢", "等于5呢"}:
        return ("等于枢轴时继续扫描。high 在右侧跳过大于或等于枢轴的值，"
                "low 在左侧跳过小于或等于枢轴的值。两指针相遇时放回保存的枢轴。")
    return None
