-- 难度标签治理（掌握度增强 · P0 第二批） · 2026-10-15
-- 背景：第一批只覆盖审计点名节点；本批为全库 difficulty<=2 系统复核后的第二批修订。
-- 范围：31 道明显偏低题；仅改 questions.question_difficulty，条件 UPDATE 防误伤。
-- 口径：1=基础定义/直接套公式；2=单一概念应用；3=需结合性质分析/常见变体；
--       4=少见结构/实现细节/摊销分析/多维结构；5=研究性（本批未用）。
-- 注意：本批仅改难度；部分题的**节点挂接仍错**（如 A*算法 下的串匹配题、分块查找 下的散列题、
--       完全二叉树 下的堆题），按用户决定另行处理，不在本脚本内。
-- 执行：psql -U chuma -d chuma -f fix_question_difficulty_batch2_2026-10-15.sql
-- 预期：31 行 CHECK=OK。

BEGIN;

-- A*算法（实为 BM/GS 串匹配，属少见算法实现）
UPDATE questions SET question_difficulty = 4 WHERE question_id = 111 AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 129 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 140 AND question_difficulty = 1;

-- KMP算法
UPDATE questions SET question_difficulty = 3 WHERE question_id = 91  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 110 AND question_difficulty = 2;

-- 二叉搜索树（旋转互转/删除拓扑/卡特兰数/查找序列）
UPDATE questions SET question_difficulty = 4 WHERE question_id = 79  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 92  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 95  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 108 AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 113 AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 130 AND question_difficulty = 1;

-- 分块查找（实为散列平方试探）
UPDATE questions SET question_difficulty = 3 WHERE question_id = 96  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 125 AND question_difficulty = 1;

-- 快速排序（中位数/逆序对/LGU划分）
UPDATE questions SET question_difficulty = 3 WHERE question_id = 100 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 106 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 126 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 138 AND question_difficulty = 1;

-- 深度优先搜索 / 优先级搜索
UPDATE questions SET question_difficulty = 3 WHERE question_id = 80  AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 86  AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 105 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 4 WHERE question_id = 121 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 122 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 127 AND question_difficulty = 1;

-- 广度优先搜索
UPDATE questions SET question_difficulty = 3 WHERE question_id = 81  AND question_difficulty = 1;

-- 完全二叉树（实为堆复杂度）
UPDATE questions SET question_difficulty = 3 WHERE question_id = 93  AND question_difficulty = 1;

-- 希尔排序 / 外部排序 / 后序遍历非递归
UPDATE questions SET question_difficulty = 3 WHERE question_id = 139 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 215 AND question_difficulty = 2;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 174 AND question_difficulty = 2;

-- 线性表（实为散列线性试探）/ 连通分量（双联通）/ 除留余数法（MAD）
UPDATE questions SET question_difficulty = 3 WHERE question_id = 132 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 107 AND question_difficulty = 1;
UPDATE questions SET question_difficulty = 3 WHERE question_id = 109 AND question_difficulty = 2;

-- 校验：31 行且 CHECK 全为 OK
SELECT q.question_id, q.question_difficulty AS now_diff, v.new_diff AS expected, q.kg_node_name,
       CASE WHEN q.question_difficulty = v.new_diff THEN 'OK' ELSE 'MISMATCH' END AS check
FROM questions q
JOIN (VALUES (111,4),(129,3),(140,3),(91,3),(110,3),(79,4),(92,3),(95,3),(108,3),(113,3),
             (130,3),(96,3),(125,3),(100,3),(106,4),(126,4),(138,4),(80,3),(86,3),(105,3),
             (121,4),(122,3),(127,3),(81,3),(93,3),(139,3),(215,3),(174,3),(132,3),(107,3),(109,3))
   AS v(id,new_diff)
  ON q.question_id = v.id
ORDER BY q.question_id;

COMMIT;
