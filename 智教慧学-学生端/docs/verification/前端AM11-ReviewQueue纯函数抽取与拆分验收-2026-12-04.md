# 前端 AM-11 ReviewQueue 纯函数抽取与拆分验收（2026-12-04）

> 类型：验收 | 状态：第一批通过（ReviewQueue） | 创建：2026-12-04 | 更新：2026-12-04 | 负责人：实施 AI Agent
> 分支：`feat/frontend-am11-review-20261204`
> 关联：[STATUS](../STATUS.md) · [CHANGELOG](../../CHANGELOG.md) · [技术文档](../技术文档.md) · [测试文档](../测试文档.md)
> 边界：本记录只代表本机前端单测、类型检查、生产构建和 mock API E2E；不代表真实后端、真实账号数据、真实移动设备或生产环境验证。

## 1. 范围

只做 AM-11 第一批：把今日复习页的领域规则从页面抽成纯函数，并把 `ReviewQueue.vue` 拆成组合式函数和展示组件。未改 SM-2 调度、掌握度公式、判分口径、复习回执语义、正式写权限或账号隔离。

## 2. 结构变化

| 文件 | 变化 | 行数 |
| --- | --- | --- |
| `frontend/src/pages/student/ReviewQueue.vue` | 只保留路由上下文、组合式函数组装和组件编排 | 1622 → 415 |
| `frontend/src/features/review/model.ts` | 新增纯函数与类型，无 Vue 依赖 | 183 |
| `frontend/src/features/review/useReviewQueue.ts` | 队列加载、筛选、定位、自评、回执恢复 | 275 |
| `frontend/src/features/review/useReviewStudy.ts` | 先回忆弹层的加载、关闭、评分 | 67 |
| `frontend/src/features/review/ReviewDuePanel.vue` | 逾期分布、筛选、搜索、到期列表、加载更多 | 519 |
| `frontend/src/features/review/ReviewOverviewPanel.vue` | 今日待清统计 | 148 |
| `frontend/src/features/review/ReviewForecastPanel.vue` | 未来 7 天排期 | 152 |
| `frontend/src/features/review/ReviewFlashCards.vue` | 概念闪卡与移除 | 281 |
| `frontend/src/features/review/ReviewStudyDialog.vue` | 先回忆 → 核对 → 自评弹层 | 262 |

`ReviewQueue.vue` 已低于 AM-11 的 800 行验收线；新增组件均低于 800 行。

## 3. 下沉的纯函数

| 规则 | 原位置 | 现位置 |
| --- | --- | --- |
| 逾期分层 30+ 天 / 7～29 天 / 0～6 天 | 页面 computed 与模板 | `dueBucket`、`groupDueItems` |
| 默认筛选、搜索优先于分层 | 页面 computed | `defaultDueFilter`、`filterDueItems` |
| 深链接 `focus_items` / `section_name` 匹配与展开 | 页面 computed | `focusReviewIds`、`focusItemLimit` |
| 题/知识点/普通卡/独立复习卡分区 | 页面 computed | `isRecallItem`、`partitionReviewItems` |
| 标题、徽标、轮次与逾期文案 | 页面函数 | `reviewItemTitle`、`reviewItemBadge`、`reviewItemMeta` |
| 未来 7 天柱高与峰值 | 页面 computed | `forecastTotal`、`forecastMaxCount`、`forecastBarHeight` |
| 三档自评文案与 4xx 换请求号 | 页面 `grade()` | `reviewGradeLabel`、`reviewGradeSuccessMessage`、`shouldRenewReviewGradeRequest` |
| 「去做」跳转与学习弹层换题文案 | 页面函数 | `reviewPracticeLocation`、`studySwapLabel` |

页面不再直接写 `30`、`7`、`12`、`0.16` 等复习阈值。

## 4. 验证命令与结果

```bash
cd 智教慧学-学生端/frontend
npm run test                 # 42 个文件 / 330 项通过
npx vue-tsc --noEmit         # 通过
npm run build                # 通过；仅保留既有大 chunk 警告
npx playwright test e2e/review-recall.spec.ts   # 2/2 通过（Edge + mock API）
```

```bash
cd 智教慧学-学生端
python tools/check_docs.py   # 通过（本机使用 backend/.venv/Scripts/python.exe）
```

新增测试：

- `features/review/__tests__/model.spec.ts`：21 项覆盖分区、30/7 天边界、默认筛选、搜索、深链接、展示文案、自评重试状态、跳转和 7 天柱高；
- `features/review/__tests__/ReviewDuePanel.spec.ts`：空态、到期行、定位高亮、搜索计数和加载更多；
- `features/review/__tests__/ReviewStudyDialog.spec.ts`：回忆步骤、参考内容、无参考内容降级、加载错误和关闭态；
- `features/review/__tests__/ReviewFlashCards.spec.ts`：无卡提示、卡面内容、翻面与定位高亮；
- `e2e/review-recall.spec.ts`：新增逾期分组切换与搜索单链路，连同原有先回忆/核对/自评共 2 条通过。

## 5. 行为保持

- `reviewGradeItem` 仍使用原请求号、`expected_due_date` 与 4xx/409 重试规则；
- 账号切换仍清空列表、丢弃在途响应并重新加载；
- 深链接仍高亮到期行、闪卡和独立复习卡并滚动到目标；
- 独立复习卡继续复用 `ReviewRecallCard.vue`，不进入普通闪卡；
- 所有原有中文文案、`aria-label`、`role` 和按钮名称保持不变。

## 6. 未覆盖边界

- AM-11 第二批未做：`MistakePatterns`、`PaperListPanel`、`KnowledgeGraph2D`、`StuckBook`、`OperationPractice` 的纯函数与组件拆分。
- 掌握度量纲未统一：图谱仍用 0～1 配色阈值（0.3/0.7），学情仍用 0～5 分档；本批只原样抽离，统一留给 AM-12。
- E2E 使用 mock API，未验证真实后端、真实复习数据、真实账号切换、弱网、移动设备和 Safari/Firefox。
- 生产构建仍有既有大 chunk 警告，本批未处理打包拆分。
