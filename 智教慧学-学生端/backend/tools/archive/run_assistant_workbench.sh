#!/usr/bin/env bash
# 独立临时PG + Linux无头浏览器；不停止业务库，不复用业务数据。
set -euo pipefail
pg_bin="${A_TEST_PG_BIN:-/usr/lib/postgresql/16/bin}"
pg_dir=$(mktemp -d /var/tmp/yirenyike-budget-ui-pg.XXXXXX)
case "$pg_dir" in /var/tmp/yirenyike-budget-ui-pg.*) ;; *) exit 1;; esac
cleanup() {
  runuser -u postgres -- "$pg_bin/pg_ctl" -D "$pg_dir/data" -m fast stop >/dev/null 2>&1 || true
  rm -rf -- "$pg_dir"
}
trap cleanup EXIT
chown postgres:postgres "$pg_dir"
runuser -u postgres -- "$pg_bin/initdb" -D "$pg_dir/data" -A trust --no-locale --encoding=UTF8 >/dev/null
runuser -u postgres -- "$pg_bin/pg_ctl" -D "$pg_dir/data" -l "$pg_dir/server.log" \
  -o "-k $pg_dir -p 25445 -c listen_addresses=''" -w start >/dev/null
export TEST_LEARNING_RELIABILITY_POSTGRES_URL="postgresql+asyncpg://postgres@/postgres?host=$pg_dir&port=25445"
cd "$(dirname "$0")/../.."
"${A_TEST_PYTHON:-python3}" tools/archive/verify_assistant_workbench.py "$@"
