-- ============================================================
-- 数据结构题库种子：第 2 章 线性表（链表重点）/ 第 3 章 栈和队列
-- 用途：本地一键灌题，配套基准图谱（kg_graphs 中 status=completed 的图）
-- 可重复执行：先清空「数据结构」课程下的全部题目再全量插入
-- 执行（Git Bash，仓库根目录）：
--   docker exec -i chuma-db psql -U chuma -d chuma < 智教慧学-学生端/local-run/seed_questions_ch2_ch3.sql
-- 约定（与 backend/app/services/practice_service.py 判分逻辑严格对齐）：
--   题型 single_choice / multiple_choice / true_false / Fill_blanks / Q_A；
--   判断题答案存英文 "true"/"false"（前端按此渲染与提交）；
--   多选题答案为连写字母（如 "ABC"，判分排序归一化）；
--   填空题多空用英文逗号 "," 分隔（判分按空给分）；
--   kg_node_name 与基准图节点 name 逐字一致（掌握度按名字弱挂接）。
-- ============================================================

BEGIN;

-- 1. 课程（不存在则建，存在则把 kg_id 对齐到当前 completed 基准图）
INSERT INTO courses (course_name, course_description, kg_id)
VALUES ('数据结构', '数据结构单科学习课程（配套数据结构基准图谱）',
        (SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1))
ON CONFLICT (course_name)
DO UPDATE SET kg_id = EXCLUDED.kg_id, updated_at = now();

-- 2. 清空该课程旧题（本脚本为该课程首批题库，重导即全量覆盖）
DELETE FROM questions
WHERE course_id = (SELECT course_id FROM courses WHERE course_name = '数据结构');

-- 3. 题目（32 题：单选 15 / 多选 3 / 判断 6 / 填空 5 / 简答 3）

-- ---------- 单选题（15 题） ----------

-- 题 1 [头结点] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'单链表中设置头结点的主要目的是什么？',
'A',
'{"A":"统一首元结点与其他位置结点的插入删除操作，并统一空表与非空表的处理","B":"用于存储链表的表长信息","C":"使单链表获得随机存取能力","D":"头结点的数据域必须存放首元结点的值"}'::json,
'single_choice', 2,
'头结点在首元结点之前附设，数据域可不存信息。好处有二：一是首元结点的插入删除与其他结点完全统一，无需特殊处理；二是空表与非空表处理统一（头指针始终指向头结点、恒非空）。头结点不存表长、与随机存取无关、数据域无强制内容（教材 2.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'头结点');

-- 题 2 [头插法建表] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'依次输入 1、2、3、4 四个元素，采用头插法建立带头结点的单链表，建表后从头到尾遍历得到的序列是？',
'B',
'{"A":"1，2，3，4","B":"4，3，2，1","C":"2，1，4，3","D":"4，1，2，3"}'::json,
'single_choice', 2,
'头插法将新结点始终插在头结点之后，最先输入的元素被不断往后推，最终结点顺序与输入顺序相反（教材 2.3 节）。若要顺序与输入一致应使用尾插法。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'头插法建表');

-- 题 3 [单链表插入删除运算] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'在单链表中，p 指向链表内某结点，s 指向待插入的新结点。要在 p 之后插入 s，下列哪组语句是正确的？',
'A',
'{"A":"s->next = p->next;  p->next = s;","B":"p->next = s;  s->next = p->next;","C":"s->next = p;  p->next = s;","D":"p->next = s->next;  s->next = p;"}'::json,
'single_choice', 3,
'必须「先接后断」：先让新结点指向 p 的原后继（保存后继链），再修改 p 的指针。B 中先执行 p->next = s 会丢失原后继，随后 s->next = p->next 等价于 s->next = s，形成自环（教材 2.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'单链表插入删除运算');

-- 题 4 [双链表插入] 难度 4
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'双链表中 p 所指结点存在后继，要在 p 之后插入 s 所指新结点（需修改四个指针）。下列哪组操作顺序是正确的？',
'B',
'{"A":"p->next = s;  s->prior = p;  s->next = p->next;  p->next->prior = s;","B":"s->prior = p;  s->next = p->next;  p->next->prior = s;  p->next = s;","C":"s->next = p->next;  p->next = s;  s->prior = p;  p->next->prior = s;","D":"p->next->prior = s;  s->prior = p;  p->next = s;  s->next = p->next;"}'::json,
'single_choice', 4,
'双链表插入的原则：先将新结点 s 的两个指针域填好（s->prior、s->next），再修改原链上的指针，否则会丢失后继链。A 先执行 p->next = s，其后 p->next->prior = s 中 p->next 已是 s，s 的 prior 指向自己；C、D 均在修改 p->next 之后才使用它，同样自环（教材 2.4 节：插入需修改四个指针，注意顺序）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'双链表插入');

-- 题 5 [循环单链表] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'带头结点的循环单链表（head 指向头结点），其判空条件是？',
'C',
'{"A":"head == NULL","B":"head->next == NULL","C":"head->next == head","D":"head->data == 0"}'::json,
'single_choice', 3,
'循环单链表尾结点的指针域指向头结点而非 NULL，故空表时头结点的 next 指向自身，判空条件为 head->next == head（教材 2.5 节）。head 本身（头指针）恒非空，B 是非循环单链表的判空条件。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'循环单链表');

-- 题 6 [尾指针] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'对带头结点的循环单链表，若仅设尾指针 rear 而不设头指针，其主要意义是？',
'B',
'{"A":"节省一个指针的存储空间","B":"可用 O(1) 时间同时找到首元结点（rear->next->next）与尾结点，便于表尾操作与两表合并","C":"使按值查找的时间复杂度降为 O(1)","D":"避免遍历时进入死循环"}'::json,
'single_choice', 3,
'循环链表中尾结点的 next 指向头结点，故由 rear 一步可得头结点（rear->next），两步可得首元结点（rear->next->next），首尾均可 O(1) 到达，特别便于在表尾合并等操作（教材 2.5 节）。查找仍需沿链扫描，无法 O(1)。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'尾指针');

-- 题 7 [游标] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'静态链表中每个数组元素所含「游标（cursor）」的含义是？',
'B',
'{"A":"该结点数据域的取值","B":"其后继结点在数组中的下标","C":"其后继结点的内存地址","D":"静态链表当前的总长度"}'::json,
'single_choice', 2,
'静态链表借助数组模拟链表，每个元素含数据域和游标，游标即后继元素在数组中的下标，代替指针起链接作用，适合没有指针类型的语言（教材 2.6 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'游标');

-- 题 8 [存储密度] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'关于顺序表与链表的存储密度，下列说法正确的是？',
'A',
'{"A":"顺序表的存储密度为 1，链表的存储密度小于 1","B":"链表的存储密度大于 1","C":"两者的存储密度都恒为 1","D":"存储密度与结点是否含指针域无关"}'::json,
'single_choice', 3,
'存储密度 = 数据元素本身所占存储量 / 结点总量。顺序表结点只存数据，密度为 1；链表结点需附加指针域表示元素间关系，密度小于 1（教材 2.7 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'存储密度');

-- 题 9 [有序表合并] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'将长度分别为 m、n 的两个有序表合并为一个新的有序表。若采用链表实现并直接利用原表结点，算法的空间复杂度为？',
'C',
'{"A":"O(m+n)","B":"O(max(m,n))","C":"O(1)","D":"O(min(m,n))"}'::json,
'single_choice', 3,
'双指针扫描两表、每次取较小元素尾插，时间复杂度 O(m+n)。链表实现直接摘取原结点重新链接，不新建存储，空间复杂度 O(1)；顺序实现则需 O(m+n) 的辅助数组（教材 2.8 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'有序表合并');

-- 题 10 [共享栈] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'两个栈共享一维数组空间 S[0..MaxSize-1]：栈 1 的栈底在下标 0 端（top1 初始为 -1），栈 2 的栈底在下标 MaxSize-1 端（top2 初始为 MaxSize），两栈顶相向而行。栈满的判定条件是？',
'B',
'{"A":"top1 == top2","B":"top1 + 1 == top2","C":"top1 - 1 == top2","D":"top1 + top2 == MaxSize"}'::json,
'single_choice', 3,
'共享栈两栈顶相向增长，仅当两栈顶指针相邻（top1 + 1 == top2，中间已无空单元）时栈满，此时空间利用率最高（教材 3.1 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'共享栈');

-- 题 11 [表达式求值] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'后缀表达式「3 4 + 2 * 7 -」（数字间以空格分隔）求值的结果是？',
'A',
'{"A":"7","B":"13","C":"1","D":"15"}'::json,
'single_choice', 3,
'后缀式求值用一个操作数栈：3、4 进栈，遇 + 弹出计算 3+4=7；2 进栈，遇 * 计算 7*2=14；7 进栈，遇 - 计算 14-7=7。即对应中缀式 (3+4)*2-7（教材 3.2 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'表达式求值');

-- 题 12 [中缀转后缀] 难度 4
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'中缀表达式 A*(B+C)-D 对应的后缀表达式是？',
'A',
'{"A":"A B C + * D -","B":"A * B C + D -","C":"A B C * D + -","D":"A B C + D * -"}'::json,
'single_choice', 4,
'按优先级转换：B+C 先算得 BC+；A 与其相乘得 ABC+*；最后减 D 得 ABC+*D-。可用运算符栈逐符号验证：遇 + 时不弹 *（优先级低）……最终栈内依次弹出。选项 D 的 ABC+D*- 实际对应 A-(B+C)*D（教材 3.2 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'中缀转后缀');

-- 题 13 [假溢出] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'顺序队列在多次入队、出队后产生「假溢出」的根本原因是？',
'B',
'{"A":"队列中的元素总数超过了数组的最大容量","B":"出队后 front 之前的存储单元无法再被利用，rear 到达数组末端即被判满","C":"出队操作错误地修改了 front 指针的位置","D":"队列的逻辑结构被破坏成了环形"}'::json,
'single_choice', 3,
'普通顺序队列出队只在队头进行，出队腾出的前部空间无法复用；rear 一旦越过数组末端即判满，而 front 之前其实还有空位——这就是假溢出。解决方法是构造循环队列（教材 3.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'假溢出');

-- 题 14 [循环队列] 难度 3
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'采用「牺牲一个存储单元」方案的循环队列（容量 MaxSize），其队满的判定条件是？',
'B',
'{"A":"rear == front","B":"(rear + 1) % MaxSize == front","C":"(front + 1) % MaxSize == rear","D":"rear + 1 == front（未取模）"}'::json,
'single_choice', 3,
'牺牲单元方案下队空条件为 front == rear，队满条件为队尾指针再进一格即追上队头：(rear + 1) % MaxSize == front。D 未对 MaxSize 取模，在 rear 位于数组末端时判断错误（教材 3.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'循环队列');

-- 题 15 [栈] 难度 5
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'设元素 1、2、3、4、5 依次进栈（进栈与出栈可交替进行），下列出栈序列中不可能得到的是？',
'B',
'{"A":"4，3，5，2，1","B":"3，1，4，2，5","C":"2，3，4，5，1","D":"1，2，3，4，5"}'::json,
'single_choice', 5,
'B 不可能：出 3 时栈内自底向顶为 1、2，下一个要求出 1，但 2 压在 1 之上，且继续把 4、5 入栈也无济于事，1 无法先于 2 出栈。A：进 1~4、出 4 3、进 5、出 5 2 1，可行；C：进 1 出 1？不行——进 1、2 后出 2，再进 3 出 3、进 4 出 4、进 5 出 5、最后出 1，可行；D：进一个出一个即可，可行。一般方法：按入栈顺序模拟，只要栈顶等于目标序列当前元素就出栈，最终能出空即合法（教材 3.1 节卡特兰数与序列合法性判断）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'栈');

-- ---------- 多选题（3 题） ----------

-- 题 16 [栈] 难度 2
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'下列应用场景中，直接以栈作为核心数据结构的有哪些？',
'ABC',
'{"A":"表达式中括号匹配的合法性检查","B":"程序运行时函数调用与递归的实现","C":"后缀表达式的求值","D":"操作系统就绪队列中任务的公平排队","E":"图的广度优先搜索"}'::json,
'multiple_choice', 2,
'括号匹配、函数调用栈（递归）、后缀表达式求值（操作数栈）都以栈的 LIFO 特性为核心；任务公平排队与广度优先搜索依赖队列的 FIFO 特性（教材 3.2、3.5 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'栈');

-- 题 17 [循环队列] 难度 4
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'关于循环队列，下列说法正确的有哪些？（除 E 项外均默认采用牺牲一个存储单元的方案）',
'ABC',
'{"A":"牺牲单元方案下，队空条件是 front == rear","B":"牺牲单元方案下，队满条件是 (rear + 1) % MaxSize == front","C":"增设元素个数计数器 size 的方案中，队满条件可写为 size == MaxSize","D":"牺牲单元方案下，front == rear 既表示队空也表示队满","E":"循环队列通过指针递增时对 MaxSize 取模，把数组逻辑上首尾相接"}'::json,
'multiple_choice', 4,
'牺牲单元方案用 front == rear 表示队空、(rear+1)%MaxSize == front 表示队满——两者不同值，故 D 错误；计数器方案队空 size==0、队满 size==MaxSize，可完整利用全部单元；循环队列的本质就是取模环形复用（教材 3.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'循环队列');

-- 题 18 [单链表插入删除运算] 难度 4
INSERT INTO questions (question_description, question_answer, question_options, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'带头结点的单链表中，p 指向表中某个结点且 p 为已知。下列操作中，时间复杂度为 O(1) 的有哪些？',
'AB',
'{"A":"在 p 所指结点之后插入一个新结点","B":"删除 p 所指结点的直接后继结点","C":"删除 p 所指结点自身","D":"在 p 所指结点之前插入一个新结点","E":"访问链表中第 i（1≤i≤n）个结点"}'::json,
'multiple_choice', 4,
'已知 p 时，后插只需两步指针操作、删后继只需一步，均为 O(1)；删除 p 自身与前插都需要先找到 p 的前驱，单链表无法反向查找，只能从头扫描 O(n)（教材 2.4 节指出双链表正是为解决此缺陷而生）；按序号访问必须沿链扫描，顺序存取 O(n)。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'单链表插入删除运算');

-- ---------- 判断题（6 题，答案统一英文 true / false） ----------

-- 题 19 [链表] 难度 1
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'与顺序表相比，链表更适合「频繁插入删除、表长变化大」的场景。',
'true',
'true_false', 1,
'链表插入删除只需修改指针（定位后 O(1)），结点动态分配不受容量限制；顺序表插入删除要移动大量元素。选型原则：查询多、增删少用顺序表；增删多、查询少用链表（教材 2.7 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'链表');

-- 题 20 [随机存取] 难度 1
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'单链表与顺序表一样，可以在 O(1) 时间内按序号直接访问指定元素。',
'false',
'true_false', 1,
'顺序表地址连续，可由 LOC(a1)+(i-1)*d 直接算出第 i 个元素的地址（随机存取 O(1)）；单链表必须从头结点沿指针链逐个扫描（顺序存取 O(n)）（教材 2.2、2.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'随机存取');

-- 题 21 [循环队列] 难度 2
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'采用牺牲一个存储单元方案的循环队列中，队满时 front == rear。',
'false',
'true_false', 2,
'该方案下 front == rear 是队空条件；队满条件是 (rear+1)%MaxSize == front。若用 front == rear 同时表示队空与队满将无法区分两种状态，判满方案二的计数器才可完整利用全部空间（教材 3.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'循环队列');

-- 题 22 [链栈] 难度 2
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'链栈的结点空间动态分配，因此不存在栈满上溢的问题。',
'true',
'true_false', 2,
'链栈每次进栈新建结点，只要系统还有可用空间就不会满，故无上溢问题；顺序栈受数组容量限制，栈满再进才会上溢（教材 3.1 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'链栈');

-- 题 23 [循环双链表] 难度 3
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'循环双链表为空时，头结点的 prior 指针和 next 指针都指向头结点自身。',
'true',
'true_false', 3,
'循环双链表令头结点 prior 指向尾结点、尾结点 next 指向头结点；空表时无其他结点，两个方向都退化为指向头结点自身，这正是其判空条件（教材 2.5 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'循环双链表');

-- 题 24 [广度优先搜索] 难度 2
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'对图进行广度优先搜索（BFS）通常借助队列保存待访问元素，而深度优先搜索（DFS）借助栈或递归调用栈实现。',
'true',
'true_false', 2,
'按层推进访问依赖队列的 FIFO 特性；深度优先「一条路走到黑再回溯」依赖栈的 LIFO 特性（教材 3.5 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'广度优先搜索');

-- ---------- 填空题（5 题，多空用英文逗号分隔） ----------

-- 题 25 [单链表插入删除运算] 难度 3
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'在单链表中，p 所指结点之后插入 s 所指新结点，需要依次执行两步操作：第一步 s->next = ______ ，第二步 p->next = ______ 。（两个空都填指针表达式，如 a->b 的写法；两空之间用英文逗号分隔）',
'p->next,p->next',
'Fill_blanks', 3,
'先接后断：第一步让新结点 s 指向 p 的原后继（保存后继链），第二步再让 p 指向 s，完成链接。两步的对象都是 p->next，但顺序不能颠倒（教材 2.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'单链表插入删除运算');

-- 题 26 [双链表删除] 难度 4
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'删除双链表中 p 所指结点（p 既有前驱也有后继），需要执行：p->prior->next = ______ ，p->next->prior = ______ 。（填指针表达式，两空之间用英文逗号分隔）',
'p->next,p->prior',
'Fill_blanks', 4,
'删除 p 只需让前驱的 next 越过 p 指向后继（p->prior->next = p->next），让后继的 prior 越过 p 指向前驱（p->next->prior = p->prior），即可把 p 从链上摘下（教材 2.4 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'双链表删除');

-- 题 27 [循环队列] 难度 4
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'循环队列的数组容量 MaxSize = 50，当前 front = 25、rear = 15，则队列中的元素个数为 ______ 。（填阿拉伯数字）',
'40',
'Fill_blanks', 4,
'循环队列求元素个数的通用公式：(rear - front + MaxSize) % MaxSize = (15 - 25 + 50) % 50 = 40（教材 3.3 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'循环队列');

-- 题 28 [栈] 难度 4
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'4 个不同元素依次进栈，进栈与出栈操作可以交替进行，则可能的出栈序列共有 ______ 种。（填阿拉伯数字）',
'14',
'Fill_blanks', 4,
'n 个不同元素依次进栈，出栈序列个数等于卡特兰数 C(2n,n)/(n+1)。n=4 时为 C(8,4)/5 = 70/5 = 14（教材 3.1 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'栈');

-- 题 29 [顺序表删除运算] 难度 3
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'长度为 20 的顺序表删除第 8 个元素，为保持逻辑关系需要依次向前移动 ______ 个元素。（填阿拉伯数字）',
'12',
'Fill_blanks', 3,
'删除第 i 个元素需将第 i+1 至第 n 个元素依次前移一位，共移动 n-i 个。n=20、i=8 时移动 12 个；等概率下平均移动 (n-1)/2 个，时间复杂度 O(n)（教材 2.2 节）。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'顺序表删除运算');

-- ---------- 简答题（3 题，答案供 LLM 评分比对） ----------

-- 题 30 [头结点] 难度 2
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'简述单链表中设置头结点的两个主要作用。',
'头结点的两个主要作用：①统一操作——使首元结点的插入、删除与其他位置结点的处理完全一致，无需对第一个位置做特殊判断；②统一空表与非空表的处理——无论表空与否头指针都指向头结点、恒非空，判空只需判断头结点的 next 是否为空（教材 2.3 节）。',
'Q_A', 2,
'评分要点：答出「首元结点操作统一」与「空表/非空表处理统一」两个要点，各占一半；表述基本准确即可给分。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'头结点');

-- 题 31 [假溢出] 难度 3
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'什么是顺序队列的「假溢出」？循环队列是如何解决这一问题的？请写出牺牲一个存储单元方案下队空与队满的判定条件。',
'假溢出：顺序队列多次入队出队后，rear 到达数组末端即被判满，而 front 之前仍存在空闲单元却无法继续入队的现象。解决：循环队列把数组逻辑上首尾相接，指针递增时对 MaxSize 取模（rear = (rear+1) % MaxSize），复用前部空间。牺牲一个存储单元方案下：队空条件 front == rear；队满条件 (rear + 1) % MaxSize == front（教材 3.3 节）。',
'Q_A', 3,
'评分要点：①说清假溢出成因（rear 到达末端、front 前有空位不能用）；②循环队列取模环形复用；③正确写出队空 front==rear、队满 (rear+1)%MaxSize==front。三部分大致均衡给分。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'假溢出');

-- 题 32 [2.7 顺序表与链表的比较] 难度 3
INSERT INTO questions (question_description, question_answer, question_type, question_difficulty, question_explanation, course_id, kg_id, kg_node_name) VALUES (
'从存取方式、插入删除效率、空间利用三个方面比较顺序表与链表的差异，并给出工程上的选型原则。',
'①存取方式：顺序表支持随机存取，按位序访问 O(1)；链表是顺序存取，必须沿链扫描，O(n)。②插入删除：顺序表平均要移动一半元素，O(n)；链表在已知位置（前驱）的前提下只需修改指针，O(1)。③空间利用：顺序表静态分配、需预估容量、存储密度为 1；链表动态分配、容量灵活，但附加指针域使存储密度小于 1。选型原则：查询多、增删少用顺序表；增删多、查询少用链表（教材 2.7 节）。',
'Q_A', 3,
'评分要点：三个方面各占约三分之一（存取 O(1) vs O(n)、移动元素 vs 改指针、密度 1 vs 小于 1），最后答出「查询多增删少用顺序表、增删多查询少用链表」的选型原则。',
(SELECT course_id FROM courses WHERE course_name = '数据结构'),
(SELECT id FROM kg_graphs WHERE status = 'completed' ORDER BY id LIMIT 1),
'2.7 顺序表与链表的比较');

COMMIT;

-- ============================================================
-- 校验（导入后单独执行，返回 0 行即全部 kg_node_name 命中基准图节点）：
--
-- docker exec chuma-db psql -U chuma -d chuma -c "
-- LOAD 'age'; SET search_path TO ag_catalog, public;
-- SELECT DISTINCT q.kg_node_name FROM questions q
-- WHERE q.kg_node_name IS NOT NULL AND NOT EXISTS (
--   SELECT 1 FROM cypher('kg_ds_textbook_f1504950',
--     \$\$ MATCH (n:Entity) RETURN n.name \$\$) AS (name agtype)
--   WHERE replace(name::text, '\"', '') = q.kg_node_name
-- );"
-- ============================================================
