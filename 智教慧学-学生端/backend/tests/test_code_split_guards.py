"""拆分分层守卫：文件/函数长度上限，任务服务包禁止函数内 import。"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

import app.services.learning_run as run_pkg
import app.services.rules as rules_pkg


class CodeSplitGuardTests(unittest.TestCase):
    def _packages(self):
        return (Path(rules_pkg.__file__).parent, Path(run_pkg.__file__).parent)

    def test_package_files_stay_under_800_lines(self):
        for root in self._packages():
            for path in sorted(root.glob("*.py")):
                with self.subTest(path=path.name):
                    self.assertLessEqual(len(path.read_text(encoding="utf-8").splitlines()), 800)

    def test_functions_stay_under_120_lines(self):
        for root in self._packages():
            for path in sorted(root.glob("*.py")):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    with self.subTest(path=path.name, function=node.name):
                        self.assertLessEqual(node.end_lineno - node.lineno + 1, 120)

    def test_run_package_has_no_function_local_imports(self):
        root = Path(run_pkg.__file__).parent
        for path in sorted(root.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)) and node.col_offset > 0:
                    self.fail(f"{path.name}:{node.lineno} 仍有函数内 import")
