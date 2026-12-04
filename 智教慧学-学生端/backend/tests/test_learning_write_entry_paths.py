"""正式写入口覆盖检查：策略、facade 方法和 REST/P5 路由都不能绕过。"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

from app.services.teaching_runtime.policy import POLICIES


ROOT = Path(__file__).resolve().parents[1]
CANONICAL_WRITES = {
    "goal:confirm",
    "run:create",
    "run:control",
    "run:enter",
    "run:acknowledge",
    "run:submit",
    "run:help",
    "run:replace",
    "run:retry_practice",
    "run:warmup_check",
    "practice:submit",
}


def _method_check_actions(path: Path) -> set[str]:
    """读取 facade 中每个公开方法实际检查的策略名。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    actions: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name.startswith("_") or node.name in {"__init__"}:
            continue
        # AM-03 起 facade 用 @write_entry("action") 同时声明策略和事务边界；
        # 兼容早期的 self._check("action") 写法。
        for decorator in node.decorator_list:
            if (isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Name)
                    and decorator.func.id == "write_entry"
                    and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)):
                actions.add(str(decorator.args[0].value))
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            func = child.func
            if not isinstance(func, ast.Attribute) or func.attr != "_check":
                continue
            if child.args and isinstance(child.args[0], ast.Constant):
                actions.add(str(child.args[0].value))
    return actions


def _route_handlers(path: Path) -> dict[str, ast.AsyncFunctionDef]:
    """按路由路径返回处理函数；同一路径只保留最后一个定义。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    handlers: dict[str, ast.AsyncFunctionDef] = {}
    for node in tree.body:
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            func = decorator.func
            if not isinstance(func, ast.Attribute) or func.attr not in {"post", "patch", "put", "delete"}:
                continue
            if decorator.args and isinstance(decorator.args[0], ast.Constant):
                handlers[str(decorator.args[0].value)] = node
    return handlers


def _calls_facade(node: ast.AsyncFunctionDef) -> bool:
    return any(
        isinstance(child, ast.Call)
        and (
            (isinstance(child.func, ast.Name) and child.func.id == "LearningWriteEntry")
            or (
                isinstance(child.func, ast.Attribute)
                and isinstance(child.func.value, ast.Name)
                and child.func.value.id == "LearningWriteEntry"
            )
        )
        for child in ast.walk(node)
    )


class WriteEntryPathTests(unittest.TestCase):
    def test_facade_covers_exactly_canonical_formal_writes(self):
        actions = _method_check_actions(ROOT / "app/services/learning_write_entry.py")
        self.assertEqual(actions, CANONICAL_WRITES)

    def test_policy_formal_writes_match_facade(self):
        formal = {name for name, policy in POLICIES.items() if policy.formal_write}
        legacy_commands = {name for name in POLICIES if name.startswith("formal:")}
        # `formal:*` 是 P5 命令别名，最终仍由 facade 的规范化方法执行；
        # 除这些别名外，正式写必须与 facade 的 10 个策略一一对应。
        self.assertEqual(formal, CANONICAL_WRITES | legacy_commands)
        for name in formal:
            self.assertFalse(POLICIES[name].read_only, name)

    def test_rest_write_routes_go_through_facade(self):
        handlers = _route_handlers(ROOT / "app/api/learning_runs.py")
        expected = {
            "/goals/sessions/{session_id}/confirmation",
            "/runs",
            "/runs/{run_id}/commands",
            "/activities/{activity_id}/enter",
            "/activities/{activity_id}/acknowledge",
            "/attempts/{attempt_id}/help",
            "/attempts/{attempt_id}/submit",
            "/attempts/{attempt_id}/replace",
            "/attempts/{attempt_id}/retry-practice",
            "/activities/{activity_id}/warmup-check",
        }
        self.assertTrue(expected <= set(handlers), expected - set(handlers))
        for path in sorted(expected):
            self.assertTrue(_calls_facade(handlers[path]), path)

    def test_practice_submit_goes_through_facade(self):
        handlers = _route_handlers(ROOT / "app/api/practice.py")
        self.assertIn("/submit", handlers)
        self.assertTrue(_calls_facade(handlers["/submit"]))

    def test_p5_formal_adapter_uses_facade_for_formal_writes(self):
        source = (ROOT / "app/services/teaching_runtime/p5/formal.py").read_text(encoding="utf-8")
        for action in (
            "create_run", "confirm_goal", "control_run", "submit_attempt",
            "help_attempt", "replace_attempt", "retry_practice",
        ):
            self.assertIn(f"self.writes.{action}", source, action)


if __name__ == "__main__":
    unittest.main()
