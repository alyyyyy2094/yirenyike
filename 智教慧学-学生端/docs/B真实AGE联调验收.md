# B真实AGE联调验收

2026-10-09，正式仓库 feature/b-learning-state，同步 main ecb6221 后的迁移 head 为015。

## 实际环境

检查发现当前Windows账户没有注册的WSL发行版。按用户授权安装Ubuntu-24.04，编译Apache AGE官方 `release/PG16/1.5.0`（源码提交0048900f372d4dfd5c236f78b8a8453bcdbb458e）与pgvector v0.8.7（f37c13f68b57d2c3472b2214fbcff699d6d34876）。实际PostgreSQL 16.15、AGE 1.5.0、vector 0.8.7可连接。

- 独立Linux PostgreSQL监听55433，验收入口仅 `127.0.0.1/chuma_b_integration`。
- 独立Redis监听16379；临时最新后端8009、AI正式KG路由子服务8019。
- Python复用仓库外旧环境，补齐现有AI依赖psycopg2-binary、networkx。没有提交依赖目录或含密码配置。
- 每次从template0创建随机 `chuma_b_age_<uuid>` 空库，真实执行Alembic base→015后建立AGE图。没有create_all、stamp、导入db_dump或操作原库chuma。

## 验证链路

入口 `backend/tests/integration_age_learning.py`，子进程 `integration_age_bridge.py` 复用实际AI AgeStorage、get_full_graph和KG路由。三个原创微型图谱通过normalize_name和既有关系词表写入AGE，不传UID；节点UID由现有存储出口生成，再从AGE真实读取。两张图同名“栈”，第三张为“顺序栈”。第二个课程是隔离对照夹具，不增加数据结构之外的产品内容。

真实HTTP与JWT验证：

- 双学生注册登录；冷启动不伪装掌握度。同名跨图/跨学生记录隔离，有效零掌握度保留。
- 当前课程图过滤，旧图记录、双方UID冲突、零作答不染色；缺UID沿用名字兼容。
- 个人图谱染色缺登录或无效JWT返回401，公开不带掌握度的图数据仍可查询。
- 下一题推荐与卡点关联采用实际AGE图ID/名字/UID；卡点列表按图过滤，另一学生编辑返回404。
- 将实际AGE输出构成确认映射存入独立Redis，正式B确认路由迁移“栈”→“顺序栈”；掌握度、题目、卡点名字/UID以及课程图绑定核对，迁移后的染色和推荐可继续使用新锚点。
- 真实PostgreSQL目标账本主键冲突返回409，题目和课程零写入；去掉冲突夹具后同一确认可成功。

发现并修复：层级聚合原先未过滤当前图/有效作答及UID；匿名可选认证原先使用id=1；图谱确认迁移原先只改掌握度/题目的UID，漏改名字。现补齐名字双写，配对做题记录同改名字；拒绝名字主键覆盖、目标课程占用、预览与客户端映射不一致、重复映射或图状态变化。仍沿用一个学习账本，没有新增名字归一化逻辑。

完整backend unittest 141项通过；其中内存SQL/ASGI回归独立验证认证、身份过滤、改名历史和冲突拒绝，不把这些替身测试充作真实AGE证据。前端类型检查通过。

## 复验与保留环境

先启动独立55433 PostgreSQL与16379 Redis，配置进程环境DATABASE_URL指向上述入口库、REDIS_URL为 `redis://127.0.0.1:16379/0`，账号须有创建/删除随机库和扩展的权限。backend与AI现有Python依赖需可导入；8009/8019空闲。在backend目录执行：

```powershell
python tests/integration_age_learning.py --confirm-isolated-database
```

脚本核对入口主机、端口与库名，finally清理本次随机库、图谱、缓存和两个子服务。Linux发行版、编译源码、独立空入口库保留，服务验收结束停止。Linux服务启动方式：

```powershell
wsl -d Ubuntu-24.04 -u root -- pg_ctlcluster 16 main start
wsl -d Ubuntu-24.04 -u root -- redis-server --port 16379 --bind 127.0.0.1 --daemonize yes --save "" --appendonly no
```

## 明确边界

本次是最新业务后端与实际AI KG模块的HTTP链路，不启动整个AI应用、Redis worker、OCR、嵌入或真实模型；没有浏览器/C页面验收。映射由验收夹具采用真实AGE出口构成，没有验收AI自动配对算法或引导教学效果。

只证明本次确认映射的B掌握度/题目/卡点及推荐身份链。未确认节点沿用现有迁移策略，试卷题目及学习计划等其他挂接的完整版本迁移仍待负责人核对，不能把本测试称作所有业务引用迁移完备。整个历史链降级、已应用旧B012/013的既有库升级对账、原库部署均未执行。

## 2026-10-10 同步后复验

现行head016（014每日数据、015卡点、016主键）。同环境重跑完整迁移、卡点专项及真实AGE脚本全部通过；主线图谱数据入口无凭据401/403，包含不染色请求。backend178、frontend10项与类型检查通过；AI可运行214项通过，两组MinerU测试未加载。AGE子服务新增显式SSE替身，仅验证正式网关的HTTP/身份/答案注入条件/过滤reasoning与只读，不运行整个AI应用或模型。随机库/schema及服务清理，原库未改。此前015编号和141项结果保留为历史证据。
