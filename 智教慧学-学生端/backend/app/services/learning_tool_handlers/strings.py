"""串、表达式与进制算例：KMP、括号匹配、后缀表达式和进制转换。"""
from __future__ import annotations

from app.services.learning_algorithms.number import base_steps, number_base_in_steps
from app.services.learning_algorithms.string import expression_steps, kmp_match_trace


def handle(args) -> dict | None:
    if args.algorithm == "kmp_next":
        if args.text is None or args.pattern is None or args.mode != "demonstrate":
            raise ValueError("KMP 匹配演示需要主串和模式串。")
        return {"algorithm": args.algorithm, "description": "按下标从 0 开始、next[0] = -1 的约定匹配。",
                **kmp_match_trace(args.text, args.pattern)}
    if args.algorithm == "bracket_match":
        if args.text is None:
            raise ValueError("括号匹配需要 text 字符串。")
        pairs = {")": "(", "]": "[", "}": "{"}
        stack: list[str] = []
        steps = []
        valid = True
        for index, char in enumerate(args.text, 1):
            if char in "([{":
                stack.append(char)
                action = f"左括号 {char} 入栈"
            elif char in pairs:
                if stack and stack[-1] == pairs[char]:
                    stack.pop()
                    action = f"右括号 {char} 与栈顶匹配，出栈"
                else:
                    valid = False
                    action = f"右括号 {char} 与栈顶不匹配"
            else:
                raise ValueError("括号串只能包含 ()[]{}。")
            steps.append({
                "char": char, "index": index, "action": action, "stack": list(stack),
                "text": f"第 {index} 个字符 {char}：{action}；栈：{'、'.join(stack) or '空'}。",
            })
        return {
            "algorithm": args.algorithm,
            "description": f"括号匹配，输入 {args.text}，左括号入栈，右括号与栈顶核对。",
            "valid": valid and not stack,
            "steps": steps,
        }
    if args.algorithm == "expression_eval":
        if args.text is None:
            raise ValueError("表达式求值需要 text 后缀表达式。")
        raw = expression_steps(args.text)
        steps = []
        for index, frame in enumerate(raw, 1):
            stack = "、".join(map(str, frame["stack"])) or "空"
            steps.append({**frame, "text": f"第 {index} 个 token {frame['token']} 后，栈：{stack}。"})
        result = raw[-1]["stack"][0] if raw and raw[-1]["stack"] else None
        return {
            "algorithm": args.algorithm,
            "description": f"后缀表达式 {args.text}，遇数字入栈，遇运算符弹出两个数计算。",
            "result": result,
            "steps": steps,
        }
    if args.algorithm in {"number_base_out", "number_base_in"}:
        if args.base not in (2, 8, 16):
            raise ValueError("进制转换需要 base ∈ {2, 8, 16}。")
        if args.algorithm == "number_base_out":
            if args.target is None:
                raise ValueError("十进制转其他进制需要 target 非负整数。")
            raw = base_steps(args.target, args.base)
            steps = []
            remainders = []
            for index, frame in enumerate(raw, 1):
                remainders.append(frame["remainder"])
                digits = "".join(format(value, "X") for value in reversed(remainders))
                steps.append({
                    **frame, "remainders": list(remainders),
                    "text": f"第 {index} 步：{frame['value'] * args.base + frame['remainder']} ÷ {args.base} "
                            f"= {frame['value']} 余 {frame['remainder']}；余数倒序 {digits or '0'}。",
                })
            result = "".join(format(value, "X") for value in reversed(remainders)) or "0"
            description = f"十进制 {args.target} 转 {args.base} 进制，除基取余，余数倒序。"
        else:
            if args.text is None:
                raise ValueError("其他进制转十进制需要 text 数字串。")
            raw = number_base_in_steps(args.text, args.base)
            steps = []
            total = 0
            for index, frame in enumerate(raw, 1):
                total += frame["contribution"]
                steps.append({
                    **frame, "total": total,
                    "text": f"第 {index} 位 {frame['digit']} × {args.base}^{frame['power']} "
                            f"= {frame['contribution']}；累计 {total}。",
                })
            result = total
            description = f"{args.base} 进制 {args.text} 转十进制，按位权展开求和。"
        return {"algorithm": args.algorithm, "description": description, "result": result, "steps": steps}
    return None
