-- ============================================================
-- 回填 questions.kg_node_uid：按 kg_node_name 从基准图节点的 n.uid 取值
-- 前置：先执行 ai/scripts/archive/backfill_node_uid.py（AGE 存量节点回填 uid）
-- 幂等：仅填充 kg_node_uid IS NULL 的行
-- 执行（Git Bash）：
--   docker exec -i chuma-db psql -U chuma -d chuma < 智教慧学-学生端/local-run/backfill_kg_node_uid.sql
-- ============================================================
LOAD 'age';
SET search_path TO ag_catalog, public;
WITH g AS (
  SELECT replace(name::text, '"', '') AS name, replace(uid::text, '"', '') AS uid
  FROM cypher('kg_ds_textbook_f1504950', $$ MATCH (n:Entity) RETURN n.name, n.uid $$) AS (name agtype, uid agtype)
)
UPDATE questions q SET kg_node_uid = g.uid FROM g
WHERE q.kg_node_name = g.name AND q.kg_node_uid IS NULL;
