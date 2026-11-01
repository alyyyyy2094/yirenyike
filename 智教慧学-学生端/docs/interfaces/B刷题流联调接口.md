# B 刷题流联调接口

2026-10-15补充：GET next-question新增可选布尔`prefer_easy`（缺省false）。目标学习的取题/相似题传true；先排除本轮已见，再在当前命中档中选最低难度，同难度随机。仍保持未做→错题→跳过→排除已做对，不跨档、不隐藏较难题、不改stats分母。自由练习不启用，非法布尔422。难度标签本身仍须内容校核，不能据参数宣称基础内容全部正确。

2026-10-12补充：GET next-question支持exclude_question_ids（CSV，最多1000个正整数，非法422），与旧exclude_question_id合并排除。没有候选时reason_code区分session_exhausted/completed/empty_scope；不从已排除列表回退，不改变统计或学习账本。页面sessionStorage保存本轮seen/skipped，回看/重开由用户主动触发。新填空与页面边界见B填空与本轮刷题体验验收.md。

2026-10-08：补强主线已有刷题接口；不替换个性化推荐、不写新账本、不接管C页面。

## 范围与身份

`GET /api/practice/next-question` 与 `GET /api/practice/question-status` 均要求有效学生JWT。未登录401/403，失效JWT401，不再回退用户1。身份取登录学生，不消费查询中的student_id。

course_id必须为正整数，缺失/非法422；课程不存在404。题库仅含该课程当前kg_id；课程未绑定图时只含kg_id为null的题。保留既有课程接口，不在此新增其它学科内容。

最新作答取当前学生每题最大do_id，之后核对记录course_id/kg_id/kg_node_name与题目完全一致。归属不匹配时不回退较旧成绩；题目旧图不进入候选池或三态。作答表没有UID列，本期只核对现有图/名字字段，不能据此宣称AGE节点身份已真实验证。

## 判分与抽题

客观do_isTrue优先；其为空时，do_score≥6为right、<6为wrong。两者均空或最新归属失效则无可靠判分，不返回状态键，并在抽题统计归入untouched（界面沿用“未做”，其含义是“没有当前有效判分”）。不将未判分记为错题，也不使用首次错误标记推断当前错误。

next-question参数：course_id必填；kg_node_names为既有知识点名的逗号分隔列表；exclude_question_id与source_paper_id可选正整数。名字沿用题库/图谱出口，不额外实现别名归一化。当前图过滤、知识点集合与来源卷取交集；空名字范围保持原不限知识点行为。

返回结构保持：`{"question": 题目或null, "stats": {"total": 数量, "untouched": 数量, "wrong": 数量, "done_right": 数量}}`。三态计数针对所选范围，计数不扣除当前排除项。候选先取无有效判分题，再取当前错题，两池分别排除当前题后抽取；已改对不重现。三个状态计数之和等于total。

question-status保持`{"status": {"题目ID": "right|wrong"}}`；无有效判分与范围外题均不返回键，避免C把untouched键算入wrong。next-question仍沿用QuestionResponse，包含标准答案/解析供既有提交后展示；B个性化推荐另用无答案题干，不能混淆两接口。

## C联调注意事项

- question=null可能是空范围、全部做对，或唯一可练题被排除。必须结合stats说明，不能一律宣称全部完成。
- 课程统计若从旧`/practice/questions`全量列表计算total，遇旧图遗留题可能与当前图刷题池不同；C需按相同当前图范围核对总数，后续联调再决定总数通道。本次未修改C页面或旧题库列表接口。
- 个性化推荐`POST /practice/recommendation/next`仍待页面接入；刷题接口只是当前范围随机练习，不按薄弱掌握度排序。

## 验证

backend unittest包含test_practice_next.py：内存真实SQL及ASGI覆盖六分线、分数题重做/耗尽、未判分、双账号、最新记录归属、当前图过滤、来源卷/知识点交集、排除、认证与参数错误。

独立真实HTTP：backend目录，显式配置DATABASE_URL到本地chuma_b_integration后运行`python tests/integration_practice_flow_http.py --confirm-isolated-database`。脚本再次核对实际配置，仅创建随机b_flow_临时schema，ORM建表后在8009启动最新服务，以真实JWT双账号执行客观题与填空5分→10分闭环，结束停止服务并删除临时schema。端口须空闲；不修改public，不执行Alembic迁移，不复用原库、AGE、Redis或模型；简答真实模型判分、C浏览器、完整迁移链仍未验收。

## 简答故障与提交身份（2026-10-09）

2026-10-09 B简答判分修复：POST /practice/submit严格学生JWT；AI请求失败、超时、缺分/非法分数或现有AI固定失败文案返回503，提交前即退出，不改作答、首次错标记、掌握度或复习队列。真实0分仍有效。7项专项与完整backend 118项通过；独立库随机schema真实HTTP验证未登录拒绝、上游禁用503且三表零写入，原填空5→10分/双账号/三态/重做/耗尽回归通过，临时服务/schema已清理。

客户端503时保持答案、允许重试；不会返回成功作答对象。AI上游score须是有限0~10数值（布尔/字符串拒绝，不钳位）；真实0分正常保存。兼容现有AI两种固定失败reason，但其它合法0分不能推断失败；结构化错误状态待AI负责人落实。现有照片入口仍是简答OCR转文本，填空拍照及大模型原图阅卷未实现。
