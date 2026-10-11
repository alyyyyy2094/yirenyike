# B 代码清理记录（2026-10-06）

## 2026-10-10 推送前清理

用户明确授权推送B分支及删除不需要的代码。fetch核对main已包含于HEAD、B分支107 ahead/0 behind；沿用feature/b-learning-state，不重写历史。

- 旧backend/app/api/guided.py已在49df65a删除，远端尚未收到，此次推送同步删除。guided_service/schema被正式ai_gateway及测试调用，保留；迁移、有效回归脚本和历史决策保留。
- 删除plan.py模型没有引用的Boolean导入，不改表定义或迁移。
- 本地联调工具删除已完成的unify-b-main.py、resolve-b-merge.py、finish-b-docs.py、update-guided-docs.py补丁生成器，禁止重放旧补丁；删除引用已不存在007_add_stuck_points.py的prepare_stuck_integration.py，现行仓库integration_stuck_migration.py替代其验收职责。
- 清理B后端9个__pycache__目录（含旧guided路由编译缓存）；这些文件未被Git跟踪，运行可再生成。联调工具README已同步。原项目/依赖环境/配置/数据库和备份未删除。

验证：学习计划12项回归及禁用模型配置的backend导入冒烟通过，git diff --check通过。上轮完整183项结果保持为已有证据，本轮清理不声称重新运行AGE/模型/页面验收。

2026-10-08复查：迁移修复1fd646e已推送B分支。同步后的旧setter、旧Create schema及005_add_stuck_points.py无剩余代码引用；移除quick路由无用quick_profile导入及已注释调用（实际仍用deepseek_profile），保留Agent仍使用的quick_profile。删除STATUS中合并残留的过时下一步建议；没有删除有效服务、测试、迁移或历史决策。

本轮7项quick/deep画像、提示词及RAG替身回归通过，未调用真实模型；diff检查通过。本地联调工具只剩仍使用的setup/serve及007验证工具，无一次性PR脚本或旧check代码残留。

## 清理依据与范围

检查 backend 学习/掌握度/画像/错题/卡点模块、AI 画像消费方、frontend API 与页面调用、测试及仓库文档引用。只处理 B 学习状态范围；不删除数据库数据、历史迁移、A 的图谱流水线或 C 的页面占位。

- 删除 `POST /api/learning/mastery/course`、`POST /api/learning/mastery/knowledge`，以及仅服务这两个接口的 setter 与 Create schema。仓库全量搜索未找到前端或 AI 调用方，README/契约注册表也未登记它们。旧接口会直接覆盖掌握度，不维护作答计数、图谱身份及 UID，与做题自动记账口径冲突。外部自行调用这些旧地址的脚本需要改用做题提交；删除后地址不再提供服务。
- 保留 progress、dashboard-progress、hierarchy、batch：分别服务完整学习状态、仪表盘进度、层级聚合及节点直查，响应与语义不同，不能合并成一个接口。
- 层级查询复用已读课程对象，移除同一次请求重复读取课程的 SQL；保留图谱查询和学习状态查询。
- 图谱染色网关把已获取的图数据传给层级聚合，删除同一请求中的第二次上游全图读取；直接调用层级接口仍自行获取图。回归用章→知识点数据确认复用后掌握度及进度不变。
- 批量掌握度显式空名单直接返回空结果，不再执行无收益 SQL；null/省略名单及其他响应契约保持原样。
- 保留 ReaderProfileService：它按选中图谱、学生及记录图身份联表过滤，不能直接用课程批量查询替换；不新增第二套账本。
- 卡点列表的 count 与分页查询分别提供 total 和 items，并非可直接删除的重复查询；保留。错题最新记录窗口函数用于兼容历史重复行，保留。
- 保留测试、两份真实 HTTP 回归脚本、迁移 005 与接口文档；它们分别验证不同功能。

## 本地文件清理

`D:\智慧教育\联调工具` 中删除已执行完的一次性 `create_b_draft_pr.py`、`update_b_pr3.py`。删除 `local_integration.py` 内已被仓库 `integration_learning_http.py` 替代的旧 check 实现与无用 import；保留 setup/serve 和 `prepare_stuck_integration.py`，它们仍承担独立库准备、服务启动及 PostgreSQL 005 验证。B 模块和联调工具的 Python 编译缓存可删除，运行时会重新生成。

旧 `D:\智慧教育\project` 是保留项目和 Python 环境来源，不作为 B 冗余目录删除；原库、隔离库账号/记录、依赖、密钥配置和数据库备份不在本次文件清理范围。

## 验证与边界

回归覆盖旧路由消失、有效读接口保留、空名单不查 SQL、层级课程查询次数，以及既有掌握度/画像/错题/卡点行为。没有进行模型效果、真实 AGE 或前端页面验收。远程 fetch 本轮网络连接失败，清理基于本地当前分支，不推送或修改 main。

验证结果：33项backend unittest通过，vue-tsc通过；重启独立库8006后，8006及8008代理的学习HTTP回归通过（错答→改对、累计掌握度及当前错题、双账号隔离）。真实AGE图谱复用效果未验收，由固定层级数据回归覆盖。
2026-10-08补充：同步main后，卡点迁移由分支原005调整为007（down_revision=006），避免与主线向量005重复；上文005单迁移验证为当时的历史记录，当前工具与测试使用007。
