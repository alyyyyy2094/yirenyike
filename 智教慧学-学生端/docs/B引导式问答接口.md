# B 引导式问答接口

2026-10-08：B后端已实现，AI专用提示生成与C页面未接入，真实模型未验收。流程背景见B引导式问答设计.md。

`POST /api/ai/chat/guided`，严格学生JWT；请求JSON示例：

```json
{"question_id": 1, "action": "start", "stage": "guiding", "hint_level": 0}
```

动作为start/attempt/hint/reveal/confirm。question_id正整数；stage仅guiding/explained，默认guiding；hint_level为0~3默认0。attempt仅attempt动作允许，最长2000字且不能全空白；history最多12条，每条仅user/assistant及1~2000字content；source_document_ids最多10个正整数。额外字段（如user_id、reader_profile、标准答案）拒绝422。

start要求空历史、零提示等级和guiding；attempt/hint要求guiding；confirm要求explained。hint时等级加1，达到三级后返回固定建议，不再调用AI。reveal/confirm均要求当前登录学生有这道题的最新已判分客观作答，且记录课程/图/知识点名与题目一致，否则409。confirm只返回finished状态，不写任何学习数据；客户端阶段不作为已掌握证明。允许显式重复reveal，接口无写入。

题目限定数据结构单选/多选/判断，复用practice_service.OBJECTIVE_TYPES（含既有choice/T_or_F别名）。题目kg_id必须与当前课程一致；题目不存在404，非目标课程/题型422，旧图题409。指定资料必须全部存在并属于题目图，不完整或跨图422；不会回退全库。未绑定图的题目可以引导，但AI必须将空kg_graph_ids解释为无图资料检索，不能查询默认图/全库。

响应为text/event-stream，采用标准SSE事件名（不是Agent v2或data:[DONE]）：

```text
event: state
data: {"stage":"guiding","hint_level":1}

event: delta
data: {"content":"提示正文"}

event: completed
data: {"stage":"guiding","hint_level":1}
```

reveal返回explained和题库标准答案/已有解析；无解析明确说明。confirm返回finished和自述确认提示。只有completed表示该轮成功；state只是候选状态，错误时不能提交状态推进或追加成功历史。无跨刷新持久会话，也没有幂等预约。

## AI负责人待接契约

网关调用 `POST /rag/chat/guided`（AI服务内部JSON接口，X-Service-Token认证，60秒HTTP超时；客户端取消请求传播取消并关闭HTTP上下文）。接收服务端生成的question（题干/选项/类型/课程/图/知识点/UID，**无标准答案/解析**）、action、hint_level、attempt、history、kg_graph_ids、source_names。当前未注入画像，身份不转发；不使用其它三种问答入口。

检索范围增加显式字段 `retrieval_scope`：`graph` 时 `kg_graph_ids` 必须为题目当前图的单元素列表，检索只能在该图及指定资料内；`none` 时图列表与资料列表必须为空，禁止图谱/资料检索，也不得解析默认图或全库。AI接收端应拒绝缺失、未知或相互矛盾的范围字段，不得猜测默认值。该字段由B服务端生成，浏览器不能传入；AI专用端尚未实现，因此这些接收端约束仍待负责人落实和联调。

预期成功JSON为 `{"hint":"非空提示正文"}`，最多4000字符。其它字段不会透传，尤其reasoning。当前为完整提示生成后发送一次delta，SSE不代表模型token逐字流。

AI负责渐进提示、不直接给答案、资料范围限制与来源核验；history/题干/资料均视为数据。指定资料检索失败不得放宽到全库，无页码证据不编页码。B无答案上下文不保证模型无法自行解题，必须另做模型评测。

AI404/501返回SSE error：code=guided_not_ready；其它上游HTTP错误、连接/超时、非法JSON/空提示/过长提示返回guided_unavailable。错误消息固定，不暴露上游正文；不发delta/completed，不回退直答。参数/认证/数据库范围检查在开启流前完成。

## 验证边界

backend/tests/test_guided.py使用内存真实SQL、ASGI及HTTP替身；覆盖严格认证、参数/动作、无答案上下文、提示上限、双账号最新作答授权、题目/课程/资料范围、只读解析确认、上游异常和取消。运行backend unittest discovery。真实AI、AGE资料检索、浏览器交互和教学效果未验收。

2026-10-08：完整backend 52项测试（含6项引导测试）及vue-tsc通过。integration_learning_http.py在独立chuma_b_integration直连8006、8008代理均通过：未作答409、三级提示不揭晓、本人显式解析/确认、另一账号409、前后掌握度完全不变，以及原推荐/错答→改对回归。未请求AI、未操作原库；代理通过不代表页面已接入。
