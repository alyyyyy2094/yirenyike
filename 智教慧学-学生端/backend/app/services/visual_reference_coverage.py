"""生成式 UI 独立参考覆盖审计（W13-A）。

提供确定性、零模型调用的纯函数校验：只从显式快照表示契约、真实控件发现结构、
初始快照与冻结用例重建线性 FIFO 队列或 LIFO 栈的独立语义，再比较用例断言。
不执行生成代码或制品 HTML，不访问网络、数据库、模型或文件系统，不修改输入，
不把制品 HTML、运行后快照或测试预期当作真值。

入口：
    audit_reference_coverage(
        *, instruction, slot, initial, controls, cases, snapshot_fields
    ) -> dict

参数取自 visual_pipeline.generate 的真实管线：
- instruction：本轮生成指令（仅在契约没有更强信号时作为结构类型的弱提示）。
- slot：计划槽，读取 state_schema、form 等约定字段。
- initial：inspect_browser(html, None) 返回的初始快照（dict）。
- controls：同一次发现报告中的控件列表，元素为 {tag, id, disabled, label, value}；
  也兼容直接传入含 controls 的发现报告字典。
- cases：模型测试或补测用例数组，每项含 name、steps、expected 及可选 restoreAfter。
- snapshot_fields：制品声明的快照字段契约（原样含 meaning，或 reference_fields
  投影后的结构均可）。

返回严格只含三个键：
    {
      "status": "verified" | "partial" | "conflict" | "unsupported",
      "checked_count": int,
      "conflicts": [
        {"case_index": int, "step_index": int | None, "reason": str}, ...
      ],
    }

口径：
- checked_count 指完成全部步骤与全部断言判定的用例数（包含判定出冲突但覆盖完整的
  用例），不是“通过数”；未识别字段/步骤/控件、初态缺失或复杂度超限的用例不计入。
- conflicts 序号均从 1 起；步骤级中间断言给出 step_index，终态断言 step_index 为
  None；每项仅含序号与固定原因码，不输出字段名、值、选择器或原文。
- reason 固定取值：type_mismatch、length_mismatch、field_set_mismatch、
  value_mismatch。数值比较沿用 visual_oracle.same_value 口径（1 与 1.0 相等，布尔
  与数值不混同）；只有独立推导出的值确定时才报冲突。
- status：存在独立证明的冲突即为 conflict；否则全部用例完整核验为 verified；
  契约可识别但部分用例证据不足为 partial；契约或变体无法无歧义识别为 unsupported。
- 限制：最多处理 64 个用例、每例 64 步、序列 256 项、控件 256 个、字段 64 个、
  冲突列表 32 条、比较深度 16；超限只降级为未完整核验，不抛异常、不输出原文。

支持的明确契约：
- 线性 FIFO 队列（入队追加到逻辑序列右端，出队移除左端）与 LIFO 栈（入栈追加到
  逻辑序列右端，出栈移除右端）。
- 操作由控件标签/标识的无歧义词表映射为入/出/复位；输入控件初值取 controls.value，
  fill/select 记录当前待用输入，入结构时按序列 item_kind 严格转换为数值或字符串。
- 快照字段按显式契约映射：唯一的标量数组为逻辑序列；result_scope=last_operation
  或明确返回值语义为最近操作返回值；布尔成功标记、元素个数、空状态、容量按语义
  唯一匹配。空取返回 null 或 labels 中唯一表示空的枚举键；入结构返回 null；复位
  恢复初态与初值（复位前若输入值已变化，输入框是否恢复视为歧义，后续未重新填写
  的入结构操作不计完整核验）。
- restoreAfter 视为在步骤级断言后重建沙箱并从当前态继续，逻辑状态不变；恢复后可
  能重置输入框，未重新填写时按歧义处理。
- 有界线性变体仅在显式声明容量字段且初态提供有效容量时按“满时拒绝、内容不变、
  ok=false”支持；缺少容量条件、循环/环形队列、共享栈、双端队列或索引指针语义
  无法确认时返回 unsupported，不按无界盲推。

真实调用示例与接线位置（接线由主控完成，本模块不修改其他文件）：
    from app.services.visual_pipeline import ReferenceConflict
    from app.services.visual_reference_coverage import audit_reference_coverage

    audit = audit_reference_coverage(
        instruction=base["instruction"],
        slot=slot,
        initial=initial["initial"],
        controls=initial["controls"],
        cases=frozen.cases,                 # 或仅传 model_cases / 补测 extra
        snapshot_fields=product.get("snapshot_fields") or {},
    )
    if audit["status"] == "conflict":
        # 进入 repair 前阻断，禁止覆盖冻结断言或改成宽松匹配。
        raise ReferenceConflict("reference_value", audit["conflicts"][0]["case_index"])

接线建议：
1. 初测：在 inspect_browser(html, None) 得到 initial、tests 得到 cases 并完成
   freeze_cases 之后，浏览器执行与任何 repair 之前调用；只审模型/补测用例或整批
   冻结用例均可，但同一用例不要跨来源重复计数。
2. 补测：action == "supplement" 追加 more/restoration 后，只用新增用例调用一次；
   若改为重审整批，应按用例序号/摘要替换旧审计结果而不是累加 checked_count。
3. 保留 visual_oracle 的 reference_cases、traversal_cases、freeze_cases 以及高风险
   crosscheck/verify_program/recount 与历史回归；本模块只补充低/中风险普通模型
   测试的独立覆盖审计，status 为 partial/unsupported 不得记为独立参考已验证，
   not_run 也不能推断程序正确或错误。
"""

from __future__ import annotations

import math
import re

STACK = "stack"
QUEUE = "queue"
UNKNOWN = object()

STATUSES = ("verified", "partial", "conflict", "unsupported")
REASONS = ("type_mismatch", "length_mismatch", "field_set_mismatch", "value_mismatch")
DIAGNOSTIC_CODES = (
    "invalid_input",
    "field_limit",
    "shared_stack_unsupported",
    "deque_unsupported",
    "circular_unsupported",
    "no_sequence_field",
    "multiple_sequence_fields",
    "ambiguous_structure",
    "sequence_initial_invalid",
    "bounded_conditions_missing",
    "ambiguous_capacity_field",
    "capacity_invalid",
    "capacity_exceeds_limit",
    "initial_exceeds_capacity",
    "index_pointer_unsupported",
    "ambiguous_result_field",
    "ambiguous_accepted_field",
    "ambiguous_empty_field",
    "ambiguous_count_field",
    "no_primary_input",
    "case_limit",
    "case_invalid",
    "restore_invalid",
    "step_invalid",
    "advance_unsupported",
    "selector_unresolved",
    "control_unclassified",
    "input_control_unsupported",
    "input_value_unknown",
    "operation_unsupported",
    "assertion_incomplete",
    "no_operations",
    "case_incomplete",
    "verified",
)

MAX_CASES = 64
MAX_STEPS = 64
MAX_ITEMS = 256
MAX_CONFLICTS = 32
MAX_CONTROLS = 256
MAX_FIELDS = 64
MAX_DEPTH = 16
MAX_COMPARE_NODES = 4096
MAX_STRING = 1024
MAX_CAPACITY = 512
MAX_SAFE_INT = 2**53 - 1
MAX_TEXT = 512

_SELECTOR_RE = re.compile(r"[#.][a-zA-Z_][\w-]{0,79}", re.ASCII)
_SPLIT_ID = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|[^A-Za-z0-9]+")
_NUMBER_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_INT_RE = re.compile(r"[+-]?\d+")

_NEGATION_RE = re.compile(
    r"(?:不要|不需要|不是|不用|取消|去掉|别用|去除|排除|非)\s*"
    r"(?:共享栈|双向栈|共享数组|双端队列|栈|队列|stack|queue|shared\s*stack)"
    r"(?:\s*(?:和|与|及|、)\s*"
    r"(?:共享栈|双向栈|共享数组|双端队列|栈|队列|stack|queue|shared\s*stack))?",
    re.I,
)
_QUEUE_WORDS = re.compile(
    r"队列|入队|出队|队首|队尾|先进先出|\bfifo\b|\bqueue\b|\benqueue\b|\bdequeue\b",
    re.I,
)
_STACK_WORDS = re.compile(
    r"栈|入栈|出栈|压栈|栈顶|后进先出|\blifo\b|\bstack\b", re.I
)
_CIRCULAR_RE = re.compile(
    r"循环队列|环形队列|循环缓冲|环形缓冲|循环数组|环形数组|circular|ring\s*buffer",
    re.I,
)
_SHARED_STACK_RE = re.compile(
    r"shared\.stack|共享栈|双向栈|共享数组|双端栈|双端共享", re.I
)
_DEQUE_RE = re.compile(r"双端队列|\bdeque\b|double[- ]ended", re.I)
_BOUNDED_RE = re.compile(
    r"有界|固定容量|容量上限|固定长度|最大容量|\bcapacity\b|\bbounded\b|\blimit\b|"
    r"最多(?:存放|存储|容纳|个元素)?|栈满|队满|满栈|满队|\bfull\b",
    re.I,
)
_INDEX_POINTER_RE = re.compile(
    r"(?:下标|索引|指针|位置|\bindex\b|\bpointer\b|\boffset\b|\bptr\b)", re.I
)
_ENDPOINT_RE = re.compile(r"栈顶|队首|队尾|\btop\b|\bfront\b|\brear\b|\bback\b|\bhead\b|\btail\b", re.I)
_AUX_ARRAY_RE = re.compile(
    r"历史|日志|记录|轨迹|步骤|搬运|转移|备份|还原点|恢复点|"
    r"保存(?:的)?(?:队列|快照|状态)|恢复(?:用|快照|队列|状态|点|前)|"
    r"操作(?:序列|列表|记录|历史|日志|轨迹)|"
    r"\bhistory\b|\blogs?\b|\btraces?\b|\bbackup\w*\b|\bbaseline\b|\bsave[ds]?\b|"
    r"\bsaved\w*\b|\brestore\w*\b|\bcheckpoint\w*\b|"
    r"\btransfer\w*\b|\bstep\w*\b|\bmove\w*\b|\bevents?\b|\bactions?\b|\bops\b|\boperations?\b",
    re.I,
)
_RESULT_TEXT_RE = re.compile(
    r"最近一次|返回值|操作结果|返回(?:的)?(?:元素|值|结果)|弹出(?:的)?(?:元素|值)?|"
    r"取出(?:的)?(?:元素|值)?|出栈(?:的)?(?:元素|值)?|出队(?:的)?(?:元素|值)?|"
    r"上次(?:操作)?(?:结果|返回值)?|\bresult\b|\breturn_value\b|\bremoved\b|"
    r"\bpopped\b|\boutput\b|\bout\b|\bret\b|\blast\s+(?:out|result|value)\b|"
    r"\blastout\b|\blastresult\b|\breturn\s+value\b",
    re.I,
)
_RESULT_EXCLUDE_RE = re.compile(
    r"计数|次数|累计|容量|下标|索引|长度|个数|数量|历史|日志", re.I
)
_ACCEPT_TEXT_RE = re.compile(
    r"是否成功|成功与否|成功标记|成功标志|操作成功|目标是否达成|是否达成|是否允许|"
    r"操作是否(?:成功|达成|完成)|\bok\b|\baccepted\b|\bsuccess\b|\bsucceeded\b|"
    r"\ballowed\b",
    re.I,
)
_EMPTY_TEXT_RE = re.compile(
    r"是否为空|为空|判空|空状态|\bempty\b|\bis_empty\b|\bisempty\b", re.I
)
_DONE_TEXT_RE = re.compile(r"终态|结束|完成|终止|\bdone\b|\bfinished\b|\bcomplete\b", re.I)
_COUNT_TEXT_RE = re.compile(
    r"不同|唯一|去重|容量|上限|最大|最小|次数|开销|索引|下标|位置|偏移|"
    r"栈顶|队首|队尾|\bfront\b|\brear\b|\bback\b|\bcapacity\b|\blimit\b|"
    r"\bmax\b|\bmin\b|操作(?:数量|次数)|步骤(?:数量|次数)",
    re.I,
)
_CAPACITY_TEXT_RE = re.compile(
    r"容量|上限|最大容量|最多(?:存放|存储|容纳)?|\bcapacity\b|\bmaxsize\b|\bmax_size\b|"
    r"\bmaxlen\b",
    re.I,
)
_CAPACITY_EXCLUDE_RE = re.compile(
    r"队首|队尾|\bfront\b|\brear\b|\bback\b|左栈|右栈|左侧|右侧|历史|次数", re.I
)
_EMPTY_LABEL_RE = re.compile(
    r"(?<!非)空|无(?:元素|值|数据|返回|可返回)|没有(?:元素|数据)|\bempty\b|\bnone\b",
    re.I,
)

_RESET_ZH = re.compile(
    r"复位|重置|初始化|恢复(?:到)?初始|还原(?:到)?初始|恢复默认|重新开始|回到初始|"
    r"重置实验|复位实验|初始状态"
)
_RESET_EN = re.compile(r"\b(?:reset|restart|reinitialize|initialize|init)\b")
_RESET_EXCLUDE = re.compile(
    r"撤销|上一步|回退|undo|输入框|输入|仅|局部|单步|清空输入|清理输入|恢复存档|快照"
)
_PUSH_EN = re.compile(r"\b(?:push|insert|add|append)\b")
_POP_EN = re.compile(r"\b(?:pop|remove|delete)\b")
_QUEUE_PUSH_EN = re.compile(r"\b(?:enqueue|push_back|pushback|append|offer)\b")
_QUEUE_POP_EN = re.compile(r"\b(?:dequeue|pop_front|popleft|poll|shift)\b")
_GENERIC_ADD_ZH = re.compile(r"添加|加入|插入|放入")
_GENERIC_REMOVE_ZH = re.compile(r"弹出|取出|移除|删除")
_STACK_PUSH_ZH = re.compile(
    r"入栈|压栈|压入|进栈|推入|放入栈|加入栈|插入栈|栈顶(?:加入|放入|插入|压入)"
)
_STACK_POP_ZH = re.compile(
    r"出栈|退栈|弹出|弹栈|弹出栈顶|移除栈顶|删除栈顶|移出栈顶|取出栈顶|移除|删除"
)
_QUEUE_PUSH_ZH = re.compile(
    r"入队|入列|进队|队尾入队|加入队尾|插入队尾|追加(?:到)?队尾|添加到队尾|队尾加入"
)
_QUEUE_POP_ZH = re.compile(
    r"出队|退队|出列|队首出队|队首弹出|队首取出|取出队首|移除队首|删除队首|弹出队首"
)
_QUEUE_PUSH_WRONG_SIDE = re.compile(
    r"队首(?:入队|加入|插入|压入|追加|添加)|从队首(?:入|加|插|放|压)|"
    r"(?:加入|加|插入|插|添加|追加|压入|放入|放到)(?:到)?队首|在队首|入队首|"
    r"\bpush_front\b|\bpushfront\b|\bunshift\b|\bfront\s*(?:push|insert|add)\b|"
    r"\bhead\s*(?:push|insert|add)\b",
    re.I,
)
_QUEUE_POP_WRONG_SIDE = re.compile(
    r"队尾(?:出队|弹出|删除|移除|取出)|从队尾(?:出|删|移|弹|取)|出队尾|"
    r"(?:删除|移除|弹出|取出)(?:到)?(?:队尾|尾端)|"
    r"\bpop_back\b|\bpopback\b|\bpop\s+back\b|"
    r"\b(?:back|tail|rear)\s*(?:pop|remove|delete)\b",
    re.I,
)
_STACK_BOTTOM_PUSH = re.compile(
    r"栈底(?:入栈|压入|插入|加入|放入|添加|进栈)|从栈底(?:入|压|插|加|放)|"
    r"(?:压入|插入|加入|放入|添加)(?:到)?栈底|在栈底(?:入|压|插|加|放)|"
    r"\bpush_?bottom\b|\bbottom\s*(?:push|insert|add)\b",
    re.I,
)
_STACK_BOTTOM_POP = re.compile(
    r"栈底(?:出栈|弹出|删除|移除|取出)|从栈底(?:出|删|移|弹|取)|"
    r"(?:删除|移除|弹出|取出)(?:到)?栈底|"
    r"\bpop_?bottom\b|\bbottom\s*(?:pop|remove|delete)\b",
    re.I,
)
_STACK_OTHER_STRUCTURE = re.compile(
    r"队列|\bqueue\b|出队|dequeue|入队|enqueue|队首|队尾|\bfront\b|\brear\b",
    re.I,
)
_PUSH_TOKENS = frozenset({"push", "insert", "add", "append", "enqueue", "offer", "unshift"})
_POP_TOKENS = frozenset({"pop", "remove", "delete", "dequeue", "poll", "shift"})
_PEEK_RE = re.compile(
    r"查看|读取|获取|peek|\btop\b|\bfront\b|取栈顶|获取栈顶|栈顶元素|队首元素|判空|"
    r"\bisempty\b|\bis_empty\b|\bempty\b",
    re.I,
)
_PEEK_READ_RE = re.compile(
    r"查看|读取|获取|peek|取栈顶|获取栈顶|栈顶元素|队首元素", re.I
)
_DERIVED_FIELD_RE = re.compile(
    r"队首(?:元素|值)?|队头(?:元素|值)?|\bfront\b|\bhead\b|"
    r"队尾(?:元素|值)?|\brear\b|\bback\b|\btail\b|"
    r"栈顶(?:元素|值)?|\btop\b|栈底(?:元素|值)?|\bbottom\b",
    re.I,
)
_DERIVED_POINTER_RE = re.compile(
    r"下标|索引|指针|位置|编号|\bindex\b|\bpointer\b|\boffset\b|\bptr\b", re.I
)
_DERIVED_EXCLUDE_RE = re.compile(
    r"次数|累计|计数|开销|容量|上限|最多|数量|个数|长度|"
    r"\bsize\b|\bcount\b|\blength\b|\bcapacity\b|\blimit\b", re.I
)


_ACCEPT_ENUM_SUCCESS_RE = re.compile(
    r"成功|接受|允许|达成|通过|\bok\b|\baccepted\b|\bsuccess(?:ed)?\b|\ballowed\b|\bpass(?:ed)?\b",
    re.I,
)
_ACCEPT_ENUM_FAILURE_RE = re.compile(
    r"未成功|不成功|失败|拒绝|不允许|无效|错误|空|满|不足|"
    r"\bfail(?:ed)?\b|\breject(?:ed)?\b|\bdenied\b|\berror\b|\binvalid\b|\bempty\b|\bfull\b|\bnone\b|\bblocked\b",
    re.I,
)
_ACCEPT_ENUM_FIELD_RE = re.compile(
    r"成功|失败|状态|结果|status|state|ok|success|accepted|result", re.I
)


def _note(diagnostics, code):
    if diagnostics is not None and code in DIAGNOSTIC_CODES and code not in diagnostics:
        if len(diagnostics) < 12:
            diagnostics.append(code)


def _fail() -> dict:
    return {"status": "unsupported", "checked_count": 0, "conflicts": []}


def _accepted_enum_mapping(name, spec):
    """仅当字符串枚举的全部字面量能唯一映射为成功/失败时才建模。"""
    if spec.get("kind") != "string" or "lifecycle" in spec:
        return None
    labels = spec.get("labels")
    if type(labels) is not dict or not labels or len(labels) > 24:
        return None
    text = _id_text(name) + " " + _text(spec.get("meaning"), 160)
    if _DONE_TEXT_RE.search(text) or not _ACCEPT_ENUM_FIELD_RE.search(text):
        return None
    success, failure = [], []
    for key, meaning in labels.items():
        if type(key) is not str or not key or len(key) > 64:
            return None
        if type(meaning) is not str or not meaning or len(meaning) > 80:
            return None
        value = _text(meaning)
        is_failure = bool(_ACCEPT_ENUM_FAILURE_RE.search(value))
        is_success = bool(_ACCEPT_ENUM_SUCCESS_RE.search(value))
        if is_failure == is_success:
            return None
        if is_failure:
            failure.append(key)
        else:
            success.append(key)
    if len(success) != 1 or len(failure) != 1:
        return None
    return {"success": success[0], "failure": failure[0]}


def _text(value, limit=MAX_TEXT):
    if type(value) is not str:
        return ""
    return re.sub(r"\s+", " ", value.strip().lower())[:limit]


def _id_text(value):
    if type(value) is not str:
        return ""
    spaced = _SPLIT_ID.sub(" ", value[:128])
    return re.sub(r"\s+", " ", spaced).strip().lower()[:160]


def _strip_negations(text):
    if type(text) is not str:
        return ""
    return _NEGATION_RE.sub(" ", text)[:MAX_TEXT]


def _json_type(value):
    if value is None:
        return "null"
    if type(value) is bool:
        return "boolean"
    if type(value) in (int, float):
        if type(value) is float and not math.isfinite(value):
            return None
        return "number"
    if type(value) is str:
        return "string"
    if type(value) is list:
        return "array"
    if type(value) is dict:
        return "object"
    return None


def _number_ok(value):
    return type(value) in (int, float) and not (
        type(value) is float and not math.isfinite(value)
    )


def _element_fits(value, item_kind):
    if item_kind == "number":
        return _json_type(value) == "number"
    if item_kind == "string":
        return type(value) is str and len(value) <= MAX_STRING
    return False


def _fits_spec(value, spec):
    if type(spec) is not dict:
        return False
    if value is None:
        return spec.get("nullable") is True
    kind = spec.get("kind")
    value_type = _json_type(value)
    if value_type is None or value_type in ("array", "object"):
        return False
    allowed = {"number": "number", "string": "string", "boolean": "boolean"}
    if kind in allowed:
        if value_type != allowed[kind]:
            return False
    elif kind == "mixed":
        if value_type not in ("number", "string", "boolean"):
            return False
    else:
        return False
    if type(value) is str and len(value) > MAX_STRING:
        return False
    labels = spec.get("labels")
    if labels is not None and labels != {}:
        if type(labels) is not dict or any(
            type(key) is not str or type(meaning) is not str
            for key, meaning in labels.items()
        ):
            return False
        if type(value) is str and value not in labels:
            return False
    if kind == "mixed" and type(value) is str:
        if spec.get("text_data") is not True and not (
            type(labels) is dict and value in labels
        ):
            return False
    return True


def _normalize_controls(raw):
    if type(raw) is dict and type(raw.get("controls")) is list:
        raw = raw["controls"]
    if type(raw) is not list:
        return None
    controls = []
    for item in raw[:MAX_CONTROLS]:
        if type(item) is not dict:
            continue
        ident = item.get("id")
        tag = item.get("tag")
        label = item.get("label")
        value = item.get("value")
        controls.append(
            {
                "id": ident[:64].strip() if type(ident) is str else "",
                "tag": tag[:16].strip().upper() if type(tag) is str else "",
                "label": label[:160] if type(label) is str else "",
                "value": (
                    value
                    if type(value) is str and len(value) <= MAX_STRING
                    else None
                ),
            }
        )
    return controls


def _primary_input(controls):
    inputs = [
        control
        for control in controls
        if control["tag"] in ("INPUT", "TEXTAREA", "SELECT")
    ]
    if len(inputs) == 1:
        return inputs[0]
    if len(inputs) > 1:
        scored = []
        for control in inputs:
            text = _text(control["label"]) + " " + _id_text(control["id"])
            if re.search(
                r"容量|上限|阈值|目标|target|capacity|limit|threshold|开关|toggle|"
                r"主题|theme|速度|speed",
                text,
                re.I,
            ):
                continue
            if re.search(r"元素|数值|值|value|item|elem|输入|input|待", text, re.I):
                scored.append(control)
        if len(scored) == 1:
            return scored[0]
    return None


def _detect_kind(instruction, slot, fields_text, seq_text, controls):
    tiers = []
    schema = slot.get("state_schema")
    form = slot.get("form")
    tiers.append(schema if type(schema) is str else "")
    tiers.append(form if type(form) is str else "")
    tiers.append(seq_text if seq_text else fields_text)
    tiers.append(
        " ".join(
            f"{control['label']} {_id_text(control['id'])}".strip()
            for control in controls
        )
    )
    tiers.append(instruction if type(instruction) is str else "")
    for raw in tiers:
        cleaned = _strip_negations(raw)
        kinds = set()
        if _QUEUE_WORDS.search(cleaned):
            kinds.add(QUEUE)
        if _STACK_WORDS.search(cleaned):
            kinds.add(STACK)
        if len(kinds) == 1:
            return next(iter(kinds))
        if len(kinds) > 1:
            return None
    return None


def _empty_result_value(spec):
    kind = spec.get("kind")
    nullable = spec.get("nullable") is True
    labels = spec.get("labels")
    if labels is not None and labels != {}:
        if type(labels) is not dict or kind not in ("string", "mixed"):
            return UNKNOWN
        if spec.get("text_data") is True:
            return UNKNOWN
        clean = {}
        for key, meaning in labels.items():
            if type(key) is not str or type(meaning) is not str:
                return UNKNOWN
            clean[key] = meaning
        matches = [key for key, meaning in clean.items() if _EMPTY_LABEL_RE.search(_text(meaning))]
        if len(matches) == 1:
            candidate = matches[0]
            return candidate if _fits_spec(candidate, spec) else UNKNOWN
        if len(matches) > 1:
            return UNKNOWN
    if nullable:
        return None if _fits_spec(None, spec) else UNKNOWN
    return UNKNOWN


def _result_candidate(name, spec):
    if spec.get("kind") not in ("number", "string", "mixed"):
        return False
    if spec.get("cumulative") is True or spec.get("result_scope") == "history":
        return False
    if spec.get("result_scope") == "last_operation":
        return True
    text = _id_text(name) + " " + _text(spec.get("meaning"), 160)
    if _RESULT_EXCLUDE_RE.search(text):
        return False
    return bool(_RESULT_TEXT_RE.search(text))


def _strong_result_candidate(name, spec):
    if spec.get("result_scope") == "last_operation":
        return True
    ident = _id_text(name)
    meaning = _text(spec.get("meaning"), 160)
    if ident in {"result", "return value", "returnvalue", "ret", "out", "output",
                 "last out", "lastout", "last result", "lastresult", "removed",
                 "popped", "last value", "lastvalue"}:
        return True
    strong = re.compile(
        r"返回值|操作结果|返回(?:的)?(?:元素|值|结果)|"
        r"(?:弹出|取出|移除|删除)(?:的)?(?:元素|值|结果)|"
        r"\breturn\s+value\b|\bremoved\s+value\b|\bpopped\s+value\b", re.I
    )
    return bool(strong.search(meaning))


def _derived_role(name, spec, kind):
    """从明确的元素字段语义推导队首/队尾/栈顶/栈底；指针或复杂度字段不参与。"""
    if spec.get("kind") not in ("number", "string", "mixed"):
        return None
    if spec.get("cumulative") is True or spec.get("result_scope") in (
        "last_operation",
        "history",
    ):
        return None
    if spec.get("fields"):
        return None
    ident = _id_text(name)
    meaning = _text(spec.get("meaning"), 160)
    text = ident + " " + meaning
    if _DERIVED_POINTER_RE.search(text) or _DERIVED_EXCLUDE_RE.search(text):
        return None
    if not _DERIVED_FIELD_RE.search(text):
        return None
    front = bool(re.search(r"队首|队头|\bfront\b|\bhead\b", text, re.I))
    back = bool(re.search(r"队尾|\brear\b|\bback\b|\btail\b", text, re.I))
    top = bool(re.search(r"栈顶|\btop\b", text, re.I))
    bottom = bool(re.search(r"栈底|\bbottom\b", text, re.I))
    if kind == QUEUE:
        if front and not back:
            return "front"
        if back and not front:
            return "back"
        return None
    if top and not bottom:
        return "top"
    if bottom and not top:
        return "bottom"
    return None


def _accepted_candidate(name, spec):
    if spec.get("kind") != "boolean":
        return False
    if "lifecycle" in spec:
        return False
    ident = _id_text(name)
    text = ident + " " + _text(spec.get("meaning"), 160)
    if _DONE_TEXT_RE.search(text) or _EMPTY_TEXT_RE.search(text):
        return False
    if _ACCEPT_TEXT_RE.search(text):
        return True
    return ident in {"ok", "accepted", "success", "succeeded", "allowed"}


def _empty_candidate(name, spec):
    if spec.get("kind") != "boolean" or "lifecycle" in spec:
        return False
    ident = _id_text(name)
    text = ident + " " + _text(spec.get("meaning"), 160)
    if _DONE_TEXT_RE.search(text) or _ACCEPT_TEXT_RE.search(text):
        return False
    if re.search(r"成功|失败|拒绝|通过|\bfail\b|\berror\b|\bpass\b", text, re.I):
        return False
    return bool(_EMPTY_TEXT_RE.search(text)) or ident in {"empty", "is empty", "isempty"}


def _count_candidate(name, spec):
    if spec.get("kind") != "number":
        return False
    if spec.get("cumulative") is True or spec.get("result_scope") in (
        "last_operation",
        "history",
    ):
        return False
    ident = _id_text(name)
    meaning = _text(spec.get("meaning"), 160)
    text = ident + " " + meaning
    if _COUNT_TEXT_RE.search(text):
        return False
    if re.search(r"个数|数量|长度|大小|数目", meaning):
        return True
    tokens = ident.split()
    if ident in ("size", "count", "length", "len"):
        return True
    if tokens and tokens[-1] in ("size", "count", "length", "len") and (
        len(tokens) == 1 or tokens[0] in ("element", "elements", "item", "items", "current")
    ):
        return True
    return False


def _capacity_candidate(name, spec):
    if spec.get("kind") != "number":
        return False
    if spec.get("cumulative") is True or spec.get("result_scope") in (
        "last_operation",
        "history",
    ):
        return False
    ident = _id_text(name)
    meaning = _text(spec.get("meaning"), 160)
    text = ident + " " + meaning
    if _CAPACITY_EXCLUDE_RE.search(text):
        return False
    if _CAPACITY_TEXT_RE.search(text):
        return True
    return ident in ("capacity", "cap", "maxsize", "max size", "maxlen", "limit")


def _sequence_candidate(name, spec):
    if spec.get("kind") != "array":
        return False
    if spec.get("item_kind") not in ("number", "string"):
        return False
    if spec.get("fields") or spec.get("cumulative") is True:
        return False
    if spec.get("result_scope") in ("history", "last_operation"):
        return False
    text = _id_text(name) + " " + _text(spec.get("meaning"), 160)
    if _AUX_ARRAY_RE.search(text):
        return False
    return True


def _single(candidates):
    return candidates[0] if len(candidates) == 1 else None


def _all_texts(instruction, slot, declared, controls):
    parts = [
        instruction if type(instruction) is str else "",
        slot.get("state_schema") if type(slot.get("state_schema")) is str else "",
        slot.get("form") if type(slot.get("form")) is str else "",
    ]
    for name, spec in declared.items():
        parts.append(name if type(name) is str else "")
        parts.append(spec.get("meaning") if type(spec.get("meaning")) is str else "")
    for control in controls:
        parts.append(control["label"])
        parts.append(_id_text(control["id"]))
    return " ".join(_strip_negations(part) for part in parts if part)


def _build_model(instruction, slot, initial, controls, snapshot_fields, diagnostics=None):
    if type(initial) is not dict or type(snapshot_fields) is not dict:
        _note(diagnostics, "invalid_input")
        return None
    if len(snapshot_fields) > MAX_FIELDS:
        _note(diagnostics, "field_limit")
        return None
    declared = {}
    for name, spec in snapshot_fields.items():
        if type(name) is str and type(spec) is dict and type(spec.get("kind")) is str:
            declared[name] = spec

    all_text = _all_texts(instruction, slot, declared, controls)
    if _SHARED_STACK_RE.search(all_text):
        _note(diagnostics, "shared_stack_unsupported")
        return None
    if _DEQUE_RE.search(all_text):
        _note(diagnostics, "deque_unsupported")
        return None
    if _CIRCULAR_RE.search(all_text):
        _note(diagnostics, "circular_unsupported")
        return None

    sequence_candidates = [
        name for name, spec in declared.items() if _sequence_candidate(name, spec)
    ]
    if not sequence_candidates:
        _note(diagnostics, "no_sequence_field")
    elif len(sequence_candidates) > 1:
        _note(diagnostics, "multiple_sequence_fields")
    sequence_field = _single(sequence_candidates)
    if sequence_field is None:
        return None

    fields_text = " ".join(
        f"{name} {spec.get('meaning') if type(spec.get('meaning')) is str else ''}"
        for name, spec in declared.items()
    )
    seq_spec = declared[sequence_field]
    seq_text = sequence_field + " " + (
        seq_spec.get("meaning") if type(seq_spec.get("meaning")) is str else ""
    )
    kind = _detect_kind(instruction, slot, fields_text, seq_text, controls)
    if kind is None:
        _note(diagnostics, "ambiguous_structure")
        return None

    result_candidates = [
        name for name, spec in declared.items() if _result_candidate(name, spec)
    ]
    explicit_results = [
        name for name in result_candidates
        if declared[name].get("result_scope") == "last_operation"
    ]
    if len(explicit_results) == 1:
        result_field = explicit_results[0]
    elif len(explicit_results) > 1:
        _note(diagnostics, "ambiguous_result_field")
        result_field = None
    else:
        if len(result_candidates) > 1:
            strong_results = [
                name for name in result_candidates
                if _strong_result_candidate(name, declared[name])
            ]
            result_field = strong_results[0] if len(strong_results) == 1 else None
            if result_field is None:
                _note(diagnostics, "ambiguous_result_field")
        else:
            result_field = _single(result_candidates)
    accepted_enum = None
    accepted_bool = [
        name for name, spec in declared.items() if _accepted_candidate(name, spec)
    ]
    if accepted_bool:
        if len(accepted_bool) > 1:
            _note(diagnostics, "ambiguous_accepted_field")
        accepted_field = _single(accepted_bool)
    else:
        enum_candidates = {}
        for name, spec in declared.items():
            if name == result_field:
                continue
            mapping = _accepted_enum_mapping(name, spec)
            if mapping is not None:
                enum_candidates[name] = mapping
        if len(enum_candidates) > 1:
            _note(diagnostics, "ambiguous_accepted_field")
        accepted_field = next(iter(enum_candidates), None)
        if accepted_field is not None:
            accepted_enum = enum_candidates[accepted_field]
    empty_candidates = [
        name for name, spec in declared.items() if _empty_candidate(name, spec)
    ]
    if len(empty_candidates) > 1:
        _note(diagnostics, "ambiguous_empty_field")
    empty_field = _single(empty_candidates)
    count_candidates = [
        name for name, spec in declared.items() if _count_candidate(name, spec)
    ]
    if len(count_candidates) > 1:
        _note(diagnostics, "ambiguous_count_field")
    count_field = _single(count_candidates)
    capacity_candidates = [
        name for name, spec in declared.items() if _capacity_candidate(name, spec)
    ]
    capacity_field = _single(capacity_candidates)

    if sequence_field not in initial or type(initial[sequence_field]) is not list:
        _note(diagnostics, "sequence_initial_invalid")
        return None
    item_kind = seq_spec.get("item_kind")
    if item_kind not in ("number", "string"):
        _note(diagnostics, "sequence_initial_invalid")
        return None
    seq_initial = initial[sequence_field]
    if len(seq_initial) > MAX_ITEMS:
        _note(diagnostics, "sequence_initial_invalid")
        return None
    for value in seq_initial:
        if not _element_fits(value, item_kind):
            _note(diagnostics, "sequence_initial_invalid")
            return None

    index_pointer = False
    for name, spec in declared.items():
        if name == sequence_field:
            continue
        ident = _id_text(name)
        meaning = _text(spec.get("meaning"), 160)
        if _INDEX_POINTER_RE.search(ident):
            index_pointer = True
            break
        if _INDEX_POINTER_RE.search(meaning) and _ENDPOINT_RE.search(ident + " " + meaning):
            index_pointer = True
            break
    bounded_signal = bool(_BOUNDED_RE.search(all_text)) or index_pointer
    bounded = False
    capacity = None
    if capacity_candidates:
        if capacity_field is None:
            _note(diagnostics, "ambiguous_capacity_field")
            return None
        if capacity_field not in initial:
            _note(diagnostics, "capacity_invalid")
            return None
        raw_capacity = initial[capacity_field]
        if not _number_ok(raw_capacity) or type(raw_capacity) is float:
            # 容量约定须为明确整数；浮点或布尔不做隐式转换。
            _note(diagnostics, "capacity_invalid")
            return None
        if type(raw_capacity) is not int or not 0 <= raw_capacity <= MAX_CAPACITY:
            _note(diagnostics, "capacity_exceeds_limit")
            return None
        if len(seq_initial) > raw_capacity:
            _note(diagnostics, "initial_exceeds_capacity")
            return None
        capacity = raw_capacity
        bounded = True
    elif bounded_signal:
        _note(diagnostics, "index_pointer_unsupported" if index_pointer else "bounded_conditions_missing")
        return None

    result_spec = declared.get(result_field) if result_field else None
    initial_result_known = False
    initial_result_value = None
    empty_result = UNKNOWN
    push_result = UNKNOWN
    if result_field is not None:
        if result_field in initial:
            value = initial[result_field]
            if not _fits_spec(value, result_spec):
                result_field = None
                result_spec = None
            else:
                initial_result_known = True
                initial_result_value = value
        if result_field is not None:
            empty_result = _empty_result_value(result_spec)
            push_result = None if _fits_spec(None, result_spec) else UNKNOWN

    initial_accepted_known = False
    initial_accepted_value = None
    if accepted_field is not None:
        if accepted_field in initial:
            value = initial[accepted_field]
            if accepted_enum is not None:
                if value == accepted_enum["success"]:
                    initial_accepted_known = True
                    initial_accepted_value = True
                elif value == accepted_enum["failure"]:
                    initial_accepted_known = True
                    initial_accepted_value = False
                else:
                    accepted_field = None
                    accepted_enum = None
            elif type(value) is bool:
                initial_accepted_known = True
                initial_accepted_value = value
            else:
                accepted_field = None

    if count_field is not None and count_field in initial:
        value = initial[count_field]
        if not _number_ok(value) or value != len(seq_initial):
            count_field = None

    if empty_field is not None and empty_field in initial:
        value = initial[empty_field]
        if type(value) is not bool or value is not (len(seq_initial) == 0):
            empty_field = None

    derived_fields = []
    for name, spec in declared.items():
        if name in {sequence_field, result_field, accepted_field, empty_field, count_field}:
            continue
        role = _derived_role(name, spec, kind)
        if role is not None:
            derived_fields.append({"field": name, "role": role, "spec": spec})

    primary_input = _primary_input(controls)
    initial_input_known = False
    initial_input_value = None
    if primary_input is not None:
        if primary_input["value"] is not None:
            initial_input_known = True
            initial_input_value = primary_input["value"]

    return {
        "kind": kind,
        "item_kind": item_kind,
        "sequence_field": sequence_field,
        "seq_initial": list(seq_initial),
        "result_field": result_field,
        "result_spec": result_spec,
        "initial_result_known": initial_result_known,
        "initial_result_value": initial_result_value,
        "empty_result": empty_result,
        "push_result": push_result,
        "accepted_field": accepted_field,
        "accepted_enum": accepted_enum,
        "initial_accepted_known": initial_accepted_known,
        "initial_accepted_value": initial_accepted_value,
        "count_field": count_field,
        "empty_field": empty_field,
        "derived_fields": derived_fields,
        "capacity": capacity,
        "bounded": bounded,
        "primary_input": primary_input,
        "initial_input_known": initial_input_known,
        "initial_input_value": initial_input_value,
    }


def _resolve_control(selector, by_id):
    if type(selector) is not str or _SELECTOR_RE.fullmatch(selector) is None:
        return None
    if selector[0] != "#":
        return None
    matches = by_id.get(selector[1:])
    if not matches or len(matches) != 1:
        return None
    return matches[0]


def _classify_control(control, kind):
    label = _text(control["label"])
    ident = _id_text(control["id"])
    ident_tokens = ident.split()
    text = (label + " " + ident).strip()
    ops = set()
    if not _RESET_EXCLUDE.search(text) and (
        _RESET_ZH.search(label)
        or _RESET_ZH.search(ident)
        or _RESET_EN.search(ident)
        or _RESET_EN.search(label)
    ):
        ops.add("reset")
    peek_like = bool(_PEEK_RE.search(text)) and not (
        _RESET_ZH.search(text)
        or _RESET_EN.search(text)
        or _GENERIC_ADD_ZH.search(text)
        or _GENERIC_REMOVE_ZH.search(text)
        or _STACK_PUSH_ZH.search(text)
        or _STACK_POP_ZH.search(text)
        or _QUEUE_PUSH_ZH.search(text)
        or _QUEUE_POP_ZH.search(text)
        or _PUSH_EN.search(text)
        or _POP_EN.search(text)
    )
    if peek_like:
        if _PEEK_READ_RE.search(text):
            ops.add("peek")
    else:
        if kind == STACK:
            if not _STACK_OTHER_STRUCTURE.search(text):
                push_bad = bool(_STACK_BOTTOM_PUSH.search(label)) or (
                    "bottom" in ident_tokens
                    and any(token in _PUSH_TOKENS for token in ident_tokens)
                )
                pop_bad = bool(_STACK_BOTTOM_POP.search(label)) or (
                    "bottom" in ident_tokens
                    and any(token in _POP_TOKENS for token in ident_tokens)
                )
                if not push_bad and (
                    _STACK_PUSH_ZH.search(text)
                    or _PUSH_EN.search(label)
                    or _PUSH_EN.search(ident)
                    or (
                        _GENERIC_ADD_ZH.search(text)
                        and not _STACK_POP_ZH.search(text)
                    )
                ):
                    ops.add("push")
                if not pop_bad and (
                    _STACK_POP_ZH.search(text)
                    or _POP_EN.search(label)
                    or _POP_EN.search(ident)
                    or (
                        _GENERIC_REMOVE_ZH.search(text)
                        and not _GENERIC_ADD_ZH.search(text)
                    )
                ):
                    ops.add("pop")
        else:
            if not re.search(r"栈|\bstack\b", text, re.I):
                push_bad = bool(_QUEUE_PUSH_WRONG_SIDE.search(label)) or (
                    any(token in ("front", "head") for token in ident_tokens)
                    and any(token in _PUSH_TOKENS for token in ident_tokens)
                )
                pop_bad = bool(_QUEUE_POP_WRONG_SIDE.search(label)) or (
                    any(token in ("back", "tail", "rear") for token in ident_tokens)
                    and any(token in _POP_TOKENS for token in ident_tokens)
                )
                if not push_bad and (
                    _QUEUE_PUSH_ZH.search(text)
                    or _QUEUE_PUSH_EN.search(ident)
                    or _QUEUE_PUSH_EN.search(label)
                    or _PUSH_EN.search(label)
                    or _PUSH_EN.search(ident)
                    or (
                        _GENERIC_ADD_ZH.search(text)
                        and not _QUEUE_POP_ZH.search(text)
                    )
                ):
                    ops.add("push")
                if not pop_bad and (
                    _QUEUE_POP_ZH.search(text)
                    or _QUEUE_POP_EN.search(ident)
                    or _QUEUE_POP_EN.search(label)
                    or _POP_EN.search(label)
                    or _POP_EN.search(ident)
                    or (
                        _GENERIC_REMOVE_ZH.search(text)
                        and not _GENERIC_ADD_ZH.search(text)
                        and not _QUEUE_PUSH_ZH.search(text)
                    )
                ):
                    ops.add("pop")
    return next(iter(ops)) if len(ops) == 1 else None


def _convert_input(raw, item_kind):
    if type(raw) is not str or len(raw) > MAX_STRING:
        return False, None
    if item_kind == "string":
        return True, raw
    if _NUMBER_RE.fullmatch(raw) is None:
        return False, None
    try:
        if _INT_RE.fullmatch(raw):
            value = int(raw)
            if abs(value) > MAX_SAFE_INT:
                return False, None
            return True, value
        value = float(raw)
        if not math.isfinite(value):
            return False, None
        return True, value
    except ValueError:
        return False, None


def _compare(expected, computed, depth, budget):
    if budget[0] <= 0 or depth > MAX_DEPTH:
        return None, None
    budget[0] -= 1
    expected_type = _json_type(expected)
    computed_type = _json_type(computed)
    if expected_type is None or computed_type is None:
        return None, None
    if expected_type != computed_type:
        return False, "type_mismatch"
    if expected_type == "null":
        return True, None
    if expected_type == "boolean":
        return (True, None) if expected == computed else (False, "value_mismatch")
    if expected_type == "number":
        return (True, None) if expected == computed else (False, "value_mismatch")
    if expected_type == "string":
        if len(expected) > MAX_STRING or len(computed) > MAX_STRING:
            return None, None
        return (True, None) if expected == computed else (False, "value_mismatch")
    if expected_type == "array":
        if len(expected) > MAX_ITEMS or len(computed) > MAX_ITEMS:
            return None, None
        if len(expected) != len(computed):
            return False, "length_mismatch"
        for left, right in zip(expected, computed):
            same, reason = _compare(left, right, depth + 1, budget)
            if same is None:
                return None, None
            if not same:
                return False, reason
        return True, None
    if len(expected) > MAX_FIELDS or len(computed) > MAX_FIELDS:
        return None, None
    if any(type(key) is not str for key in expected) or any(
        type(key) is not str for key in computed
    ):
        return None, None
    if set(expected.keys()) != set(computed.keys()):
        return False, "field_set_mismatch"
    for key in sorted(expected):
        same, reason = _compare(expected[key], computed[key], depth + 1, budget)
        if same is None:
            return None, None
        if not same:
            return False, reason
    return True, None


class _Collector:
    def __init__(self):
        self.conflicts = []
        self._seen = set()

    def add(self, case_index, step_index, reasons):
        for reason in REASONS:
            if reason not in reasons:
                continue
            key = (case_index, step_index, reason)
            if key in self._seen or len(self.conflicts) >= MAX_CONFLICTS:
                continue
            self._seen.add(key)
            self.conflicts.append(
                {"case_index": case_index, "step_index": step_index, "reason": reason}
            )

    def extend(self, other):
        for item in other.conflicts:
            self.add(item["case_index"], item["step_index"], [item["reason"]])


def _compare_assertion(expected, values, case_index, step_index, budget, collector):
    """比较单个断言对象；返回是否完整（全部字段可判定）。冲突另行记录。"""
    if type(expected) is not dict or len(expected) > MAX_FIELDS:
        return False, True
    complete = True
    reasons = set()
    for key, value in expected.items():
        if type(key) is not str:
            complete = False
            continue
        if key not in values:
            complete = False
            continue
        computed = values[key]
        if computed is UNKNOWN:
            complete = False
            continue
        same, reason = _compare(value, computed, 0, budget)
        if same is None:
            complete = False
            continue
        if not same:
            reasons.add(reason or "value_mismatch")
    if reasons:
        collector.add(case_index, step_index, reasons)
    return complete, False


def _state_values(model, state):
    values = {model["sequence_field"]: list(state["seq"])}
    if model["result_field"] is not None and state["result"] is not UNKNOWN:
        values[model["result_field"]] = state["result"]
    if model["accepted_field"] is not None and state["accepted"] is not UNKNOWN:
        enum = model.get("accepted_enum")
        if isinstance(enum, dict):
            values[model["accepted_field"]] = (
                enum["success"] if state["accepted"] else enum["failure"]
            )
        else:
            values[model["accepted_field"]] = state["accepted"]
    if model["count_field"] is not None:
        values[model["count_field"]] = len(state["seq"])
    if model["empty_field"] is not None:
        values[model["empty_field"]] = len(state["seq"]) == 0
    for entry in model.get("derived_fields") or []:
        seq = state["seq"]
        spec = entry["spec"]
        if not seq:
            value = _empty_result_value(spec)
        else:
            role = entry["role"]
            element = seq[0] if role in ("front", "bottom") else seq[-1]
            value = element if _fits_spec(element, spec) else UNKNOWN
        if value is not UNKNOWN:
            values[entry["field"]] = value
    return values


def _new_state(model):
    return {
        "seq": list(model["seq_initial"]),
        "result": (
            model["initial_result_value"]
            if model["initial_result_known"]
            else UNKNOWN
        ),
        "accepted": (
            model["initial_accepted_value"]
            if model["initial_accepted_known"]
            else UNKNOWN
        ),
        "pending": (
            model["initial_input_value"]
            if model["initial_input_known"]
            else UNKNOWN
        ),
    }


def _reset_pending(model, state):
    pending = state["pending"]
    if (
        pending is not UNKNOWN
        and model["initial_input_known"]
        and pending == model["initial_input_value"]
    ):
        state["pending"] = model["initial_input_value"]
    else:
        state["pending"] = UNKNOWN


def _apply_op(model, state, op):
    """执行一项独立语义操作；无法独立判定时返回 False 表示该用例中止。"""
    if op == "push":
        pending = state["pending"]
        if pending is UNKNOWN:
            return False
        ok, element = _convert_input(pending, model["item_kind"])
        if not ok:
            return False
        if model["bounded"] and len(state["seq"]) >= model["capacity"]:
            if model["accepted_field"] is not None:
                state["accepted"] = False
            if model["result_field"] is not None:
                state["result"] = model["push_result"]
            return True
        if len(state["seq"]) >= MAX_ITEMS:
            return False
        state["seq"].append(element)
        if model["accepted_field"] is not None:
            state["accepted"] = True
        if model["result_field"] is not None:
            state["result"] = model["push_result"]
        return True
    if op == "pop":
        if state["seq"]:
            value = state["seq"].pop() if model["kind"] == STACK else state["seq"].pop(0)
            if model["accepted_field"] is not None:
                state["accepted"] = True
            if model["result_field"] is not None:
                state["result"] = (
                    value
                    if _fits_spec(value, model["result_spec"])
                    else UNKNOWN
                )
        else:
            if model["accepted_field"] is not None:
                state["accepted"] = False
            if model["result_field"] is not None:
                state["result"] = model["empty_result"]
        return True
    if op == "peek":
        if state["seq"]:
            value = (
                state["seq"][0] if model["kind"] == QUEUE else state["seq"][-1]
            )
            if model["accepted_field"] is not None:
                state["accepted"] = True
            if model["result_field"] is not None:
                state["result"] = (
                    value
                    if _fits_spec(value, model["result_spec"])
                    else UNKNOWN
                )
        else:
            if model["accepted_field"] is not None:
                state["accepted"] = False
            if model["result_field"] is not None:
                state["result"] = model["empty_result"]
        return True
    if op == "reset":
        state["seq"] = list(model["seq_initial"])
        if model["accepted_field"] is not None:
            state["accepted"] = True
        if model["result_field"] is not None:
            state["result"] = (
                model["initial_result_value"]
                if model["initial_result_known"]
                else UNKNOWN
            )
        _reset_pending(model, state)
        return True
    return False


def _audit_case(case, case_index, model, by_id, collector, diagnostics=None):
    if type(case) is not dict:
        _note(diagnostics, "case_invalid")
        return False
    name = case.get("name")
    if type(name) is not str or not name.strip():
        _note(diagnostics, "case_invalid")
        return False
    steps = case.get("steps")
    if type(steps) is not list or not steps or len(steps) > MAX_STEPS:
        _note(diagnostics, "case_invalid")
        return False
    expected_terminal = case.get("expected")
    if type(expected_terminal) is not dict or not expected_terminal:
        _note(diagnostics, "case_invalid")
        return False
    if len(expected_terminal) > MAX_FIELDS:
        _note(diagnostics, "case_invalid")
        return False

    restore_after = None
    if "restoreAfter" in case:
        position = case["restoreAfter"]
        if (
            type(position) is not int
            or not 1 <= position <= len(steps)
            or type(steps[position - 1]) is not dict
            or type(steps[position - 1].get("expected")) is not dict
        ):
            _note(diagnostics, "restore_invalid")
            return False
        restore_after = position

    state = _new_state(model)
    budget = [MAX_COMPARE_NODES]
    complete = True
    ops_done = 0
    case_collector = _Collector()

    for position, step in enumerate(steps, 1):
        if type(step) is not dict:
            _note(diagnostics, "step_invalid")
            return False
        action = step.get("action")
        selector = step.get("selector")
        if action not in ("click", "advance", "select", "fill"):
            _note(diagnostics, "step_invalid")
            return False
        if type(selector) is not str or _SELECTOR_RE.fullmatch(selector) is None:
            _note(diagnostics, "step_invalid")
            return False

        if action in ("fill", "select"):
            value = step.get("value", "")
            if type(value) is not str or len(value) > MAX_STRING:
                _note(diagnostics, "step_invalid")
                return False
            control = _resolve_control(selector, by_id)
            if control is None:
                _note(diagnostics, "selector_unresolved")
                return False
            if model["primary_input"] is None or control is not model["primary_input"]:
                _note(diagnostics, "input_control_unsupported")
                return False
            state["pending"] = value
        elif action == "click":
            control = _resolve_control(selector, by_id)
            if control is None:
                _note(diagnostics, "selector_unresolved")
                return False
            op = _classify_control(control, model["kind"])
            if op is None:
                _note(diagnostics, "control_unclassified")
                return False
            if not _apply_op(model, state, op):
                if op == "push":
                    _note(diagnostics, "input_value_unknown")
                else:
                    _note(diagnostics, "operation_unsupported")
                return False
            ops_done += 1
        else:
            # advance 需要 done 终态机语义，当前线性模拟器契约不推断该变体。
            _note(diagnostics, "advance_unsupported")
            return False

        if "expected" in step:
            step_complete, invalid = _compare_assertion(
                step.get("expected"),
                _state_values(model, state),
                case_index,
                position,
                budget,
                case_collector,
            )
            if invalid:
                _note(diagnostics, "assertion_incomplete")
                return False
            if not step_complete:
                complete = False
                _note(diagnostics, "assertion_incomplete")

        if restore_after == position:
            # 恢复会重建沙箱并注入当前快照，逻辑状态延续；输入框重置与否按歧义处理。
            _reset_pending(model, state)

    if ops_done == 0:
        complete = False
        _note(diagnostics, "no_operations")

    terminal_complete, invalid = _compare_assertion(
        expected_terminal,
        _state_values(model, state),
        case_index,
        None,
        budget,
        case_collector,
    )
    if invalid:
        _note(diagnostics, "assertion_incomplete")
        return False
    if not terminal_complete:
        complete = False
        _note(diagnostics, "assertion_incomplete")
    if not complete:
        _note(diagnostics, "case_incomplete")
        return False
    collector.extend(case_collector)
    return True


def _normalize_slot(slot):
    if slot is None:
        return {}
    return slot if type(slot) is dict else None


def audit_reference_coverage_report(
    *, instruction, slot, initial, controls, cases, snapshot_fields
):
    """与 audit_reference_coverage 同口径，另附固定原因码 diagnostics 供脱敏证据记录。"""
    diagnostics = []
    if type(cases) is not list or not cases:
        _note(diagnostics, "case_invalid")
        return {"status": "unsupported", "checked_count": 0, "conflicts": [],
                "diagnostics": diagnostics}
    normalized_slot = _normalize_slot(slot)
    if normalized_slot is None:
        _note(diagnostics, "invalid_input")
        return {"status": "unsupported", "checked_count": 0, "conflicts": [],
                "diagnostics": diagnostics}
    normalized_controls = _normalize_controls(controls)
    if normalized_controls is None:
        _note(diagnostics, "invalid_input")
        return {"status": "unsupported", "checked_count": 0, "conflicts": [],
                "diagnostics": diagnostics}
    model = _build_model(
        instruction, normalized_slot, initial, normalized_controls, snapshot_fields,
        diagnostics,
    )
    if model is None:
        return {"status": "unsupported", "checked_count": 0, "conflicts": [],
                "diagnostics": diagnostics}

    by_id = {}
    for control in normalized_controls:
        if control["id"]:
            by_id.setdefault(control["id"], []).append(control)

    collector = _Collector()
    checked = 0
    for index, case in enumerate(cases, 1):
        if index > MAX_CASES:
            _note(diagnostics, "case_limit")
            continue
        if _audit_case(case, index, model, by_id, collector, diagnostics):
            checked += 1

    conflicts = collector.conflicts
    if conflicts:
        status = "conflict"
    elif checked == len(cases):
        status = "verified"
        diagnostics = ["verified"]
    else:
        status = "partial"
        if not diagnostics:
            diagnostics = ["case_incomplete"]
    return {"status": status, "checked_count": checked, "conflicts": conflicts,
            "diagnostics": [code for code in diagnostics if code in DIAGNOSTIC_CODES][:12]}


def audit_reference_coverage(
    *, instruction, slot, initial, controls, cases, snapshot_fields
):
    """独立核对线性 FIFO 队列/LIFO 栈用例断言；返回仅含 status、checked_count、conflicts。"""
    report = audit_reference_coverage_report(
        instruction=instruction, slot=slot, initial=initial, controls=controls,
        cases=cases, snapshot_fields=snapshot_fields,
    )
    return {
        "status": report["status"],
        "checked_count": report["checked_count"],
        "conflicts": report["conflicts"],
    }
