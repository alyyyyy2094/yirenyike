"""在工作台对学生给出的具体题面做有界复算。"""
import re
import unicodedata

from app.services.learning_example_algorithms import circular_queue_trace, linear_probe_trace
from app.services.learning_shortest_path import answer_shortest_path
from app.services.learning_section_rules import _kmp_next


_NUMBER = r"-?[0-9]{1,9}(?![0-9])"
_HASH_SIZE = re.compile(rf"(?:哈希表长度|表长(?:度)?|表大小|表容量|散列表长度|哈希表(?:的)?容量)"
                        rf"\s*(?:是|为|[:=])?\s*({_NUMBER})")
_HASH_SLOTS = re.compile(rf"(?:哈希表|散列表)\s*(?:一共|总共|共有|有)?\s*({_NUMBER})\s*(?:个\s*)?(?:槽(?:位)?|格|位置)")
_HASH_KEYS = re.compile(r"(?:依次\s*(?:插入|放入)\s*(?:关键字|键)?\s*[:=]?|"
                        r"(?:插入顺序|插入序列|关键字序列|关键字)\s*(?:为|是|:)|"
                        r"先\s*(?:插入?|放入)\s*(?=-?\d))")
_HASH_SUBSEQUENT = re.compile(r"(?:然后|接着|再|最后)\s*(?:插入?|放入)")
_HASH_PREFIX = re.compile(rf"(?:只算|算|统计|计|截止)?(?:插入?|放入)?(?:到|截至)\s*(?:插入?|放入)?\s*"
                          rf"(?:关键字\s*)?({_NUMBER})\s*(?:为止|(?=(?:共|累计|一共|的?冲突)))|"
                          rf"(?:插入?|放入)\s*(?:关键字\s*)?({_NUMBER})\s*之前")
_HASH_PREFIX_STEPS = re.compile(r"(?:前\s*(\d{1,4})\s*次插入|(?:截至|到)\s*第\s*(\d{1,4})\s*次插入\s*为止)")
_HASH_KEYS_END = re.compile(rf"[。\n!?！？；;]|(?:为什么|为啥|请问|问|求|计算|采用|使用|共发生|一共|"
                             rf"第\s*\d+\s*(?:次插入|个关键字)|最终|最后(?!\s*(?:插|放))|给出|写出|"
                             rf"(?:累计|总)?冲突(?:总)?次数)|(?:[,，]\s*)(?=(?:键|关键字)?\s*{_NUMBER}\s*"
                             rf"(?:最终|最后|的)?\s*(?:落|存|写|插入时|在哪|位置|下标|分别))")
_HASH_FORMULA = re.compile(r"(?:H(?:ash)?\s*\(\s*(?:key|k|x|关键字)\s*\)|H)\s*=\s*([^,，、。；;\n？?]+)", re.I)
_MODULO = re.compile(r"(?:key|k|x|关键字)\s*(?:mod|%|取模)\s*(\d{1,4})\s*", re.I)
_HASH_TARGETS = (
    re.compile(rf"(?:关键字|键)\s*({_NUMBER})"),
    re.compile(rf"({_NUMBER})\s*(?:最后|最终|的)?\s*(?:落|存|写(?:入|到|哪)|插在哪|插入时|探测|在哪|位置|下标)"),
    re.compile(rf"插入\s*({_NUMBER})\s*(?:时|后)(?=\s*(?:发生|有|会|共|冲突|探测))"),
)
_COLLISIONS = re.compile(r"冲突(?:的)?(?:总)?(?:次数|数|了?几次|了?多少次)|(?:几次|多少次)冲突")
_HASH_LOCATIONS = re.compile(r"落|存(?:在|哪|储)|写(?:入|到|哪)|在(?:哪|第)|位置|下标")
_HASH_SEVERAL_KEYS = re.compile(rf"((?:{_NUMBER}\s*(?:、|和|与|及)\s*)+{_NUMBER})\s*(?:分别|各自)")
_LINEAR = re.compile(r"线性(?:探测|开放定址)")
_HASH_OTHER = re.compile(r"二次探测|平方探测|链地址|拉链法|双重散列|双散列|再散列|向左探测|倒序探测|非空表|已有关键字|初始占用|原有关键字")
_QUEUE_SIZE = re.compile(rf"(?:队列长度|容量|队列大小|数组长度)\s*(?:是|为|[:=])?\s*({_NUMBER})")
_QUEUE_LIST = re.compile(r"(?:操作序列|操作顺序|操作)\s*(?:为|是|:)|依次(?:执行)?")
_QUEUE_VALUE = rf"(?:{_NUMBER}|[A-Za-z](?![A-Za-z0-9]))"
_ENQUEUE = re.compile(rf"(?:入队|enqueue)\s*[:=(]?\s*({_QUEUE_VALUE})\s*\)?", re.I)
_DEQUEUE = re.compile(r"(?:出队|dequeue(?:\s*\(\s*\))?)", re.I)
_STEP_NUMBER = r"(?:\d{1,4}|[一二三四五六七八九两十]{1,3})"
_SERIES = rf"{_STEP_NUMBER}(?:\s*(?:、|和|及|与)\s*{_STEP_NUMBER})*"
_QUEUE_STEP = re.compile(rf"(?:(?:第|(?<=[和与及]))\s*({_SERIES})\s*(?:步|个操作|次(?:操作)?)|"
                         rf"完成\s*({_STEP_NUMBER})\s*步后)")
_QUEUE_END = re.compile(rf"[。!?！？]|(?:请问|试问|问|求|计算|为什么|此时|最后|最终|执行完|下一步|"
                        rf"第\s*{_SERIES}\s*(?:步|个操作|次)|(?:完成|执行)后|之后|以后|"
                        r"后?(?=\s*(?:front|rear|count|元素个数|队头下标|队列内容|队头元素)))", re.I)
_QUEUE_FIELD = re.compile(r"(?<![A-Za-z])(?:front|rear|count)(?![A-Za-z])|元素个数|队头下标|下一写入下标|队列内容|元素顺序|队头元素", re.I)
_QUEUE_OTHER = re.compile(r"空一槽|空一格|牺牲一个|非空队列|链队列|双端队列|优先队列|队满覆盖|覆盖队头|队满扩容|"
                          r"rear\s*指向\s*队尾元素", re.I)
_PATTERN = re.compile(r"(?:模式串\s*(?:P\b)?|(?<![A-Za-z])P\s*(?=[=:]))\s*(?:是|为|[:=])?\s*"
                      r"(?:['\"「“]([^'\"」”\n]+)['\"」”]|([A-Za-z0-9]+))", re.I)
_BARE_PATTERN = re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9]{2,64})\s*的?\s*next\s*(?=[\[(])", re.I)
_NEXT_INDEX = re.compile(r"\bnext\s*(?:[\[(]\s*(-?\d{1,4})\s*[\])]|(-?\d{1,4})(?![A-Za-z0-9]))", re.I)
_NEXT_TAIL = re.compile(r"^\s*(?:、|和|与|及|以及)\s*\[\s*(-?\d{1,4})\s*\]")
_NEXT_ORDINAL = re.compile(rf"第\s*({_SERIES})\s*(?:项|位|个值)")
_NEXT_CONVENTION = re.compile(r"(?:约定|定义|口径|且|并且|规定)\s*next\s*\[\s*1\s*\]\s*=\s*0", re.I)
_NEXT_OTHER = re.compile(r"nextval|\bLPS\b|前缀函数|首次匹配|匹配位置|比较次数|下标(?:从|由)\s*0|next\s*\[\s*0\s*\]|"
                         r"(?:约定|采用|假定|按)\s*next\s*\[\s*1\s*\]\s*=\s*-\d+", re.I)
_NO_FINAL = re.compile(r"只(?:给|要|说|看)(?:我)?(?:一个|一点)?(?:提示|思路)|"
                       r"(?:别|不要|不用|暂不|先不|不直接)\s*(?:(?:直接|告诉我|给我|透露|给|说出|说|看|把)\s*)*"
                       r"(?:最终|完整)?(?:答案|结果|算完|完整推导)")
_HINT = re.compile(r"提示|给(?:个|一点)思路|下一步(?:怎么|如何)")
_ANSWER_WITHOUT_HINT = re.compile(r"不用提示|不需要提示|不要提示|(?:直接|现在|这次|可以)(?:给|说|回答|告诉我)"
                                  r"(?:出)?(?:最终)?(?:答案|结果)|直接算")
_FOLLOWUP = {
    "hash_size": _HASH_SIZE,
    "hash_keys": re.compile(_HASH_KEYS.pattern + r"\s*[\[(]?\s*" + _NUMBER + r"[0-9\s,，、及和()\[\]-]*"),
    "hash_method": re.compile(r"(?:(?:冲突处理(?:方法)?|探测方法)\s*)?(?:用|是|为|[:=])?\s*线性探测"),
    "queue_size": _QUEUE_SIZE,
    "queue_operations": re.compile(r"(?:操作(?:序列|顺序)?\s*(?:为|是|:)|依次执行).+"),
    "pattern": _PATTERN,
}
_MAX_ITEMS = 64
_MAX_CAPACITY = 128
_FOLLOW_ON = re.compile(r"^(?:那(?:么)?|同一题|沿用|还是那道题|接着|继续问|上[面次轮]的题|刚才(?:那道|的)?题)|呢[。？?!！ ]*$")
_CHANGED = re.compile(r"换成|改成|改为|如果|假设|要是|不再|从今|换一道")
_DIGITS = {char: value for value, char in enumerate("零一二三四五六七八九")} | {"两": 2}


def _reply(algorithm, status, reply):
    return {"algorithm": algorithm, "status": status, "reply": reply}


def _clarify(algorithm, text, field, reply):
    return {**_reply(algorithm, "clarify", reply), "missing": field, "_question": text}


def _numbers(pattern, text):
    return list(dict.fromkeys(int(match[1]) for match in pattern.finditer(text)))


def _hint_only(text, default=False):
    if _NO_FINAL.search(text):
        return True
    if _ANSWER_WITHOUT_HINT.search(text):
        return False
    return default or bool(_HINT.search(text))


def _complete(algorithm, requested, details, basis, facts, *, hint=False):
    """每个解析出来的子问题都有对应片段，才返回完整的回答或提示。"""
    if list(details) != list(requested) or not all(details.values()):
        return _reply(algorithm, "unsupported", "这句话里还有一项未能定位，请把要问的步骤或结果分别写出。")
    reply = "\n\n".join([*details.values(), basis]).strip()
    return {**_reply(algorithm, "hint" if hint else "answered", reply), "parts": list(requested), "_facts": facts}


def _insertions(text, marker):
    tail = text[marker.end():].lstrip(" :\t\n")
    ends = [match.start() for pattern in (_HASH_KEYS_END, _HASH_PREFIX, _HASH_PREFIX_STEPS)
            if (match := pattern.search(tail))]
    # “12 和 62 分别……”是查询中的两个关键字，属于问句。
    if group := _HASH_SEVERAL_KEYS.search(tail):
        if group.start() and tail[:group.start()].rstrip().endswith((",", "，", "。", "\n")):
            ends.append(group.start())
    end = min(ends, default=len(tail))
    raw = _HASH_SUBSEQUENT.sub(",", tail[:end]).strip(" :[,]()，、后")
    question = text[:marker.start()] + tail[end:]
    values = [part for part in re.split(r"[,，、及和\s]+", raw) if part]
    if not values or not all(re.fullmatch(_NUMBER, value) for value in values):
        return [], question
    return list(map(int, values)), question


def _hash_facts(text):
    algorithm = "hash_probe"
    issues = _HASH_OTHER.search(text)
    if issues:
        return _reply(algorithm, "unsupported", f"题面涉及「{issues[0]}」。当前可核对从空表开始的线性探测，"
                                                "请给出这种口径的题目。")
    sizes = list(dict.fromkeys(_numbers(_HASH_SIZE, text) + _numbers(_HASH_SLOTS, text)))
    keys_match = _HASH_KEYS.search(text)
    if len(sizes) > 1:
        return _reply(algorithm, "unsupported", "题面出现了不同的表长，请保留实际使用的表长后重发。")
    if not sizes:
        return _clarify(algorithm, text, "hash_size", "哈希表的长度是多少？补上表长后就能核对探测和回绕。")
    size = sizes[0]
    if not 2 <= size <= _MAX_CAPACITY:
        return _reply(algorithm, "unsupported", f"请给出 2 到 {_MAX_CAPACITY} 之间的表长。")
    if not keys_match:
        return _clarify(algorithm, text, "hash_keys", "关键字按什么顺序插入？可以回复「依次插入 26、12、62」。")
    if not _LINEAR.search(text):
        return _clarify(algorithm, text, "hash_method", "发生冲突时用线性探测吗？如果是，请回复「冲突处理是线性探测」。")
    keys, question = _insertions(text, keys_match)
    if not 1 <= len(keys) <= min(size, _MAX_ITEMS) or len(set(keys)) != len(keys):
        return _reply(algorithm, "unsupported", "请给出互不相同的关键字，插入数量需在表容量内。")
    formula = _HASH_FORMULA.search(text)
    if formula and not (modulo := _MODULO.fullmatch(formula[1].strip())):
        return _reply(algorithm, "unsupported", "当前支持形如 H(key)=key mod m 的散列函数，请补充这样的公式。")
    divisor = int(modulo[1]) if formula else size
    if not 1 <= divisor <= size:
        return _reply(algorithm, "unsupported", "散列函数的模数需要在 1 和表长之间。回绕始终按表长计算。")
    return {"size": size, "keys": keys, "divisor": divisor}, question


def _hash_requests(question, keys):
    """区分单次、截至某个关键字及整组统计。目标均来自原问句。"""
    requests = {}
    last_target = None
    clauses = re.split(r"[。！？!?；;\n,，]+|以及|并且|另外|还有", question)
    for clause in clauses:
        if re.search(r"装填因子|负载因子|删除后|查找失败|探测(?:的)?次数", clause):
            raise ValueError("目前能核对插入落点与冲突次数。这条消息还包含其他操作或统计，请把要问的部分分开发。")
        collisions = bool(_COLLISIONS.search(clause))
        if collisions and (prefix_steps := _HASH_PREFIX_STEPS.search(clause)):
            count = int(prefix_steps[1] or prefix_steps[2])
            if not 1 <= count <= len(keys):
                raise ValueError(f"题面只有 {len(keys)} 次插入，请核对统计边界。")
            requests[f"前 {count} 次插入的累计冲突"] = ("through", keys[count - 1])
            continue
        if boundary := _HASH_PREFIX.search(clause):
            target = int(boundary[1] or boundary[2])
            if target not in keys:
                raise ValueError(f"插入序列里没有关键字 {target}，请核对统计边界。")
            if collisions:
                if boundary[2]:
                    requests[f"插入 {target} 之前的累计冲突"] = ("before", target)
                else:
                    requests[f"插入至 {target} 的累计冲突"] = ("through", target)
                continue
            if not _HASH_LOCATIONS.search(clause):
                raise ValueError("要核对截止该关键字的冲突次数，还是某个关键字的落点？请明确要算的量。")
        if group := _HASH_SEVERAL_KEYS.search(clause):
            targets = [int(value) for value in re.findall(_NUMBER, group[1])]
        else:
            target = next((int(match[1]) for pattern in _HASH_TARGETS if (match := pattern.search(clause))), None)
            order = re.search(r"第\s*(\d{1,4})\s*(?:次插入|个关键字)", clause)
            if target is None and order:
                number = int(order[1])
                if not 1 <= number <= len(keys):
                    raise ValueError(f"题面只有 {len(keys)} 次插入，请核对所问的次数。")
                target = keys[number - 1]
            if target is None and re.search(r"最后(?:一|那一)个(?:关键字|键)|最后一次插入", clause):
                target = keys[-1]
            if target is None and re.search(r"它|该关键字|这个关键字", clause):
                target = last_target
            targets = [target] if target is not None else []
        for target in targets:
            if target not in keys:
                raise ValueError(f"插入序列里没有关键字 {target}，请核对要问的关键字。")
            last_target = target
            if not collisions or _HASH_LOCATIONS.search(clause):
                requests[f"关键字 {target} 的落点"] = ("slot", target)
            if collisions:
                requests[f"插入 {target} 时的冲突"] = ("key_count", target)
        if collisions and not targets:
            requests["整组插入的冲突次数"] = ("total", None)
    return requests or {"整组插入的落点": ("placements", None)}


def _hash_target_reply(target, index, keys, paths, divisor):
    path = paths[index]
    occupied = {previous[-1]: key for key, previous in zip(keys[:index], paths[:index])}
    bumps = "、".join(f"下标 {slot} 已被 {occupied[slot]} 占用" for slot in path[:-1])
    blocked = f"{bumps}。探测顺序为 {' → '.join(map(str, path))}。" if bumps else ""
    return f"{target} mod {divisor} = {path[0]}。{blocked}下标 {path[-1]} 为空，所以写入这里。"


def _hash_problem(text, facts=None, *, hint_default=False):
    algorithm = "hash_probe"
    if facts is None:
        parsed = _hash_facts(text)
        if isinstance(parsed, dict):
            return parsed
        facts, question = parsed
    else:
        question = text
    size, keys, divisor = facts["size"], facts["keys"], facts["divisor"]
    try:
        requests = _hash_requests(question, keys)
    except ValueError as error:
        return _reply(algorithm, "unsupported", str(error))
    hint = _hint_only(text, hint_default)
    intro = f"从空表开始，表长 {size}，按 H(key)=key mod {divisor} 做线性探测。"
    paths = linear_probe_trace(size, keys, modulus=divisor) if not hint else []
    details = {}
    explained = set()
    for label, (kind, target) in requests.items():
        index = keys.index(target) if target is not None else None
        if hint:
            if kind in ("through", "before", "total"):
                details[label] = f"核对{label}时，每遇到一个已占用位置记一次。按题目要求的范围停止累计。"
            else:
                focus = target if target is not None else keys[0]
                details[label] = (f"核对{label}时，先对 {focus} 取余，看起始槽被谁占用。"
                                  f"若被占，用 (当前下标 + 1) mod {size} 找下一格。")
        elif kind == "placements":
            placements = "、".join(f"{key} → 下标 {path[-1]}" for key, path in zip(keys, paths))
            details[label] = "按插入顺序，" + placements + "。"
        elif kind in ("through", "before", "total"):
            end = index + int(kind == "through") if index is not None else len(keys)
            total = sum(len(path) - 1 for path in paths[:end])
            steps = "、".join(f"插入 {key} 时 {len(path) - 1} 次" for key, path in zip(keys[:end], paths[:end]) if len(path) > 1)
            title = f"{label}共 **{total} 次**。" if index is not None else f"**共 {total} 次冲突。**"
            details[label] = title + " " + (steps or "该范围内没有冲突。")
        else:
            path = paths[index]
            title = (f"插入 {target} 时发生 **{len(path) - 1} 次冲突**。" if kind == "key_count"
                     else f"关键字 {target} 写入下标 **{path[-1]}**。")
            details[label] = (title if target in explained else
                              title + "\n\n" + _hash_target_reply(target, index, keys, paths, divisor))
            explained.add(target)
    return _complete(algorithm, requests, details, intro, facts, hint=hint)


def _queue_operations(text):
    marker = _QUEUE_LIST.search(text)
    first = marker or _ENQUEUE.search(text) or _DEQUEUE.search(text)
    if not first:
        return []
    tail = _QUEUE_END.split(text[first.end() if marker else first.start():].lstrip(), maxsplit=1)[0]
    tokens = re.split(r"\s*(?:[,，、；;→\n]|然后|接着|再(?=入队|出队))\s*", tail.strip(" :[]()"))
    operations = []
    for token in tokens:
        token = token.strip().removeprefix("再").strip()
        if not token:
            continue
        if _DEQUEUE.fullmatch(token):
            operations.append(None)
        elif match := _ENQUEUE.fullmatch(token):
            value = match[1]
            operations.append(value if value.isalpha() else int(value))
        elif re.fullmatch(_QUEUE_VALUE, token):
            operations.append(token if token.isalpha() else int(token))
        else:
            return None
    return operations


def _queue_facts(text):
    algorithm = "circular_queue"
    initial = _QUEUE_LIST.split(text, maxsplit=1)[0]
    nonempty = re.search(r"(?:初始|开始时)[^。\n]{0,60}(?:front|rear|count)\s*=\s*[1-9]", initial, re.I)
    if _QUEUE_OTHER.search(text) or nonempty:
        return _reply(algorithm, "unsupported", "这题使用了不同的队列约定。当前能复算从 front=rear=count=0 开始、"
                                                "用计数器区分空满的循环队列。")
    sizes, operations = _numbers(_QUEUE_SIZE, text), _queue_operations(text)
    if len(sizes) > 1:
        return _reply(algorithm, "unsupported", "题面给出了不同的容量，请保留实际使用的容量后重发。")
    if not sizes:
        return _clarify(algorithm, text, "queue_size", "循环队列的容量是多少？这个值决定下标什么时候回绕。")
    if operations is None:
        return _reply(algorithm, "unsupported", "操作序列里有一项无法核对。请按「入队 1、出队、入队 4」的格式重发题面。")
    if not operations:
        return _clarify(algorithm, text, "queue_operations", "请按顺序补上入队与出队操作，例如「操作为入队 1、出队、入队 4」。")
    capacity = sizes[0]
    if not 1 <= capacity <= _MAX_CAPACITY or len(operations) > _MAX_ITEMS:
        return _reply(algorithm, "unsupported", f"可复算容量 1 到 {_MAX_CAPACITY}、至多 {_MAX_ITEMS} 步的循环队列。")
    return {"capacity": capacity, "operations": operations}, text


def _queue_fields(text):
    aliases = {"元素个数": "count", "队头下标": "front", "下一写入下标": "rear", "元素顺序": "队列内容"}
    names = (raw.lower() for raw in _QUEUE_FIELD.findall(text))
    return list(dict.fromkeys(aliases.get(name, name) for name in names))


def _step_numbers(group):
    for token in re.findall(_STEP_NUMBER, group):
        if token.isdecimal():
            yield int(token)
        elif token in _DIGITS:
            yield _DIGITS[token]
        else:
            left, sep, right = token.partition("十")
            if not sep or (left and left not in _DIGITS) or (right and right not in _DIGITS):
                raise ValueError(f"无法核对步号或下标「{token}」，请用数字重发。")
            yield _DIGITS.get(left, 1) * 10 + _DIGITS.get(right, 0)


def _queue_requests(question, count):
    if re.search(r"复杂度|出队顺序|删除全部", question):
        raise ValueError("目前能核对指定步骤后的指针、元素个数和队列内容。请把其他问题另发一条。")
    default = ["front", "rear", "count"]
    steps = {}
    references = list(_QUEUE_STEP.finditer(question))
    if references:
        pending = []
        for index, reference in enumerate(references):
            pending.extend(_step_numbers(reference[1] or reference[2]))
            next_start = references[index + 1].start() if index + 1 < len(references) else len(question)
            fields = _queue_fields(question[reference.end():next_start])
            if fields or index == len(references) - 1:
                for number in pending:
                    steps[number] = list(dict.fromkeys([*steps.get(number, []), *(fields or default)]))
                pending = []
    else:
        last_query = re.search(r"最终|最后|执行完|请问|求|计算|每一步", question)
        fields = _queue_fields(question[last_query.start():] if last_query else question) or default
        steps = dict.fromkeys(range(1, count + 1) if "每一步" in question else (count,), fields)
    if any(not 1 <= number <= count for number in steps):
        raise ValueError(f"题面只给了 {count} 步操作，请核对所问的全部步号。")
    if len(steps) > 12:
        raise ValueError("请先指定最多 12 步，便于逐步检查。")
    return {f"第 {number} 步 {'、'.join(fields)}": (number, fields) for number, fields in steps.items()}


def _queue_problem(text, facts=None, *, hint_default=False):
    algorithm = "circular_queue"
    if facts is None:
        parsed = _queue_facts(text)
        if isinstance(parsed, dict):
            return parsed
        facts, question = parsed
    else:
        question = text
    capacity, operations = facts["capacity"], facts["operations"]
    try:
        requests = _queue_requests(question, len(operations))
    except ValueError as error:
        return _reply(algorithm, "unsupported", str(error))
    intro = f"按容量 {capacity}、初始空队列和计数器区分空满的口径。rear 指向下一写入位置。"
    hint = _hint_only(text, hint_default)
    trace = circular_queue_trace(capacity, operations) if not hint else []
    details = {}
    for label, (number, fields) in requests.items():
        if hint:
            action = "出队" if operations[number - 1] is None else f"入队 {operations[number - 1]}"
            focus = []
            if "count" in fields:
                focus.append("成功入队才加 1，成功出队才减 1。")
            if set(fields) & {"front", "rear", "队列内容", "队头元素"}:
                focus.append(f"成功后只移动对应指针，移动后的下标对 {capacity} 取模。")
            if set(fields) & {"队列内容", "队头元素"}:
                focus.append("从新的 front 开始读取队列。")
            details[label] = (f"第 {number} 步是{action}。先用上一步的 count 判断操作能否执行。"
                              + "".join(focus) + "没有执行就保留原状态。")
            continue
        current = trace[number - 1]
        previous = trace[number - 2] if number > 1 else {"front": 0, "rear": 0, "count": 0}
        elements = [current["slots"][(current["front"] + offset) % capacity] for offset in range(current["count"])]
        values = {**current, "队头元素": str(elements[0]) if elements else "空",
                  "队列内容": " → ".join(map(str, elements)) if elements else "空"}
        value_text = "、".join(f"{field} = {values[field]}" for field in fields)
        changed = "、".join(f"{field} 从 {previous[field]} 变为 {current[field]}"
                           for field in ("front", "rear", "count") if previous[field] != current[field])
        reason = current["text"] + (changed + "。" if changed else "状态保持不变。")
        details[label] = f"第 {number} 步后，**{value_text}**。\n\n{reason}"
    return _complete(algorithm, requests, details, intro, facts, hint=hint)


def _given_pattern(text):
    pattern_match = _PATTERN.search(text)
    if pattern_match:
        return pattern_match[1] or pattern_match[2]
    short = _BARE_PATTERN.search(text)
    return short[1] if short and short[1].lower() != "kmp" else ""


def _kmp_facts(text):
    algorithm = "kmp_next"
    pattern = _given_pattern(text)
    if not pattern:
        return _clarify(algorithm, text, "pattern", "模式串 P 是什么？可以回复「模式串是 ABABA」。")
    if not 1 <= len(pattern) <= _MAX_ITEMS or not re.fullmatch(r"[A-Za-z0-9]+", pattern):
        return _reply(algorithm, "unsupported", f"请给出 1 到 {_MAX_ITEMS} 位的字母或数字模式串。")
    return {"pattern": pattern}, text


def _next_requests(text):
    query = _NEXT_CONVENTION.sub("", text)
    indices = []
    for reference in _NEXT_INDEX.finditer(query):
        indices.append(int(reference[1] or reference[2]))
        rest = query[reference.end():]
        while trail := _NEXT_TAIL.match(rest):
            indices.append(int(trail[1]))
            rest = rest[trail.end():]
    for reference in _NEXT_ORDINAL.finditer(query):
        indices.extend(_step_numbers(reference[1]))
    return list(dict.fromkeys(indices))


def _kmp_problem(text, facts=None, *, hint_default=False):
    algorithm = "kmp_next"
    if _NEXT_OTHER.search(text):
        return _reply(algorithm, "unsupported", "当前支持教材的 next 数组，下标从 1 开始且 next[1]=0。"
                                                "如使用其他数组或要检查整个匹配过程，请注明对应规则。")
    if facts is None:
        parsed = _kmp_facts(text)
        if isinstance(parsed, dict):
            return parsed
        facts, text = parsed
    pattern = facts["pattern"]
    try:
        indices = _next_requests(text)
    except ValueError as error:
        return _reply(algorithm, "unsupported", str(error))
    if any(index < 1 or index > len(pattern) for index in indices):
        return _reply(algorithm, "unsupported", f"{pattern} 有 {len(pattern)} 个字符，请核对 next 的下标，范围是 1 到 {len(pattern)}。")
    if len(indices) > 12:
        return _reply(algorithm, "unsupported", "请先指定最多 12 个下标，或直接问整个 next 数组。")
    hint = _hint_only(text, hint_default)
    basis = "按教材口径，下标从 1 开始。" if hint else "按教材口径下标从 1 开始，next[1]=0。"
    values = _kmp_next(pattern) if not hint else []
    requests = {f"next[{index}]": index for index in indices} or {"整个 next 数组": None}
    details = {}
    for label, index in requests.items():
        if index == 1:
            details[label] = ("先核对 next[1] 的初始约定。" if hint
                              else "**next[1] = 0**，这是教材的首项约定。")
        elif hint:
            focus = f"先写出 {label} 前面的片段「{pattern[:index - 1]}」。" if index else "从每个所求位置之前的字符开始。"
            details[label] = focus + "找最长相等的真前缀和真后缀，再按教材口径换算。"
        elif index is None:
            details[label] = (f"模式串 {pattern} 的 next 数组是 **[{', '.join(map(str, values))}]**。"
                              "从第二项起，把该位置前面片段的最长相等真前后缀长度加 1。")
        else:
            prefix = pattern[:index - 1]
            length = values[index - 1] - 1
            detail = f"最长相等真前后缀为「{prefix[:length]}」，长度 {length}" if length else "没有非空的相等真前后缀"
            details[label] = f"**{label} = {values[index - 1]}**。前面的片段是「{prefix}」，{detail}，把长度加 1。"
    return _complete(algorithm, requests, details, basis, facts, hint=hint)


_SOLVERS = {"hash_probe": _hash_problem, "circular_queue": _queue_problem, "kmp_next": _kmp_problem}


def _inherits_facts(algorithm, text):
    if algorithm not in _SOLVERS:
        return False
    if not _FOLLOW_ON.search(text) or _CHANGED.search(text):
        return False
    if algorithm == "kmp_next":
        return (not _given_pattern(text) and (_NEXT_INDEX.search(text) or _NEXT_ORDINAL.search(text))
                and not re.search(r"队列|哈希|散列", text))
    if algorithm == "circular_queue":
        return (not any(pattern.search(text) for pattern in (_QUEUE_SIZE, _QUEUE_LIST, _ENQUEUE, _QUEUE_OTHER))
                and (_QUEUE_STEP.search(text) or _QUEUE_FIELD.search(text))
                and not re.search(r"哈希|散列|\bnext", text, re.I))
    return (not any(pattern.search(text) for pattern in (_HASH_KEYS, _HASH_SIZE, _HASH_SLOTS, _HASH_FORMULA, _HASH_OTHER))
            and (any(pattern.search(text) for pattern in _HASH_TARGETS) or _HASH_PREFIX.search(text)
                 or _HASH_PREFIX_STEPS.search(text) or _COLLISIONS.search(text))
            and not re.search(r"队列|\bnext", text, re.I))


def answer_problem(message, recent=None):
    """补条件沿用待答题面。续问只继承同一题的已确认条件。"""
    text = unicodedata.normalize("NFKC", message).strip()
    shortest = answer_shortest_path(text)
    if shortest:
        return shortest
    if text.startswith("核对步骤"):
        return None
    if recent and recent.get("status") == "clarify" and len(text) <= 240:
        field = recent.get("missing")
        followup = _FOLLOWUP.get(field)
        answer = text.rstrip("。.?？!！")
        if field in ("hash_size", "queue_size") and re.fullmatch(_NUMBER, answer):
            answer = ("表长 " if field == "hash_size" else "容量 ") + answer
        if followup and followup.fullmatch(answer):
            return {**_SOLVERS[recent["algorithm"]](recent["_question"] + "\n" + answer), "_continued": True}
    if recent and recent.get("_facts") and _inherits_facts(recent["algorithm"], text):
        result = _SOLVERS[recent["algorithm"]](text, recent["_facts"], hint_default=recent["status"] == "hint")
        return {**result, "_continued": True}
    hash_subject = re.search(r"哈希|散列|线性探测|表长", text)
    queue_subject = re.search(r"队列|入队|出队|(?<![A-Za-z])(?:front|rear|count)(?![A-Za-z])", text, re.I)
    kmp_subject = re.search(r"\b(?:KMP|next|nextval)\b", text, re.I) or _NEXT_INDEX.search(text)
    candidates = [
        algorithm for algorithm, matched in (
            ("hash_probe", hash_subject and (_HASH_KEYS.search(text) or _HASH_FORMULA.search(text)
                                              or _HASH_SLOTS.search(text) or (_HASH_SIZE.search(text) and "哈希" in text))),
            ("circular_queue", queue_subject and (_QUEUE_SIZE.search(text) or _QUEUE_LIST.search(text) or _ENQUEUE.search(text))),
            ("kmp_next", kmp_subject and (_PATTERN.search(text) or _NEXT_INDEX.search(text))),
        ) if matched
    ]
    if len(candidates) > 1:
        return _reply(candidates[0], "unsupported", "检测到两种以上的算法题面。请先发其中一道，我会按这道题的条件核对。")
    if not candidates and recent and recent.get("_facts") and _FOLLOW_ON.search(text) and _CHANGED.search(text):
        return _reply(recent["algorithm"], "unsupported", "这句话改了原题条件，请把新条件和要问的结果一起写出。")
    return _SOLVERS[candidates[0]](text) if candidates else None
