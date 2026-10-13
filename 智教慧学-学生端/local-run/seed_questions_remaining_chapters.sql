-- ============================================================
-- 数据结构题库种子（增量）：第 1、4、5、6、7、8 章
-- 用途：补齐第 2/3 章（seed_questions_ch2_ch3.sql）之外的章节题源
-- 可重复执行：按 (course_id, question_description) 去重，只增不删——
--   不会覆盖/删除卷题入库（source_paper_id 题目）与既有种子题
-- 执行（Git Bash，仓库根目录）：
--   docker exec -i chuma-db psql -U chuma -d chuma < 智教慧学-学生端/local-run/seed_questions_remaining_chapters.sql
-- 约定（与 seed_questions_ch2_ch3.sql 相同，判分口径严格对齐）：
--   题型 single_choice / multiple_choice / true_false / Fill_blanks / Q_A；
--   判断题答案存英文 "true"/"false"；多选连写字母；填空英文逗号分空；
--   kg_node_name 与基准图节点 name 逐字一致（文末自带 0 未命中校验）。
-- ============================================================

BEGIN;

-- 课程（对齐 completed 基准图，与既有脚本一致）
INSERT INTO courses (course_name, course_description, kg_id)
VALUES ('数据结构', '数据结构单科学习课程（配套数据结构基准图谱）',
        (SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1))
ON CONFLICT (course_name)
DO UPDATE SET kg_id = EXCLUDED.kg_id, updated_at = now();

-- ============================================================
-- 第 1 章 绪论（12 题：单选 6 / 多选 1 / 判断 2 / 填空 2 / 简答 1）
-- ============================================================

-- 题 1 [时间复杂度] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '语句 for(i=1; i<=n; i*=2) for(j=1; j<=n; j++) a++; 的时间复杂度是？', 'B',
'{"A":"O(n)","B":"O(nlogn)","C":"O(n²)","D":"O(logn)"}'::json, 'single_choice', 2,
'外层 i 每次翻倍执行 O(logn) 次，内层每次 O(n)，总计 O(nlogn)（教材 1.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '时间复杂度'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='语句 for(i=1; i<=n; i*=2) for(j=1; j<=n; j++) a++; 的时间复杂度是？');

-- 题 2 [渐近时间复杂度] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'T(n) = 3n² + 10n + 100 的渐近时间复杂度是？', 'C',
'{"A":"O(3n²)","B":"O(10n)","C":"O(n²)","D":"O(n³)"}'::json, 'single_choice', 3,
'大 O 记法取最高阶项并忽略常数系数：3n² + 10n + 100 = O(n²)（教材 1.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '渐近时间复杂度'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='T(n) = 3n² + 10n + 100 的渐近时间复杂度是？');

-- 题 3 [最坏时间复杂度] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '在长度为 n 的顺序表中用顺序查找找某个值，最坏时间复杂度是？', 'B',
'{"A":"O(1)","B":"O(n)","C":"O(logn)","D":"O(n²)"}'::json, 'single_choice', 2,
'最坏情况是查到表尾或不存在，比较 n 次，O(n)（教材 1.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '最坏时间复杂度'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='在长度为 n 的顺序表中用顺序查找找某个值，最坏时间复杂度是？');

-- 题 4 [逻辑结构] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '下列属于数据的逻辑结构（而非存储结构）的是？', 'A',
'{"A":"线性结构","B":"顺序存储","C":"链式存储","D":"索引存储"}'::json, 'single_choice', 2,
'逻辑结构指数据元素间的关系（集合/线性/树形/图形），与实现无关；顺序、链式、索引存储都是存储结构（教材 1.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '逻辑结构'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='下列属于数据的逻辑结构（而非存储结构）的是？');

-- 题 5 [有穷性] 难度 1
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '算法必须在执行有限步骤之后结束，这体现的是算法的哪个特性？', 'B',
'{"A":"确定性","B":"有穷性","C":"可行性","D":"健壮性"}'::json, 'single_choice', 1,
'有穷性：算法对任何合法输入必须在有限步骤内结束；确定性是每条指令含义明确无二义（教材 1.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '有穷性'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='算法必须在执行有限步骤之后结束，这体现的是算法的哪个特性？');

-- 题 6 [空间复杂度] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '一个算法所需辅助存储空间与问题规模 n 无关（为常数），则其空间复杂度为？', 'A',
'{"A":"O(1)","B":"O(n)","C":"O(logn)","D":"O(0)"}'::json, 'single_choice', 2,
'辅助空间为常数即原地工作，空间复杂度 O(1)；没有 O(0) 的写法（教材 1.5 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '空间复杂度'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='一个算法所需辅助存储空间与问题规模 n 无关（为常数），则其空间复杂度为？');

-- 题 7 [算法] 难度 2（多选）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '算法具有哪些特性？', 'ABCD',
'{"A":"有穷性","B":"确定性","C":"可行性","D":"输入输出（零个或多个输入、至少一个输出）"}'::json, 'multiple_choice', 2,
'算法五大特性：有穷性、确定性、可行性、输入（零个或多个）、输出（一个或多个）（教材 1.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '算法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='算法具有哪些特性？');

-- 题 8 [存储结构] 难度 1（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '同一种逻辑结构可以有多种不同的存储结构实现。', 'true', NULL, 'true_false', 1,
'例如线性表既可顺序存储（顺序表）也可链式存储（链表），逻辑结构与存储结构是多对多的选择关系。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '存储结构'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='同一种逻辑结构可以有多种不同的存储结构实现。');

-- 题 9 [数据元素] 难度 1（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '数据项是数据不可分割的最小单位，数据元素是数据的基本单位。', 'true', NULL, 'true_false', 1,
'数据元素由若干数据项组成；数据项是不可分割的最小标识单位（教材 1.1 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '数据元素'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='数据项是数据不可分割的最小单位，数据元素是数据的基本单位。');

-- 题 10 [时间复杂度] 难度 3（填空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '程序段 i=1; while(i<=n) i=i*3; 的时间复杂度为 O(____)。（提示：填形如 n 的表达式，不含 O）', 'log3n', NULL, 'Fill_blanks', 3,
'i 依次取 1,3,9,…,3^k 直到超过 n，共执行 k+1 次且 3^k≤n，故 O(log₃n)。对数底数在大 O 中常省略写作 logn，两者都视为正确口径，本空按 log3n 记。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '时间复杂度'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '程序段 i=1; while(i<=n) i=i*3; 的时间复杂度为 O(____)%');

-- 题 11 [逻辑结构] 难度 2（填空，两空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '数据的逻辑结构分为集合、____、树形结构和图形结构四类。（第一空）；数据的存储结构主要有顺序存储、____、索引存储和散列存储四类。（第二空）', '线性结构,链式存储', NULL, 'Fill_blanks', 2,
'逻辑结构四类：集合/线性/树形/图形；存储结构四类：顺序/链式/索引/散列（教材 1.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '逻辑结构'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '数据的逻辑结构分为集合、____、树形结构和图形结构四类%');

-- 题 12 [算法] 难度 3（简答）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '简述算法的五个重要特性，并各用一句话解释。', '要点：①有穷性——有限步骤内必须结束；②确定性——每条指令含义明确、无二义；③可行性——操作均可通过基本运算有限次实现；④输入——零个或多个取自某集合的量；⑤输出——一个或多个与输入有确定关系的量。', NULL, 'Q_A', 3,
'考察教材 1.3 节算法特性定义的记忆与表述，五点齐全即可。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '算法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='简述算法的五个重要特性，并各用一句话解释。');

-- ============================================================
-- 第 4 章 串、数组和广义表（12 题：单选 6 / 多选 1 / 判断 2 / 填空 2 / 简答 1）
-- ============================================================

-- 题 13 [串] 难度 1
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '串是一种特殊的线性表，其特殊性体现在？', 'B',
'{"A":"只能用顺序存储","B":"数据元素是字符","C":"长度必须固定","D":"只能整体访问"}'::json, 'single_choice', 1,
'串是内容受限的线性表：元素限定为字符；存储上顺序（堆分配/定长）与块链均可（教材 4.1 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '串'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='串是一种特殊的线性表，其特殊性体现在？');

-- 题 14 [子串] 难度 2（答案键勘误 2026-10-13：串长 13 → 长度4子串 10 个，D→C）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '串 s = "datastructure"，其长度为 4 的不同子串个数至少为（仅统计本质不同的子串）：下列哪个数最接近？（提示：枚举 10 个起点）', 'C',
'{"A":"8","B":"9","C":"10","D":"11"}'::json, 'single_choice', 2,
'串长 13，长度 4 的子串共 13−4+1 = 10 个：data/atas/tast/astr/stru/truc/ruct/uctu/ctur/ture，逐一核对无重复，故为 10（选 C）。长度 n 的串长度为 k 的子串至多 n−k+1 个。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '子串'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '串 s = "datastructure"，其长度为 4 的不同子串个数至少为%');

-- 题 15 [KMP算法] 难度 4（答案键勘误 2026-10-13：next 数组应为 0 1 1 2 2 3，B→A）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '模式串 "abaabc"（下标从 1 开始）的 next 数组值是？', 'A',
'{"A":"0 1 1 2 2 3","B":"0 1 1 1 2 2","C":"0 1 2 1 2 3","D":"0 1 1 2 1 2"}'::json, 'single_choice', 4,
'next[j] = 最长相等前后缀长度 + 1（严蔚敏教材口径）：a→0；ab→1；aba 的最长相等真前后缀为 "a"（长度 1）→ 2；abaa→2；abaab 为 "ab" → 3；abaabc 为 "ab" → 3。故 0 1 1 2 2 3（选 A）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), 'KMP算法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '模式串 "abaabc"（下标从 1 开始）的 next 数组值是？');

-- 题 16 [模式匹配] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'KMP 算法相比朴素的 BF 模式匹配算法，最坏时间复杂度从 O(mn) 优化到？', 'C',
'{"A":"O(m)","B":"O(n)","C":"O(m+n)","D":"O(logmn)"}'::json, 'single_choice', 3,
'KMP 主串指针不回溯，匹配 O(n)，求 next 表 O(m)，合计 O(m+n)（教材 4.1 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '模式匹配'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='KMP 算法相比朴素的 BF 模式匹配算法，最坏时间复杂度从 O(mn) 优化到？');

-- 题 17 [对称矩阵] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'n 阶对称矩阵压缩存储（只存下三角含对角线）所需单元数是？', 'B',
'{"A":"n²","B":"n(n+1)/2","C":"n(n-1)/2","D":"n²/2"}'::json, 'single_choice', 3,
'下三角含对角线共 1+2+…+n = n(n+1)/2 个元素（教材 4.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '对称矩阵'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='n 阶对称矩阵压缩存储（只存下三角含对角线）所需单元数是？');

-- 题 18 [广义表] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '广义表 L = (a, (b, c)) 的表头 head(L) 和表尾 tail(L) 分别是？', 'A',
'{"A":"a 与 ((b, c))","B":"a 与 (b, c)","C":"(a) 与 ((b, c))","D":"a 与 b"}'::json, 'single_choice', 2,
'表头是第一个元素本身 a；表尾是其余元素组成的表 ((b,c))——注意表尾永远是表（教材 4.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '广义表'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='广义表 L = (a, (b, c)) 的表头 head(L) 和表尾 tail(L) 分别是？');

-- 题 19 [稀疏矩阵] 难度 2（多选）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '稀疏矩阵常用的压缩存储结构有哪些？', 'AB',
'{"A":"三元组表","B":"十字链表","C":"邻接矩阵","D":"双链表"}'::json, 'multiple_choice', 2,
'稀疏矩阵压缩：三元组顺序表（行、列、值）与十字链表（每行每列一条链）；邻接矩阵存图、双链表存线性表（教材 4.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '稀疏矩阵'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='稀疏矩阵常用的压缩存储结构有哪些？');

-- 题 20 [串的存储结构] 难度 1（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '空串与空格串是同一个概念。', 'false', NULL, 'true_false', 1,
'空串长度为 0；空格串由空格字符组成，长度为空格个数，二者不同（教材 4.1 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '串的存储结构'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='空串与空格串是同一个概念。');

-- 题 21 [取表尾] 难度 2（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '任何非空广义表的表尾一定是一个广义表。', 'true', NULL, 'true_false', 2,
'表尾定义为除去表头后剩余元素组成的表，因此必为表；表头可以是原子或子表（教材 4.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '取表尾'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='任何非空广义表的表尾一定是一个广义表。');

-- 题 22 [三元组表] 难度 2（填空，两空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '稀疏矩阵三元组表的每个三元组记录非零元的（____，____，值）。（两空分别填行列名，英文逗号分隔，如 row,col）', 'row,col', NULL, 'Fill_blanks', 2,
'三元组 = (行号, 列号, 元素值)，按行序为主序存储时矩阵转置可高效进行（教材 4.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '三元组表'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '稀疏矩阵三元组表的每个三元组记录非零元的%');

-- 题 23 [KMP算法] 难度 4（填空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'KMP 算法的核心思想是：匹配失败时主串指针不回溯，通过已算好的 ____ 数组将模式串滑动到合适位置继续比较。（填数组名，三个字母）', 'next', NULL, 'Fill_blanks', 4,
'next[j] 记录模式串第 j 位失配时应回退比较的位置，由最长相等前后缀推得（教材 4.1 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), 'KMP算法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE 'KMP 算法的核心思想是：匹配失败时主串指针不回溯%');

-- 题 24 [广义表] 难度 3（简答）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '已知广义表 L = ((a,b), c, (d, (e,f)))。写出 head(L)、tail(L)、head(tail(L))，并说明 L 的长度和深度。', '要点：head(L)=(a,b)（子表）；tail(L)=(c,(d,(e,f)))；head(tail(L))=c；L 的长度为 3（最高层元素个数），深度为 3（括号嵌套最大层数：L→(d,(e,f))→(e,f)）。', NULL, 'Q_A', 3,
'考察表头表尾运算与广义表长度/深度定义：长度=最高层元素个数，深度=括号嵌套层数（空表深度 1，原子深度 0）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '广义表'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '已知广义表 L = ((a,b), c, (d, (e,f)))%');

-- ============================================================
-- 第 5 章 树和二叉树（12 题：单选 6 / 多选 1 / 判断 2 / 填空 2 / 简答 1）
-- ============================================================

-- 题 25 [二叉树] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '一棵二叉树有 10 个度为 2 的结点，则叶子结点有多少个？', 'B',
'{"A":"9","B":"11","C":"10","D":"12"}'::json, 'single_choice', 2,
'二叉树性质 n₀ = n₂ + 1 = 11（教材 5.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '二叉树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='一棵二叉树有 10 个度为 2 的结点，则叶子结点有多少个？');

-- 题 26 [完全二叉树] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
-- 2026-10-12 选项规范清理：推导公式移入解析，选项改裸值（原 C"7 层（⌈log₂(100+1)⌉）"与 B 数值等价泄底）
SELECT '含有 100 个结点的完全二叉树的高度为（结点从 1 开始编号，高度为层数）？', 'B',
'{"A":"6","B":"7","C":"8","D":"9"}'::json, 'single_choice', 3,
'⌈log₂(n+1)⌉ = ⌈log₂101⌉ = 7（2⁶=64 < 100 < 128=2⁷，第 7 层）（教材 5.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '完全二叉树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='含有 100 个结点的完全二叉树的高度为（结点从 1 开始编号，高度为层数）？');

-- 题 27 [二叉树遍历] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '某二叉树的先序遍历序列为 ABDECF，中序遍历序列为 DBEAFC，则其后序遍历序列为？', 'A',
'{"A":"DEBFCA","B":"DEFBCA","C":"EDBFCA","D":"DEBCFA"}'::json, 'single_choice', 3,
'由先序 A 为根，中序分左 (DBE) 右 (FC)；递归：左子树先序 BDE/中序 DBE → B 为根，D 左 E 右；右子树先序 CF/中序 FC → C 为根，F 为右孩子。后序 = 左右根：D E B F C A（教材 5.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '二叉树遍历'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='某二叉树的先序遍历序列为 ABDECF，中序遍历序列为 DBEAFC，则其后序遍历序列为？');

-- 题 28 [后序遍历] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '二叉树后序遍历的非递归实现中，结点第一次出栈后不能立即访问的原因是？', 'B',
'{"A":"栈空间不足","B":"右子树尚未遍历，需等右子树遍历完再访问","C":"需要先访问兄弟结点","D":"父结点必须先访问"}'::json, 'single_choice', 2,
'后序为"左右根"，结点出栈时右子树可能未处理，需标记（lastVisited）并在右子树完成后再次出栈访问（教材 5.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '后序遍历'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='二叉树后序遍历的非递归实现中，结点第一次出栈后不能立即访问的原因是？');

-- 题 29 [哈夫曼树] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '4 个叶子结点权值为 2、4、5、3，其哈夫曼树的带权路径长度 WPL 为？', 'A',
'{"A":"28","B":"33","C":"34","D":"36"}'::json, 'single_choice', 3,
'合并过程：(2,3)→5，(4,5)→9，(5,9)→14。树形：根 14，孩子为新结点 5（其孩子为叶 2、3）与新结点 9（其孩子为叶 4、5）。四个叶子的路径长度均为 2（边数），WPL = (2+3+4+5)×2 = 28（教材 5.6 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '哈夫曼树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='4 个叶子结点权值为 2、4、5、3，其哈夫曼树的带权路径长度 WPL 为？');

-- 题 30 [线索二叉树] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'n 个结点的二叉链表中有 n+1 个空指针域，将其利用为线索后，中序线索二叉树中指向前驱/后继的线索共多少条？', 'B',
'{"A":"n-1","B":"n+1","C":"n","D":"2n"}'::json, 'single_choice', 3,
'n+1 个空链域全部改造为线索（指向前驱或后继），普通链指针 n−1 条（教材 5.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '线索二叉树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE 'n 个结点的二叉链表中有 n+1 个空指针域%');

-- 题 31 [树转换为二叉树] 难度 2（多选）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '关于树/森林与二叉树的转换，下列说法正确的有哪些？', 'ABD',
'{"A":"树转换成的二叉树没有右子树（根无兄弟）","B":"森林转换成的二叉树，第一棵树的根作为整棵树的根","C":"转换后二叉树的结点个数比原森林多","D":"树的后根遍历序列与其转换二叉树的中序遍历序列相同"}'::json, 'multiple_choice', 2,
'孩子兄弟表示法：长子作左孩子、兄弟挂右链——树的根无兄弟故无右子树；森林首树之根为总根；结点数不变；树的后根遍历 = 对应二叉树中序遍历（教材 5.5 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '树转换为二叉树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='关于树/森林与二叉树的转换，下列说法正确的有哪些？');

-- 题 32 [满二叉树] 难度 1（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '满二叉树一定是完全二叉树，但完全二叉树不一定是满二叉树。', 'true', NULL, 'true_false', 1,
'满二叉树每层都满，满足完全二叉树定义；完全二叉树允许最后一层不满（教材 5.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '满二叉树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='满二叉树一定是完全二叉树，但完全二叉树不一定是满二叉树。');

-- 题 33 [哈夫曼编码] 难度 2（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '哈夫曼编码是前缀码，任何字符的编码都不是另一个字符编码的前缀。', 'true', NULL, 'true_false', 2,
'哈夫曼树中字符只在叶子上，路径到叶不会经过另一叶，天然满足前缀码性质（教材 5.6 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '哈夫曼编码'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='哈夫曼编码是前缀码，任何字符的编码都不是另一个字符编码的前缀。');

-- 题 34 [二叉树] 难度 2（填空，两空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '一棵有 n 个结点的二叉树，其空指针域个数为 ____；若改为三叉链表（含父指针），非空指针共 ____ 个。（两空，英文逗号分隔，第二个填数字表达式 n-1）', 'n+1,n-1', NULL, 'Fill_blanks', 2,
'二叉链表共 2n 个链域，非空 n−1（边数），空 2n−(n−1)=n+1；三叉链表另加父指针 n−1 条但原空链域不变——第二空按"非空指针总数"记 n−1（二叉链口径）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '二叉树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '一棵有 n 个结点的二叉树，其空指针域个数为%');

-- 题 35 [层次遍历] 难度 2（填空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '二叉树的层次遍历需要借助的基本数据结构是 ____（两个字）。', '队列', NULL, 'Fill_blanks', 2,
'层次遍历按 BFS 序访问，先进先出用队列；先序非递归用栈（教材 5.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '层次遍历'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='二叉树的层次遍历需要借助的基本数据结构是 ____（两个字）。');

-- 题 36 [哈夫曼树] 难度 3（简答）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '简述哈夫曼树的构造过程（哈夫曼算法），并说明为什么它能使带权路径长度 WPL 最小。', '要点：①把 n 个带权叶结点看作 n 棵只有根的树构成森林；②每次选取权值最小的两棵树合并为新树（新根权值为两者之和），从森林中删去这两棵、加入新树；③重复 n−1 次直到只剩一棵树。WPL 最小的原因（直观）：权值越大的结点离根越近（编码越短）、权值越小的离根越远，贪心选择每步局部最优可证明全局最优（交换论证：若权大者更深，与浅处小权交换必增大 WPL）。', NULL, 'Q_A', 3,
'考察哈夫曼算法步骤与贪心正确性的直观解释。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '哈夫曼树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='简述哈夫曼树的构造过程（哈夫曼算法），并说明为什么它能使带权路径长度 WPL 最小。');

-- ============================================================
-- 第 6 章 图（12 题：单选 6 / 多选 1 / 判断 2 / 填空 2 / 简答 1）
-- ============================================================

-- 题 37 [有向图] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '一个有 n 个顶点的有向简单图，最多有多少条弧？', 'C',
'{"A":"n(n-1)/2","B":"n²","C":"n(n-1)","D":"n(n+1)/2"}'::json, 'single_choice', 2,
'有向完全图每对顶点两条方向相反的弧：n(n−1)；无向图才是 n(n−1)/2（教材 6.1 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '有向图'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='一个有 n 个顶点的有向简单图，最多有多少条弧？');

-- 题 38 [邻接矩阵] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '具有 n 个顶点的有向图用邻接矩阵存储，其入度为 i 的顶点对应矩阵的什么？', 'B',
'{"A":"第 i 行非零（非∞）元素个数是其入度","B":"第 i 列非零（非∞）元素个数是其入度","C":"第 i 行与第 i 列元素之和","D":"对角线元素"}'::json, 'single_choice', 2,
'行出列入：第 i 行非零个数为出度，第 i 列非零个数为入度（教材 6.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '邻接矩阵'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='具有 n 个顶点的有向图用邻接矩阵存储，其入度为 i 的顶点对应矩阵的什么？');

-- 题 39 [广度优先搜索] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '图的广度优先搜索（BFS）遍历类似于二叉树的哪种遍历，辅助数据结构是什么？', 'A',
'{"A":"层次遍历，队列","B":"先序遍历，栈","C":"中序遍历，队列","D":"后序遍历，栈"}'::json, 'single_choice', 2,
'BFS 按层次扩展，队列保证先访问的顶点其邻接点先被处理；DFS 用栈、类似先序（教材 6.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '广度优先搜索'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='图的广度优先搜索（BFS）遍历类似于二叉树的哪种遍历，辅助数据结构是什么？');

-- 题 40 [Prim算法] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'Prim（普里姆）算法适合用于下列哪种场景求最小生成树？', 'B',
'{"A":"顶点很多、边很少的稀疏图","B":"顶点少、边很多的稠密图","C":"有向带权图","D":"带负权的图"}'::json, 'single_choice', 3,
'Prim O(n²) 与边数无关，适合稠密图；Kruskal O(eloge) 适合稀疏图；MST 要求无向连通带权（教材 6.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), 'Prim算法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='Prim（普里姆）算法适合用于下列哪种场景求最小生成树？');

-- 题 41 [Dijkstra算法] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '关于 Dijkstra 算法，下列说法正确的是？', 'C',
'{"A":"能处理带负权边的图","B":"求所有顶点对之间的最短路径","C":"每次从未确定集合中选距离源点最近的顶点并入","D":"时间复杂度为 O(n²logn)"}'::json, 'single_choice', 3,
'Dijkstra 贪心要求边权非负；单源最短路；基础实现 O(n²)（堆优化 O((n+e)logn)）；全源是 Floyd（教材 6.5 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), 'Dijkstra算法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='关于 Dijkstra 算法，下列说法正确的是？');

-- 题 42 [拓扑排序] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '一个有向图顶点编号 0..4，边集 {(0,1),(0,2),(1,3),(2,3),(3,4)}，下列哪个不是其合法拓扑序列？', 'D',
'{"A":"0 1 2 3 4","B":"0 2 1 3 4","C":"0 1 3 2 4","D":"1 0 2 3 4"}'::json, 'single_choice', 3,
'边 (0,1) 要求 0 在 1 前，D 中 1 先于 0 不合法；A/B/C 均满足所有约束。本题考察拓扑序的约束检查（教材 6.6 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '拓扑排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='一个有向图顶点编号 0..4，边集 {(0,1),(0,2),(1,3),(2,3),(3,4)}，下列哪个不是其合法拓扑序列？');

-- 题 43 [最小生成树] 难度 2（多选）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '关于最小生成树（MST），下列说法正确的有哪些？', 'ABD',
'{"A":"MST 不一定唯一（权值有并列时）","B":"连通带权无向图必存在 MST","C":"MST 的总权值可以大于任意一棵生成树","D":"若各边权互不相等则 MST 唯一"}'::json, 'multiple_choice', 2,
'MST 是生成树中权值和最小的，不可能大于其他生成树；权互异时唯一、有并列可能多个；连通无向带权图必有生成树（教材 6.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '最小生成树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='关于最小生成树（MST），下列说法正确的有哪些？');

-- 题 44 [连通图] 难度 2（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'n 个顶点的连通无向图至少有 n-1 条边。', 'true', NULL, 'true_false', 2,
'n−1 条边恰构成生成树（无环连通）；再少则不连通（教材 6.1 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '连通图'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='n 个顶点的连通无向图至少有 n-1 条边。');

-- 题 45 [AOV网] 难度 2（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'AOV 网中若存在回路（环），则拓扑排序无法完成。', 'true', NULL, 'true_false', 2,
'环上顶点互为先驱，入度永不为 0，拓扑序列无法覆盖全部顶点——这也正是拓扑排序判环的原理（教材 6.6 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), 'AOV网'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='AOV 网中若存在回路（环），则拓扑排序无法完成。');

-- 题 46 [邻接表] 难度 2（填空，两空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '无向图邻接表中，边表结点总数为 2e（e 为边数），则顶点 vi 的度为对应边表 ____（一个字，写"长"）；有向图邻接表中出度看边表长度、入度需遍历全表或另建 ____ 表（三个字）。（两空，英文逗号分隔）', '长,逆邻接', NULL, 'Fill_blanks', 2,
'无向图每条边在两端各出现一次，度 = 边表长度；有向图入度需逆邻接表（教材 6.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '邻接表'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '无向图邻接表中，边表结点总数为 2e%');

-- 题 47 [Floyd算法] 难度 3（填空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'Floyd 算法求所有顶点对最短路径，时间复杂度为 O(____)（填 n 的幂形式，如 n^3 写 n3）。', 'n3', NULL, 'Fill_blanks', 3,
'三重循环以每个顶点 k 作中转更新 dist[i][j]，O(n³)，适合稠密图/全源（教材 6.5 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), 'Floyd算法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='Floyd 算法求所有顶点对最短路径，时间复杂度为 O(____)（填 n 的幂形式，如 n^3 写 n3）。');

-- 题 48 [关键路径] 难度 4（简答）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '简述 AOE 网中关键路径的定义与求法，并说明缩短工程工期应压缩哪类活动。', '要点：①定义：从源点到汇点路径长度（边上权值之和）最长的路径，其长度即最短工期；②求法：先拓扑序列，正推求事件最早发生时间 ve，逆推求最迟发生时间 vl；对活动 <j,k>，e(j,k)=ve(j)，l(j,k)=vl(k)−w(j,k)；时间余量 l−e=0 的活动为关键活动，由关键活动组成的路径即关键路径；③缩短工期必须压缩关键活动，且可能使关键路径改变（多条关键路径时需同时压缩），压缩非关键活动不能缩短工期。', NULL, 'Q_A', 4,
'考察 AOE 网关键路径四时间量（ve/vl/e/l）的推算与关键活动判定。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '关键路径'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='简述 AOE 网中关键路径的定义与求法，并说明缩短工程工期应压缩哪类活动。');

-- ============================================================
-- 第 7 章 查找（12 题：单选 6 / 多选 1 / 判断 2 / 填空 2 / 简答 1）
-- ============================================================

-- 题 49 [折半查找] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '长度为 100 的有序表折半查找，在等概率下查找成功的平均查找长度约为（log₂101−1 近似 5.8，取最接近整数）？', 'B',
'{"A":"4","B":"6","C":"7","D":"100"}'::json, 'single_choice', 3,
'ASL ≈ log₂(n+1) − 1 ≈ 6（教材 7.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '折半查找'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='长度为 100 的有序表折半查找，在等概率下查找成功的平均查找长度约为（log₂101−1 近似 5.8，取最接近整数）？');

-- 题 50 [二叉排序树] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '二叉排序树中查找某关键字，查找路径恰为 50、30、40、35，则被查关键字是？', 'C',
'{"A":"30 或 50","B":"只能重新插入","C":"35","D":"40"}'::json, 'single_choice', 3,
'查找路径最后访问的结点即目标（35）：50→左 30→右 40→左 35（教材 7.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '二叉排序树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='二叉排序树中查找某关键字，查找路径恰为 50、30、40、35，则被查关键字是？');

-- 题 51 [平衡二叉树] 难度 4
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '向平衡二叉树插入结点导致失去平衡，新插入点在最小失衡子树"根的左孩子的左子树"上，应做的调整是？', 'A',
'{"A":"LL 型右旋","B":"RR 型左旋","C":"LR 型先左旋后右旋","D":"RL 型先右旋后左旋"}'::json, 'single_choice', 4,
'LL 型（左左）一次右旋恢复平衡；LR 型两次旋转（教材 7.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '平衡二叉树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='向平衡二叉树插入结点导致失去平衡，新插入点在最小失衡子树"根的左孩子的左子树"上，应做的调整是？');

-- 题 52 [B树] 难度 4
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
-- 2026-10-12 选项规范清理：推导等式移入解析，选项改裸值（原 B"⌈3/2⌉−1 = 1 个"与 A 数值等价泄底）
SELECT '一棵 3 阶 B 树（2-3 树）中，除根结点外每个非叶结点至少含有多少个关键字？', 'B',
'{"A":"0","B":"1","C":"2","D":"3"}'::json, 'single_choice', 4,
'm 阶 B 树非根结点至少 ⌈m/2⌉−1 个关键字、至多 m−1 个；3 阶即 1..2 个（教材 7.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), 'B树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='一棵 3 阶 B 树（2-3 树）中，除根结点外每个非叶结点至少含有多少个关键字？');

-- 题 53 [哈希表] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '关键字序列 {14, 36, 49, 52, 68, 57} 依次插入哈希表，表长 11，散列函数 H(key)=key mod 11，用线性探测处理冲突，则 57 最终存放在哪个单元（下标从 0 开始）？', 'C',
'{"A":"3","B":"5","C":"6","D":"9"}'::json, 'single_choice', 3,
'逐个插入：14→3；36→3 冲突探测放 4；49→5；52→8；68→2；57 mod 11 = 2，冲突后依次探测 3、4、5 均被占用，6 空闲，最终放 6（教材 7.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '哈希表'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '关键字序列 {14, 36, 49, 52, 68, 57} 依次插入哈希表%');

-- 题 54 [分块查找] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '分块查找（索引顺序查找）要求块内无序但块间什么？', 'A',
'{"A":"有序（后一块最小元素大于前一块最大元素）","B":"也无序","C":"每块元素个数相等","D":"块间用链表连接"}'::json, 'single_choice', 2,
'分块查找先在索引表中确定块（需块间有序），再块内顺序查找；块内无序、块大小不必相等（教材 7.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '分块查找'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='分块查找（索引顺序查找）要求块内无序但块间什么？');

-- 题 55 [顺序查找] 难度 2（多选）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '为提高顺序查找效率、减少平均比较次数，可以把哪些元素放在表尾？', 'BC',
'{"A":"查找概率最大的","B":"查找概率最小的","C":"经常查不到的哨兵值附近","D":"任意元素"}'::json, 'multiple_choice', 2,
'顺序查找 ASL 与位置有关：概率大的放前面、概率小的放后面可降 ASL，故概率小者宜放表尾（教材 7.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '顺序查找'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='为提高顺序查找效率、减少平均比较次数，可以把哪些元素放在表尾？');

-- 题 56 [B+树] 难度 3（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'B+ 树中所有关键字都出现在叶子结点，非叶结点仅作索引。', 'true', NULL, 'true_false', 3,
'B+ 树叶结点含全部关键字及记录指针，且叶子间有链相连便于范围查找；B 树关键字散布所有结点（教材 7.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), 'B+树'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='B+ 树中所有关键字都出现在叶子结点，非叶结点仅作索引。');

-- 题 57 [散列函数] 难度 2（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '好的散列函数应使散列地址尽可能均匀分布，以减少冲突。', 'true', NULL, 'true_false', 2,
'均匀分布是散列函数设计的首要目标，冲突越少查找效率越高（教材 7.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '散列函数'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='好的散列函数应使散列地址尽可能均匀分布，以减少冲突。');

-- 题 58 [除留余数法] 难度 3（填空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '除留余数法 H(key) = key ____ p，p 通常选不大于表长的最大 ____（填两空：运算符、一种数，英文逗号分隔）', 'mod,素数', NULL, 'Fill_blanks', 3,
'取模 p 且 p 选素数（质数）可使地址分布更均匀（教材 7.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '除留余数法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '除留余数法 H(key) = key ____ p%');

-- 题 59 [链地址法] 难度 2（填空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '链地址法处理冲突时，同义词被组织到同一地址的 ____（两字）中；与之相对、需要"空"标记以便探测的是 ____法（四字）。（两空，英文逗号分隔）', '链表,开放定址', NULL, 'Fill_blanks', 2,
'链地址法把散列到同一单元的记录链成单链表；开放定址法冲突时按探测序列找空单元，删除需打删除标记（教材 7.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '链地址法'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '链地址法处理冲突时，同义词被组织到同一地址的%');

-- 题 60 [平均查找长度] 难度 3（简答）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '什么是平均查找长度（ASL）？写出等概率下查找成功时 n 元素顺序表与有序表折半查找 ASL 的量级，并各说明一种适用场景。', '要点：①ASL = Σ PiCi（Pi 为查找第 i 个元素概率，Ci 为所需比较次数），是衡量查找算法效率的主要指标；②顺序表顺序查找 ASL = (n+1)/2 即 O(n)，适合无序表/链式存储/小规模；③折半查找 ASL ≈ log₂(n+1) − 1 即 O(logn)，要求顺序存储且有序，适合静态有序表。', NULL, 'Q_A', 3,
'考察 ASL 定义与两大基础查找的量级及适用条件。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '平均查找长度'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='什么是平均查找长度（ASL）？写出等概率下查找成功时 n 元素顺序表与有序表折半查找 ASL 的量级，并各说明一种适用场景。');

-- ============================================================
-- 第 8 章 排序（12 题：单选 6 / 多选 1 / 判断 2 / 填空 2 / 简答 1）
-- ============================================================

-- 题 61 [稳定排序] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '下列排序算法中，不稳定的是？', 'C',
'{"A":"直接插入排序","B":"冒泡排序","C":"快速排序","D":"归并排序"}'::json, 'single_choice', 2,
'快排的划分交换会跨越相等元素，不稳定；插入、冒泡、归并均稳定（教材 8.1/8.8 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '稳定排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='下列排序算法中，不稳定的是？');

-- 题 62 [快速排序] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '快速排序在下列哪种情况下最不利于发挥其长处（退化为 O(n²)）？', 'B',
'{"A":"待排序数据量太大","B":"待排序数据已基本有序","C":"待排序数据中含有多个相同值","D":"数据分布随机"}'::json, 'single_choice', 3,
'基本有序时每趟划分极度失衡（划分深度 n），每层只排除一个元素，退化为 O(n²)；随机分布最接近平均 O(nlogn)（教材 8.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '快速排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='快速排序在下列哪种情况下最不利于发挥其长处（退化为 O(n²)）？');

-- 题 63 [堆排序] 难度 4
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '含 n 个元素的大顶堆，堆顶元素与堆底交换并调整后，再取堆顶需比较的"下沉"调整过程最坏比较次数量级为？', 'B',
'{"A":"O(1)","B":"O(logn)","C":"O(n)","D":"O(nlogn)"}'::json, 'single_choice', 4,
'交换后新堆顶下沉最多到叶子，路径长 ⌊log₂n⌋，每层至多 2 次比较（选两个孩子较大者、再与自身比），O(logn)（教材 8.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '堆排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='含 n 个元素的大顶堆，堆顶元素与堆底交换并调整后，再取堆顶需比较的"下沉"调整过程最坏比较次数量级为？');

-- 题 64 [希尔排序] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '希尔排序的实质是？', 'A',
'{"A":"分组插入排序，增量逐趟缩小到 1","B":"分治递归排序","C":"交换相邻逆序元素","D":"选择最小元素前移"}'::json, 'single_choice', 3,
'按增量 d 分组做插入排序，d 逐渐减至 1；前期粗排让序列基本有序，最后一步近乎有序的插入排序很快（教材 8.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '希尔排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='希尔排序的实质是？');

-- 题 65 [归并排序] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
-- 2026-10-12 选项规范清理：推导等式移入解析，选项改裸值（原 C"⌈log₂8⌉ = 3"与 B 数值等价泄底）
SELECT '对 8 个元素做二路归并排序，共需进行几趟归并？', 'B',
'{"A":"2","B":"3","C":"4","D":"7"}'::json, 'single_choice', 2,
'n 个元素二路归并共 ⌈log₂n⌉ = 3 趟；比较次数与初始序列无关（教材 8.5 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '归并排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='对 8 个元素做二路归并排序，共需进行几趟归并？');

-- 题 66 [基数排序] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '对 n 个 d 位 r 进制数做基数排序（最低位优先），时间复杂度为？', 'B',
'{"A":"O(nlogn)","B":"O(d(n+r))","C":"O(n²)","D":"O(d·n·logn)"}'::json, 'single_choice', 3,
'd 趟分配-收集，每趟分配 O(n)、收集 O(r)，共 O(d(n+r))，与关键字的比较无关（教材 8.6 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '基数排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='对 n 个 d 位 r 进制数做基数排序（最低位优先），时间复杂度为？');

-- 题 67 [排序] 难度 2（多选）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '下列排序算法中，平均时间复杂度为 O(nlogn) 的有哪些？', 'ACD',
'{"A":"快速排序","B":"直接插入排序","C":"堆排序","D":"二路归并排序"}'::json, 'multiple_choice', 2,
'快排平均 O(nlogn)（最坏 O(n²)）、堆排序与归并恒 O(nlogn)；直接插入平均 O(n²)（教材 8.8 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='下列排序算法中，平均时间复杂度为 O(nlogn) 的有哪些？');

-- 题 68 [冒泡排序] 难度 1（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '冒泡排序某一趟未发生任何交换，说明序列已有序，可提前结束。', 'true', NULL, 'true_false', 1,
'这是冒泡的常见优化：无交换即无逆序相邻对（教材 8.3 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '冒泡排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='冒泡排序某一趟未发生任何交换，说明序列已有序，可提前结束。');

-- 题 69 [外部排序] 难度 2（判断）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '外部排序的主要瓶颈通常在于内存大小，而非磁盘读写次数。', 'false', NULL, 'true_false', 2,
'外部排序代价主要取决于 I/O（内外存交换）次数，减少归并趟数/增大归并路数都是为了减少读写（教材 8.7 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '外部排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='外部排序的主要瓶颈通常在于内存大小，而非磁盘读写次数。');

-- 题 70 [堆] 难度 3（填空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT 'n 个元素自底向上建堆（大顶堆）的时间复杂度为 O(____)（填 n 的表达式，提示：非 nlogn）', 'n', NULL, 'Fill_blanks', 3,
'自底向上筛选法建堆 O(n)：约一半结点为叶无需调整，各层调整代价构成等比收敛级数（教材 8.4 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '堆'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='n 个元素自底向上建堆（大顶堆）的时间复杂度为 O(____)（填 n 的表达式，提示：非 nlogn）');

-- 题 71 [直接插入排序] 难度 2（填空，两空）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '直接插入排序在序列 ____ 有序时效率最高达 O(n)（填两字状态词）；其适合元素数较少或基本有序的场景，因为每次插入需要逐个 ____（两字）移动元素。（两空，英文逗号分隔）', '基本,后移', NULL, 'Fill_blanks', 2,
'基本有序时每趟只比较 1 次、移动 0 次（记录暂存后逐个后移再插入），达最好 O(n)（教材 8.2 节）。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '直接插入排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description LIKE '直接插入排序在序列 ____ 有序时效率最高达 O(n)%');

-- 题 72 [排序算法总结与选型] 难度 4（简答）
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name)
SELECT '要从 n 个元素中选出最大的前 k 个（k 远小于 n），比较堆排序（维护 k 小顶堆）与全量快速排序两种方案的时间量级，并说明选型建议。', '要点：①全量快排 O(nlogn) 把所有元素都排好，n 大时代价高；②维护大小为 k 的小顶堆：每个元素与堆顶比较，更大则替换并下沉 O(logk)，总 O(nlogk)；k≪n 时 O(nlogk) ≪ O(nlogn)；③选型：只需前 k 个用小顶堆法（Top-K），需全序输出且内存放得下用快排，内存受限或要求稳定可用归并；补充：也可用部分堆排序 O(n + klogn) 口径，结论一致。', NULL, 'Q_A', 4,
'考察 Top-K 问题的时间量级推导与排序选型思维。',
c.course_id, (SELECT id FROM kg_graphs WHERE status='completed' ORDER BY id LIMIT 1), '排序'
FROM courses c WHERE c.course_name='数据结构'
AND NOT EXISTS (SELECT 1 FROM questions q WHERE q.course_id=c.course_id AND q.question_description='要从 n 个元素中选出最大的前 k 个（k 远小于 n），比较堆排序（维护 k 小顶堆）与全量快速排序两种方案的时间量级，并说明选型建议。');

-- ============================================================
-- 执行后输出该课程题库种子题总数（卷题入库不计）；挂接校验见配套说明：
-- 用 AGE cypher 比对 kg_node_name 与基准图节点（见测试文档/README 的验证命令）
-- ============================================================
SELECT count(*) AS seed_questions
FROM questions q
WHERE q.course_id = (SELECT course_id FROM courses WHERE course_name = '数据结构')
  AND q.source_paper_id IS NULL;

COMMIT;
