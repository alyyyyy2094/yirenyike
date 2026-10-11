# B暂存学习闭环验收（2026-10-12）

正式仓库feature/b-learning-state，开工HEAD ab272a5；实际fetch后main为146f526，其视频更新本轮未合入。本轮只做B后端与接口类型，不推送、不创建PR、不合并main。

## 真实环境与保留夹具

继续使用既有Ubuntu PG16.15/AGE1.5.0/vector0.8.7，127.0.0.1:55433，库chuma_b_stage_44f6c371（024）。Redis独立16379/1；原5432/chuma及恢复副本均未写入，未重跑setup/备份/迁移。私有材料目录：`D:\智慧教育\联调工具\备份与暂存\20261011-234603-17a8d1c9`，配置、密码与日志不入Git。

- 真实AGE图登记ID1为课程base，ID2为material隔离对照。每图含“数据结构”章与“栈”概念及“包含”关系，通过正式AgeStorage、normalize_name和关系词表写入，UID由既有流水线生成；同名栈UID不同。
- 数据结构course_id=1绑定图1。原创题ID1单选、2判断、3填空、4简答属于图1；ID5同课程另一图同名题专供隔离验证。仅最小夹具，不是完整课程教材。
- `learning-fixture.json`保存精确图名/UID/题号，复跑复用，不覆盖已有课程。每次复跑创建两个新测试学生；失败中间数据也保留，方便复查。最终成功学生7/8；相应`.accounts.json`仅仓库外供后续登录，报告无密码。

## 验收路径与结果

正式后端8009连接实际暂存表；8019使用正式AI KG路由/服务token/真实AGE读写，没有模型端点或SSE正文替身。`backend/tests/integration_stage_learning.py`限定确切数据库55433及Redis16379/1，显式确认后运行。

1. 真实注册/登录双JWT，冷启动掌握度为空；规则计划候选通过正式PlanService校验/落库。学生1固定今日题夹具用于确定性状态验收，学生2通过正式每日抽题，均排除另图ID5。
2. ID1答错进入当前错题与SM-2队列，另学生队列为空；good自评排到未来；重新答对后当前错题清零。两次尝试掌握度0.5，计划自动done=1；今日题固定、answered_today=true，画像今日题数1，重复读取一致，另学生无掌握度/计划。
3. 填空部分正确5分再全对10分。卡点确认服务端名字/UID双写；重做题含本图ID1、排除另图ID5，另一学生更新404，本人可解决。
4. 真实图描述模板生成闪卡。显式把本测试学生卡片身份改成另一图UID，重新生成返回identity_conflict，单卡数量和已有冲突UID不变，不覆盖旧卡。
5. KG-only上游无简答评分端点：正式提交503，exercise_records、student_knowledge_mastery、review_items数量均不变。推荐排除另图同名题。
6. PG管理连接实际TimeZone=Asia/Shanghai；后端新作答created_at与UTC now时间差小于60秒，上海午夜后的每日已答状态通过。

首次真实HTTP暴露CardSkipItem遗漏identity_conflict导致500，补后端Literal及前端类型/契约。第二次跨上海午夜暴露PG now()本地裸时间和UTC日切冲突；后端asyncpg会话固定UTC，未改实例或历史记录。最后包含错题消退、冲突零覆盖与UTC断言的完整复验通过。后端unittest 298项、vue-tsc通过；没有重新执行AI全量或浏览器。

最终成功报告为私有目录`learning-loop-20261012-000546.json`（passed=true，学生7/8）；000345报告为时区故障留痕，不应当作通过证据。复验账号保存在同前缀.accounts.json。

## 复验与日常启动

以下是本机仓库外工具，不是生产部署命令。复用已安装环境，禁止再次执行setup或backup-and-stage。

```powershell
wsl -d Ubuntu-24.04 -u root -- pg_ctlcluster 16 main start
wsl -d Ubuntu-24.04 -u root -- redis-server --port 16379 --bind 127.0.0.1 --daemonize yes --save "" --appendonly no
# 完整复验：保留夹具、每次新增两个学生，报告及账号输出到私有目录
& 'D:\智慧教育\project\.venv\Scripts\python.exe' 'D:\智慧教育\联调工具\run-stage-learning.py'
# 日常启动：仅启动真实AGE网关8019及暂存后端8009，不迁移、不新建数据
& 'D:\智慧教育\project\.venv\Scripts\python.exe' 'D:\智慧教育\联调工具\run-stage-services.py'
```

启动器Ctrl+C结束两子服务，日志services-age.log/services-backend.log在私有目录。旧run-stage-backend.py单独启动仍采用禁用AI地址，不能用它宣称图读取可用。闭环脚本启动的8009/8019验收后自动关闭，图/业务数据保留。

日常启动器已实测health200及真实AGE保留图2节点读取通过；收尾关闭8009/8019、独立55433/16379，pg_lsclusters显示55433 down；最后监听仅原127.0.0.1:5432（PID31680）。数据与外部启动器保留，下次使用先启动独立中间件。

## 未覆盖的边界

本次是最小原创课程的B真实数据库/HTTP闭环，不代表整个网站已验收。没有向量资料或真实RAG、真实模型简答成功评分/引导效果、AI生成学习计划、浏览器操作。计划候选与固定今日题明确为规则夹具；简答仅故障零写入验收。测试卡片含故意的冲突身份，不能当正常演示卡。

学习统计按最新题记录/created_at口径，重做仍保留原created_at，不是完整尝试事件历史。旧非UTC记录不自动纠正，需来源对账；原库旧节点/事件/状态映射与最终部署尚未实施。后续A接真实模型和资料，C验证页面，B配合接口/状态验收。
