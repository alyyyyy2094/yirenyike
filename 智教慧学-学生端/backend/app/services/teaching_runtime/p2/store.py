"""P2 实验持久存储：回合、执行、等待、事件 outbox、效果日志、租约与模拟回执。

只使用 SQLite，一个实验目录一个库；每行都可跨进程重建，禁止把数据库连接、
ORM 实体或框架对象写入快照。生产 P3 才映射到 PostgreSQL 表。
"""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


class CursorExpired(Exception):
    """事件游标早于保留窗口。"""


class LeaseBusy(Exception):
    """同一会话已有其他执行者持有租约。"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS turns (
    turn_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    request_id TEXT,
    message TEXT NOT NULL,
    status TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    generation INTEGER NOT NULL DEFAULT 0,
    execution_id TEXT,
    wait_json TEXT,
    error_json TEXT,
    result_json TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_turns_request
    ON turns(conversation_id, request_id) WHERE request_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_turns_conversation ON turns(conversation_id, created_at);
CREATE TABLE IF NOT EXISTS events (
    turn_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    type TEXT NOT NULL,
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    published_at TEXT,
    PRIMARY KEY (turn_id, seq)
);
CREATE TABLE IF NOT EXISTS waits (
    wait_id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    prompt TEXT NOT NULL,
    binding_json TEXT NOT NULL,
    expires_at TEXT,
    consumed_by_turn TEXT
);
CREATE INDEX IF NOT EXISTS ix_waits_turn ON waits(turn_id, status);
CREATE TABLE IF NOT EXISTS executions (
    execution_id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL,
    status TEXT NOT NULL,
    generation INTEGER NOT NULL,
    checkpoint_ref TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_executions_turn ON executions(turn_id, started_at);
CREATE TABLE IF NOT EXISTS effects (
    effect_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    result_json TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    effect_id TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS leases (
    conversation_id TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    generation INTEGER NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS counters (
    turn_id TEXT NOT NULL,
    name TEXT NOT NULL,
    value REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (turn_id, name)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

COUNTER_NAMES = (
    "model_calls",
    "tool_calls",
    "business_writes",
    "recovery_count",
    "late_results",
    "lease_conflicts",
    "prompt_tokens",
    "completion_tokens",
)


class ExperimentStore:
    """线程内每次操作使用独立连接；跨进程依靠 SQLite 事务。"""

    def __init__(self, db_path: str | Path):
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self.initialize()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=15, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout=15000")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        yield conn

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    # ---------- 回合 ----------

    def accept(
        self,
        message: str,
        *,
        conversation_id: str = "course:1:1",
        request_id: str | None = None,
    ) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if request_id:
                    row = conn.execute(
                        "SELECT * FROM turns WHERE conversation_id=? AND request_id=?",
                        (conversation_id, request_id),
                    ).fetchone()
                    if row is not None:
                        conn.execute("COMMIT")
                        return dict(row)
                turn_id = f"turn-{uuid.uuid4().hex[:12]}"
                now = utcnow()
                conn.execute(
                    "INSERT INTO turns(turn_id, conversation_id, request_id, message, status,"
                    " created_at, updated_at) VALUES(?,?,?,?,?,?,?)",
                    (turn_id, conversation_id, request_id, message, "accepted", now, now),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        self.add_event(turn_id, "turn_accepted", {"message": message})
        return self.get_turn(turn_id) or {}

    def get_turn(self, turn_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM turns WHERE turn_id=?", (turn_id,)).fetchone()
        return self._turn_row(row) if row is not None else None

    def find_turn_by_request(self, conversation_id: str, request_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM turns WHERE conversation_id=? AND request_id=?",
                (conversation_id, request_id),
            ).fetchone()
        return self._turn_row(row) if row is not None else None

    def pending_turns(self, conversation_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM turns WHERE conversation_id=? AND status IN ('accepted','running')"
                " ORDER BY created_at, turn_id",
                (conversation_id,),
            ).fetchall()
        return [self._turn_row(row) for row in rows]

    def set_status(
        self,
        turn_id: str,
        status: str,
        *,
        execution_id: str | None = None,
        error: dict[str, Any] | None = None,
        result: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                "UPDATE turns SET status=?, execution_id=COALESCE(?, execution_id),"
                " error_json=?, result_json=COALESCE(?, result_json), updated_at=? WHERE turn_id=?",
                (
                    status,
                    execution_id,
                    json.dumps(error, ensure_ascii=False) if error is not None else None,
                    json.dumps(result, ensure_ascii=False) if result is not None else None,
                    utcnow(),
                    turn_id,
                ),
            )
        return self.get_turn(turn_id) or {}

    def request_cancel(self, turn_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "UPDATE turns SET cancel_requested=1, generation=generation+1, updated_at=?"
                    " WHERE turn_id=? AND status NOT IN ('finished','failed')",
                    (utcnow(), turn_id),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        turn = self.get_turn(turn_id) or {}
        if turn.get("status") not in ("finished", "failed", "cancelled"):
            self.add_event(turn_id, "cancel_requested", {"generation": turn.get("generation", 0)})
            self.set_status(turn_id, "cancelled")
            self.add_event_once(turn_id, "cancel-finish", "turn_finished", {"status": "cancelled"})
        return self.get_turn(turn_id) or {}

    def bump_generation(self, turn_id: str) -> int:
        with self.connect() as conn:
            conn.execute(
                "UPDATE turns SET generation=generation+1, updated_at=? WHERE turn_id=?",
                (utcnow(), turn_id),
            )
            row = conn.execute("SELECT generation FROM turns WHERE turn_id=?", (turn_id,)).fetchone()
        return int(row[0]) if row is not None else 0

    def is_cancelled(self, turn_id: str, generation: int) -> bool:
        turn = self.get_turn(turn_id) or {}
        return bool(turn.get("cancel_requested")) or turn.get("status") == "cancelled" or int(
            turn.get("generation", 0)
        ) != generation

    @staticmethod
    def _turn_row(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        for key in ("wait_json", "error_json", "result_json"):
            if item.get(key):
                item[key[:-5]] = json.loads(item.pop(key))
            else:
                item.pop(key, None)
        return item

    # ---------- 等待 ----------

    def open_wait(
        self,
        turn_id: str,
        *,
        kind: str,
        prompt: str,
        binding: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        existing = self.find_open_wait(turn_id)
        if existing is not None:
            return existing
        wait_id = f"wait-{uuid.uuid4().hex[:12]}"
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO waits(wait_id, turn_id, kind, status, prompt, binding_json)"
                " VALUES(?,?,?,?,?,?)",
                (wait_id, turn_id, kind, "open", prompt, json.dumps(binding or {}, ensure_ascii=False)),
            )
            conn.execute(
                "UPDATE turns SET wait_json=?, status='waiting', updated_at=? WHERE turn_id=?",
                (
                    json.dumps(
                        {"wait_id": wait_id, "kind": kind, "status": "open", "prompt": prompt,
                         "binding": binding or {}},
                        ensure_ascii=False,
                    ),
                    utcnow(),
                    turn_id,
                ),
            )
        self.add_event(turn_id, "wait", {"wait_id": wait_id, "kind": kind, "prompt": prompt})
        return self.get_wait(wait_id) or {}

    def get_wait(self, wait_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM waits WHERE wait_id=?", (wait_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["binding"] = json.loads(item.pop("binding_json") or "{}")
        return item

    def find_open_wait(self, turn_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM waits WHERE turn_id=? AND status='open' ORDER BY rowid DESC LIMIT 1",
                (turn_id,),
            ).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["binding"] = json.loads(item.pop("binding_json") or "{}")
        return item

    def consume_wait(self, wait_id: str, *, answer: str, new_turn_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM waits WHERE wait_id=?", (wait_id,)).fetchone()
                if row is None or row["status"] != "open":
                    conn.execute("ROLLBACK")
                    return None
                conn.execute(
                    "UPDATE waits SET status='consumed', consumed_by_turn=? WHERE wait_id=?",
                    (new_turn_id, wait_id),
                )
                conn.execute(
                    "UPDATE turns SET wait_json=NULL, status='finished', updated_at=? WHERE turn_id=?",
                    (utcnow(), row["turn_id"]),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        self.add_event(row["turn_id"], "wait_consumed", {"wait_id": wait_id, "turn_id": new_turn_id})
        return self.get_wait(wait_id)

    # ---------- 执行 ----------

    def begin_execution(self, turn_id: str, generation: int) -> str:
        execution_id = f"exec-{uuid.uuid4().hex[:12]}"
        now = utcnow()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO executions(execution_id, turn_id, status, generation, started_at)"
                " VALUES(?,?,?,?,?)",
                (execution_id, turn_id, "running", generation, now),
            )
            conn.execute(
                "UPDATE turns SET execution_id=?, status='running', revision=revision+1, updated_at=?"
                " WHERE turn_id=?",
                (execution_id, now, turn_id),
            )
        return execution_id

    def finish_execution(self, execution_id: str, status: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE executions SET status=?, ended_at=? WHERE execution_id=?",
                (status, utcnow(), execution_id),
            )

    def execution(self, execution_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM executions WHERE execution_id=?", (execution_id,)
            ).fetchone()
        return dict(row) if row is not None else None

    # ---------- 事件 ----------

    def add_event(self, turn_id: str, event_type: str, data: dict[str, Any] | None = None) -> int:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE turn_id=?", (turn_id,)
                ).fetchone()
                seq = int(row[0])
                conn.execute(
                    "INSERT INTO events(turn_id, seq, type, data_json, created_at)"
                    " VALUES(?,?,?,?,?)",
                    (turn_id, seq, event_type, json.dumps(data or {}, ensure_ascii=False), utcnow()),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        self.increment(turn_id, "event_count")
        return seq

    def add_event_once(
        self,
        turn_id: str,
        key: str,
        event_type: str,
        data: dict[str, Any] | None = None,
    ) -> int | None:
        """同一逻辑事件只写一次；用于 DBOS 重放时避免重复事件。"""
        meta_key = f"event-once:{turn_id}:{key}"
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT value FROM meta WHERE key=?", (meta_key,)).fetchone()
                if row is not None:
                    conn.execute("COMMIT")
                    return None
                seq_row = conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE turn_id=?", (turn_id,)
                ).fetchone()
                seq = int(seq_row[0])
                conn.execute(
                    "INSERT INTO events(turn_id, seq, type, data_json, created_at)"
                    " VALUES(?,?,?,?,?)",
                    (turn_id, seq, event_type, json.dumps(data or {}, ensure_ascii=False), utcnow()),
                )
                conn.execute("INSERT INTO meta(key, value) VALUES(?,?)", (meta_key, str(seq)))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        self.increment(turn_id, "event_count")
        return seq

    def events(self, turn_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        floor = int(self.get_meta(f"retention:{turn_id}", "0") or 0)
        if after_seq < floor:
            raise CursorExpired(f"游标 {after_seq} 早于保留窗口 {floor}")
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT seq, type, data_json, created_at FROM events"
                " WHERE turn_id=? AND seq>? ORDER BY seq",
                (turn_id, after_seq),
            ).fetchall()
        return [
            {"turn_id": turn_id, "seq": row["seq"], "type": row["type"],
             "data": json.loads(row["data_json"]), "created_at": row["created_at"]}
            for row in rows
        ]

    def publish_pending(self, turn_id: str) -> int:
        with self.connect() as conn:
            cursor = conn.execute(
                "UPDATE events SET published_at=? WHERE turn_id=? AND published_at IS NULL",
                (utcnow(), turn_id),
            )
            return cursor.rowcount

    def set_retention_floor(self, turn_id: str, floor: int) -> None:
        self.set_meta(f"retention:{turn_id}", str(max(0, floor)))

    def last_event_seq(self, turn_id: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM events WHERE turn_id=?", (turn_id,)
            ).fetchone()
        return int(row[0])

    # ---------- 效果与回执 ----------

    def effect_begin(self, effect_id: str, kind: str) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM effects WHERE effect_id=?", (effect_id,)).fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO effects(effect_id, kind, status, attempts, updated_at)"
                        " VALUES(?,?,?,?,?)",
                        (effect_id, kind, "started", 1, utcnow()),
                    )
                    conn.execute("COMMIT")
                    return {"effect_id": effect_id, "kind": kind, "status": "started", "attempts": 1}
                if row["status"] == "started":
                    conn.execute(
                        "UPDATE effects SET attempts=attempts+1, updated_at=? WHERE effect_id=?",
                        (utcnow(), effect_id),
                    )
                conn.execute("COMMIT")
                item = dict(row)
                item["attempts"] = int(item["attempts"]) + (1 if row["status"] == "started" else 0)
                if item.get("result_json"):
                    item["result"] = json.loads(item.pop("result_json"))
                return item
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def effect_commit(self, effect_id: str, result: dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE effects SET status='committed', result_json=?, updated_at=? WHERE effect_id=?",
                (json.dumps(result, ensure_ascii=False), utcnow(), effect_id),
            )

    def effect_unknown(self, effect_id: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE effects SET status='unknown', updated_at=? WHERE effect_id=?",
                (utcnow(), effect_id),
            )

    def submit_receipt(self, effect_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """模拟原业务命令：同一 effect_id 只落一次回执，重复调用返回原回执。"""
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM receipts WHERE effect_id=?", (effect_id,)
                ).fetchone()
                created = row is None
                if created:
                    conn.execute(
                        "INSERT INTO receipts(effect_id, payload_json, created_at) VALUES(?,?,?)",
                        (effect_id, json.dumps(payload, ensure_ascii=False), utcnow()),
                    )
                    conn.execute(
                        "UPDATE effects SET status='committed', result_json=?, updated_at=?"
                        " WHERE effect_id=?",
                        (json.dumps(payload, ensure_ascii=False), utcnow(), effect_id),
                    )
                    conn.execute("COMMIT")
                else:
                    conn.execute("COMMIT")
                    payload = json.loads(row["payload_json"])
            except Exception:
                conn.execute("ROLLBACK")
                raise
        if created:
            self.increment("system", "business_writes")
        return {"effect_id": effect_id, "created": created, "receipt": payload}

    def receipt(self, effect_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM receipts WHERE effect_id=?", (effect_id,)).fetchone()
        if row is None:
            return None
        return {"effect_id": row["effect_id"], "payload": json.loads(row["payload_json"])}

    # ---------- 租约 ----------

    def acquire_lease(self, conversation_id: str, owner: str, ttl_seconds: float = 30.0) -> bool:
        import time

        now = time.time()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute("DELETE FROM leases WHERE expires_at<?", (now,))
                row = conn.execute(
                    "SELECT * FROM leases WHERE conversation_id=?", (conversation_id,)
                ).fetchone()
                if row is None:
                    conn.execute(
                        "INSERT INTO leases(conversation_id, owner, generation, expires_at)"
                        " VALUES(?,?,?,?)",
                        (conversation_id, owner, 1, now + ttl_seconds),
                    )
                    ok = True
                elif row["owner"] == owner:
                    conn.execute(
                        "UPDATE leases SET expires_at=? WHERE conversation_id=?",
                        (now + ttl_seconds, conversation_id),
                    )
                    ok = True
                else:
                    ok = False
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        if not ok:
            self.increment("system", "lease_conflicts")
        return ok

    def release_lease(self, conversation_id: str, owner: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "DELETE FROM leases WHERE conversation_id=? AND owner=?", (conversation_id, owner)
            )

    # ---------- 计数与元信息 ----------

    def increment(self, turn_id: str, name: str, amount: float = 1) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO counters(turn_id, name, value) VALUES(?,?,?)"
                " ON CONFLICT(turn_id, name) DO UPDATE SET value=value+excluded.value",
                (turn_id, name, amount),
            )

    def counter(self, turn_id: str, name: str) -> float:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value FROM counters WHERE turn_id=? AND name=?", (turn_id, name)
            ).fetchone()
        return float(row[0]) if row is not None else 0.0

    def metrics(self, turn_id: str) -> dict[str, Any]:
        values = {name: self.counter(turn_id, name) for name in COUNTER_NAMES}
        values["event_count"] = self.counter(turn_id, "event_count")
        return values

    def set_meta(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES(?,?)"
                " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row is not None else default
