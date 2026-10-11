# B 学生确认卡点记录接口

2026-10-09统一：主线59b7273已合入本地B分支。只有一个StuckPoint映射及一套CRUD；主线提炼/归并/上下文注入/重做继续复用这张表。未调用真实模型或验收浏览器页面。
全部接口要求学生JWT，学生ID取登录身份；不能访问或修改其他学生条目，越权和不存在统一404。

## 保存

`POST /api/stuck-points`，成功201：

```json
{
  "confirmed": true,
  "description": "不理解栈顶指针为何这样移动",
  "evidence": "学生确认的原提问或补充说明",
  "source": "manual"
}
```

confirmed必须提供且为true；后端不自动提取、不自动写入未经确认的建议。source可为manual/chat/feedback/review，默认manual，只是学生声明的来源；description去首尾空白后1~2000字符，evidence默认空串、最多4000字符。未知字段（含stu_id、kg_node_uid、status）拒绝422。

未选节点时省略kg_id和node_name，两者均为null。选中节点时须同时提供正整数kg_id与node_name（1~128字符），名字直接取图谱接口出口，不能自行转换或合并别名。服务端查图并调用现有AI `/kg/graph/data`，精确采用现有normalize_name出口的名字及UID；不调用模型、不生成UID。图不存在404、未完成409、名字未命中422、同名身份不唯一409、图接口失败503，均不写入条目。缺少图服务时可以确认保存未关联条目，不能以客户端UID绕过核对。

kg_node_name与node_name均接受，二者同时传必须一致；返回同时带两种名字字段，底层仅存kg_node_name。

返回单条：id、kg_id、node_name、kg_node_name、kg_node_uid、description、evidence、source、status、created_at、updated_at、resolved_at。时间为带时区ISO格式。创建状态open、resolved_at=null；不返回stu_id。

## 查询

`GET /api/stuck-points?kg_id=12&status=open&limit=100&offset=0`

支持kg_node_name精确名字过滤；全部过滤可省略；kg_id正整数、status为open/resolved、limit为1~500、offset非负整数。返回 `{ "total": 0, "items": [] }`，total为分页前数量；按created_at降序、id降序稳定排序。默认全部状态，不按知识点分组，C可以按(kg_id,node_name)在页面分组，避免跨图同名合并。未知图过滤为空，不要求图服务在线。

## 编辑、解决、重新打开

`PATCH或PUT /api/stuck-points/{id}`，成功200。仅支持description、evidence、status，至少提供一项；显式null和空对象拒绝422。evidence空串可清空。节点归属、source及创建时间不可编辑。

```json
{ "status": "resolved" }
```

open→resolved记resolved_at；重复提交resolved不重置解决时间。resolved→open清空resolved_at。编辑或状态变化由ORM更新updated_at，重复无变化修改可保持原时间；created_at始终保留。不写掌握度账本，不自动表示“掌握该知识点”。

## 删除

`DELETE /api/stuck-points/{id}`，成功204、无响应体。重复删除404；仅能删除自己的记录。删图谱时外键SET NULL，保留原node_name/UID供历史查看；kg_id为空的记录必须展示“未关联/原图已删除”，不能继续推断所属图谱。删学生则卡点级联删除。

## 归并、重做与前端兼容

归并预览按(kg_id,kg_node_name,kg_node_uid)分组，未关联卡点跳过；上游仅返回名字，逐组请求并携带原组身份组装预览，避免跨图同名混合。仅有界合法文本可进入预览，失败为空建议。确认须至少两条互不重复、本人open、同图同名同UID卡点；整批先锁行校验再修改。越权404、归属/过期409、重复或单条422，失败不部分归并。成功旧条目resolved并记resolved_at，新条目继承服务端锚点，不写掌握度。

POST /stuck-points/{id}/redo仅返回卡点图与课程当前图一致的同名题，UID矛盾排除，未关联返回空；卡点图谱迁移仅改用户确认映射并双写目标名/UID，未确认条目留旧图。quick/deep/agent注入仅限存在且completed图的open卡点，仍为只读增强项。

前端consolidation.ts将{total,items}转换为页面既有数组、删除204转换为成功结果；候选确认传confirmed=true，Practice快照新增题目kg_id而非随换题读取当前题。无图题仅可保存未关联卡点。页面视觉工作仍由C负责。

## 迁移与验证

保留正式主线010_p1_consolidation_tables及011；移除未合入主线的B010重复建表，新增012_unify_stuck_points接011，唯一head012。012增加UID与resolved_at、合并来源值、证据空值回填、UTC时间和两个外键。历史失效图置NULL，历史UID不伪造；新增manual/feedback数据存在时拒绝有损降级。

主线Alembic结构备份后可升012；旧B005/007/010曾单独建表、ORM create_all且未记迁移版本的环境必须先对账，不能直接升级或stamp。原chuma未操作，已有独立public表未改。本轮只在chuma_b_integration随机临时schema验证主线010→012升级/降级/再升级、历史回填与两个外键，结束自动清理。011是图谱列迁移，此专项不执行；完整base→head、真实AGE挂接与模型效果仍待验收。

自动验证见tests/test_stuck_points.py、test_stuck_distill.py及tests/integration_stuck_migration.py（须显式DATABASE_URL指向独立库并加--confirm-isolated-database）。
