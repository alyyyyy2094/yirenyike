# B 引导式问答接口

2026-10-14客户端显示补修：提示与自由追问消息使用reactive代理，流式回调逐段更新；nextTick后滚动实际父容器，首字前显示等待状态。引导客户端仅在有可见正文且收到DONE时成功，空正文或缺DONE明确报错，已有部分正文时追加错误说明。接口与学习账本契约不变；真实提示1/2/3点击和延迟流浏览器回归通过，详见测试文档。

2026-10-14客户端契约补修：页面看讲解内部使用level=0作按钮标识，不能原样发给本接口。sendGuidedHint在unveil=true时发送level=1，讲解态仍由unveil独立控制；普通提示0仍422，后端1~3守卫不变。HTTP错误展示后端detail。真实浏览器客户端讲解请求已验证200、lecture元数据、正文及DONE，未提交作答或写学习记录。

2026-10-10统一主线协议，旧B动作与JSON上游协议停用。AI策略和C页面已有主线代码；本轮负责网关校验与范围联调，没有运行真实模型。

`POST /api/ai/chat/guided` 严格JWT登录。

```json
{"question_id":101,"level":1,"unveil":false,"repeat":false,"student_answer":"我的思路","history":[],"source_document_ids":[]}
```

question_id须为正整数；level严格整数1~3，unveil/repeat严格布尔值。student_answer最多2000字；history最多12条user/assistant，每条1~2000字；资料ID最多10个，去重后全部校验同图。客户端身份、画像、判分与题干答案字段被忽略；旧action/stage/hint_level/attempt明确422，避免旧揭晓请求静默变为提示。

题目不存在404，非数据结构或不支持题型422，旧图题409。支持practice_service现有OBJECTIVE_TYPES/FILL_TYPES/QA_TYPES别名。当前学生最新作答须匹配课程、图与知识点名字（作答表没有UID列）后才认作判分；其他学生或失效身份不进入讲解态。客观题看do_isTrue，主观题须有效0~10分且以6分为通过阈值。主动unveil或有效已判分进入讲解态，携带题库答案与解析；未判分提示不携带这些字段。揭晓无需先提交，这是统一后的主线产品规则。

服务端画像和open卡点仅注入题目图。指定资料全部有效同图；上游传retrieval_scope=graph/none、kg_graph_ids单图、source_names。无图跳过RAG；指定资料检索无结果/失败返回503，普通同图检索失败可无引用提示，不扩大到全库。

上游`POST /rag/chat/guided`使用服务token，返回SSE；浏览器消费 `data: {"meta":...}`、`data: {"content":"..."}`、`data: {"error":"..."}`和`data: [DONE]`。网关过滤reasoning，不回退quick/deep；HTTP失败、无效数据或未DONE断流明牌error且不发DONE。模型错误事件直接结束，不冒充完成。

此接口不写作答、掌握度、卡点或复习队列，不持久化引导会话。客户端级别与自述不是成绩证明。上下文不携带题库答案无法保证模型不泄漏答案。A负责策略、出处与模型效果，C负责页面与浏览器验收；B负责JWT、题库/账本身份、范围和传输。最新本地验证详见测试文档。
