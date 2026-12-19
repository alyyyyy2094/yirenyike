"""演算能力边界。原题的结构和操作不能由示例数据改写。"""
import re

from app.services.learning_algorithms.queue import stack_trace

_LIMITS = {
    "stack": r"双向栈|共享栈|共用栈|双栈|[两二2]个?栈|栈.{0,12}(共享|共用|队列)|左右栈|调用栈|单调栈|shared\s*stack|two\s*stacks?",
    "queue": r"循环队列|双端|优先队列|栈.{0,10}队列|deque",
    "linked_list": r"双向链表|循环链表|静态链表",
    "sequential_list": r"链表",
}


def conflicts(message, arguments, data=None):
    candidate = arguments.get("algorithm") or (data or {}).get("algorithm")
    message = re.sub(r"(?:不要|不需要|不是|不用|取消|去掉|别用)\s*(?:共享栈|双向栈|shared\s*stack)", "", message, flags=re.I)
    if candidate in _LIMITS and re.search(_LIMITS[candidate], message, re.I):
        return ["structure_scope"]
    if data and candidate and data.get("algorithm", candidate) != candidate:
        return ["algorithm"]
    if candidate == "stack":
        from app.services.teaching_runtime.p4.preflight import stack_operations_from_message
        required = stack_operations_from_message(message)
        if not required and re.search(r"\bpush\s*[:=]", message, re.I):
            required = [f"push:{value.upper()}" if value else "pop"
                        for value in re.findall(r"push\s*[:=]\s*(\w+)|\bpop\b", message, re.I)]
        operations = arguments.get("stack_operations")
        if operations and not required and not re.search(r"栈|stack|push|pop", message, re.I):
            return ["structure_scope"]
        if required and operations != required:
            return ["stack_operations"]
        if data and data.get("steps") and operations:
            try:
                expected = stack_trace(operations)
            except (ValueError, TypeError):
                return ["stack_operations"]
            if data["steps"] != expected:
                return ["stack_trace"]
    return []


def scoped_evidence(message, evidence):
    if not evidence:
        return None
    args = {**evidence.get("parameters", {}), "algorithm": evidence.get("algorithm")}
    if conflicts(message, args):
        return None
    if args["algorithm"] == "stack":
        # 此处是公开投影，步骤仅剩截断后的文字，不能直接与原始步骤对象比较。
        operations = args.get("stack_operations")
        if not isinstance(operations, list) or not operations or len(operations) > 8:
            return None
        try:
            expected = [step["text"][:120] for step in stack_trace(operations)]
        except (TypeError, ValueError):
            return None
        if evidence.get("steps") != expected:
            return None
    return evidence
