"""答案校验闸（L0 结构自洽 + L1 可复算自检 + L2 大模型盲测）。

设计（docs/plans 无独立立项，随 STATUS 记录）：
- **单一实现**：入库前校验（卷题确认 / AI 出题 warnings）与后置体检（audit 脚本）共用本模块，
  禁止第二套答案判定逻辑（与红线 6 的同类纪律）。
- **只报告不自动改、不静默拦截**：输出分级问题清单，人工是最终裁决。
- **L2 盲测**：大模型独立作答时**不得告知库内答案**（否则被锚定，校验失效）。

三层：
- L0（确定性、普适）：答案键与选项一致性、判断题布尔、填空空数/空段、选项内容重复。
- L1（确定性、白名单）：对可独立复算的题（卡特兰数、n0=n2+1、完全二叉树高度、哈夫曼结点数/WPL、
  先序+中序→后序、循环队列元素数、顺序表删除移动数、KMP next 数组）复算并与库内答案比对。
- L2（概率性、普适）：把题干+选项交给大模型独立作答，与库内答案不一致 → 存疑。

不处理：需要领域推理且无法确定性复算的题（多数概念题），只能靠 L2 兜底 + 人工复核。
"""
from __future__ import annotations

import heapq
import math
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

# 题型家族归一（对齐判分白名单，判分服务 OBJECTIVE/FILL/QA_TYPES 同口径）
OBJECTIVE_TYPES = {"single_choice", "multiple_choice", "choice", "T_or_F", "true_false"}
CHOICE_TYPES = {"single_choice", "multiple_choice", "choice"}
FILL_TYPES = {"Fill_blanks", "fill_Blanks", "fill_blanks"}
QA_TYPES = {"Q_A", "q_a"}


@dataclass
class VerifyIssue:
    """单条校验问题。level=L0/L1/L2；severity=error（确定错）/suspect（存疑）/info（提示）。"""

    level: str
    severity: str
    code: str
    message: str


@dataclass
class VerifyResult:
    question_id: int | None
    verdict: str  # ok / suspect / error
    issues: list[VerifyIssue] = field(default_factory=list)


# ── 归一化工具 ────────────────────────────────────────────────────────────

def _to_half(value: str) -> str:
    """全角 ASCII → 半角；不动上标等有意义符号。"""
    return "".join(chr(ord(c) - 0xFEE0) if 0xFF01 <= ord(c) <= 0xFF5E else c for c in str(value or ""))


def _norm(value: str) -> str:
    """比较用归一：全角→半角、去全部空白、统一大小写。"""
    return re.sub(r"\s+", "", _to_half(value)).casefold()


def option_items(options) -> list[tuple[str, str]]:
    """把选项统一成 [(字母, 文本)]：dict 直接取键；list 剥离 "A. xxx" 前缀（须带分隔符）。"""
    if isinstance(options, dict):
        return [(str(k).strip().upper(), str(v).strip()) for k, v in options.items()]
    if isinstance(options, list):
        items: list[tuple[str, str]] = []
        for index, raw in enumerate(options):
            text = str(raw).strip()
            m = re.match(r"^([A-Za-z])\s*[\.、\)）]\s*(.+)$", text)
            if m and m.group(2).strip():
                items.append((m.group(1).upper(), m.group(2).strip()))
            else:
                items.append((chr(65 + index), text))
        return items
    return []


def answer_letters(answer: str | None) -> list[str]:
    return [c.upper() for c in str(answer or "") if c.isalpha()]


def _effective_answer_text(question_type: str, options, answer: str | None) -> str:
    """库内答案的"内容形态"：选择题取选项文本，其余取答案本身。"""
    if question_type in CHOICE_TYPES:
        by_key = dict(option_items(options))
        return ",".join(by_key.get(letter, letter) for letter in answer_letters(answer))
    return str(answer or "")


# ── L0：结构 / 自洽 ──────────────────────────────────────────────────────

def verify_structure(question_type: str, description: str, options, answer: str | None) -> list[VerifyIssue]:
    issues: list[VerifyIssue] = []
    ans = str(answer or "").strip()

    if question_type in CHOICE_TYPES:
        items = option_items(options)
        if not items:
            issues.append(VerifyIssue("L0", "error", "no_options", "选择题缺少选项"))
            return issues
        letters = answer_letters(ans)
        if not letters:
            issues.append(VerifyIssue("L0", "error", "empty_answer", "选择题答案为空"))
        keys = {k for k, _ in items}
        bad = [letter for letter in letters if letter not in keys]
        if bad:
            issues.append(VerifyIssue("L0", "error", "answer_not_in_options",
                                      f"答案字母 {''.join(bad)} 不在选项 {sorted(keys)} 内"))
        if len(set(letters)) != len(letters):
            issues.append(VerifyIssue("L0", "error", "dup_answer_letter", f"答案字母重复：{ans}"))
        texts = [_norm(t) for _, t in items]
        dups = sorted({t for t in texts if texts.count(t) > 1})
        if dups:
            issues.append(VerifyIssue("L0", "suspect", "dup_option_text", f"存在内容重复的选项：{dups}"))

    elif question_type == "true_false":
        if _norm(ans) not in {"true", "false", "t", "f", "正确", "错误", "√", "×"}:
            issues.append(VerifyIssue("L0", "error", "bad_bool_answer", f"判断题答案非布尔：{ans!r}"))

    elif question_type in FILL_TYPES:
        if not ans:
            issues.append(VerifyIssue("L0", "error", "empty_answer", "填空答案为空"))
        segments = ans.split(",")
        if any(not s.strip() for s in segments):
            issues.append(VerifyIssue("L0", "error", "empty_blank", f"填空标准答案含空项：{ans!r}"))

    elif question_type in QA_TYPES:
        if not ans:
            issues.append(VerifyIssue("L0", "error", "empty_answer", "简答参考答案为空"))

    return issues


# ── L1：可复算自检（白名单）──────────────────────────────────────────────

@dataclass
class Recompute:
    rule: str
    value: str


def _catalan(n: int) -> int:
    return math.comb(2 * n, n) // (n + 1)


def huffman_wpl(weights: list[int]) -> int:
    heap = list(weights)
    heapq.heapify(heap)
    total = 0
    while len(heap) > 1:
        a = heapq.heappop(heap)
        b = heapq.heappop(heap)
        total += a + b
        heapq.heappush(heap, a + b)
    return total


def postorder_from_pre_in(pre: str, inorder: str) -> str:
    if not pre:
        return ""
    root = pre[0]
    idx = inorder.index(root)
    return (postorder_from_pre_in(pre[1:1 + idx], inorder[:idx])
            + postorder_from_pre_in(pre[1 + idx:], inorder[idx + 1:]) + root)


def kmp_next(pattern: str) -> list[int]:
    """严蔚敏口径的 next 数组（下标从 1 起，next[1]=0）。"""
    m = len(pattern)
    nxt = [0] * (m + 1)
    if m == 0:
        return []
    nxt[1] = 0
    j, k = 1, 0
    while j < m:
        if k == 0 or pattern[j - 1] == pattern[k - 1]:
            j += 1
            k += 1
            nxt[j] = k
        else:
            k = nxt[k]
    return nxt[1:m + 1]


def _extract_weights(text: str) -> list[int]:
    m = re.search(r"\{([\d、,，\s]+)\}", text) or re.search(r"权值[为是:：]?\s*([\d、,，\s]+)", text)
    if not m:
        return []
    return [int(x) for x in re.findall(r"\d+", m.group(1))]


def recompute(question_type: str, description: str, options) -> Recompute | None:
    """识别可复算题型并独立算出答案；无法识别返回 None（不误报）。"""
    d = _to_half(description or "")

    # 卡特兰数：依次进栈的出栈序列数 / 不同 BST 个数（仅"求个数"题；排除"哪个不可能"判断题）
    counting = (("种" in d) or ("个数" in d) or ("多少" in d) or ("共有" in d and "个" in d)) \
        and "不可能" not in d and "下列" not in d
    if counting and "出栈序列" in d and ("依次进栈" in d or "进栈" in d):
        m = re.search(r"(\d+)\s*个\s*不同元素", d)
        if not m:
            seq = re.search(r"设元素\s*([\d、,，\s]+)依次进栈", d)
            if seq:
                n = len(re.findall(r"\d+", seq.group(1)))
                if n:
                    return Recompute("卡特兰数(出栈序列)", str(_catalan(n)))
        elif m:
            return Recompute("卡特兰数(出栈序列)", str(_catalan(int(m.group(1)))))
    if counting and ("BST" in d or "二叉搜索树" in d or "二叉排序树" in d) and "共有" in d and ("互异" in d or "不同" in d):
        m = re.search(r"(\d+)\s*个", d)
        if m:
            return Recompute("卡特兰数(不同BST)", str(_catalan(int(m.group(1)))))

    # 二叉树性质 n0 = n2 + 1
    if "度为2的结点" in d or "度为 2 的结点" in d:
        m = re.search(r"(\d+)\s*个度为\s*2\s*的结点", d)
        if m and ("叶子" in d):
            return Recompute("n0=n2+1", str(int(m.group(1)) + 1))

    # 完全二叉树高度
    if "完全二叉树" in d and "高度" in d:
        m = re.search(r"(\d+)\s*个结点", d)
        if m:
            n = int(m.group(1))
            return Recompute("完全二叉树高度", str(math.ceil(math.log2(n + 1))))

    # 哈夫曼树：叶结点数 → 总结点数 2n-1（排除 WPL 题）
    if "哈夫曼树" in d and "叶结点" in d and "共有" in d and "WPL" not in d and "带权路径" not in d:
        m = re.search(r"(\d+)\s*个叶结点", d)
        if m:
            return Recompute("哈夫曼总结点数", str(2 * int(m.group(1)) - 1))

    # 哈夫曼 WPL
    if "WPL" in d or "带权路径长度" in d:
        weights = _extract_weights(d)
        if len(weights) >= 2:
            return Recompute("哈夫曼WPL", str(huffman_wpl(weights)))

    # 先序 + 中序 → 后序
    if "先序遍历序列" in d and "中序遍历序列" in d:
        pre = re.search(r"先序遍历序列[为是:：]?\s*([A-Za-z]+)", d)
        ino = re.search(r"中序遍历序列[为是:：]?\s*([A-Za-z]+)", d)
        if pre and ino and sorted(pre.group(1)) == sorted(ino.group(1)):
            return Recompute("先序+中序→后序", postorder_from_pre_in(pre.group(1), ino.group(1)))

    # 循环队列元素个数
    if "front" in d and "rear" in d and ("元素个数" in d or "队列中" in d):
        front = re.search(r"front\s*[=＝]\s*(\d+)", d)
        rear = re.search(r"rear\s*[=＝]\s*(\d+)", d)
        size = re.search(r"MaxSize\s*[=＝]\s*(\d+)", d) or re.search(r"容量\s*[=＝]?\s*(\d+)", d)
        if front and rear and size:
            f, r, m = int(front.group(1)), int(rear.group(1)), int(size.group(1))
            return Recompute("循环队列元素个数", str((r - f + m) % m))

    # 顺序表删除移动元素数
    if "顺序表" in d and "删除第" in d and "移动" in d:
        n = re.search(r"长度[为是:：]?\s*(\d+)", d)
        i = re.search(r"删除第\s*(\d+)\s*个", d)
        if n and i:
            return Recompute("顺序表删除移动数", str(int(n.group(1)) - int(i.group(1))))

    # KMP next 数组
    if "next" in d and ("数组" in d or "表" in d):
        m = re.search(r'模式串\s*[""]([A-Za-z]+)[""]', d) or re.search(r'模式串\s*([A-Za-z]+)', d)
        if m:
            return Recompute("KMP next数组", " ".join(str(x) for x in kmp_next(m.group(1))))

    return None


def _extract_claimed_number(answer: str, keyword: str) -> str | None:
    """从简答参考答案里抽取"WPL=…=59"这类结论数值（取该行最后一个等号后的数字）。"""
    for line in str(answer or "").splitlines():
        if keyword in line and "=" in _to_half(line):
            tail = _to_half(line).split("=")[-1]
            m = re.search(r"(\d+(?:\.\d+)?)", tail)
            if m:
                return m.group(1)
    return None


def verify_recompute(question_type: str, description: str, options, answer: str | None) -> list[VerifyIssue]:
    hit = recompute(question_type, description, options)
    if hit is None:
        return []
    if question_type in QA_TYPES:
        # 简答：只抽结论数值比对（如 WPL=…=59），文本整体差异不判错
        keyword = "WPL" if "WPL" in (description or "") or "WPL" in (answer or "") else "带权路径"
        claimed = _extract_claimed_number(answer or "", keyword)
        if claimed is not None and _norm(claimed) != _norm(hit.value):
            return [VerifyIssue("L1", "suspect", "recompute_mismatch",
                                f"复算 {hit.rule} = {hit.value}，参考答案给出 {claimed}")]
        return []
    effective = _effective_answer_text(question_type, options, answer)
    if _norm(effective) != _norm(hit.value):
        return [VerifyIssue("L1", "suspect", "recompute_mismatch",
                            f"复算 {hit.rule} = {hit.value}，库内答案对应 {effective!r}")]
    return []


# ── L2：大模型盲测比对（调用方负责盲测作答，这里只做比对）─────────────────

def _tf_norm(value: str | None) -> str:
    v = _norm(value)
    if v in {"true", "t", "正确", "√", "对", "yes"}:
        return "true"
    if v in {"false", "f", "错误", "×", "错", "no"}:
        return "false"
    return v


def compare_llm_answer(question_type: str, options, answer: str | None,
                       llm_answer: str | None) -> list[VerifyIssue]:
    """把大模型独立作答（盲测，未见库内答案）与库内答案比对；不一致 → 存疑。"""
    if not llm_answer:
        return []
    if question_type in CHOICE_TYPES:
        a = "".join(sorted(answer_letters(answer)))
        b = "".join(sorted(answer_letters(llm_answer)))
        if a and b and a != b:
            return [VerifyIssue("L2", "suspect", "llm_disagree",
                                f"大模型盲测作答 {llm_answer}，库内答案 {answer}")]
    elif question_type == "true_false":
        if _tf_norm(answer) and _tf_norm(answer) != _tf_norm(llm_answer):
            return [VerifyIssue("L2", "suspect", "llm_disagree",
                                f"大模型盲测作答 {llm_answer}，库内答案 {answer}")]
    elif question_type in FILL_TYPES:
        try:
            from app.services.fill_grading import score_fill
            score = score_fill(str(answer or ""), str(llm_answer))
        except Exception:
            score = None
        if score is not None and score < 10:
            return [VerifyIssue("L2", "suspect", "llm_disagree",
                                f"大模型盲测作答 {llm_answer}，与库内 {answer} 不等价")]
    elif question_type in QA_TYPES:
        ratio = SequenceMatcher(None, _norm(answer), _norm(llm_answer)).ratio()
        if ratio < 0.3:
            return [VerifyIssue("L2", "info", "llm_differs",
                                "大模型独立参考答案与库内差异较大，建议人工复核")]
    return []


# ── 编排 ────────────────────────────────────────────────────────────────

def verify_question(question, *, llm_answer: str | None = None) -> VerifyResult:
    """对单题跑 L0+L1（+可选 L2）。question 需具备 question_type/description/options/answer 属性。"""
    qtype = str(getattr(question, "question_type", "") or "")
    desc = str(getattr(question, "question_description", "") or "")
    options = getattr(question, "question_options", None)
    answer = getattr(question, "question_answer", None)
    qid = getattr(question, "question_id", None)

    issues = verify_structure(qtype, desc, options, answer)
    l1_issues = verify_recompute(qtype, desc, options, answer)
    issues += l1_issues
    if llm_answer is not None:
        l2_issues = compare_llm_answer(qtype, options, answer, llm_answer)
        # L1 有命中且与库内一致时，把 L2 的"存疑"降为"提示"（确定性复算优先于概率盲测）
        if recompute(qtype, desc, options) is not None and not l1_issues:
            for issue in l2_issues:
                if issue.severity == "suspect":
                    issue.severity = "info"
                    issue.message += "（L1 复算与库内一致，倾向库内正确）"
        issues += l2_issues

    if any(i.severity == "error" for i in issues):
        verdict = "error"
    elif any(i.severity == "suspect" for i in issues):
        verdict = "suspect"
    else:
        verdict = "ok"
    return VerifyResult(qid, verdict, issues)
