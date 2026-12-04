"""AM-03 静态闸门：业务 service/API 不得直接 commit/rollback。"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOTS = [BACKEND / "app" / "services", BACKEND / "app" / "api"]
COMMIT = re.compile(r"^\s*await\s+[\w.]+\.commit\s*\(", re.M)
ROLLBACK = re.compile(r"^\s*await\s+(?:db|self\.db|self\.session|sdb)\.rollback\s*\(", re.M)


def _sources():
    for root in ROOTS:
        for path in root.rglob("*.py"):
            yield path, path.read_text(encoding="utf-8")


class TransactionOwnershipTests(unittest.TestCase):
    def test_services_and_api_do_not_commit_directly(self):
        offenders = []
        for path, text in _sources():
            for match in COMMIT.finditer(text):
                line = text[:match.start()].count("\n") + 1
                offenders.append(f"{path.relative_to(BACKEND)}:{line}")
        self.assertEqual(offenders, [], "业务层应使用 commit_or_flush/checkpoint_or_commit")

    def test_services_and_api_do_not_rollback_directly(self):
        offenders = []
        for path, text in _sources():
            for match in ROLLBACK.finditer(text):
                line = text[:match.start()].count("\n") + 1
                offenders.append(f"{path.relative_to(BACKEND)}:{line}")
        self.assertEqual(offenders, [], "业务层应使用 reset_session_after_error 或 savepoint")

    def test_deferred_commit_alias_removed(self):
        offenders = [str(path.relative_to(BACKEND)) for path, text in _sources()
                     if "DeferredCommitSession" in text]
        self.assertEqual(offenders, [])
