# B 学生确认卡点记录接口

2026-10-06，本地feature/b-learning-state。后端基础记录闭环，前端StuckBook仍为demo。全部接口要求学生JWT，学生ID取登录身份；不能访问或修改其他学生条目，越权和不存在统一404。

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

confirmed必须提供且为true；后端不自动提取、不自动写入未经确认的建议。source可为manual/chat/feedback，默认manual，只是学生声明的来源；description去首尾空白后1~2000字符，evidence默认空串、最多4000字符。未知字段（含stu_id、kg_node_uid、status）拒绝422。

未选节点时省略kg_id和node_name，两者均为null。选中节点时须同时提供正整数kg_id与node_name（1~128字符），名字直接取图谱接口出口，不能自行转换或合并别名。服务端查图并调用现有AI `/kg/graph/data`，精确采用现有normalize_name出口的名字及UID；不调用模型、不生成UID。图不存在404、未完成409、名字未命中422、同名身份不唯一409、图接口失败503，均不写入条目。缺少图服务时可以确认保存未关联条目，不能以客户端UID绕过核对。

返回单条：id、kg_id、node_name、kg_node_uid、description、evidence、source、status、created_at、updated_at、resolved_at。时间为带时区ISO格式。创建状态open、resolved_at=null；不返回stu_id。

## 查询

`GET /api/stuck-points?kg_id=12&status=open&limit=100&offset=0`

全部过滤可省略；kg_id正整数、status为open/resolved、limit为1~500、offset非负整数。返回 `{ "total": 0, "items": [] }`，total为分页前数量；按created_at降序、id降序稳定排序。默认全部状态，不按知识点分组，C可以按(kg_id,node_name)在页面分组，避免跨图同名合并。未知图过滤为空，不要求图服务在线。

## 编辑、解决、重新打开

`PATCH /api/stuck-points/{id}`，成功200。仅支持description、evidence、status，至少提供一项；显式null和空对象拒绝422。evidence空串可清空。节点归属、source及创建时间不可编辑。

```json
{ "status": "resolved" }
```

open→resolved记resolved_at；重复提交resolved不重置解决时间。resolved→open清空resolved_at。编辑或状态变化由ORM更新updated_at，重复无变化修改可保持原时间；created_at始终保留。不写掌握度账本，不自动表示“掌握该知识点”。

## 删除

`DELETE /api/stuck-points/{id}`，成功204、无响应体。重复删除404；仅能删除自己的记录。删图谱时外键SET NULL，保留原node_name/UID供历史查看；kg_id为空的记录必须展示“未关联/原图已删除”，不能继续推断所属图谱。删学生则卡点级联删除。

## 迁移与验证

卡点迁移现为Alembic 007，down_revision=006（2026-10-08同步主线后调整；原B分支005未用于Alembic版本记账）。主线005负责向量512维，006负责资料表，不可混用。已按Alembic管理到006且尚无stuck_points表的库备份后可执行 `python -m alembic upgrade head`；更早版本须逐项核查前置迁移及向量数据，不能盲目升级。不要在本次ORM create_all建表且无迁移版本的独立库上冒然升级整条历史迁移链，也不要用stamp掩盖结构差异。

29项单元/ASGI/内存SQL回归通过。PostgreSQL只在chuma_b_integration临时schema验证005升级/降级/再升级与外键，临时DDL事务回滚；之后在该独立库按005创建卡点表供HTTP测试，未stamp历史版本、未验证完整历史迁移链。8006及8008代理均通过未关联卡点的确认/创建/隔离/编辑/解决/重开/过滤/删除。测试账号保留，测试卡点最后删除；原chuma库未连接或修改。

后端验收账号verify-stuck-0417df2c9c@chuma.local / verify-stuck-c783e463db@chuma.local；代理账号verify-stuck-8365ee5047@chuma.local / verify-stuck-c10e94ea50@chuma.local。测试密码Demo2026!，与demo学生数据无关。

真实AGE节点关联、页面闭环、LLM提取/总结、Agent卡点注入、redo/distill、SM-2复习均尚未实现或未验收。registry登记后端可用并注明页面待接；不把它等同于C页面已接通。

2026-10-08验证补记：36项后端回归、类型检查及独立PostgreSQL临时schema的007单迁移升降级/外键检查通过。原库未连接，完整历史链在线执行未验收。如果其他环境曾把B的旧卡点005记入alembic_version，必须先核查向量列、资料表、卡点表和迁移记录，不可直接当作主线向量005继续升级，也不可直接stamp到007。
