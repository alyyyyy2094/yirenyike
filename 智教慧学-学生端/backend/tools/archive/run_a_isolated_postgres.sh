#!/usr/bin/env bash
# 使用已有 PostgreSQL 16 和 Python，创建临时实例；不连接或停止原业务库。
set -euo pipefail
python_bin="${A_TEST_PYTHON:-python3}"
pg_bin="${A_TEST_PG_BIN:-/usr/lib/postgresql/16/bin}"
pg_dir=$(mktemp -d /tmp/yirenyike-a-1116.XXXXXX)
case "$pg_dir" in /tmp/yirenyike-a-1116.*) ;; *) exit 1;; esac
cleanup() {
  runuser -u postgres -- "$pg_bin/pg_ctl" -D "$pg_dir/data" -m fast stop >/dev/null 2>&1 || true
  rm -rf -- "$pg_dir"
}
trap cleanup EXIT
chown postgres:postgres "$pg_dir"
# 中文 JSON 字段检索必须使用 UTF8，不能随 --no-locale 落为 SQL_ASCII。
runuser -u postgres -- "$pg_bin/initdb" -D "$pg_dir/data" -A trust --no-locale --encoding=UTF8 >/dev/null
runuser -u postgres -- "$pg_bin/pg_ctl" -D "$pg_dir/data" -l "$pg_dir/server.log" \
  -o "-k $pg_dir -p 25444 -c listen_addresses=''" -w start >/dev/null
cd "$(dirname "$0")/../.."
export TEST_LEARNING_RELIABILITY_POSTGRES_URL="postgresql+asyncpg://postgres@/postgres?host=$pg_dir&port=25444"
export PYTHONUTF8=1
"$python_bin" -m unittest discover -s tests -p "${A_TEST_PATTERN:-test_learning_reliability.py}" -v
