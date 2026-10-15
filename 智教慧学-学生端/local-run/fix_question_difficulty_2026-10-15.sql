-- 难度标签治理（掌握度评价体系增强 · P0） · 2026-10-15
-- 背景：试卷 8（2016期末）拆题入库的部分高级考点被标为难度 1~2，
--       导致目标学习"先易后难"(prefer_easy) 与前端难度展示失真。
-- 范围：22 道题，仅改 questions.question_difficulty；条件 UPDATE 防误伤（旧值不匹配则不生效）。
-- 口径：1=基础定义/直接套公式；2=单一概念应用；3=需结合性质分析/常见变体；
--       4=少见结构/实现细节/摊销分析/多维结构；5=研究性（本批未用）。
-- 来源：本批题来自试卷拆题入库，无种子文件；权威源为库本身。
--       执行后按 AGENTS 规范（重新导出 db_dump.sql 前先说明）提示后重导 local-run/db_dump.sql。
-- 执行：docker exec -i chuma-db psql -U chuma -d chuma -f /tmp/fix_question_difficulty_2026-10-15.sql
-- 预期：22 行 CHECK=OK。

BEGIN;

-- 查找表（跳表，非入门）
UPDATE questions SET question_difficulty = 3 WHERE question_id = 99  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 131 AND question_difficulty = 1;

-- 树（多维结构空间复杂度 / 伸展树）
UPDATE questions SET question_difficulty = 4 WHERE question_id = 112 AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 134 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 135 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 137 AND question_difficulty = 1;

-- 堆（多叉堆 / 左式堆 / Crane / Heapify）
UPDATE questions SET question_difficulty = 3 WHERE question_id = 82  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 85  AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 94  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 2 WHERE question_id = 97  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 102 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 123 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 124 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 136 AND question_difficulty = 1;

-- 红黑树 / AVL树
UPDATE questions SET question_difficulty = 3 WHERE question_id = 90  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 133 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 84  AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 87  AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 89  AND question_difficulty = 1;

-- B 树（实现细节 / 期望分裂 / kd-search）
UPDATE questions SET question_difficulty = 4 WHERE question_id = 83  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 98  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 101 AND question_difficulty = 1;

-- 校验：22 行且 CHECK 全为 OK
SELECT q.question_id, q.question_difficulty AS now_diff, v.new_diff AS expected, q.kg_node_name,
       CASE WHEN q.question_difficulty = v.new_diff THEN 'OK' ELSE 'MISMATCH' END AS check
FROM questions q
JOIN (VALUES (82,3),(83,4),(84,3),(85,3),(87,4),(89,3),(90,3),(94,3),(97,2),(98,4),
             (99,3),(101,4),(102,3),(112,4),(123,3),(124,4),(131,3),(133,4),
             (134,3),(135,4),(136,3),(137,3)) AS v(id,new_diff)
  ON q.question_id = v.id
ORDER BY q.question_id;

COMMIT;
