# B期末急救统计接口

2026-10-09。本次只修复已有复习路径统计与学习账本身份核对，不开发C页面、试卷解析或AI建议引擎。

## 请求与统计范围

`GET /api/exam/overview` 严格使用登录学生JWT。可选查询参数 `kg_graph_id` 必须是正整数，非法值返回422；省略时统计全部completed试卷，指定时只统计该图的completed试卷。没有相应试卷时返回空路径。试卷统计沿用现有共享试卷范围，个人掌握度只读登录学生账本。

路径以 `(试卷kg_graph_id, kg_node_name)` 聚合，同名跨图分开。名字仍是关联主键，不另建账本或名字标准化出口；未挂接题不进入路径。`node_count` 为图与名字组合数。考频分母、分值权重最大值、样本不足提示均按本次筛选的试卷范围计算，ROI公式和Top15规则不变。

## 掌握度与输出

沿用原字段，路径单项新增：

| 字段 | 含义 |
| --- | --- |
| kg_id | 该项所属试卷图ID，不是课程ID |
| kg_node_uid | 同图同名卷题唯一非空UID；没有或发生冲突时为null |
| identity_conflict | 同图同名卷题含多个不同非空UID时为true |

仅采用图当前绑定课程中、登录学生、相同名字、相同kg_id且answered_count>0的掌握度记录。双方UID均存在时必须一致；一方缺失时保持既有名字兼容。同图同名卷题UID冲突时保留考试统计，但不采用个人掌握度。无当前课程、旧图/null图记录、无作答或UID不匹配均返回mastery=0、mastery_known=false；确实作答且得0分的记录为mastery_known=true。课程换绑后不借用旧图账本，也不跨课程挑较高掌握度。

接口只读，不改作答、掌握度、复习队列、卡点或试卷挂接；不访问模型或AGE。当前Course.kg_id有唯一约束，服务对遗留多课程同图仍保守跳过个性化。

## C接入事项

API客户端 `fetchRescueOverview(kgGraphId?)` 已支持筛图。C需使用所选课程的当前图ID请求，并用图ID与名字共同标识路径项；章节匹配和去练习使用同一课程范围，不能把图ID当课程ID。现有 `/exam/advice` 仍按名字返回建议，尚未增加多图身份契约，建议按单图分别请求。此次没有修改页面，也未验收浏览器闭环。

## 验证边界

`tests/test_exam.py` 18项通过，新增7项覆盖跨图同名、旧图/null图/零作答、有效零掌握度、UID兼容与冲突、课程换绑、唯一课程约束及查询参数/认证。完整backend unittest 125项通过，vue-tsc通过。

`tests/integration_exam_overview_http.py --confirm-isolated-database` 仅允许本机chuma_b_integration，随机schema和临时8009服务结束清理。真实HTTP验证双账号JWT、冷启动、跨图同名、图过滤分母、旧图排除、有效掌握度、课程换绑和读取零写入。仅ORM创建测试结构，未执行Alembic；HTTP夹具UID全为空，无真实AGE/UID生成或模型调用。原库与独立库已有表未改。
