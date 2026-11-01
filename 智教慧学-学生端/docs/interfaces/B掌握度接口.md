# B 掌握度接口交接

本次沿用 main 已有实现，不搬入旧 project 的三张独立状态表，不新建第二套掌握度账本。名字仍是现行主键，UID 仍是并行锚点，遵循既有图谱决策。

## 2026-10-15 未进入章树的知识点

真实验收发现“连通分量”仅被知识点“深度优先搜索”以包含关系引用，未进入章节树；旧层级摊平遗漏其已作答掌握度。`GET /mastery/hierarchy`新增`unassigned_knowledge_points`数组，字段与原knowledge_points一致；仅收集当前图唯一非Chapter且未在章树叶学习单元出现的节点，已有图/UID/有效作答隔离保持。课程按章树与该数组的唯一学习单元汇总，with_mastery图接口也合入该数组；不写图、不伪造章、不回写历史。零分有作答仍为0，缺记录仍为null。

原批量接口契约不变，旧题/旧账本UID为空仍按既有规则兼容，非空冲突继续拒绝；不能用验收脚本的额外严格断言冒充产品错误。

## 调用方式

`POST /api/learning/mastery/batch`，携带学生登录得到的 `Authorization: Bearer <token>`。

```json
{"course_id": 9, "node_names": ["栈", "队列"]}
```

- course_id 必须大于 0，使用真实课程 ID；示例 9 非本机数据保证。
- node_names 省略或 null：该课程全部已作答知识点；[]：空结果；最多 500 项。
- 名字直接来自真实图谱/题库接口，不另做前端自定义归一化。
- 服务端从登录身份取学生 ID，客户端不能选择其他学生。
- 本接口只查学习账本，不查 AGE；未知课程/节点及冷启动返回空字典，不校验节点是否存在。

## 返回示例

```json
{
  "course_id": 9,
  "masteries": {"栈": 0.0},
  "answered_counts": {"栈": 1},
  "node_states": {
    "栈": {
      "kg_id": 12,
      "kg_node_uid": null,
      "mastery": 0.0,
      "mastery_status": "weak",
      "answered_count": 1,
      "correct_count": 0,
      "updated_at": "2026-10-05T12:00:00"
    }
  }
}
```

这里只返回 answered_count>0 的节点。示例中的栈是作答过且零分，不是未评估；队列缺记录，消费方标为“未评估”，不能当零分。手工设置过但作答次数为 0 的行同样不纳入本查询。UID 未回填可为 null，禁止由 B/C 临时生成假 UID。

保留旧 masteries/answered_counts 字段供现有调用方使用。新增 node_states 不改变现有图数据接口；现有图谱页继续使用 with_mastery=true。

## 档位

与现有图谱保持一致：mastered（绿，≥0.7）、learning（黄，≥0.3 且<0.7）、weak（红，<0.3）；无记录灰色“未评估”。使用归一化后的展示掌握度判断，不是新增知识追踪算法，也不是仅按答对率计算。

## 与 A、C 的衔接

2026-10-06 Agent消费边界修复：读者画像仅使用kg_id与课程当前绑定图一致的记录，旧图和图身份为空的记录暂不注入；不改本批量接口原始账本返回。Agent查询准备共用2秒预算，画像失败保留图范围、图范围失败503、所选图不存在404，C应展示接口detail并让学生重新选择/重试。未新增字段或接口。

- A 已提供图谱 uid 与题库 kg_node_uid；B 沿用既有 submit_exercise → update_knowledge_mastery 双写，不新建 ID 生成逻辑。
- C 可直接使用 node_states 的统计/档位；姓名键来自图谱出口，图身份与 UID 用于核对，不在本阶段切换主键。
- 下一步：P0 读者画像与 search_kg 掌握度标注，或 P1 错题/复习后端，需按共享任务板确认认领。

## 验证边界

后端测试包含内存数据库 SQL 执行、ASGI 契约及记账替身回归。2026-10-06 重跑22项通过，并在独立 PostgreSQL 库 chuma_b_integration 经8006与8008代理验证双账号隔离、名单语义及错答/重做后的node_states计数和档位；只写专用验收账号与原创题作答记录，详见 `B非LLM联调验收.md`。AGE真实图谱、模型效果与浏览器页面三服务联调仍未验收，无数据库迁移或远程推送。
