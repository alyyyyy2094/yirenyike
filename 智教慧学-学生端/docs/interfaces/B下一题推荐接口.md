# B 下一题推荐接口

> 类型：接口 | 状态：已实现 | 整理：2026-11-02

`POST /api/practice/recommendation/next`，严格学生登录，不调用模型、AGE或新增数据表；只读取现有题库、学生掌握度和做题记录。旧仪表盘随机接口保留，页面待C接入。

## 请求

```json
{"course_id": 9, "exclude_question_ids": [101, 102]}
```

course_id为正整数，课程不存在404，非数据结构课程422。exclude_question_ids默认[]，最多100个正整数，重复ID去重使用；可由页面保存本轮已展示题目。额外字段（例如学生ID/画像/图谱ID）拒绝422。身份仅取JWT，图范围仅取课程当前kg_id；无图课程仅查询kg_id为空的题。

## 规则与身份

1. 优先取未做题：薄弱档知识点 → 有当前错题的知识点 → 普通新题；同档按掌握度升序（无记录按中性0.5排序，不视为薄弱）、当前错题数降序、难度升序、题ID升序。初版为可解释的稳定规则排序，不是随机加权概率，也不做前置知识点推理或难度自适应。
2. 每名学生每题取最大do_id，再核对记录课程、图谱、节点身份（UID 优先、空 UID 名字回退）与当前题一致；有有效判分才算已做，跳过落痕（`__skipped__` 且判分双空）单列为跳过档，不计入已做对或当前错题。最新未判分或身份失效按未做候选处理，不回退旧成绩。最新false或未给布尔判分且score<6才算当前错题；6分及以上不算错。与刷题流共用同一判断模块。
3. 只有当前可用新题全部用完（或被本轮排除）时，才回退当前错题重做；改对后退出此项。当前错题也为空时，最后回退跳过档（`skipped_retry`）。跳过题不计入作答/正确统计。未关联节点的错题可按题ID重做，但不推断知识点错题数。
4. 掌握度按学生/课程/现行节点名/图谱身份/answered_count>0联表；双方UID明确矛盾不使用该掌握度。沿用掌握度批量接口的0~1舍入和<0.3薄弱阈值。节点名使用既有题库出口，不做新归一化或自动别名搬账。
5. 初版每次读取当前课程范围候选题并在服务层排序（两次业务查询：课程、候选联表；不逐题查询）。适合当前小题库，大规模题库应再做SQL排序/分页优化。

## 响应

```json
{
  "course_id": 9,
  "status": "ready",
  "mode": "new",
  "reason_code": "weak_new",
  "reason": "该知识点已有作答记录且处于薄弱档，先练一道未做题。",
  "question": {
    "question_id": 103,
    "question_description": "题干",
    "question_options": {"A": "选项甲", "B": "选项乙"},
    "question_type": "single_choice",
    "question_difficulty": 1,
    "course_id": 9,
    "kg_id": 12,
    "kg_node_name": "队列",
    "kg_node_uid": "示例UID"
  },
  "evidence": {"mastery": 0, "answered_count": 2, "current_wrong_question_count": 1}
}
```

question刻意不包含标准答案/解析；推荐过程不直接给答案。其它既有题目详情接口本身仍返回答案，本接口不代表完成全站答案权限改造。掌握度为null表示缺可靠评估；wrong数量仅统计当前课程图范围内已核对身份且同名知识点的不同题数，不代表历史错误次数或误区诊断。

| reason_code | 含义 | status / mode |
| --- | --- | --- |
| weak_new | 薄弱知识点的新题 | ready / new |
| mistake_new | 当前错题知识点的另一道新题 | ready / new |
| new_question | 普通新题，冷启动不伪造个性化 | ready / new |
| wrong_retry | 可用新题耗尽后重做当前错题 | ready / retry |
| skipped_retry | 可用新题与当前错题耗尽后回顾跳过题 | ready / retry |
| no_questions | 当前课程图范围无题 | empty / none |
| all_excluded | 本次排除名单覆盖全部题 | exhausted / none |
| completed | 无可用新题、当前错题或跳过题 | exhausted / none |

非ready响应question=null；空题库/耗尽仍返回200，客户端据状态展示提示，不能循环自动重试。DB异常不伪造推荐或扩大图范围，按后端错误处理。

## 页面对接与验证

页面显示reason及题干，保存本轮已展示ID并在下一次请求中传入；提交答案继续走既有 `/api/practice/submit`。本接口不保存“已展示”记录，也不预占题目：不提交且不传排除名单时，稳定排序会返回同一题，不能称为自动去重闭环。

`backend/tests/test_recommendation.py`使用真实内存SQL覆盖双账号、课程/图身份、UID冲突、零作答、阈值、当前错题、历史重复改对、主观分数边界/未评分、未关联题、冷启动、排除/耗尽、认证/参数与不透出答案。真实HTTP推荐断言并入 `integration_learning_http.py`，只在独立chuma_b_integration库运行。AGE节点真实性、浏览器页面和教学效果不属于这批验证。

2026-10-08实测：后端完整46项unittest（含10项推荐测试）、vue-tsc通过；直连8006及8008前端代理的真实HTTP+PostgreSQL验收均通过，覆盖冷启动、错答后同知识点新题、双账号隔离、排除/耗尽与改对退出重做。使用新建验收账号及原创联调题，记录只保留在独立库；未调用模型或操作原库。代理通过不等于推荐页面已接入。
