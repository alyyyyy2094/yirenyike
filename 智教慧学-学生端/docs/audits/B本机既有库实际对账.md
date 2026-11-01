# B 本机既有库实际对账

日期：2026-10-11。B代码基线d5c7923（c73ab67已推送）；fetch后origin/main为146f526（视频笔记修复，无迁移文件变更），本轮未合入这两个新增主线提交。B迁移目标仍为024。

## 实际采集目标与证据

正式仓库项目根和backend均无本地.env。仅从复用环境`D:\智慧教育\project\.env`读取DATABASE_URL，核实其目标为127.0.0.1:5432/chuma；未复制配置或输出密码/模型密钥。原5432可连接。它是本机既有库，不能据此认定为A/C当前网站部署库。

采集全过程在REPEATABLE READ、READ ONLY事务中，仅SELECT及会话局部超时设置；未升级、stamp、安装扩展、恢复dump、删表或改数据。完整报告存仓库外：`D:\智慧教育\联调工具\deployment-audit-20261011-233045.json`，不提交原始报告或配置。初次序列化失败留下的报告不作为证据，以此成功文件为准。

## 实际结构与数据

| 核对项 | 结果 | 影响 |
| --- | --- | --- |
| 数据库 | Windows PostgreSQL16.15，127.0.0.1:5432/chuma | 原库，只读 |
| 版本登记 | public没有alembic_version表，版本列表[] | 不能视为主线021、旧B015/016或已迁移024 |
| 扩展 | pg_extension只有plpgsql1.0，未安装AGE/pgvector/pg_trgm | 当前图数据库和向量检索前置条件不满足；不代表其它schema/外部环境没有内容 |
| 基础数据 | students1、kg_graphs2；courses/questions/exercise_records/student_knowledge_mastery均0 | 图谱登记不证明存在可用AGE图；不能宣称最新网站数据在此库 |
| 主键 | student_knowledge_mastery=(stu_id,course_id,kg_node_name) | 已为三列，不能据此推断执行过023 |
| 新表 | source_documents/document_chunks/exam_papers/exam_questions及卡点、复习、偏好、计划、每日、视频、复习评分、时长、操作题表缺失 | 当前代码不能直接用此库完成业务闭环 |
| 缺列 | questions缺kg_node_uid/source_paper_id；mastery缺kg_node_uid；kg_graphs缺scope/quality_report | 不能把现存基础表当作当前ORM完整结构 |
| 闪卡 | review_items表不存在，重复卡指标null | null表示无法检查，不能当作重复数0 |
| 向量 | document_chunks不存在，embedding_type=null，无HNSW | 不满足vector512验收条件 |
| 教师遗留 | teachers/classes/teacher_class/teacher_course/interaction_messages/interaction_answers存在，当前数量均0 | 空表仍保留，本轮不删除 |
| 旧节点状态 | learning_nodes3、node_answer_events4、node_learning_states2 | 含历史数据，不能丢弃、自动转换为当前掌握度或删除旧账本 |

以上数量为采集时点快照；除上述汇总外，不在仓库文档记录账号资料或学生正文。缺列比较基于当前已注册ORM，操作题表另由目录采集确认；不是完整类型/默认值/所有业务身份一致性验收。

## 该库的具体处理路径

结论：此库属于**无版本登记且结构有差异的既有库**，不是已证明的旧B编号迁移库。直接`alembic upgrade head`会把它当作base重放历史建表；`stamp 021/024`会跳过缺表/缺列/扩展，均不成立。本轮不发布针对它的改号脚本。

遵守“原库保留、禁止修改”的既有约束，部署准备按以下顺序推进：

1. 明确最终网站目标：由部署方给出实际运行后端的Git SHA和脱敏数据库主机/端口/库名。若不是这个库，对实际目标重新只读采集，不能套用本报告。当前正式仓库无本地运行配置，不据复用目录推断部署事实。
2. 对需要保留的旧库做新鲜备份，核对备份可读性和恢复结果；不使用仓库旧db_dump.sql。记录全部schema、表、序列、扩展与数据数量，恢复到独立副本。此步骤尚未执行。
3. 在独立新库安装所需扩展并走base→024；先作为暂存环境，不替换原5432/chuma，也不自动把独立验收入口库改成业务部署库。随机空库base→024已验收，实际新部署目标尚未创建或授权切换。
4. 旧学生账号、两条图谱登记及三张节点状态表分别核对来源与用途。只有可证明身份/关系的内容才制定显式导入映射；既有节点事件不直接转换为掌握度，不伪造历史UID、课程或AGE图。原库与备份完整保留，可选择将历史保持归档而不导入。
5. 在独立副本/暂存库演练导入，检查唯一性、外键、序列、数量及原始数据校验；再完成JWT、做题失败零写入、当前图/UID隔离、计划/每日/卡点/复习验收。A负责真实模型，C负责页面。
6. 环境、数据保留方式和联调证据明确后，形成具体切换与回滚步骤，再申请部署授权。回滚指向旧配置/旧服务；不靠有损数据库downgrade恢复业务数据。

不能据此声称“既有库已升级”“数据可直接迁移”或“网站已部署”。当前原库未改，目标部署库身份、备份恢复、历史数据映射、暂存切换仍待完成。

## 工具修复与验证

原WindowsPG系统目录constraint type返回bytes，导致JSON序列化TypeError。工具新增catalog_value严格UTF-8解码，不静默替换非法字节；先序列化再创建输出文件，避免序列化错误生成半份新报告。补查教师遗留和三张旧节点状态表数量。

3项专项通过（目录char字节、数字/null/字符串保留、非法编码拒绝）。修复后本机原库成功生成只读报告；独立Ubuntu55433随机空库迁移/对账复验通过，包括base→024、ORM列/主键、vector512/HNSW、023保护、024重复卡拒绝升级与NULL唯一性、只读事务拒写。随机库清理，独立服务验证后停止。未重跑业务全量、真实模型或浏览器，不沿用旧验收报告作为当前部署证据。
