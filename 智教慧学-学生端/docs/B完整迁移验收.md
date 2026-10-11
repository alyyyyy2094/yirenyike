# B完整迁移验收

2026-10-09后续同步：主线ecb6221新增012清教师遗留与013学习计划。B尚未推送的卡点012/主键013顺延为014→015，最新真实空库base→015、015升降级/拒绝有损降级、全部ORM列/主键与卡点014专项重新通过，132项backend及vue-tsc通过。下文base→013为同步前验收记录，不是当前部署版本。已经应用旧B012/013的库须先核对结构与版本，不可直接upgrade/stamp；此次只迁移新的随机空库，未改任何既有业务库。

2026-10-09，正式仓库feature/b-learning-state。远程main仍为59b7273且已包含在本分支，工作区开工前干净。此次执行真实Alembic在线迁移，不用ORM create_all或stamp替代历史链。

## 环境与发现

现有127.0.0.1:5432独立库预检只有pg_trgm可用，缺vector与AGE。为完成完整迁移，在仓库外编译官方pgvector v0.8.7（源码提交f37c13f68b57d2c3472b2214fbcff699d6d34876），安装到PostgreSQL 16.15副本；初始化新的UTF8集群，监听127.0.0.1:55432。Windows initdb在中文路径报UTF8编码错误，因此运行副本放在ASCII临时目录。未修改5432服务、原库chuma、独立库既有业务表或db_dump.sql。

第一次base→012执行成功，但结构核对发现002创建的student_knowledge_mastery主键仍为(stu_id,kg_node_name)，e009新增course_id时未替换主键，与ORM三列主键不符。

新增013接012：旧两列主键改为(stu_id,course_id,kg_node_name)；已正确的三列主键保持不变；未知结构拒绝自动修改。不推断旧课程归属、不删行、不另建账本或更换名字主键。降级前检查跨课程同名记录，存在则拒绝无损无法保证的降级并保持事务/版本/数据不变。迁移会取得表DDL锁，正式部署须先核对实际表与版本、备份并安排升级窗口。

## 实测结果

- 从template0随机空库在线执行001→002→003→e009→004→005→006→007→008→009→010→011→012→013，单head与版本表均为013。
- 真实vector/pg_trgm扩展创建；embedding最终为vector(512)，HNSW cosine索引存在。未跳过003/005、未替换向量类型。
- 全部已注册ORM所需列存在、全部主键列集合一致；DocumentChunk为部分列映射。此项不代表所有索引/默认值/类型/历史数据已逐项对账。
- 013空表降级到012再升级通过；同一学生两个数据结构验收课程记录“栈”，更新第一条后第二条保持原值。013对已有正确主键执行保持数据不变。
- 有跨课程同名数据时013降级拒绝，版本仍为013且两条记录保留。
- 另跑卡点专项010→012升降级/再升级、历史空值/失效图回填、图删除置空、学生级联删除通过；这项单迁移测试仍搭建前置夹具，不冒称完整历史数据迁移。
- 完整backend unittest 125项通过。随机空库及卡点临时schema结束清理，55432验收服务停止；编译源码与运行副本保留在仓库外便于复验。

## 复验入口

准备本机有vector/pg_trgm可用扩展的独立PostgreSQL服务，建立名为chuma_b_integration的验收入口库并提供有CREATEDB权限的账号。在backend目录配置进程环境DATABASE_URL（不要提交含密码的配置），运行：

```powershell
python tests/integration_full_migration.py --confirm-isolated-database --preflight
python tests/integration_full_migration.py --confirm-isolated-database
python tests/integration_stuck_migration.py --confirm-isolated-database
```

完整脚本只允许127.0.0.1/chuma_b_integration入口；随机创建chuma_b_migration_<uuid>空库，在该库执行真实迁移，finally只清理本次创建的库，不迁移入口库。缺扩展直接拒绝。不要用ORM建表的已有独立库直接upgrade/stamp猜版本。

## 验收边界

本轮没有AGE扩展或真实图谱，没有模型、Redis或浏览器调用；完整空库在线升级已通过，真实AGE关联隔离仍待单独验收。只验证013降级与已有卡点专项，不宣称整个历史链head→base降级通过。已有生产数据从各历史版本升级、旧B重复卡点表结构对账与历史课程归属处理仍须单独核对；不对原库直接应用此次迁移。
