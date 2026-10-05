# B 错题客观统计接口

`GET /api/mistakes/patterns?course_id=9&limit=100`

需携带学生 JWT。course_id 可省略（所有课程），指定时必须正整数；limit 为 1~500，默认100。客户端不能指定其他学生。返回只读动态统计，不支持手工增删模式；再练一组接口仍未实现。

```json
{
  "total_wrong_questions": 2,
  "total_patterns": 1,
  "basis": "每道题最后保存的答题结果；非作答次数或误区诊断",
  "items": [{
    "course_id": 9,
    "kg_id": 12,
    "node_name": "栈",
    "wrong_question_count": 2,
    "question_type_counts": {"single_choice": 1, "Q_A": 1},
    "last_recorded_at": "2026-10-05T12:00:00",
    "summary": "栈：当前有 2 道错题；其中 Q_A 题型有 1 道。建议优先复习并核对这些题目。"
  }]
}
```

示例 ID 为说明用途。数量按当前不同题目计算：先取登录学生每道题最大 do_id 行，再按当前判分确定错误。旧行首次做错但重做已正确不纳入；两项判分均为空不纳入；主观题6分及以上不算当前错题。评分服务失败曾落0分的旧记录无法区分真实0分，本接口不声称已解决此数据质量问题。

同名知识点按课程和图谱分别汇总，未关联知识点的 node_name 可以为 null；不猜测图谱节点身份。题型缺值使用 unknown，返回题库原始类型码。items 按错题数降序排列，并列按课程/图谱/名字稳定排序；limit 只截断 items，total_* 为全部匹配结果。

last_recorded_at 是该组当前错题记录最大创建时间，不是最近重做时间：现有表缺少更新时间，不能据此推断近期趋势或反复出错次数。summary 为固定规则文本，不分析学生认知误区。

无错题返回空 items 和0数量；未知课程同样返回空数据。现有 MistakePatterns 页面仍显示 demo，C 需替换为此接口并把“错几次/近两周趋势”改成“当前错几道/记录创建时间”。接口提供前端与后续提示词消费的数据，尚未自动注入 Agent。

验证：自动化内存 SQL 与 ASGI 契约通过；真实 PostgreSQL、页面联调和 LLM 误区归纳未实现或未验证。本次无迁移、无真实业务数据写入。
