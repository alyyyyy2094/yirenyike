# B 主线合流与新学习载体验收（2026-10-11）

来源：origin/main 4f8f00b。继续feature/b-learning-state，保留此前B评分失败零写入、统一卡点、引导SSE、每日/计划修复；本轮只本地提交。

## 迁移与既有库

保留主线015视频/016闪卡/017复习流水/018时长/019操作题/020操作扩展/021题面；B迁移改为022卡点接021、023课程主键接022；024闪卡部分唯一索引接023，唯一head024。022来源包含manual/chat/feedback/review/operation，降级保留operation但拒绝manual/feedback有损降级。

024按学生/非空名字约束card唯一，补question_id=NULL导致旧唯一约束不互斥的问题；已有重复卡拒绝升级、保留版本与记录。不同图同名旧卡报告identity_conflict，不覆盖快照；需核对后按既有删除/生成流程处理。

旧B015/016库禁止直接upgrade或stamp。本轮未连接原chuma。既有库须备份后只读对比alembic_version、video_notes、review_items.card_meta、stuck_points.kg_node_uid/resolved_at与来源约束、掌握度三列主键、操作/时长/复习流水表及重复卡；编号相同而结构不同需另制定保留数据升级方案。空库结果不能替代该对账，整个历史链降级也未验收。

## 行为与兼容边界

- course_scope复用当前数据结构图的唯一名字出口和UID兼容纪律；挂接比对已normalize_name的图节点，不新建归一化规则或账本。确认时锁Course行防课程换绑；AGE节点独立编辑不由业务行锁序列化。
- 覆盖计题数只认当前图/唯一名/兼容UID，掌握度再要求已有作答。缺口草稿携带kg_id/kg_node_uid；确认入库再校验并由服务端双写名字/UID，失效身份在skipped明牌。旧客户端不带锚点时只能校验当前图，无法还原生成时身份。
- 操作题在既有initial_state._learning_identity保存服务端图/UID快照，ingest覆盖客户端该元数据；提交只复算动作。无锚点通用种子题可练/判分，不推断首课程记账；有锚点题核对当前图，旧图账本不混算。作答/掌握度同事务，故障回滚作答；错步卡点图/UID经正式HTTP Schema与前端透传到现有确认口。
- 新计划plan_detail._node_uids记录身份快照，同名重建不嫁接live、不核销、不注入pending；AI生成前捕获图/UID，保存再核对，冲突保留旧active且saved=false。旧计划缺历史UID时保留既有兼容，重新生成后才有新快照。
- 周报掌握数按(course_id,kg_id,name)关联当前图有效账本；主观有效0~10有限分数按6分线计正确。日历/周报活动仍读ExerciseRecord历史明细，不是尝试流水，不包含独立OperationRecord活动；重做created_at历史语义保留。
- 闪卡明确从当前课程图取内容/出处，card_meta.identity保存课程/图/UID；同名不同身份明牌冲突。旧卡展示/评分定位历史内容复习，不把旧快照写入掌握度。

## 实际验证

- 后端完整unittest最终295项（新增9项新载体身份专项），实际SQLite SQL，图与模型显式替身；禁用模型导入冒烟通过。
- 前端vue-tsc及vitest63项通过，只做字段/契约验证，未做页面验收。按原锁文件同步shaders等依赖，未提交依赖目录或改锁文件。
- 独立55433 PG16/AGE/vector：integration_full_migration.py随机空库base→024、全部ORM列/主键/vector512/HNSW、023升降级与有损降级保护、024重复卡拒绝升级/版本和记录保留/NULL唯一性通过。
- integration_age_learning.py随机空库真实AGE/JWT/跨图/名字迁移409，新增补题旧身份拒绝/正确UID写入、操作题正式HTTP入账及卡点图UID响应、闪卡生成，以及计划/每日快照通过。引导HTTP正文为显式SSE替身，无真实模型调用。
- integration_stuck_migration.py临时schema022历史回填/升降级/外键及operation来源通过，属于专项结构夹具，不是整链降级。

首次独立库连接拒绝，监听稳定后重试通过。随机库/schema、缓存、8009/8019子服务清理，独立服务结束停止；原Windows5432/chuma不改。没有AI全量/OCR/真实模型质量/浏览器验收，主线历史报告不代替本轮证据。
