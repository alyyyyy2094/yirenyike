"""AI 数据库连接收口回归（AM-06 第一批）

- DSN 唯一构造：psycopg3 conninfo / asyncpg URL 都来自 `app.db.dsn`；
- 旧入口（`age_client.build_dsn`、`config.get_pgvector_dsn`）只做委托；
- AI app 不再 import psycopg2；
- 重复的 `kg_pipeline/graph_access.py` 已删除，唯一鉴权入口是 `app.graph_access`。
"""
from __future__ import annotations

import importlib
import re
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.config import settings
from app.db.dsn import age_conninfo, pgvector_dsn


def test_age_conninfo_escapes_credentials(monkeypatch):
    monkeypatch.setattr(settings, "AGE_HOST", "db.internal")
    monkeypatch.setattr(settings, "AGE_PORT", 55433)
    monkeypatch.setattr(settings, "AGE_DB", "chuma db")
    monkeypatch.setattr(settings, "AGE_USER", "chu ma")
    monkeypatch.setattr(settings, "AGE_PASSWORD", "p a'ss")

    from psycopg.conninfo import conninfo_to_dict

    parsed = conninfo_to_dict(age_conninfo())
    assert parsed["host"] == "db.internal"
    assert parsed["port"] == "55433"
    assert parsed["dbname"] == "chuma db"
    assert parsed["user"] == "chu ma"
    assert parsed["password"] == "p a'ss"


def test_pgvector_dsn_encodes_url_and_honors_override(monkeypatch):
    monkeypatch.setattr(settings, "PGVECTOR_DSN", "")
    monkeypatch.setattr(settings, "AGE_HOST", "db.internal")
    monkeypatch.setattr(settings, "AGE_PORT", 55433)
    monkeypatch.setattr(settings, "AGE_DB", "chuma db")
    monkeypatch.setattr(settings, "AGE_USER", "chu ma")
    monkeypatch.setattr(settings, "AGE_PASSWORD", "p a'ss")

    assert pgvector_dsn() == (
        "postgresql://chu%20ma:p%20a%27ss@db.internal:55433/chuma%20db"
    )

    monkeypatch.setattr(settings, "PGVECTOR_DSN", "postgresql://override/pgvector")
    assert pgvector_dsn() == "postgresql://override/pgvector"


def test_legacy_dsn_entries_delegate_to_single_source():
    from app import config
    from app.kg_pipeline import age_client, storage

    with patch("app.db.dsn.age_conninfo", return_value="conninfo-sentinel"):
        assert age_client.build_dsn() == "conninfo-sentinel"

    with patch("app.kg_pipeline.storage.age_conninfo", return_value="storage-sentinel"):
        assert storage.AgeStorage(graph_name="kg_test")._dsn == "storage-sentinel"

    with patch("app.db.dsn.pgvector_dsn", return_value="pgvector-sentinel"):
        assert config.get_pgvector_dsn() == "pgvector-sentinel"


def test_graph_registry_uses_psycopg3_and_unified_dsn():
    from app.kg_pipeline import graph_registry

    graph_registry.reset_connection()
    fake_conn = MagicMock()
    fake_conn.closed = False
    try:
        with patch("app.kg_pipeline.graph_registry.psycopg.connect", return_value=fake_conn) as connect, \
             patch("app.kg_pipeline.graph_registry.age_conninfo", return_value="dsn-sentinel"):
            assert graph_registry.get_connection() is fake_conn
        connect.assert_called_once_with("dsn-sentinel", autocommit=True)
    finally:
        graph_registry.reset_connection()


def test_question_analysis_connection_uses_unified_dsn():
    from app.agent.tools import question_analysis_db

    fake_conn = MagicMock()
    with patch.object(question_analysis_db.psycopg, "connect", return_value=fake_conn) as connect, \
         patch.object(question_analysis_db, "age_conninfo", return_value="dsn-sentinel"):
        assert question_analysis_db._get_conn() is fake_conn
    connect.assert_called_once_with("dsn-sentinel", autocommit=True)


def test_ai_app_has_no_psycopg2_imports():
    root = Path(__file__).resolve().parent.parent / "app"
    offenders = []
    for path in root.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if re.search(r"^\s*(?:import psycopg2|from psycopg2)", text, re.M):
            offenders.append(str(path.relative_to(root)))
    assert offenders == [], f"AI app 仍直接依赖 psycopg2: {offenders}"


def test_duplicate_graph_access_module_is_removed():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("app.kg_pipeline.graph_access")

    from app.graph_access import require_graph_access

    assert callable(require_graph_access)
