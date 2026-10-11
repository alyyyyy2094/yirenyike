# STATUS — 项目当前状态

> 每次任务收尾必须更新本文件。保持 ≤100 行，长了说明该把完成的内容沉到其他文档里。
> 更新日期：2026-10-11

## 当前版本

0.1.0（GitHub 私有仓库 alyyyyy2094/zhihuijiaoxue，多人协作开发，main 只进 PR）

## 重大决定

| 日期 | 决定 |
| --- | --- |
| 2026-10-05 | 图谱类型摇摆与边型同义对决策为**现在不处理**：合并链路现状无类型校验（名字匹配 + 类型以基准图为准），改善项 6 实现时按"向量相似度为主、类型软兼容组为辅"；边归一化挂到 P2 随消费方定义方向语义（详见 docs/plans/智教慧学-图谱决策-类型软兼容与边型归一化.md） |
| 2026-10-04 | **开发状态转多人协作**（协作者已加入 GitHub 仓库）。产品定位不变，仍为单人自用平台；main 只进 PR，协作约定见 AGENTS.md「Git 规范（多人协作）」 |
| 2026-10-04 | **内容范围收窄为只做数据结构**（原 408 考研 + 数据库原理）。平台架构不变，收窄的是提示词口径与灌入的图谱/题库内容 |
| 2026-09-29 | 去教师端，转型单人自用（见 docs/plans/改善项-知识导入.md 的定位变更节） |

## 已完成（可运行主链路）

- 注册/登录/JWT、资料编辑；做题闭环五种题型（含简答题 LLM 评分）；掌握度自动聚合（知识点→小节→章节→学科）
- KG 七步构建流水线（MD/TXT 直读；PDF/图片依赖 MinerU，当前未部署）
- Agent 三模式对话（quick/deep/agent，SSE 流式 + v2 事件协议 + 工具过程面板 + kg_hit 子图）
- 学习分析 / 学习规划 / 题目分析三个 ReAct Agent；图谱浏览与节点/边 CRUD
- 文档体系建立（AGENTS.md + STATUS/需求/技术/测试/CHANGELOG），git 仓库已初始化

## 进行中 / 待办

### 全端 shader 氛围层与高光时刻微光（2026-10-11，feature/shader-ambience，简约高级感）
- [x] **接入 shaders.com 组件库**（`npm install shaders`，WebGPU + 官方 Vue 入口，MIT）：统一封装 `components/ShaderAmbient.vue`——五种 variant（mesh=Hero 氛围 / flow=空态流云 / leak=判定横幅扫光 / sparkle=达成星芒 / edge=核销描边流光），品牌粉 #f472b6 + 邻近紫极淡参数。**三道降级闸缺一不渲染**（父容器本有 CSS 静态底，降级=只是少了动效不穿帮）：①prefers-reduced-motion（DEV 构建 `?shader-force=1` 调试逃生口可绕过）②WebGPU requestAdapter 探测 ③运行中 GPU 永久失败（Shader @unavailable 事件）；懒加载动态 import('shaders/vue') 不进主包；页面隐藏 pause / 回可见 resume；深浅双主题分档透明度（深 0.16/浅 0.07 档）
- [x] **P1 主页 Hero 氛围层**：MeshGradient（粉+紫 3 色点慢游）叠在原 hero-glow 之上，hero-row 内容 z-index 在光层之上；深色主题明显、浅色极淡，WebGPU 不可用回退纯 CSS hero-glow
- [x] **P2 高光时刻微光（动效只给里程碑，平时答题只有文本横幅）**：①刷题流连对每满 5 题 → 判定横幅 LightLeak 扫光 1.6s；②掌握度向上跨越 0.7 已掌握线（与图谱染色绿档同线）→ Sparkle 星芒 2.2s + 横幅里程碑文案——提交前 watch 当前题 kg_node_name 记录 before（fetchMasteryBatch 既有接口首次前端封装 + 竞态防御），判对后查 after 对比，before 缺失不触发（无对照不算突破）；③学习计划项新核销 → LightEdge 描边流光 2.5s——localStorage 按计划 id 存上次 done 快照对比新 done（首次见到只记快照不闪，防换新计划闪一片；上限 2 个）；④结构操作题"一次通过"→ 结算面板 Sparkle 1.8s。判据全部抽 `utils/shaderMilestones.ts` 纯函数（vitest 8 项）
- [x] **P3 空状态氛围**：ReviewQueue 复习清空态 + PracticeHome 冷启动无课程空态挂 FlowingGradient 极淡流云（该空态仅空库出现，本库有全局课程未触达；组件与复习页同款已验证）
- [x] 验证：vue-tsc 0 错误；vitest 新增 8 项全量 **63** 过（连对计数/0.7 边界两侧/跨线方向/null 不触发/新核销对比三态）；**真实浏览器点验（WebGPU intel adapter 实机渲染）**：Hero mesh 深浅双主题截图 ✓、复习页空态流云 ✓、操作题真实做对"一次通过"→ settle 出现 +600ms canvas 挂载 ✓、判定横幅 leak+sparkle 双层待命挂载 ✓；**降级路径多点实证**——本机自动化浏览器系统级开启"减弱动态效果"，所有无 shader-force 的路径（Hero/横幅/结算）全部安静降级 0 层 0 报错，静态底正常显示
- 已知边界：自动点验环境为 reduced-motion，`?shader-force=1` 仅 DEV 构建生效（生产用户 reduced-motion 下一律静态，符合可访问性纪律）；LearningPlan 核销扫光需真实核销事件未在浏览器触发（对比逻辑 vitest 覆盖、LightEdge 组件已在操作题侧验证）；PracticeHome 冷启动空态仅空库出现；WebGPU 浏览器兼容面（Chrome/Edge 113+、Safari 18+、Firefox 141+ Win）之外的浏览器全部走降级闸 ②

### 视频笔记四项实测修复 + 存入我的资料（2026-10-11，用户实测反馈四问题 + 一问确认）
- [x] **①笔记乱码（`n&gt;0` 红字）**：库里 markdown 实测干净（0 实体）——根因在前端渲染顺序：`marked.parse` 先把数学式里的 `> < &` 转成 HTML 实体，KaTeX 解析到 `&` 直接报错，`throwOnError:false` 红字回退显示 `&gt;` 原文。新建共享工具 `utils/mathRender.ts` `renderKatex()`（喂 KaTeX 前还原实体；KaTeX 输出自身是安全 HTML），VideoNotePanel 与 ChatMessage（聊天同款缺陷一并修）接入；vitest 3 项（实体串与原串渲染一致/displayMode 透传/产出为公式 HTML）
- [x] **②笔记名用了合集名**：`fetch_video_meta` 恒取 view API 的 archive `title`（如"浙江大学数据结构 陈越"），分 P 视频用户看/存的是这一集。抽纯函数 `resolve_meta_fields`：有 pages 时取 `pages[p].part` 分集名（缺失/空白回退合集名，p 越界回退第 1 集），标题随 meta 流入笔记 H1/prompt/落库；ai 回归 4 分支
- [x] **③部分截图不显示**：磁盘只有 shot_001/006 而笔记引用 001/003/004/005/006——`capture_shots` dHash 去重**边走边删旧帧**，但同一文件可被多个标记引用，重指向只回写簇内首个标记→其余引用悬空。修复：去重只做引用重指向不删文件，循环结束后统一清扫无引用文件（返回的每个文件名都保证存在）；回归用 3 标记 2 簇断言"引用文件全在盘 + 目录恰剩引用集"。**历史笔记已删文件不可恢复**（临时视频已清），前端预览加 img onerror 明牌占位"截图文件缺失，重新生成可恢复"
- [x] **④笔记只能预览不能进知识库资料**：新增 `POST /video/notes/{id}/archive`（backend 严格认证）——**不并图的独立动作，与「合并图谱」互补**（合并=进图谱走差集确认制；存档=只进资料域）：存档 upsert source_documents（文件名 `视频笔记-{标题}.md` 与合并链路存档同名收敛——同图同名唯一约束刷新 + has_source 切片幂等跳过，两路不产生重复资料）+ 切片经 ai 新端点 `POST /video/notes/ingest-chunks`（复用试卷切片实现抽出的 `ingest_text_chunks` 共用核，source_type='video_note' 与合并笔记同入默认检索域，非 exam 排除域）→ deep 指定该资料可问答；切片失败不回滚存档（明牌"可重试存档补齐"）；删笔记不级联已存档资料。前端清单卡「存入资料」按钮 + toast 明牌；planned.ts/README 登记
- 验证：backend 新增 5 项（未完成 400/越权 404/存档转发与文件名/同名刷新不新增/切片失败降级不回滚）全量 **212** 过；ai 新增 6 项（分集名 4 分支+截图悬空+meta 字段）全量 **277** 过；vitest 66 过、vue-tsc 0 错误。**真实链路冒烟**：新号+造 completed 笔记 → archive 200（material_id=3 挂基准图、**真实切片 6 条入 pgvector**）→ 重复存档同 id 刷新+切片幂等跳过 → 我的资料清单可见 → 删资料联动清 6 切片、删冒烟笔记零残留
- 用户问"融入知识图谱需要自己确认吗"：**确认制**——「合并图谱」只发起，LLM 抽取差集停在 pending_confirm 预览，人工确认才落库（拍板记录：确认制不绕过）；新加的「存入资料」则完全不碰图谱

### 两项线上修复（2026-10-11，用户实测反馈）
- [x] **覆盖分析同名行重复**（用户报"出现四个队列"）：诊断确认图数据正常（0 同名节点/0 重复边），根因是 **KG 构建产物的多父知识点**——同一知识点被多个章节"包含"（真实图 103 个，如「队列」×4 ← 第3章/3.3/3.4/3.5，教材多节讲同一概念），覆盖收集按章节递归时每个父章产出一行。修复：收集按知识点名字全局去重（挂接/题库/掌握度全按名字聚合，覆盖视图天然按名字唯一）；去重后全景 340→**239 节点**（消除 101 行重复），真实库验证「队列」×1 零残留。**顺带发现既有问题未修**：mastery_service._build_chapter_node 的章聚合对多父知识点重复计权（影响课程掌握度均值的权重分布，行不重复显示），建议单独治理
- [x] **学习时长上报全量丢失**（日志排查覆盖问题时发现）：前端 toISOString() 带 UTC 时区（aware），PG 列 naive——asyncpg 插入直接 DataError，**用户真实时长数据一直没落库**（第二批上线时的漏网缺陷，sqlite 测试不报）。修复：record_time 入库前 aware → naive UTC（astimezone + 剥 tzinfo，与全库 UTC 纪律一致）；真实验证带 tz ISO 上报 200 落库 + 日历分钟数正确。注：冒烟脚本经系统代理会 502，httpx 须 trust_env=False（与 ai 侧 SSL 报错同源）

### 视频转写模型加载被系统代理劫持——缓存即零网络加载（2026-10-11，用户实测报错）
- [x] **现象与根因**：视频转笔记音频转写失败 `LocalEntryNotFoundError`——**模型缓存完整（142MB）却报"本地缓存找不到"**。实测三事实：① `WhisperModel` 默认每次加载都向 HF 端点做存在性校验（local_files_only=False），即使模型已完整缓存；② huggingface_hub 底层 requests 在 Windows 上拾取注册表系统代理（127.0.0.1:7892），该请求被间歇劫持返回"伪 200 无 HF 头"→ FileMetadataError；③ 对照实验：纯断网（ConnectionError）hub 会回退本地缓存正常加载，但 FileMetadataError 类别**不回退**直接抛错——本机代理 TLS 劫持（STATUS 已知问题 11 同源）的又一发作形态，huggingface_hub 无 trust_env 旋钮、代码层绕不开
- [x] **修复**：`transcriber._get_model` 按缓存权重（快照下 model.bin——下载中断的"有目录无权重"半成品缓存仍走联网补齐）决定 `local_files_only`：缓存完整即零网络加载，对代理劫持免疫，冷启动 3.3s→1.0s；`is_model_cached` 就绪门禁语义不变。回归 `test_get_model_local_files_only_follows_cache` 三分支（无缓存联网/有权重零网络/半成品联网），ai 全量 **275** 过 + 真实缓存冒烟（日志明牌"本地缓存"）

### 结构操作题面陈述修复——回应"期望序列不可推导=猜谜"（2026-10-11，用户实测反馈）
- [x] **归因与修复**（拍板记录二，alembic **021**）：树遍历题无此问题（规则在题面唯一可推导），但栈/队列/链表题原题面只有短标题，期望序列是私定剧本、不可推导=只能猜——题面设计缺陷。修复为**模拟执行型题面**：`operation_questions` 加 `description` 列，题面明示完整操作序列（"空栈依次执行：push A → … pop → push D，注意 pop 弹的是栈顶 C"），学生照题面精确执行并观察结构变化（教材"画出依次操作后结果"的数字化），expected 与题面一一对应零猜测；种子题 9 道 021 统一 UPDATE 改写；validate_draft 强制题面陈述非空（缺则淘汰）+ ai 出题 prompt 同步；前端做题页显示题面陈述框 + **题目选择器**（带每题最新判分三态）+「跳过」按钮（选题自由）。修两坑：FastAPI response_model 过滤未声明字段（OperationQuestionOut 漏 description 致前端拿不到）；一次 backend 重启未生效（端口未释放新进程启动失败，health 200 来自旧进程——重启后必须核对进程启动时间）
- 验证：backend 41 项（validate_draft 题面门 + ingest 落库 description）全量 **205** 过、vue-tsc 0、vitest 55；升库 021（种子题面补写核对）；浏览器点验（题面陈述渲染/选择器切题/跳过）全通。后续方向（v2 再议）：推导型题面（给目标状态自行推序列）与多解判定

### 功能拓展第四批落地——题库覆盖缺口分析 M1+M2（2026-10-11，docs/plans-nine-features 续）
- [x] **九项拓展第 7 项做完（覆盖全景 + 缺口补题）**：`GET /practice/coverage`（M1 纯只读实时聚合零缓存）——三档口径 = "有题"（uncovered 零题/thin 1~2/covered ≥3，题源口径与掌握度染色同视觉语言不同语义、图例明牌）；章节聚合复用 mastery_service._parse_hierarchy "包含"边层级口径（子章知识点并入顶级章，不发明第二套层级）；priority_gaps 零题节点按"有作答且掌握 <0.3"最痛置顶（拍板记录 2，与期末急救 ROI 同源）。**缺口补题（M2 双锚定）**：`POST /practice/questions/coverage-generate`——内容锚定教材切片（chunk 实体标注命中节点，≤2 片/6000 字，与闪卡出处同口径；无切片 400 明牌拒绝）+ 风格锚定同课程最近 3 道单选题 few-shot；复用 ai 共用出题端点 /questions/generate（KG flash 档，零新 ai 代码）；kg_node_name 服务端强制为缺口节点（红线 6）；入库走既有 /practice/questions/ingest 确认制（一份落库口三处消费）。前端：PracticeHome 第四 tab「覆盖分析」（CoveragePanel：图例/四格总览/最痛缺口 Top10/按章折叠分组三档圆点/缺口行 AI 出题；dialog 草稿勾选入库后刷新实时反映）+ ?tab=coverage 深链。**无迁移零新表**
- 验证：backend 新增 7 项（三档边界/子章并入/缺口排序/无图降级/双锚定内容组装与强制挂接/无切片拒绝/ai 挂降级 502）全量 **205** 过；vue-tsc 0 错误、vitest 55 过；**真实冒烟**：全景实证（340 节点/零题 166/偏薄 127/已覆盖 47、缺口 170 条低掌握置顶）→ 真实 LLM 对缺口节点「图」出 3 道草稿（单选/判断/填空，内容忠实切片原文，挂接强制）→ ingest 入库 → 覆盖查询实时「图」0 题红档→3 题绿档；浏览器点验（tab 深链/总览/缺口清单/dialog 渲染）全通。已知边界：ai LLM 调用偶发环境 SSL 拦截安静降级空草稿（前端明牌"生成失败可重试"，重试即恢复）；同名节点的重复行是图数据现状诚实呈现（挂接主键就是名字）
- 拍板记录见立项文档五·二节（练习页 tab/低掌握零题置顶/KG flash 档/双锚定与强制挂接口径）

### 功能拓展第三批落地——结构操作交互题 M1+M2+M3 全量（2026-10-11，docs/plans-nine-features 续）
- [x] **九项拓展第 6 项做完（四类结构 + AI 题源 + 账本闭环）**：alembic **019/020** `operation_questions` + `operation_records`（独立小表不并入五题型判分口径；种子题 9 道：栈 3/队列 3/树遍历 3 迁移内置，均过校验器自证可解；020 顺修 bulk_insert 显式 id 不推进 PG 序列的 setval）。后端纯规则状态机 `operation_service`：序列槽位模型四类结构（栈=槽位+top、队列=槽位+front/rear、链表=节点值序列 head 隐含首位、树遍历=静态树按序点选无状态转移）；`validate_question_payload` 确定性校验器（结构不变量/操作词表白名单/期望序列可走通；树遍历强制"期望序列 === 树本身算出的遍历序"）。**AI 只做题源**（M2）：ai `operation_gen`（KG flash 档 + 三级 JSON 容错，链表/树两套 prompt）→ backend `/operation/questions/generate` 转发后逐题过校验器（不合格明牌淘汰 + 原因）→ `/operation/questions/ingest` 确认制落库（服务端二次校验防直灌）。**账本闭环**（M3）：做对按客观题口径入掌握度（mastery_service OBJECTIVE_TYPES 扩 'operation'，判对满账/判错零账；课程缺省首课程惯例解析 kg_id）；错步产出卡点候选（source 新枚举 **'operation'**，020 扩 stuck_points 约束）→ 结算面板「记入卡点」确认制走既有 POST /stuck-points。**防两端漂移**：operationMachine.ts 同逻辑 TS 移植（含 placeTree 中序位布局），共享 operationFixtures.json 17 组场景逐字断言文案。前端：Canvas 四形态（栈纵向 top/队列 front·rear/链表 head→→NULL/树 SVG 连线 + 圆节点点选 + 访问序号徽标）+ 页面三段操作条（值池 ∪ 画布节点值动态并集、位号池随长度伸缩）+ AI 出题 dialog（题型/数量/草稿勾选/淘汰原因明牌）+ 结算卡点候选卡
- 验证：backend **41** 项（新增链表/树单测 + 账本闭环 + 草稿校验）全量 **198** 过；ai 新增 5 项全量 **274** 过；vitest **33** 项全量 **55** 过；vue-tsc 0 错误；实库升 020（9 种子 + 卡点约束）。**真实链路冒烟**：ingest 链表题 → 错步重试走通（mastery_recorded + source=operation 候选）→ 卡点落库过新约束 → mastery batch 实证「单链表/二叉树」1.0 mastered → 树种子 perfect；**真实 LLM 出题**：链表 3 道草稿校验器逮住 1 道 LLM 幻觉（"删除不存在的 B"）明牌淘汰、2 道入库后实战 perfect 入账；树遍历 2 道草稿全过（遍历序一致校验）。**浏览器点验**：树画布（错点当场指出/序号徽标/SVG 渲染）、链表画布（head→→NULL、三段操作条、AI 题一次通过入账）、AI dialog 渲染全通。修两坑：bulk_insert 序列 setval；链表按值删除目标不在值池（值池 ∪ 现有节点值动态并集）
- 已知边界：AI 出题单次 ≤5 道、180s 超时窗（LLM 慢时前端明牌"生成中"）；树遍历 AI 草稿偶发遍历序不一致被校验器整题淘汰（重试即可）；掌握度入账要求题挂 kg_node_name 且库内存在课程（种子题均挂"栈/队列/二叉树/链表"）
- 拍板记录见立项文档五·二节（练习式重试/树 ≤7 节点/M2 出题走 KG_MODEL_* 档/种子题迁移内置等）

### 功能拓展第二批落地——视频笔记消费深化 + 学习时长埋点（2026-10-11，docs/plans-nine-features 续）
- [x] **视频笔记一键合并进图谱**：backend `POST /video/notes/{id}/merge`——markdown 落盘临时 .md 后以 JSON `{file_path, graph_name, kg_graph_id, source_name}` 转交既有 kg merge/upload 管线（backend→ai 一跳本就不是 multipart，零新合并逻辑；收编拦截/别名建议/向量挂载/切片补灌全部既有防线继承；目标图缺省第一张 completed，显式 id 404 校验）；**确认制不绕过**——只发起，LLM 抽取差集仍走既有 pending_confirm 预览。前端：清单卡「合并图谱」按钮 → 发起后自动切「笔记合并」tab，MergePanel 新增 `startFromTask` expose（已有 task_id 跳过上传区直接轮询预览），KnowledgeLibrary 中转（pendingMergeTask + watcher + nextTick，兼容 KeepAlive 唤醒/首挂两态）
- [x] **AI 从笔记出题（共用出题组件落成）**：ai 新模块 `question_gen/`（内容无关，首个消费者视频笔记、后续覆盖缺口补题共用）——`POST /questions/generate` LLM 草稿 + **确定性净化**（五码归一白名单/单选多选选项-答案字母一致性/判断答案 true/false 白名单/难度 clamp/字段截断，不合格整题丢弃"宁可少一道不出坏题"）；复用 KG flash 档与 `_parse_llm_json_response` 三级容错，失败安静降级空列表。backend `POST /video/notes/{id}/questions/generate`（转发，timeout 180s 适配 LLM）+ **`POST /practice/questions/ingest` 确认制落库口**（服务端二次净化：题型码对齐判分白名单 fill_blank→Fill_blanks/课程缺省首课程/kg_id 随课程继承）。前端：清单卡「AI 出题」→ dialog 草稿勾选（默认全选/题型徽标/挂接名/答案解析展示）→ 入库 toast 明牌跳过数。实测课程内容笔记出 4~5 道高质量单链表题，挂接全是基准图真实术语（节点/头结点/指针域/单链表）
- [x] **学习时长埋点（time-on-task M1+M2）**：alembic **018** `study_time_log`（scene 白名单/服务端 clamp ≤3600s 第二闸/批量 ≤50，非法项安静跳过）。前端 `useStudyTimer` composable——visibilitychange 可见性时钟（隐藏即结算，挂机不计）+ 60s 心跳滚动切段 + 卸载 `fetch keepalive` 上报 + 失败安静丢弃永不阻塞主链路；构造逻辑抽 `utils/studyTime.ts` 纯函数（<5s 噪声丢弃/30min 封顶/ended_at 按封顶推导，vitest 覆盖）。挂载练习页×2/复习页/图谱页（探索确认页面级无 KeepAlive，unmount 即收段）。消费：日历 API 每日 minutes + 周报"学习时长"行（七指标）+ 主页第 6 张统计卡"今日专注 X 分"（读日历末日，接口失败 '--'）
- 验证：backend 新增 16 项回归（转交 payload/临时文件落盘/默认图解析/越权 404/未完成 400/出题转发 timeout/入库归一净化/课程继承/时长白名单 clamp 批量上限/日历周报分钟数）全量 **157** 过；ai 新增 8 项（归一/选项答案一致性/判断白名单/上限截断/短内容拒/失败降级）全量 **269** 过；vitest 新增 4 项全量 **22** 过；vue-tsc 0 错误；实库升 018。**真实链路冒烟**：真实 LLM 出题（3s，草稿字段齐）→ 入库 → 题库可查；合并发起 → 真实 LLM 抽取 → **pending_confirm 预览**（新建 12/合并 2/新边 25）→ 放弃零落库。**浏览器全链路**：AI 出题 dialog 真实生成 5 道四题型（视觉 ✓）→ 入库 toast「已入库 5 道」→ DB 落库（挂接全图内术语）；「合并图谱」→ 确认框 → 自动切「笔记合并」tab → MergePanel 预览渲染 → 放弃清理
- 已知边界：**门禁语义**——王道导学片笔记（广告性质内容）合并会被内容相关性门禁明牌拦截（改善项 5 正确工作，错误可重试/明牌原因）；出题忠实于笔记内容（导学片会出"课程由谁讲授"这类题——输入质量决定输出，界面明牌"AI 生成请过目核对"）；时长为页面可见时长下界近似（30min 封顶/失败丢弃不补偿）；出题确认面板 v1 内嵌 VideoNotePanel（覆盖缺口 M2 复用时再抽共用组件——ai 端点与 ingest 落库口已是共用）
- 冒烟残留清理：出题入库的测试题已删（题库回 198→测试后 203 为 browsee2e 号浏览器入库的 5 道真实单链表题，留库作种子）

### 功能拓展第一批落地——闪卡 + 日历周报 + 技能树（2026-10-11，docs/plans-nine-features 续）
- [x] **拍板先行**：三篇 plans 文档追加"拍板记录"节（锁形克制视觉/依赖分层为底；卡题分区/批量≤10/复用 DELETE；streak 宽口径/统计卡下通栏/周起始周一）
- [x] **知识点闪卡**（alembic **016**）：不新增 kind 列——`review_items.target_type` 枚举扩展 **'card'**（'node' 已有去练语义不混载，唯一约束天然保证每生每知识点一张卡）+ `card_meta` JSONB 内容快照（图谱描述/教材章节路径/文件名，生成时点定格，due 零额外取数）。生成 `POST /review/cards/generate`：节点存在性以 ai 图数据为准（直连 `/kg/graph/data` trust_env=False，同 mastery_service 模式；不可用 502 明牌不安静生成空卡）、出处从切片实体标注取章节路径、批量≤10 超出 omitted 明牌、新卡次日到期（SM-2 新卡纪律）、保存点逐卡回退防并发重名。SM-2 调度/due/forecast/grade/DELETE 全部零改动复用；卡背出处实测命中（"循环队列→数据结构 > 第3章 栈和队列 > 3.3 队列的定义与实现"）。前端：复习页"概念闪卡"分区（与题分区呈现——拍板）、点击翻面先回忆后看答案、三档评分/移除复用既有语义（移除加确认框）；图谱节点详情"加入复习"入口（Chapter 不参与）
- [x] **学习日历 + 周报**（alembic **017** `review_grade_log` 评分流水，与 grade 同事务落库不设复习项外键）：新路由组 `insights.py`——`GET /learning/calendar?weeks=26`（明细实时聚合按 UTC 日分桶、周一列对齐、streak 宽口径今天缺从昨天回溯）+ `GET /learning/weekly?offset=N`（本周 vs 上周六指标：做题/正确率/新掌握/卡点解决/复习完成；新掌握=窗口有作答且当前 kg_degree≥3.0 近似口径、卡点按 updated_at 近似、复习完成自流水上线起积累——三条近似口径界面明牌）。聚合模式照 daily_service 拉明细 Python 分桶（跨 SQLite/PG 可复算），不读 daily_profiles 快照（时点值不回刷）。前端：主页统计卡与今日画像之间通栏"学习日历+周报"（GitHub 风格热力格四档粉、🔥连续 N 天、六行对比块），接口失败安静降级不渲染
- [x] **技能树闯关地图 M1**（纯前端零新接口）：`utils/skillTree.ts` 纯函数状态机——"依赖/前提"边（trim 后精确匹配、source=前置→target=依赖方与写入端 prompt 同口径）+ 掌握度四态（锁定/解锁未学/进行中/已掌握），**解锁线 0.7 与染色绿档同线不发明第二套口径**；锁定只作用于未学节点（在学不堵死）；前置环宁解锁勿假锁（O(V·E) 环检测，图规模百级）；自环防御跳过（读接口不过滤）；章节节点不参与四态。KnowledgeExplore 工具栏"技能树"按钮（与总览/薄弱视图互斥）+ 左侧"可学清单"面板（按章分组并集语义、四态计数、行点击直达刷题流/无课程回退 kg_node_name 转发）+ 图中锁定节点 🔒 前缀与灰显（KG2D 标签/水球名/缓存签名三处小改）
- 验证：backend 新增 17 项回归（生成幂等/not_in_graph/批量上限/快照出处/次日到期/评分流水/日历分桶/streak 断签回溯/周窗口六指标/offset 回看/冷启动）全量 **145** 过；vitest 新增 8 项（四态/0.69 vs 0.70 边界/环解锁/自环/章节跳过/可学清单排序）全量 **18** 过；vue-tsc 0 错误；实库 alembic 015→017 升级 ✓；真实 API 冒烟 **18/18**（随机新号注册→冷启动日历周报→真实图生成闪卡带真实切片出处→幂等→提前到期 due 附 card_meta→评分流水→周报联动 review_done=1→未登录 401/空名单 422）；浏览器 E2E（browsee2e-card 造数）：主页热力格/streak=2/周报六行 ✓ → 复习页闪卡 3 张带出处、翻面评分 3→2 ✓ → 技能树 242 知识点=122 锁+119 可学+1 已掌握（与该号 mastery 恰 0.7 自洽）、去练跳转 flow URL 正确 ✓
- 已知边界：闪卡卡面为生成时点快照（图谱描述更新不回刷，界面明牌）；复习完成数不回溯（上线前日期如实为 0）；技能树 M1 无专属拓扑布局视图（M2 待做：依赖分层为底、章归属色彩标注——拍板记录）；个别噪声依赖边假锁定靠"忽略锁定"逃生口（点锁定节点仍可强行去练）；IAB 自动化对技能树按钮 Playwright 派发偶发失灵（已知环境问题，页面内原生 click 验证正常）
- **实现偏离说明**：立项设计写"review_items 加 kind 列"，实现改为扩展既有 `target_type` 枚举（同判别语义、少一列，'node' 行语义保留不混载）——探索发现模型已有 target_type+kg_node_name 双列，扩展即达成设计意图

### 功能拓展九项立项（2026-10-11，docs/plans-nine-features，其中三项已于同日落地见上节）
- [x] **立项设计 9 篇入库 `docs/plans/`**（只新增不改写，决策记录）：①技能树闯关地图（依赖边+掌握度→锁定/解锁四态，纯前端 M1 起步）②知识点闪卡（KG 描述模板组卡零幻觉，review_items 加 kind 复用 SM-2）③自组模拟考（规则组卷+刷题流 exam 通道，作答走既有 submit 不建平行账本）④学习日历+周报（exercise_records 按日聚合热力格；复习评分需新流水表 review_grade_log 从上线起积累）⑤结构操作交互题（栈队/链表/树遍历三类，纯规则状态机判定，AI 只做题源走确认制——九项中工作量最大差异化最强）⑥费曼检验（学生讲 AI 评点三段式 ✓△✗，软证据不动账本）⑦题库覆盖缺口分析（260 节点 vs 102 挂接的全景缺口，M2 补题双锚定+pending_confirm）⑧视频笔记消费深化（一键合并走既有 merge 管线零新概念 + 笔记出题共用确认制组件）⑨学习时长埋点（可见性时钟+合批上报，30min 封顶防虚增）
- 共性设计判断：**"既有数据新消费"优先**（①②③④⑦几乎全在现有账本/图谱上做文章）；AI 生成类（⑤⑦⑧出题）一律 pending_confirm 确认制；账本单一来源不引入平行记账；掌握度唯一变化源仍是做题判分
- 建议推进顺序：~~技能树 / 闪卡 / 视频笔记深化 / 时长埋点~~（均已落地 2026-10-11）→ **覆盖缺口 M1 / 模拟考**（下一个，低成本高确定性；覆盖缺口 M2 补题可直接复用已成型的共用出题组件）→ 结构操作题 / 费曼检验（独立里程碑）；动工前先确认各文档"待拍板问题"节

### 视频导入二期——多平台 / 转写兜底 / 笔记增强 / 视频理解（2026-10-11，feat/video-note 续）
- [x] **多平台（用户需求①）**：B 站 + **YouTube**（yt-dlp 字幕 vtt/json3 解析、元信息，代理 `YTDLP_PROXY` 可配）+ **本地视频上传**（backend multipart 存临时文件 → ffmpeg 提音频，零平台接口依赖的可靠底座）；抖音/快手明确不做（BiliNote 自身实现即脆弱网页接口）
- [x] **转写兜底（推翻一期取舍 2，多平台后的刚需）**：faster-whisper CPU int8（默认 base 档 `WHISPER_MODEL_SIZE` 可配，hf-mirror 下载约 140MB，惰性单例）；获取链变为**平台字幕 → 音频转写 → 明牌**，whisper segments 自带时间戳与字幕同构进标记协议
- [x] **笔记增强（用户需求②③）**：风格三档 **minimal 精简（默认）/ detailed / tutorial**（借鉴 BiliNote style_map 裁剪学习向）；**目录由代码生成**（解析 ## 标题插「## 目录」块，slug 与前端 heading id 同规则两端一致，预览点击平滑滚动）；原片截图（`*Screenshot-[mm:ss]` 标记 → ffmpeg 截帧 → **dHash 感知去重** → 经 backend 转发内嵌，`GET /video/notes/shot/...`；删除笔记顺带清图）；时间戳跳转一期已有
- [x] **视频理解（用户需求④）**：`video_understanding` 开关 → ffmpeg 15s 间隔截帧 → 相邻帧 sha256 去重 → 2×2 网格拼图（每格 mm:ss 黄色水印）→ base64 进多模态消息（LLMClient 透传 content 数组零改动）；**依赖新配置组 `VIDEO_VL_*`**（deepseek 纯文本不可用），未配置时 capabilities 明牌 `vl_ready=false` 前端开关禁用
- [x] **E2E（真实链路）**：**本地视频全链**——SAPI 合成中文课程语音 + ffmpeg 合成测试视频 → 上传 → 真实 whisper 转写（9 段中文）→ 真实 LLM 笔记（3 小节/简体/忠实）→ TOC 生成；**B 站转写兜底**——王道导学片（无字幕）→ yt-dlp 下音频 → whisper → 6 小节笔记全带 `?t=` 跳转链接 + 目录锚点全部命中 heading id（离线复算 + 浏览器点击平滑滚动验证）；capabilities 明牌、前端新控件（风格 pills/截图勾选/理解禁用态/上传按钮）浏览器全验
- [x] **治了三个环境坑**：① `ai/.venv/Scripts/pip.exe` 是从旧目录复制来的、launcher 内嵌绝对路径——`pip install` 装到别处，**一律 `python -m pip`**（部署指南已警示）；② HF 直连不可达 → transcriber 内 `HF_ENDPOINT` 默认 hf-mirror；③ faster-whisper 1.2.1 与 huggingface_hub 1.x / av 19 不兼容（`metadata_errors` 移除，av 14 无 Windows wheel）→ **requirements 钉 hub<1.0 + 转写器绕开 av 解码（ffmpeg 直出 16k float32 PCM 喂 numpy）**；④ B 站 playurl 无 cookie 高频请求触发频率风控（空 formats，冷却恢复）→ 下载退避加长 3s/10s/20s，cookie 可大幅缓解
- 验证：ai 新增 15 项回归（平台路由/YouTube 字幕解析/转写降级链 mock/风格段/TOC slug/截图标记替换/dHash/local 无链接形态/VL 多模态消息）全量 **261** 过；backend 网关测试同步二期契约（YouTube 合法化/参数透传/ORM 实例删除）全量 **133** 过；vue-tsc 0 错误
- **同日续：视频理解真实跑通（用户指正 + 实测）**——实测 `deepseek-flash`（用户当前 DeepSeek 端点的 flash 档）**支持图像输入**（图像识别问答正确，此前"deepseek 纯文本"的判断只适用于 `deepseek-chat` 旧别名）；`.env` 已配 `VIDEO_VL_*` 指向 deepseek-flash（复用主 key），capabilities `vl_ready=true`，本地视频开启理解后帧拼图（1 张 2×2 网格）真实进模型并生成笔记；顺修上传标题 bug（backend 把原始文件名随 parse 传给 ai，此前显示 mkstemp 临时名）
- 已知边界：截图真实触发需带演示画面的视频（导学片 LLM 合理不插，机械链路单测+一期 E2E 覆盖）；YouTube 链路未真实跑通（需代理环境，解析器单测覆盖）；B 站合集视频 yt-dlp extract 会遍历全部分 P（本例 104 集，noplaylist 下取单集正常但首次 extract 较慢）；deepseek-v4-pro 接受图像但识别不稳定（视觉档用 deepseek-flash）

### 视频导入——B 站链接转学习笔记（2026-10-10，feat/video-note）
- [x] **单一功能边界（用户拍板）**：只做"视频 → 笔记"，产出 Markdown 由用户自行走既有「笔记合并」进基准图——合并/资料域代码零改动。设计记录 `docs/plans/智教慧学-视频导入-视频转笔记.md`（借鉴 BiliNote：字幕直拉/URL 解析/标记协议/合并纪律；不引入其框架）
- [x] **ai 侧** `video_pipeline/`：URL 解析（BV/`b23.tv` 短链跟随重定向/分 P/分享文本提链）→ view API 元信息 → player wbi API 字幕选轨（人工中文 > AI 中文 > 任意；AI 字幕需 `BILIBILI_COOKIE` 登录态，cookie 惰性读取每次任务最新）→ LLM 生成笔记（deepseek 档；超预算按段分组 map-reduce，合并纪律不发明新内容；prompt 中文/LaTeX 公式/去广告/不虚构）→ `*Content-[mm:ss]` 标记后处理替换原片跳转链接（单 P `?t=`、分 P `?p=N&t=`，修正 BiliNote 单 P 缺 `?` 的 quirk）。任务 `@task_handler("video_note")` 走既有 Redis 队列，进度 `video:progress:`、结果 `video:result:`（TTL 24h）；全部 B 站请求 trust_env=False + Referer（绕代理劫持同款）
- [x] **backend** alembic **015** `video_notes` 独立小表（不写 source_documents 不碰合并链路）+ `video_gateway.py`（提交浅校验/状态轮询 terminal 幂等回写/清单剥正文/删除，全部严格认证）；**frontend** 知识库页新 tab「视频导入」（提交 → 轮询 → 清单徽标 → 预览 marked+KaTeX 渲染、链接统一新标签页/复制/下载 .md）；planned.ts 登记 4 接口、README/技术文档同步
- [x] **E2E**：真实链路失败语义 ✓（王道导学片 BV1b7411N798 无字幕 → worker NoSubtitleError 明牌 → backend 回写 error 不穿帮）；成功路径半真实 E2E ✓（patch 字幕注入自造课程文本，其余全真实——真实 deepseek 生成 5 小节带精确时间戳跳转链接 + `$O(1)$`/`$O(n)$` KaTeX 渲染、内容忠实无编造；真实队列/回写/前端预览/下载）；拦截 400/未登录 403/越权 404/删除归属全验；浏览器截图视觉确认（aly 风格面板/徽标/预览卡）。**附带修复**：① 预览链接 target=_blank 的 DOM 时序 bug（改 marked HTML 字符串后处理）；② `.env.example` 存量 `OCR_VLM_URL` 键名丢失（孤立 URL 行）
- 验证：ai 新增 20 项（URL 解析/选轨/分组/标记替换/笔记头/map-reduce 编排）全量 **246** 过；backend 新增 10 项（登录契约/浅校验/幂等回写/越权/删除归属）全量 **127** 过；vue-tsc 0 错误
- 已知边界：**B 站 AI 字幕必须 `BILIBILI_COOKIE`（.env 新键，实测无 cookie 时 AI 字幕不下发、热门 20 视频零人工字幕——实际可用性依赖此配置）**；一期不做音频转写兜底（无字幕明牌失败，决策记录取舍 2）；B 站接口非官方，风控/签名变化需跟进上游（BiliNote 活跃维护可对照）；真实 cookie 全链路（真视频字幕→真笔记）待用户配 cookie 后复验

### 同名异义节点拆分（改善项 6 延伸收口，2026-10-10，feat/node-split）
- [x] **分析→裁决→确认制拆分链路**：ai `node_split.py` + `POST /kg/split/analyze|confirm/{task_id}` + backend 网关（严格认证）+ 图谱页节点详情"同名异义拆分"弹层。分析按**对端顶层章聚成语境簇**（规则可复算不引入 LLM——章祖先沿"包含"链上溯、多父取最长链、防环，顶层章对齐题库模块口径：唯一根章自动展开为子章）；confirm 单事务新建拆分节点（挂来源簇顶层章、新 uid）并逐边重定向，重名防御回滚；**题目/掌握度按名保留在原名节点**（拆分零影响既有挂接）
- [x] **真实图 E2E：头结点拆分落地**——拆前 6 边混两语境（第2章链表 5 边 + 第5章线索 1 边）→ 分析聚类为两簇 → 确认拆走第5章簇（新名"头结点·线索二叉树"）→ 拆后原节点剩 4 条纯链表边、新节点带第5章挂载 + 树.依赖 + 线索二叉树.使用 三条边、题目 Q1/Q30 与 4 条掌握度零影响；题库章归属自动恢复（头结点不再进树模块）。HTTP 全链路（网关→ai）+ 未认证 403 + 拆后单语境节点 splittable=false 均验证
- [x] ai 回归 8 项（章祖先/聚类/建议名/confirm 参数序/重名回滚/空名与越界拦截），全量 196 过；vue-tsc 0 错误
- 已知边界：语义裁决仍靠人工在预览中选簇与命名（建议名取簇内首个非"包含"对端，可改）；题目若属于被拆走语境需人工改挂（v1 未做题目重分配——实测头结点 2 题均链表语境）；E2E 途中发现 ai/backend 常驻进程均需重启才加载新代码（开发环境已重启）
- **附带修复**：服务重启后端到端验证了 2026-10-10 工程卫生批次的 AGE 参数化在全部查询路径生效

### 每日触达第一版——主页今日提醒（2026-10-10，feat/daily-nudge）
- [x] **纯前端聚合，零新接口零后端改动**：主页 onMounted 原本就并行拉 SM-2 到期（review/due）/ 卡点（stuck-points）/ 计划核销（plans/current）三路数据——缺的只是"推到眼前"。Hero 与统计卡之间新增**今日提醒横幅**三态：todo（有到期任务 → 品牌粉强调底 + 任务清单文案 + 主按钮直达第一优先任务：复习 > 卡点 > 计划）/ done（有作答记录且无到期任务 → 绿勾"今日到期任务已全部完成，保持节奏 ✓"+ 继续刷题）/ guide（零记录冷启动 → "今天从一道题开始吧"+ 开始练习，不穿帮）；数据加载失败横幅不渲染（安静降级）
- [x] **统计卡升级为行动入口**：今日待复习 → /student/review、未解决卡点 → /student/stuck、计划完成 → /student/plan 三卡可点击直达；N>0（计划为未核销完）时卡片品牌粉描边 + 粉色数值 + 标签旁提醒点
- [x] **判据修正（E2E 发现）**：done/guide 区分最初用 avgProgress>0——实测全错作答掌握度为 0 且树外知识点（如污染治理后的"头结点"）不进 course_process 聚合，会被误判为冷启动；改用 `/learning/progress` 的 knowledge_mastery 行数（hasAnswerRecord）判"有过作答记录"
- E2E（真实浏览器，新注册号 nudge-e2e2）：guide 态渲染 ✓ → 故意答错一题（SM-2 立即到期）→ todo 态「今日任务：1 题到期待复习」+ 粉色视觉断言（横幅底 rgba(244,114,182,.12)/描边 .32、卡片 BUTTON+粉描边+粉数值）全对 ✓ → 横幅「去复习」与统计卡点击均直达 /student/review ✓ → 复习页评分"顺利" → done 态「保持节奏 ✓」✓；vue-tsc 0 错误。已知边界：IAB 自动化对部分元素点击派发失灵（已知环境问题，统计卡经页面内原生 click 验证处理器生效）；"每日"语义即打开主页时点验，无后端定时任务（每日画像/每日一题占位仍在 STATUS 问题 1）

### RAG 第三阶段 Reranker 精排重启（2026-10-10，feat/reranker-restart）
- [x] **bge-reranker-base 落地**：compose 新增 `bge-reranker` 服务（:8011，复用 `bge_service` 同一份 app.py 的 `BGE_MODE=rerank` 角色——该模式与 `/v1/score` 协议当时已内置，客户端 `RerankerClient` 协议完全匹配，ai 主服务零新增依赖）；模型权重 1.04GB 本地挂载（.gitignore 已覆盖 models/）；`.env`/`.env.example` 接线 `BGE_RERANKER_URL`（.env.example 原本缺失 RERANKER 两键，补齐红线 5）
- [x] **真实链路 E2E**：RerankerClient 打分冒烟（栈 0.731 > 队列 0.721 > 红黑树 0.507，排序正确）；`RagPipeline.retrieve` 三阶段全通——"哈希冲突的处理方法" top4 全为 7.4 哈希表且 Stage3 改写了第 4/5 位次序（降级路径按融合分排序不会出现该倒挂，证明精排生效），"红黑树的性质" top3 全 7.3 树形查找、相关(0.72)与弱相关(0.51)区分度清晰；耗时 4.5~7s（deep 检索 8s 预算内，15 候选 CPU 精排约百毫秒级）；ai 全量 188 项回归通过
- [x] **附带修复：RerankerClient 与 EmbeddingClient 补 `trust_env=False`**——E2E 途中实测系统代理劫持 localhost 调用（embedding 客户端无信任环境参数返回 502、带参数的 reranker 客户端正常），与 2026-10-08 LLM 客户端治本同款，两处 httpx 补参数
- 已知边界：常驻 ai 服务无自动重载，三服务重启后 deep/agent 线上链路才吃到新配置（管道级 retrieve 已验证）；Reranker 精排对最终答案质量的收益经由"检索序"间接体现

### 两个已知问题收口——RAG 多图融合 + 测试覆盖与遗留表（2026-10-10，feat/daily-digest 续，合流自 #11/#12 两分支各自记录）
- [x] **判分钩子失效快照**：practice 判分后（两处调用点，`_invalidate_daily_profile` 与 SM-2 入队/计划核对同纪律）删当日 daily_profiles 行——只失效画像不动作答，每日一题当日固定不换；失败安静降级不阻断提交；下次 GET /api/daily/today 惰性重算
- [x] **快照补今日做题统计**：answered_today/correct_today 进 snapshot（拉昨日以来的明细行按 UTC 日切 Python 分段聚合），画像卡从"只看昨天"变成活的今日进度
- [x] **前端**：画像卡统计行今日为主（今日 N 题·答对 M·昨日 X 题；今日未做回退昨日；两者皆无给"从每日一题开始"引导）+ 每日一题答完后出现**「再来一道同考点」**（带 kg_node_name 直达刷题流面板，与错题共性"再练一组"同款）
- [x] **顺修刷题流直达骨架卡死（真 bug）**：`Practice.vue` 的 `loading` 初始 true 而 `loadAll` 的 flow 分支从不关闭——**全新挂载直达 flow**（主页"再来一道同考点"首次出现的路径）永远卡"正在加载题目…"；既有 E2E 因 keep-alive 缓存过面板实例未暴露。flow 分支补 `loading.value = false`
- 验证：backend 102 项（+2：失效只删画像保一题/钩子失败降级）+ vue-tsc 0 错误；真实链路——提交 Q1 答对后快照重算（answered_today 2、generated_at 更新、一题保持 83 不变），浏览器主页"今日 2 题·答对 2"与"再来一道同考点"→ B树 刷题流（未做 4/共 5）全链路渲染 ✓

### 两个已知问题收口——RAG 多图融合 + 测试覆盖与遗留表（2026-10-10，feat/daily-digest 续）
- [x] **RAG 图信号融合多图治本（问题 4）**：切片按自身 `kg_graph_id` 分组查度数——`ChunkResult` 带图身份、`_vector_search` 补查该列、id→图名一次参数化 SQL 解析、逐图 cypher 度数循环（度数循环抽 `_query_entity_degrees` 可测缝），替换原"全部实体只查第一张 completed 图"的默认猜测；无图身份/图解析失败/AGE 异常该组退纯余弦（退化纪律不变，单图库行为等价）；ai 新增 5 项多图回归 + 既有 2 项断言同步新契约，全量 197 过，真实库冒烟融合增益正常
- [x] **alembic 历史迁移收敛（问题 8 后半，用户拍板改"历史不追溯"旧决策）**：002 删 teachers 建表、e009 删五张教师端遗留表与 students.class_id 建段（evaluation_analysis 在用保留）、012 转 no-op 保留锚点——空库重建不再先建后删；**顺修 e009 downgrade 三处存量地雷**（匿名外键 drop_constraint(None) 必报错 / sa.NullType 不可渲染 / document_chunks 误判重建与遗留表 drop）——临时库实测空库 upgrade head 零遗留表、downgrade 全链到 base 再升回 014 往返一致
- [x] **测试覆盖补齐（问题 8 前半，一次有边界批次）**：backend 五个零覆盖 service 全部补上（auth 注册哈希+登录契约+明文兼容+更新只动非空字段 / course CRUD / learning 两级掌握度 upsert 与学生隔离 / evaluation AI 建议 upsert / material 清单过滤+删除语义），SQLite 下 BigInteger 主键不自增用改列类型的表副本建表，全量 **100** 项；frontend 测试基建从零建立——vitest 纯函数测试跑 node 环境（不引 jsdom，组件级仍走浏览器 E2E）+ `npm run test` 入口，首批 datetime UTC 语义（getTime 断言不依赖测试机时区）+ planned 契约注册表健全性 **10** 项——**顺手抓出真实重复**：/review/due 双登记，已去重
- 已知边界：覆盖补齐是"零覆盖 service 清零 + 前端基建立起来"，非全覆盖宣言；组件级前端测试仍以浏览器 E2E 为准；本分支基于 main(ecb6221) 切出，未含 feat/node-split 的 9 个 commit（含其 STATUS 销账记录），两分支合 main 时 STATUS 需手工合流

### 每日触达定时任务——每日画像 + 每日一题（2026-10-10，feat/daily-digest）
- [x] **backend**：alembic **014** 两表（daily_profiles / daily_questions，各按 (stu_id, 日期) 唯一）+ `daily_service.py`（快照纯只读聚合：分课程掌握均值/薄弱 Top5/昨日做题对错；一题复用既有加权抽题"为你推荐"口径，不引入第二套抽题逻辑；时钟 UTC 与账本同纪律）+ `GET /api/daily/today`（严格学生认证）+ `POST /api/internal/daily/refresh`（X-Service-Token 服务间认证，遍历全部学生幂等预热）
- [x] **惰性兜底（关键健壮性）**：当日行缺失时 GET /daily/today 现场生成落库（唯一约束冲突静默让位并发方）——单人自用机器凌晨多半关机，定时任务只是预热，不开机也不穿帮；作答状态查询时实时核对不落库存（避免状态漂移）
- [x] **ai 侧**：两个占位任务（daily_profile 4:00 / daily_question 4:30）实现为 HTTP 调 backend 内部刷新端点（共用一个端点，ensure_today 幂等）；BACKEND_URL 缺失跳过、失败告警不抛栈（次日定时重试+惰性兜底双保险）；httpx trust_env=False 绕代理（与 LLM 客户端治本同款）；.env/.env.example 补 BACKEND_URL
- [x] **frontend**：主页统计卡与学习概览之间新增**「今日画像」区**（数据结构卡：掌握均值+昨日做题统计+薄弱知识点 chips 点击带 names 进刷题流；每日一题卡：题干截断+题型难度+「去答今天的题」直达练习面板 idList 单题，答过显示"今日已完成 ✓"）；接口失败/零数据安静降级不渲染（与横幅纪律一致）
- 验证：backend 新增 5 项回归（惰性幂等/快照口径含薄弱升序与昨日统计/实时作答核对/冷启动 null+纯随机退化/refresh 全学生）全量 87 过；ai 新增 3 项（cron 注册/BACKEND_URL 缺失跳过/HTTP 失败不抛栈）全量 191 过；vue-tsc 0 错误；014 临时库空库全链 upgrade→downgrade→upgrade 往返演练过（AGE 扩展需预装）后实库升 014；真实链路 E2E：新号 daily-e2e@test.com 冷启动惰性生成 ✓ → refresh 18 学生全 ok ✓ → 改日期模拟次日重新生成新题 ✓ → ai 任务函数手动触发回调 200 ✓ → 浏览器全链路（登录→主页画像卡渲染→点每日一题直达练习→答对入账→回主页"今日已完成 ✓"翻转+为你推荐同步换题）✓。已知边界：薄弱 Top5 与昨日统计为快照时点值（当日后续做题不回刷，次日刷新反映）；定时任务真实 4:00 触发未过夜验证（调度注册与回调链路已验证）
### 引导式问答（B 任务 /rag/chat/guided，2026-10-09 立项，5 阶段推进）
- [x] **阶段 0 简答评分失败=未提交（2026-10-09）**：`practice_service._score_qa` 失败重试一次，仍失败抛 `QAScoreUnavailableError` → `/practice/submit` 返回 503 明牌"AI 评分服务暂不可用"，**不落 0 分记录**（旧逻辑静默降级 0 分并照常落库，污染掌握度与错题账本——B错题统计文档记为数据质量债的治本）；评分 0 分是有效结果（答错）不触发失败语义。前端 Practice 提交 catch 按 503 状态明牌提示，答案保留输入框可直接重试。backend 新增 4 项回归（重试一次成功/两次失败上抛/0 分有效/提交零落库）全过（全量 86 项）、vue-tsc 0 错误；分支 fix/qa-score-explicit-failure
- [x] 阶段 1 提示粒度设计 **已落地（2026-10-09）**：决策记录 `docs/plans/智教慧学-引导式问答-提示粒度设计.md`——核心设计判断"**按题型分策略，不搞统一阶梯**"：交互协议统一（L1/L2/L3/unveil + 跳级累计 + 同级重述不放水）+ **五册策略书**（S1 模拟陪跑 / S2 对照走查——判断题 L2 给精确规则即设计本身 / S3 不变量与次序 / S4 方法迁移——小例迁移不碰本题数据 / S5 框架脚手架），各册给/禁/停笔点机械化定义（验收可判读不靠模型自觉）；附八族 L3 停笔点模板、接地策略（图谱节点→教材切片出处→自述明牌，open 卡点 L1 优先提起）、边界规则（判分后自动切讲解态/直索答案固定话术）、真实模型试测集 **19 道实题**（落到 question_id）与"不越级/不空洞/可推进"三判读标准；阶段 2 的 system prompt 以该文档为唯一内容依据
- [x] 阶段 2 ai 侧 `/rag/chat/guided` **已落地（2026-10-09）**：`app/agent/guided_playbooks.py`（五册策略书 system prompt + `classify_strategy` 服务端确定性策略判定——设计文档 §三 判定顺序的纯函数化，true_false 无条件 S2 等规则）+ `app/api/chat.py` 新端点（SSE meta 事件带 strategy/level/lecture；`level`/`unveil`/`repeat`/`judge_status` 判分态自动切讲解；**答案物理隔离**——reference_answer 仅讲解态入 prompt；级别 token 上限 160/320/640；两级失败语义：LLM 失败明牌 error 事件、检索失败安静降级）。回归 `test_guided_chat.py` 21 项全过（全量 203 过、存量 6 失败不变）。**真实模型试测完成**（19 题 × L1→L2→L3→unveil = 76 调用/轮，三轮 prompt 迭代：R1 34 flag→修复 options dict 归一/判断题无条件 S2/S3 表达式禁令→R2 16→R3 定向→最终实质泄露 0、组装等式消失、字母类 4 例人工判读全合规；试测脚本 `ai/scripts/test_guided_real_model.py` 入库，报告见 `docs/引导式问答-真实模型试测报告.md`）。已知边界：① 本机代理间歇 TLS 劫持致 ~20% 调用失败（环境问题，复跑渐进补齐）；② LLM 概率性偶发越级（203 一例，同题复测 3/3 过），上线由明牌+学生裁决兜底
- [x] 阶段 3 backend 网关 `/api/ai/chat/guided` **已落地（2026-10-09）**：`ai_gateway.py` 新路由（严格学生认证）——题目上下文一律以题库为准（客户端伪造的题干/题型/知识点/答案不采信，题不存在 404）；**判分状态服务端判定**（查 exercise_records 该生该题最新行：客观 do_isTrue / 主观 <6 分，客户端传值覆盖）；题库 options 的 json dict 归一 "A. xxx" 列表（试测发现形态）；**参考答案仅讲解态注入**（unveil 或已判分才随 payload 携带，级别提示物理不带）；画像/卡点注入同 quick/deep 口径（全部图谱范围 + 2 秒预算安静降级）。backend 新增 `test_guided_gateway.py` 8 项回归全过（全量 94 项）。**strictness 偏好的消费说明**：服务端不消费（引导是显式用户动作，不该被偏好劫持），偏好档作为阶段 4 前端"引导模式"开关默认值的来源（GET /api/preferences 已有）
- [x] 阶段 4 前端题目问答引导模式接入 **已落地（2026-10-09，浏览器真实链路 E2E 全通）**：`api/ai.ts` 新增 `sendGuidedHint`（SSE 解析 meta 事件/明牌 error 事件）；Practice.vue 题目问答面板新增引导行——开关默认读偏好 `strictness`（socratic=开，direct/未设置=关，冷启动纪律），开启后「提示 1/2/3」+「直接看讲解」chips（同级别再点=换角度重述），回复带策略徽标（「对照走查 · 提示 2/3」，SSE meta 解析）；**判分后自动切讲解态**（级别按钮隐藏 → 「看讲解」+ 明牌"已判分，进入讲解模式"）；换题重置提示阶梯。**浏览器真实链路 E2E 全通**（新代码三服务 + 测试号 guided-e2e2）：注册登录 → 刷题流进入 → 开启引导 → 提示 1（S2 判定正确、L1 不给答案）→ 跳级提示 3（累计规则行 + 四成分走查 + 教材出处 + 结论留给学生）→ 提交判分（横幅/统计/考点展开正常）→ 讲解态联动 → 看讲解（lecture 徽标 + 含答案完整讲解）→ 偏好改 socratic 后 reload 默认开启。planned.ts / README 已登记
- [x] **附带修复：刷题流卡"正在加载题目…"（巡检 P1 回归，浏览器 E2E 途中撞见）**：`v-if="loading"` 通用加载骨架是巡检第二批（5e46060）补的，但 flow 分支在 loadAll 中提前 return、从不设置 `loading=false`——**刷题流自那个提交起整条卡死在加载骨架**（巡检后 E2E 未跑 flow 故漏网）。修复：flow 分支入口显式 `loading.value = false`（flow 有独立 flowLoading 骨架）。E2E 实测题目正常加载、抽题/判分/统计全通

### 引导式问答五阶段全部收口（2026-10-09）
阶段 0（评分失败=未提交）/ 1（提示粒度设计记录）/ 2（ai 端点 + 真实模型试测）/ 3（backend 网关）/ 4（前端接入 + E2E）全部落地，详见上方各阶段条目与 `docs/plans/智教慧学-引导式问答-提示粒度设计.md`。剩余延伸（未排期）：卡点 Chat 页来源、Judge 复核层

### LLM 可信度 · Judge 复核层（2026-10-08 立项讨论，**只写文档未实施**）
- [ ] 设计记录见 `docs/plans/智教慧学-LLM可信度-Judge复核层设计评估.md`——结论：LLM-as-a-Judge 技术成熟但非创新点本身，对外叙事用"分层可信框架"；只落两个口：M3 卷题入库答案复核（分歧走 pending_confirm 人工确认）与 qa_score 简答评分复核（分歧超阈值不计掌握度）；对话逐条审查不做。实施优先级低于补题与 P1 巩固闭环

### 数据结构范围落地（优先）
- [x] **知识库资料域（2026-10-07，两期完成）**：`source_documents` 表（alembic 006）——合并上传自动存档笔记原文（重传刷新、失败降级），知识库页"我的资料"（清单/原版 markdown 预览/删除：删存档+删检索切片，图谱知识保留，E2E 验证通过）；**deep 指定资料问答**——对话页 deep 模式资料范围选择器，检索按资料收敛（metadata.source 过滤），出处标注切换（资料 章节路径），资料外问题明牌"未涉及"，默认模式零回归（真实模型 E2E 通过）。存量笔记无原文不补（诚实边界）
- [x] 清理代码中写死的 408/数据库表述（2026-10-04 完成：7 文件 9 处——chat.py quick+deep、orchestrator、stu_analysis、qa_score、question_analysis、learning_plan、read_document 示例词；实际范围比原记录多 3 处）
- [x] 题库/课程数据收敛为数据结构单科——**全部完成**：课程「数据结构」已建（kg_id 对齐基准图）。①首批 32 题（2026-10-05，`seed_questions_ch2_ch3.sql`，第 2/3 章重点）；②**其余章节 72 题补齐（2026-10-08，`local-run/seed_questions_remaining_chapters.sql`）**：第 1/4/5/6/7/8 章各 12 题（单选 6/多选 1/判断 2/填空 2/简答 1，难度 1~5），**增量幂等**（按题干去重只增不删，不动卷题入库），kg_node_name 严格挂接基准图节点、AGE 比对 0 未命中（102 个挂接节点）；E2E：题库总量 198（32 种子 + 72 新增 + 94 卷题），新增单选判分正确（答对 True/答错 False/首错保留语义正常），各章挂接节点均有题源
- [x] 数据结构基准图谱已建成（2026-10-05）：语料为原创 8 章教材讲义 `corpus/数据结构教材.md`（按严版章节体系），经 KG 流水线产出 **260 知识点节点 / 763 边 / 57 章节节点**，质量抽检通过（类型全在 6 类白名单、关系全落在词表、无垃圾节点）；LLM 抽取与跨章节同名合并会产生自环边破坏前端章节层级，已在 pipeline 写库前统一剔除（存量自环已清）；向量切片已补灌（2026-10-07：57 切片 → 219 子切片，`scripts/backfill_document_chunks.py`，document_chunks 列随 alembic 005 调整为 512 维，RAG 检索实测恢复可用）

### 个性化落地（按 docs/plans/智教慧学-个性化落地方案.md 的 P0→P1→P2 推进）
- [x] P0：回答深度自适应 **已全部落地并验收（2026-10-07）**——Agent 画像与 search_kg 标注（B，2026-10-05）+ quick/deep 画像注入（2026-10-06：严格认证 + 服务端画像 + system prompt 注入，2 秒预算失败安静降级）+ 提示词契约差异化（quick 直答契约 512 token 硬上限 / deep 讲义契约）。**真实模型双账号验收通过**：薄弱号（答错 2 题积累 0 掌握度）vs 对照号同题对比，quick 明牌"依据：掌握度为 0，从定义讲起"而对照号无个性化话术，deep/agent 讲义结构与薄弱适配正常，浏览器端到端明牌 + kg_hit 子图 + 工具面板全部渲染；冷启动降级（无记录账号）不穿帮。
- [x] P0：掌握度批量接口 **已落地（2026-10-05）**——`POST /api/learning/mastery/batch`（节点名列表→掌握度 0~1 + 做题次数；仅含有记录节点，"未学"与"0 分"靠是否在返回中区分）
- [x] B：批量掌握度契约补强（2026-10-05，本地分支）：强制学生登录，空名单返回空结果，零作答行不算已评估；新增 node_states 透出 UID/图 ID/答对次数/档位，沿用现有账本及染色阈值；自动化测试覆盖 SQL 隔离与接口，完整三服务联调待验证。
- [x] P0：图谱按掌握度染色 **已落地（2026-10-05）**——`GET /kg/graph/data?with_mastery=true` 按图绑定课程合入节点掌握度（知识点=直查值、章/节=层级平均，图未绑课程安静降级）；前端水球染色从"类型色"升级为"掌握档位色"（绿≥70%/黄 30~70%/红<30%/灰=未学），顶层章视图同样染色，图例新增档位说明（明牌），知识点层新增"只看薄弱"过滤器；前端 masteryMap 数据源从层级树接口切换为图数据合入（省一次全图拉取）
- [x] P1：卡点本 / SM-2 复习队列 / 错题共性 / 偏好设置 **后端已落地（2026-10-08，alembic 010 三表 + /api 新路由，三页接真实接口，见下节）**；~~加权抽题仍待做~~（2026-10-09 已落地，见下节）；~~错题共性的 LLM 误区归纳仍待做~~（2026-10-09 已落地，见"错题共性收尾"节）
- [x] P1：薄弱加权检索 **已落地（2026-10-09，方向三 3.2，P0/P1 至此全部收口）**——RAG Stage2 融合分叠加个人相关度：`fused = cosine × (1 + 图增益) × 个人因子`，切片实体命中读者画像时按最薄弱知识点前移（`1 + RAG_PERSONAL_ALPHA×(1−掌握度)`，默认 α=0.3 可配 0=关闭）、已掌握>0.8 恒乘 0.7 阻尼后移；画像与 search_kg 掌握度标注同源（deep 请求体 / agent reader_profile ContextVar 注入，ai 侧零新增 DB 查询）；α=0/无画像/无命中因子恒 1（冷启动纪律），无实体与 AGE 失败退化路径不叠加保持纯余弦。ai 新增 11 项回归（因子纯函数/画像展平跨图取最薄弱/未作答不虚构薄弱/融合排序/退化路径）+ test_chat_profile 2 项断言同步 reader_profile 透传；真实库三路冒烟：同问"哈希冲突的处理方法"，无画像 top5 全为 7.4 哈希表切片，薄弱画像（0.0）融合分 ×1.3 排序稳定，已掌握画像（0.95）哈希切片全部让位、其他章节素材上浮。已知边界：候选池高度集中于已掌握单一知识点时阻尼会显著改写 topN（进阶/变体素材上浮的机制本身，α 与阻尼可配）；检索个性化效果经由"答"间接兑现，明牌由既有画像注入话术承担
- [x] P2：方向五 学习计划结构化核销 **已落地（2026-10-09，落地方案方向五，P2 首项）**——计划从"一段文字"变为挂在图谱坐标上可核销的清单：**alembic 013** 两表（learning_plans / plan_items，计划项挂 kg_node_name 坐标 + 目标掌握度 + 建议动作，名字走掌握度账本出口不引入第二套归一化）；**生成链路**：ai 学习规划 Agent 输出 plan_items（提示词约束 node 只能取自知识图谱候选清单，服务端校验防臆造、current_mastery 以账本实际值覆盖、target 截 0.5~0.9、上限 5 条）→ backend ai_gateway 在 ai 成功后落库（每学科一份 active、旧 active 转 superseded 可追溯，失败明牌 plan_persisted.saved=false 不影响文本展示），并把上期未完成知识点注入下期规划输入（连续性）；**做题自动核销**：practice 判分钩子在掌握度更新后调 PlanService.check_and_complete（live=kg_degree/5 ≥ target → done，失败安静降级，两调用点在响应序列化之后防 MissingGreenlet）；新路由 `GET /api/learning/plans/current`（进度+live 掌握度）与 `DELETE /api/learning/plans/items/{id}`（条目可增删，严格认证）；**前端**：学习计划页重构（计划项卡片+掌握度进度条带目标刻度+"去练一组"直进刷题流+移除确认，讲义文字部分随 plan_detail 保留）+ 仪表盘新增"计划完成"统计卡（X/Y，无计划诚实显示 --，统计卡网格改自适应列）。E2E：backend 新增 7 项回归（落库 supersede/live join/阈值核销/越权拒绝/作用域隔离/pending 去重）、ai 新增 5 项（节点校验防臆造/截断上限/候选与 pending 文本）全过（backend 全量 82 项、ai 182 过存量 6 失败不变）；013 迁移空库全链+downgrade+dump 还原演练通过，db_dump 重导（高冲突文件已在 PR 说明）；vue-tsc 0 错误。已知边界：浏览器端计划页与仪表盘卡人工点验待做（链路 API 级验证）；核销只由做题触发（掌握度唯一变化源，口径一致）

### 加权抽题——仪表盘"随机新题"改"为你推荐"（2026-10-09 已落地，P1 全部收尾）
- [x] `get_random_new_question` 按掌握度薄弱加权（个性化落地方案 4.1）：`weight = (1 − kg_degree/5) × abs(random())` 取最大——薄弱知识点关联的未做题优先；**abs 跨库一致**（PostgreSQL random() 恒 [0,1) 但 SQLite 是有符号整数，取绝对值让"权重 0 的已满掌握节点恒排最后"在两库语义一致）；无掌握度记录的节点（含未挂接题）按中值 0.5 参与，学生零记录时退化为纯随机（冷启动纪律）；"未做过的题"过滤口径不变。接口路径与契约零变化，纯实现替换
- [x] 前端 Dashboard 文案明牌：`【最新】`改`【为你推荐】`，跳转练习按钮 title 说明"按你的掌握度推荐——薄弱知识点的题优先"
- E2E：真实 PostgreSQL 直连冒烟 PASS（掌握度记录最多的账号抽 40 次全部命中薄弱节点题、已掌握节点题 0 次）；backend 新增 4 项回归（薄弱统计优先/冷启动随机退化/未挂接与无记录节点中值参与+已满掌握挤出/已做剔除）全过，存量 6 失败不变；vue-tsc 0 错误
- [x] deep 对话检索增强 **已落地（2026-10-07）**：deep 端点回答前经三阶段 RAG 自动检索教材切片（top3，8 秒预算失败安静降级为无引用讲义），注入 system prompt「教材参考」段并要求句末标注（教材 章节路径）；新增 `RagPipeline.retrieve()` 结构化接口（与 run() 同管道不做展示格式化）；~~前置：补灌向量切片~~（2026-10-07 已完成）。浏览器 E2E：哈希冲突问题返回完整讲义 + 六处教材出处标注 + 画像明牌。形成 quick 直答 / deep 带出处讲义 / agent 多步工具的能力阶梯。
- [x] B：错题客观汇总后端已实现（本地分支）：GET /api/mistakes/patterns 按登录学生、课程/图谱/知识点汇总当前不同错题数、题型分布、记录创建时间；重复行取最新 ID，重做答对不算当前错题。2026-10-06 重跑22项回归通过；独立 PostgreSQL 库及8008代理 HTTP 验收通过（双账号隔离、错答→改对、名单语义）。**前端错题共性页已接入（2026-10-07）**：demo 替换为真实接口，统计口径改为"当前错几道"（不作答次数/不显示趋势），补空态与接口错误提示（401 由请求层跳登录），"再练一组"以禁用+待接入标示；浏览器 E2E 以薄弱号（2 道当前错题）验证。具体误区归纳（LLM）仍待做。
- [x] B：非LLM独立库联调脚本入库（2026-10-06）：`backend/tests/integration_learning_http.py`，显式确认隔离库后运行；只使用原创测试题和新验收账号。运行说明/边界见 `B非LLM联调验收.md`；代理通过不代表页面闭环，AGE/Redis/迁移/真实模型未验收。
- [x] B：画像隔离与查询准备超时修复（2026-10-06）：掌握度记录kg_id必须与选中图一致，旧图/无图身份记录不注入；图谱解析和画像共用2秒预算，画像失败保留图范围降级，图范围失败503/图不存在404，不转发为空名单全库检索。23项回归通过；联调后端已重启，8006/8008真实HTTP含失效图404检查通过，未调用模型。
- [x] 图谱探索增强：知识点关联子图 **已落地（2026-10-05）**——双击知识点弹出以它为中心的 1-hop 邻域子图（`GET /kg/graph/neighbors`，含邻居间内部边，邻居超 40 按全图度数择优），复用 KG2D 组件与掌握度档位染色，Esc/按钮关闭；解决"知识点无法像章节一样钻取"的导航断点（层级到知识点为止，关联靠邻域图表达）
- [x] 前置：改善项 1（图谱追加合并）**已落地（2026-10-05）**——`POST /kg/merge/upload` → 抽取 → 差集预览（pending_confirm）→ 确认后 MERGE upsert 落库（同名节点描述融合追加、同名同关系边跳过），前端"知识库→笔记合并"页接通。**向量挂载兜底已实装**（bge-small-zh）：笔记自带章节树与基准章节不同名时，浮动章节根按语义相似度挂到最相似基准章节（阈值 0.45，实测 0.65/0.73/0.81 级别命中正确章节），服务不可用或低于阈值回退基准根章节。**合并内容切片补灌已接通（2026-10-07）**：确认合并后笔记切片自动写 pgvector（挂基准图 kg_graph_id，实体标注按"节点名出现在切片文本"恢复），合并内容进入 RAG 检索域——deep 问答可引用笔记出处；同来源幂等跳过、失败安静降级不回滚合并——**并实测发现 RAG 图融合乘性惩罚会把笔记切片压沉底，已改增益式（RAG_FUSION_ALPHA，详见 CHANGELOG Fixed），复验笔记切片余弦第一名正常召回**。**合并描述 LLM 融合摘要已接（2026-10-07）**：会触发截断的合并候选先由 LLM 融合为摘要再落库，失败/未命中/开关关闭回退纯追加（KG_MERGE_SUMMARY_* 可配）。**别名归并前半已接（2026-10-07，改善项 6）**：基准节点挂 aliases 属性（JSON），合并预览对将新建节点做 BGE 向量疑似同义建议（阈值 0.70，只建议不自动合并防同名错融），预览勾选并入并确认后落库到规范节点并回写别名，此后同名变体自动并入；别名解析走 normalize_name（红线 6），用户裁决优先于自动命中；真实链路 E2E 通过（预览建议命中 B-树→B树、裁决回写 n.aliases、无残留节点）。**附带修复：backend 网关 _proxy 请求体改为原样字节透传**（原实现 JSON 解析失败静默丢 body）。未做：构建期自动实体对齐、基于别名的存量掌握度迁移（改善项 7）

### 期末急救（试卷解析与复习路径，2026-10-07 立项，M1+M2+M3 已落地）

设计记录见 `docs/plans/智教慧学-期末急救-试卷解析与复习路径.md`（原始框架、评估结论、关键设计判断：**试卷不建图只挂接基准图**、**路径=规则引擎为主 LLM 包装**、**练复用现有练习闭环**）。

- [x] 试卷纳入资料域 **已落地（2026-10-08）**：上传试卷同步存档原文（source_documents，资料下拉可见）+ 解析全文经 Redis 中转落 exam_papers.paper_text 列（alembic 009）→ 确认落定时切片进检索域（**source_type='exam'** 标记；RAG `_vector_search` 新增 exclude_exam 通道——默认"教材参考"检索排除试卷切片，仅 deep 指定该卷时检索，保持教材域纯净）。E2E：全文 14130 字符落列 → confirm 切 8 片入库 → deep 指定 sample_A 卷正确引用卷内题目并标注（资料 …）、资料未涉及诚实说未涉及 → 默认 deep 同款问题引用 2 处全为（教材 …）零试卷引用。删试卷联动清存档与切片（尽力而为）；confirm 同步切片失败安静降级（重传触发）
- [x] M1 单卷解析 **已落地（2026-10-07）**：`POST /api/exam/papers` 上传（PDF/MD/TXT，PDF 走 OCR 本地 pipeline）→ ai `exam_pipeline` LLM 结构化拆题（复用 KG_MODEL_* 档，整卷单次调用，题型映射题库五码）→ 知识点挂接（normalize_name → AGE 精确/子串 → BGE 语义降级，置信度 exact 0.98/子串 0.80/语义=余弦，`RESCUE_LINK_MIN_CONFIDENCE=0.5` 以下置空进人工确认）→ 轮询回写 exam_questions（pending_confirm）→ 前端逐题核对/节点搜索改挂（manual 满置信）→ 确认落定回写题数与总分。**试卷不建图不写 AGE**（考核证据非知识本体，红线 6 挂接纪律）；alembic 007（exam_papers/exam_questions），全部接口严格学生认证
- [x] M2 聚合 + 路径 **已落地（2026-10-07）**：`GET /api/exam/overview` 多卷聚合 → ROI = 考频×分值权×(1−掌握度) 纯规则可复算，TopN=15；掌握度按卷子绑定课程查账本（无作答记录按 0 计且 mastery_known=False 明牌）；卷数 <3 橙条样本警示；`POST /api/exam/advice` LLM 建议文案（手动生成、失败回退排序不受影响）；"去练一组"复用 practice/questions 已有的 kg_node_name 过滤（路径页不展示 ROI 公式标题，2026-10-07 按反馈移除）
- [x] M3 卷题入库可练 **已落地（2026-10-07）**：`POST /api/exam/papers/{id}/ingest`——已挂接题目写入题库 questions（新列 source_paper_id 来源标记，alembic 008），卷面无答案的题经 ai `/exam/answers` 批量生成参考答案（每题一次调用并发 4，格式对齐判分口径：单选/多选只输出字母、判断 true/false、填空英文逗号分空、简答要点式）；入库题型码对齐判分服务白名单（fill_blank→Fill_blanks，否则提交直接 ValueError）、难度按题型默认档。**幂等可重试**：同卷同题干跳过，代理抖动导致答案生成失败的题再点一次渐进补齐（实测 23+3）。入库题完全走现有做题闭环——判分/掌握度/错题统计自动生效（E2E：答对入库单选 → do_isTrue=True → 单链表掌握度落账）；删试卷不级联删已入库题。答案正确性抽查 10/10（LLM 生成的单选/判断答案）。已知边界：答案为 LLM 生成存在幻觉风险（设计文档 R4，用户已接受）；本机代理间歇 TLS 劫持会跳过部分题，重试入库可补齐
- E2E（2026-10-07 真实链路全通）：两份原创仿真卷（test-docs/exam_rescue_sample_A/B.md）各拆 28 题、题型映射全对、56 题全部自动挂接（精确/语义/子串三级，含章节节点 substring 命中留给人工确认的场景）；两卷统计精确 100 分；做题答对循环队列 → 掌握度落账 → 该点 ROI 归 0 挤出 TopN；LLM 建议文案生成正常；浏览器三面板（上传/确认统计/复习路径）渲染与交互全通过；backend 回归 36 项、ai 新增 14 项、vue-tsc 0 错误


### 基础设施
- [x] 建 GitHub 远程仓库并推送 main：**alyyyyy2094/zhihuijiaoxue**（私有；本机 git 已配置 github.com 专用代理 `http.https://github.com/.proxy=127.0.0.1:7892`，代理换端口需同步更新；gh CLI 已登录；代理 HTTP/2 隧道下 git push 报 TLS unexpected eof 时追加 `-c http.version=HTTP/1.1` 可稳定推送）
- [x] **learning_plan 死维度剥离（2026-10-09）**：teacher_opinion 移除（ai learning_plan_agent / learning_plan_db + 前端 learningPlan.ts / LearningPlan.vue 共 4 文件），三维等权各 1/3，规划输出去 teacher_notes 字段；三维全齐才规划（≤2 维拒绝）——与剥离前实际行为一致（彼时教师维恒缺，可用维度上限本就是 3）
- [x] **节点稳定 UID 引入（2026-10-05，改善项 6/7 地基）**：AGE 节点 `n.uid`（uuid4，首次入图生成，合并以基准图为准）→ 全部查询接口透出 → `questions`/`student_knowledge_mastery` 加 `kg_node_uid` 双写列（alembic 004，名字仍是现行主键）；存量已回填（AGE 318 节点 + 32 题）；名字挂接纪律入 AGENTS.md 红线 6，决策记录见 docs/plans/智教慧学-图谱决策-节点稳定UID与名字挂接纪律.md
- [x] **alembic 012 drop 教师端遗留表 + 重导 db_dump（2026-10-09）**：实际 drop 六表——teachers/classes/teacher_class/teacher_course 之外连带 interaction_messages/interaction_answers（互动专区同属教师端遗留、外键引用 teachers，不删无法清干净）与 students.class_id 死列（e009 遗留、外键指向 classes、ORM 从未映射）；数据仅 teachers 1 行测试残留其余全空，零数据损失；**db_dump.sql 已重导为 012 实库真实状态**（2.1MB：198 题 / 227 切片 / 基准图 / 测试账号），旧 dump"图谱已清空废弃勿还原"警告解除；空库全链 001→012、downgrade 回滚、dump 还原进临时库三项演练全过
- [x] 邀请协作者（GitHub 仓库页 Settings → Collaborators）——已加入，开发按多人协作纪律执行
- [x] **部署 BGE 嵌入服务（2026-10-05 完成，轻量方案）**：自建轻量容器（`local-run/bge_service/`，CPU 推理），compose 服务 `bge-embed`(:8010, OpenAI 兼容 /v1/embeddings)，模型 **bge-small-zh-v1.5**（512 维，仅 95MB，本地文件挂载离线可用）；客户端模型名/维度已配置化（BGE_M3_MODEL_NAME / BGE_M3_DIM）。Reranker 已砍（RAG 第三阶段自动降级，客户端保留待未来重启）；模型主文件下载易断，推荐 `curl -C -` 断点续传（见部署指南 2.1 节）。向量挂载阈值按新模型实测校准为 0.45（相关 0.53~0.73 / 无关 0.38~0.41）
- [x] **OCR(MinerU) 本地 pipeline 解析落地（2026-10-07）**：`OCR_BACKEND` 配置化（pipeline=本地 CPU，默认；vlm-http-client=外部 VLM）。补装 `mineru[core]~=3.4.0`（venv 原为残缺空壳；**4.x 删除 mineru.cli.common，requirements 已钉 3.x**，fastapi 被 gradio 拖高已钉回 0.115）；两个 Windows 坑已修：中文仓库路径下 fasttext 模型打不开（资源复制到 %TEMP% 并重定向）、pipeline 输出目录探测补 `auto` 层。E2E：测试 PDF → markdown 逐字正确。**已知隐患**：试卷含图片时裁剪图写入中文路径可能失败（cv2.imwrite 限制），文本提取不受影响，待真实试卷验证；数据结构试卷的图形题本身仍会丢图

## 界面先行、后端待接入

~~卡点本（StuckBook）、今日复习 SM-2（ReviewQueue）、偏好设置（Preferences）~~（2026-10-08 全部接真实接口，见上节）。当前无待接入页面；接口契约见 `frontend/src/api/planned.ts`（仅剩 stuck distill 为 planned）。

### 前端收敛（2026-10-08，用户反馈三点：冗余文案/配色突兀/问答框位置）
- [x] **删解释性文案**：填空"按空判分每空 X 分"、OCR"可再手动修改（首次 10~40 秒）"、复习页"评分口径：忘了=…EF 下限 1.3"、题库页"点击任意一题进入练习——…"、路径页"按章汇总…点章头展开细看"与底部脚注、判定横幅"详情见下方/6 分及格"——交互自明的口径文字全部移除（样本不足橙条等功能性警示保留）
- [x] **配色收敛（治本）**：EP 的 `--el-color-success/warning/info/error` 此前从未映射到 aly 令牌，success 蓝绿/warning 黄/info 灰蓝与品牌粉冲突——aly.scss 深浅两主题补全四组功能色映射（success=aly 绿、warning=aly 橙、info=中性灰、error=aly 红）；**dark 块选择器改 `html.dark:root`**（0,2,0）压过 EP dark css-vars 的 html.dark（0,1,1）——EP 样式表加载在后，平级特异性会被默认色反覆盖；难度徽标 warning 黄改 info 中性；做题页 title-blue/title-green 死类清理（标题统一 text-primary）
- [x] **问答输入框移底部**：从 AI 面板顶部移到面板底部（聊天式惯例）——滚动区放会话流与分析内容，输入行固定底部
- E2E：功能色 computed 值确认为 aly 系（success #45d09e / warning #d8664d / info #9aa0a8 / error #ff4155）、各文案移除生效、输入框底部定位 ✓、截图视觉确认配色统一无突兀蓝黄；vue-tsc 0 错误

### 做题页三项体验改进（2026-10-08，用户反馈三点）
- [x] **① 左栏动态占比**：答题区/答案区从固定 1:1 改为动态——未提交 7:3（答题为主），提交后 3:6.5（答案解释为主），section-container 绑定 question-focus/answer-focus class
- [x] **② 砍「同类型题型列举」面板**：与刷题流"相似题"功能完全重复（同知识点其他题，入口三连击路径冗长）——移除右下角面板及 state/函数/样式，AI 分析独占右栏（内容长不再被压缩）；相似题入口保留刷题流动作条
- [x] **③ 题目问答**：AI 面板顶部新增"问这道题"输入框——**提交前后都可用**（不懂就问，不必先硬答），走 quick SSE 流式（复用现有三模式基建），上下文自动带题干/选项/已提交作答，每题独立会话（换题清空），流式光标渲染。placeholder 随提交状态切换
- **附带修复：ai 服务 LLM 客户端被系统代理 TLS 劫持**（STATUS 已知问题 11 的治本）——`ai/app/engines/llm/client.py` 两处 httpx.AsyncClient 加 `trust_env=False`（与 backend 2026-10-05 绕代理同款），quick/deep/agent/qa_score 全部 LLM 出站请求不再走系统代理，实测 deepseek 恢复正常返回；原"退避重试"仍保留兜底
- E2E：动态占比 class 切换 ✓、同类面板消失 ✓、问答框渲染与 placeholder 切换 ✓、quick SSE API 级真实 LLM 返回 ✓（修复后）；backend 回归 40 项、ai 导入冒烟、vue-tsc 0 错误。已知边界：IAB 自动化对页面输入派发持续失灵（问答端到端人工点验），后端链路已 API 级验证

### 简答题拍照作答——OCR 转文字（2026-10-08）
- [x] 练习页简答题答题区新增「📷 拍照上传答案 / 从相册选图」：图片走既有 `/api/ocr/tasks`（MinerU 本地 pipeline，公式/表格关提速）→ 轮询终态（2s 间隔 120s 超时）→ jszip 解压结果 ZIP 取首个 .md → 识别文字自动填入答题区（可手动修改后提交，判分/掌握度/复习入队走既有闭环）。`ocr.ts` 新增 `waitOcrTaskDone / fetchOcrResultText / ocrImageToText` 组合封装 + jszip 依赖，零后端改动。E2E：合成手写答案图 API 级 OCR 识别逐字正确（低分辨率合成图会漏检，真实拍照无碍）、简答题页按钮/提示渲染与手动输入提交正常；backend 回归 40 项、vue-tsc 0 错误。边界：IAB 自动化无法注入文件选择（真实浏览器人工点验）；公式/图形手写效果取决于 MinerU。**附带修复 P1 引入的重复错答 400**：SM-2 入队钩子唯一约束冲突回滚使 ExerciseRecord 过期致响应序列化 MissingGreenlet——两处调用点后移到响应序列化之后（Q30 复现→修复→复验通过）

### P1 巩固闭环后端（2026-10-08 已落地：卡点本 / SM-2 复习队列 / 偏好设置）
alembic 010 三表（stuck_points / review_items / user_preferences，均行级隔离）+ `app/api/consolidation.py` 新路由组（全部严格学生认证）+ `consolidation_service.py`（三服务合一）。前端三页接真实接口，侧边栏"今日复习/卡点本/偏好设置"摘掉待接入橙点，planned.ts 状态翻 live（仅剩 stuck distill 为 planned）。**卡点本**：GET/POST/PUT/DELETE /api/stuck-points + `/{id}/redo`（返回该知识点题目 idList，前端带进练习面板顺序切换）；未挂接知识点归"未挂接"兜底组。**SM-2**：`/review/due`（到期清单附题干）+ `/forecast`（7 天前瞻）+ `/{id}/grade`（忘了=重置明天 EF−0.20 / 费劲=微增 EF−0.15 / 顺利=进阶 1→6→×EF，EF∈[1.3,2.8]）+ DELETE；**入队钩子**接在 practice_service 判分后（错题/主观题 <6 分立即到期，做对不提前调度；唯一约束 upsert，失败安静降级不阻断做题）。**偏好**：GET/PUT /api/preferences（GET 未设置不落库返回默认档；风格 neutral/example/exam、严格度 direct/socratic、个性化总开关）。E2E：后端 API 冒烟全流程（偏好 GET/PUT、错题→自动入队→due 可见→good 评分 reps=1 间隔 1 天 EF 2.52→forecast 明日+1、卡点建/查/redo/解决/删除）+ 浏览器三页渲染与"顺利"评分按钮实时联动（到期 2→1、前瞻当日减明日增）全通；backend 回归 40 项、vue-tsc 0 错误。已知边界：入队 upsert 依赖唯一约束冲突回退（并发窗口内可能双插失败重试）；「错题共性再练一组」仍标待接入（等 LLM 误区归纳一起接）。

### 错题共性收尾——LLM 误区归纳 + 再练一组解禁（2026-10-09 已落地）
- [x] **AI 误区归纳**：`POST /api/mistakes/insight`（严格学生认证）——`MistakeService.wrong_details` 按 patterns 同口径（每题取最新作答行、当前错）查错题明细（题干/学生答案/标准答案，外连接防历史缺题静默丢失，上限 40 道各截断 200 字符、truncated 明牌）→ ai `mistake_insight_agent`（`POST /analysis/mistake_insight`，单次 LLM 调用）按知识点归纳共性理解偏差（mistake ≤80 字聚焦理解偏差非表面错误）+ 具体补救动作（suggestion ≤60 字），证据不足的知识点不硬凑、node_name 与输入一致、去重、上限 12 条、解析三级容错。**软证据纪律**：手动触发、只产出展示层文本，不落库不进掌握度账本，失败降级空归纳（客观统计不受影响），条目内明牌"AI 归纳·仅供参考"。前端 MistakePatterns 接「AI 归纳误区」按钮（重新归纳/归纳中态），归纳块内嵌对应知识点条目下方；客观统计刷新后旧归纳过期清空
- [x] **「再练一组」解禁**：不新增接口——复用刷题流通道（`?mode=flow&module=<course_id>&names=<知识点>`，未做优先+错题重现口径天然偏向错题，与"重练本章"同款）；未关联知识点条目保持禁用并明牌无抽题范围；planned.ts 删除 planned 的 patterns/practice 条目
- E2E：真实模型冒烟 PASS（循环队列两道共性题归纳出"队空/队满混淆+牺牲空位语义"、孤立二叉树题归纳出"高度与节点数对数关系"误区，建议具体可执行）；ai 新增 11 项、backend 新增 7 项回归（明细口径含重做改对剔除/外连接缺题防御/limit 截断标记；网关登录契约/course_id 校验/无错题跳过 LLM/转发明细/失败降级）全过，存量 6 失败不变；vue-tsc 0 错误。附带：Mimosa 将 SQLAlchemy ORM 参数化查询误报 SQL 注入拦截了一次直写（db.execute 形态），已改 db.scalars 等价两步查询（安全性不变）。已知边界：浏览器端按钮人工点验待做（链路 API 级验证）

### 卡点提炼——题目问答来源 + 确认制（2026-10-09 已落地）
- [x] **来源对齐（决策记录 `docs/plans/智教慧学-卡点提炼-题目对话确认制.md`）**：卡点来源定为做题页"题目问答"（上下文自带题干/知识点挂接/判分状态，换题即会话边界）；Chat 页三模式对话暂不做；简答题 AI 评语来源（source='review'）按用户决定砍掉（AI 主观生成不可靠）
- [x] **提炼链路已落地**：换题时（prevQuestion/nextQuestion 入口，resetAnswer 清空会话前）抓问答会话快照 → `POST /api/ai/analysis/stuck_extract`（backend 严格认证，按登录身份查该知识点 open 卡点注入 existing_points 防重复、覆盖客户端伪造值）→ ai `stuck_extract_agent` 单次 LLM 调用产出候选（判入：直接困惑/概念混淆/错题后基础追问/同疑追问≥2 次；排除：延伸好奇/操作请求/已讲明白/空泛感受；上限 2 条，description ≤50 字提炼 + evidence 原文摘录）→ 前端右下角候选卡（StuckCandidateCard）→ **用户点「记入」才落库**（POST /stuck-points，source='chat'），忽略即丢弃；提炼失败/无困惑安静降级不出卡；连续切题旧候选作废（序号 guard）。零新表零迁移
- E2E：真实模型冒烟 PASS（错题追问出 2 条高质量候选、答对后延伸好奇排除为空、已有相似卡点防重复生效）；ai 新增 12 项回归、backend 新增 5 项回归（登录契约/已有卡点服务端注入覆盖伪造/无知识点跳库查询/DB 失败仍提炼/ai 失败降级空候选）全过，存量 6 失败不变；vue-tsc 0 错误。已知边界：离开练习页（路由离开）不提炼只做换题触发（跨页浮层复杂度不成比例，主场景"答一题→下一题"已覆盖）；浏览器端候选卡人工点验待做（链路为 API 级验证）

### 分类题库（2026-10-08 已落地；同日按反馈改版为模块入口式）
练习页"分类题库" tab（BrowsePanel，**不再做筛选式面板**）：**第一层模块入口**——"章节模块"卡按**章级粒度**（基准图顶层是"数据结构"根章，自动展开为其子章：第1章绪论…第8章排序 + 合并笔记章各自成卡，题目按子章整棵知识点子树递归归属；**归属为并集语义**——多章"包含"同一共享知识点（如"广度优先搜索"同挂第3章综合应用与第6章图）时，题在多个章模块出现，图里本就是多引用、单归属会把题藏错地方，实测各章 15/24/27/7/27/12/18/15+结语15+笔记4/2+未挂接5 全量覆盖不藏题）；"试卷模块"每张已确认卷一张卡（**未入库置灰明牌"先到急救页入库可练"**）；未挂接到任何章的题归"未挂接知识点"兜底卡。**第二层模块题目列表**（题号/题型/难度/考点/三态徽标，`GET /practice/question-status`），点任意一题带整模块 idList 进练习面板（上一题/下一题在模块内顺序切换）；卡上「随机刷」直接进刷题流（章节按知识点集合、试卷按 source_paper_id 后端过滤）。数据链路：题目全量拉取本地归组 + parseHierarchy；KeepAlive onActivated 回 tab 静默刷新。E2E：章级模块卡渲染→第2章列表恰 24 道链表题→点题进面板→试卷模块随机刷 paper=8 抽题不出卷，全通。

### 刷题流（2026-10-08 已落地，练习交互升级）
练习 tab 课程卡升级三态统计卡（未做/做对/错题，`question-status` 汇总）+「开始刷题」入口；Practice 面板新增 flow 模式（`?mode=flow&module=1&names=知识点列表` 或 `&paper=试卷ID` 按来源卷过滤；题头明牌范围标签〔章节模块/试卷模块/全课程〕）：**抽题口径 = 未做过优先 + 做错可重现 + 排除已做对**（`GET /practice/next-question`，随机池 Python 组装，附 stats 三态计数）；**考点默认折叠**（防剧透）——提交判分后自动展开并可点击切换；答题后动作条两去向：「下一题（随机未做/错题，排除当前题）」「相似题（同知识点随机一道，没有则提示）」；范围刷完显示三态汇总与引导（换模块/分类题库）。E2E：统计卡 124/2/0 正确 → 抽题未做池 → 提交后考点自动展开+stats 刷新（123/0/3）→ 相似题切同考点另一题 → 下一题抽新题考点重新折叠 → 试卷模块 paper=8 抽题不出卷，全通。已知边界：Mimosa 提示 random.choice 非密码学随机（抽题场景无安全要求，接受）。

### 做题/急救界面体验完善（2026-10-08，feature/practice-rescue-ux）
- **提交即时判定横幅**：提交后答题区顶部显示 ✓回答正确 / ✗回答错误 / AI 评分 N/10（简答/部分分），配合 toast 与"答案与解释"区；判定取自提交接口返回的 do_isTrue/do_score，零新增接口
- **题型/难度徽标**进题头（作答前可见，不影响考点防剧透）；**填空题按空作答**（空数按标准答案英文逗号推得，每空分值明牌，提交按空逗号拼接对齐判分口径，覆盖 fill_blank/Fill_blanks 两码）
- **刷题流按钮收敛**：题头只留"退出刷题"（去掉与动作条重复的"下一题"）；提交前可「跳过此题」（不算作答直接抽下一题）
- **「举一反三」从死功能接真数据**：拉同知识点其他题列表（纯前端组装 fetchQuestions），点"去练习"原地切题
- **练习首页去占位卡**：只渲染真实课程卡（原"学科1~4/作业与考试/专项练习"占位与"待接入"徽标移除），无课程给空态
- **「去练一组」跳转断裂修复**：复习路径页跳 `/student/practice?kg_node_name=…`，PracticeHome onMounted 检测该参数后 router.replace 转发进刷题流（module=首课程，names=该知识点）；Practice 面板知识点参数名统一为 kg_node_name（保留 kgNodeName 兼容）
- **急救页流程化**：三 tab 改步骤标签「① 上传试卷 / ② 确认挂接 / ③ 复习路径」+ 流程提示行；试卷清单/复习路径空态给「去上传」按钮（面板事件切 tab）；确认落定后出现「去复习路径」引导条（可稍后）
- **修复：prefers-reduced-motion 下路由切换挂起**（浏览器 E2E 发现）：路由 Transition `mode="out-in"` 依赖 transitionend，reduced-motion 媒体查询把过渡置 none 后离开回调永不触发，出现"URL 已变、页面不切换"——显式 `:duration` 兜底修复
- E2E（真实链路，测试号 ux-e2e）：判定横幅+考点自动展开+三态统计刷新（9→8/1）→ 举一反三 8 道真实 BST 题 → 填空分空渲染（第1空+每空10分提示）→ 急救 ①②③ 步骤标签与复习路径渲染 → 去练一组转发进 flow（URL/视图确认）；vue-tsc 0 错误。已知边界：IAB 自动化环境对侧栏链接点击派发不生效（元素可达、无遮挡、真实浏览器不受影响），侧栏导航未在自动化中点验

### 急救统计章节级下钻（2026-10-08，用户反馈"知识点粒度太小，应从章节开始"）
- [x] **复习路径改"章 → 知识点"两级**：知识点按基准图章节归属归章（parseHierarchy 子章子树递归、并集语义，与题库/错题页同口径），章头聚合统计（知识点数/题数/总分/掌握度均值+未做题点数明牌/ROI 合计）按 ROI 合计降序、前 3 章默认展开、点章头折叠；章头「重练本章」带该章进路径的知识点集合进刷题流；知识点行保留原 rank 与单点 ROI（排序口径不变，纯展示分组）。无章节树安静降级为单组平铺；未挂接知识点兜底组
- [x] **单卷考点分布改按章分组**：PaperListPanel 打开详情时按该卷绑定图拉章节树（按图缓存），章内知识点条形按分值降序、章按总分降序、未挂接兜底；无章节树降级单组
- [x] RescueCenter 支持 `?tab=upload|papers|path` 深链（与练习页 ?tab= 一致）
- E2E（真实链路）：复习路径深链直达 → 章按 ROI 合计降序（第7章0.71→第5章0.63→…）→ 前3章默认展开 ✓ → 章头聚合统计与"重练本章"渲染 ✓ → "平衡二叉树"并集同现第5/7章 ✓ → 第3章"掌握度均值 0%（1 点未做题按 0）"与测试号做题账本吻合 ✓；单卷统计因 IAB 自动化点击持续受阻未点验（与复习路径共用同一归组逻辑，vue-tsc 0 错误，待手动确认）。附带发现：Vite 对部分文件修改偶发不推 HMR（touch 后恢复），仅开发环境影响

### 错题记录章节级分组（2026-10-08，用户反馈"学科粒度太大"）
- [x] RecordsPanel 重写：分组从"学科→平铺"改为**按章分组**（基准图 parseHierarchy 子章整棵子树递归归属，与分类题库同口径同并集语义——共享知识点多章同现不藏题，未挂接落兜底组）；左栏**章节过滤卡**（章名+当前错题数，单科平台不保留学科层）；组头带**「重练本章」**直进刷题流（names 范围，未做优先+错题重现）；错题行**双击重做改为单击+明示"重做 →"**；搜索升级为实时过滤（题干/知识点/章名）。PracticeHome 新增 `?tab=` 深链支持（practice/browse/records，便于外部直达与测试）。零后端改动零新接口。E2E（真实链路）：两道错题（链表/循环队列）正确归入第2/3章、链表并集同现第5章、搜索"循环队列"只剩第3章、清空恢复全组、左栏点选过滤生效，布局截图确认无重叠；vue-tsc 0 错误。边界：章节树拉取失败安静降级为不分组的单列表（记录不丢）；"未挂接"组无重练按钮（无知识点范围）

### 图谱可视化降噪与全图总览（2026-10-09，用户反馈"看着乱、抓不住重点"）
- [x] **诊断（KG2D 代码实读）**：① 力导向无聚簇——260+ 节点/763 边全局互斥，章节归属在空间上不可见（毛线球的根）；② 标签全开且 `hideOverlap:false`——名字互相叠压；③ 全部边经自绘 SVG 层渲染且统一带 blur 光晕——画布整体发糊，骨架边与引用边无视觉分级。另勘误：探索页本是逐层钻取（顶层→章→知识点），从无一屏 300 节点的视图，"乱"集中在知识点层；"课程全貌"反而一直没有视图
- [x] **第一批降噪**：**标签分级**——大图（>30 节点）只给枢纽（度数前 10%）/薄弱（有记录 <0.3）/搜索焦点常显名字，其余 hover 才出（ECharts emphasis formatter 兜底 + 水球名字 DOM 直切，布局停帧下也生效），"标签"开关回到"全部名字"语义；`labelLayout.hideOverlap:true`。**边分级**——"包含"=章节树骨架（灰 1.2 细线、透明度 0.14）、依赖/前提=语义边（2.0/0.34）、其余引用边（1.5/0.22）；全局 glow 撤除（原 763 条 blur 光晕是"发糊"主因），仅 hover 邻域点亮（邻接边 glow 0.3+加粗提亮，非邻接压暗到四成）——focus+context
- [x] **第二批结构化**：**全图总览模式**——工具栏新增"全图总览"，整图按"包含"树分岛（唯一根章时其子章各成一簇 + 未挂接兜底簇），网格摆簇 + 簇内黄角度螺旋（度数降序、枢纽靠中心）确定性布局（`computeClusterLayout`，`layout:'none'` 替代力导向；<12 节点自动回退力导）；总览中双击章退出总览进入该章层级钻取。**聚焦重点默认视图**——总览默认只显示骨架章 ∪ 枢纽（度数前 20%）∪ 薄弱（有记录 <0.3）∪ 搜索焦点（>40 节点时生效），"聚焦重点"开关随时看全量——重点 = 你薄弱的 + 图里最核心的
- [x] **第三批收尾**：**前置链路点亮**——搜索命中/焦点节点沿"依赖/前提"边向上游回溯（深度 6 层、上限 12 节点防枢纽点亮半个图），链上边次强点亮（hover 邻接仍最强，层级：hover 邻接 > 前置链路 > 常规），链上节点名字常显——回答"要先经过什么"；**薄弱/未学统计卡**——工具栏常驻"薄弱 N · 未学 M"（全图口径排除章节节点：薄弱=有记录<0.3、未学=无做题记录；冷启动诚实显示 0/全量），点击进入总览的薄弱/未学视图（骨架章 ∪ 未学 ∪ 薄弱），与"聚焦重点"互斥（总览摘要明牌当前视图模式）。**3D 视图弱化无需改动**——KnowledgeGraph3D 已在 P2 巡检作为零引用组件删除（grep 确认 src 无 3d-force-graph 引用）
- E2E：vue-tsc 0 错误。已知边界：视觉效果人工点验待做（含聚簇布局的观感校准——SPACING/簇间距为经验值）；纯前端渲染改动，零接口与数据流变化，Chat kg_hit 子图不受影响

### 主页合并学习仪表盘 + 头像替换（2026-10-09，用户反馈"两个页面重复、头像太奇怪"）
- [x] **合并**：原 Dashboard.vue（个人信息 / AI 助学建议 / 学科进度与"为你推荐"/巩固跳转）整体并入 HomeHub——Hero 升级为"头像 + 问候 + 评级徽标 + 座右铭 + 编辑个人信息入口"，统计卡下新增"学习概览"两列区（左 AI 助学建议、右学科进度网格，窄屏收单列）；dashboard-progress 接口单次调用同时供统计卡均值与学科卡进度（原两页各打一次）；侧边栏"学习仪表盘"导航项与功能地图卡片摘除，`/student/dashboard` 重定向 `/student/home`（书签不失效，侧栏 match 兼容旧路径高亮），Dashboard.vue 删除
- [x] **头像替换**：原 emoji（👩‍🎓/👨‍🎓/🧑）改为**姓名首字符的品牌粉渐变圆徽**（白字 + 白描边 + 柔光阴影，与 aly 视觉语言一致）；性别字段保留在编辑弹窗
- [x] **排版修正（同日续，用户反馈"主页排版太奇怪"）**：**真根因是重写 HomeHub 时整段样式丢失**——统计卡内部（.stat-card/.stat-ico/.stat-value）、功能地图全套（.map-grid/.feat-*）、.stagger 入场动画与 .section 均未随重写带过来，SVG 无尺寸约束按浏览器默认 300px 渲染成巨图、卡片无底色（用户截图证实）；已从 git 历史（d88d6cd^）恢复全部丢失样式。布局同时优化：学习概览翻转为**学科进度主列（1fr）+ AI 助学建议右侧栏（380px，窄屏单列时学科在前）**；学科卡内部"为你推荐/巩固"从两行贴边细字改为**双磁贴**（标签 + 两行截断描述 + 按钮，auto-fit 填充宽度，多课程时自动换行）；Hero 评级徽标移出 h1 独立对齐、座右铭从日期行截断改为独立成行；统计卡与学习概览补上区块间距
- [x] **排版再修（同日三续，用户反馈"学习概览不整齐"）**：通栏"知识图谱"按钮收进学科卡标题行（标题左、右侧"进度% + 知识图谱"分组），卡片底部收敛为磁贴行收边；dash-layout 去掉 align-items:start，两栏面板**等高拉伸对齐**（AI 面板 flex:1 填满侧栏高度）
- [x] **排版三修（同日四续，用户反馈"中间大量留白、AI 面板只占小部分"）**：学科卡改**横向 dashboard 条**——左侧摘要块（课程名 + 知识图谱按钮 + **34px 大号进度数字**锚点 + 贴底进度条，固定 230px），右侧"为你推荐/巩固"双磁贴以竖分隔线隔开填满剩余宽度（内容不再漂在大片空白里；窄卡自动上下堆叠）；AI 侧栏加宽 380→420px，未分析态补**三维度预览徽标 + 通栏"开始 AI 分析"按钮**撑起面板，不再只有一小段文字
- [x] **排版四修（同日五续，用户截图定位）**：真正的留白根因是 `.main-col` 用了 `repeat(auto-fill, …)`——auto-fill 为"未来的卡片"预留空轨道，单课程时学科卡只占第一格（~460px），与右侧 AI 面板之间隔着整段空轨道（截图证实磁贴被挤成竖排文字）；改 **auto-fit**（空轨道折叠、单卡占满整行，卡片内部横向布局正好吃满宽度），AI 未分析内容垂直居中、"开始 AI 分析"通栏按钮贴面板底部
- E2E：vue-tsc 0 错误。已知边界：视觉效果人工点验待做；测试文档手动主链路 #5 对应主页"学习概览"区

### 做题页两处体验修复（2026-10-09，用户反馈"题目乱码 + 下一题位置不好"）
- [x] **题面 LaTeX 渲染**：卷题原文含 LaTeX（如 `$O ( \log n )$`），纯文本插值露出标记被当"乱码"——新增 `renderMathText`（`$$..$$`/`$..$` 段交 KaTeX、其余文本 HTML 转义防注入，不做 markdown），用于题干/选项/正确答案/解析四处。浏览器实测 id 100 卷题渲染为斜体数学式 ✓。（注："(12-A1)"、末尾"0"等是卷子原文自带的题号/标记，属数据层内容，渲染层不处理）
- [x] **刷题流"下一题/相似题"移到题头**：原动作条在解析尾部（长解析要滚很久才见按钮）——先试了 sticky 吸附方案但题目卡 scroll-area 可视区被压缩、sticky 不触发；改为提交后在题头操作区显示「下一题」「相似题」（与"退出刷题"并排，始终可见可点），未提交时不显示。浏览器实测提交后题头三按钮渲染与功能 ✓
- E2E：vue-tsc 0 错误；浏览器截图验证两处效果

## 已知问题 / 技术债

1. ~~每日画像/每日一题定时任务未实现~~（2026-10-10 已落地，见"每日触达定时任务"节）
2. ~~quick 对话定义了 `quick_profile()` 但实际用 `deepseek_profile()`~~（2026-10-10 已清理）：`quick_profile()`/`local_profile()` 死函数与 `QUICK_MODEL_*`/`LOCAL_MODEL_*` 配置（指向不存在的本地 Qwen 端点）已删除，quick/deep/agent 统一走 `deepseek_profile()`/`remote_profile()`；`.env.example` 已同步
3. ~~部分学生接口可选认证且回退用户 ID 1~~（2026-10-10 已收敛）：删除 `get_current_user_optional` 与 uid=1 匿名回退，practice/learning/knowledge/kg_gateway 共 23 个端点全部改 `get_current_user` 严格学生认证（解码 + 查库验证学生存在，无凭据/伪造一律 401）；前端路由守卫 + 请求层统一带 token，行为无感
4. ~~RAG 图信号融合只查默认第一张图~~（2026-10-10 治本：切片按自身 kg_graph_id 分组查度数，见"两个已知问题收口"节）
5. ~~删图谱时 AGE 清图是尽力而为，失败仅告警，可能留孤儿图~~（2026-10-10 治本）：删除链路改为"ai 清理校验状态 + 重试一次，失败保留 kg_graphs 记录 502 明牌可重试"（原实现 ai 报错也照常删行）；检索切片删除挪到清理成功后（失败零副作用）；回归 `test_delete_graph_guard.py` 3 项（连接失败/上游 502/成功删除）；存量体检工具 `ai/scripts/audit_orphan_graphs.py`（只读列出 + --drop --yes 确认制删除）——实测清掉历史孤儿图 kg_ds_textbook_cf3dcc12，复检无孤儿
6. ~~AGE Cypher 用 f-string 拼接（有转义非参数化）~~（2026-10-10 治本）：AGE 层查询全部经 `age_client.execute_cypher` 参数化——AGE 1.5 的 cypher() 第三参只接受协议级参数，psycopg2 客户端拼接产生不了是历史上"参数绑定不可用"的根因，改用 psycopg3 扩展协议（值走 $n 绑定；图名只能为字面量，经字符集白名单校验——图名由 API 查询参数透传、历史上无转义直拼，是真实注入面）。真实库冒烟全链路通过（基准图读对齐 318/939、特殊字符往返无损、节点/边 CRUD、收编拦截、浮动章节挂载兜底）；顺带修复裸 `desc` 保留字列别名致 create/update/_get_node 三方法必然报错的存量 bug（冒烟暴露）；ai 新增 psycopg[binary] 依赖（psycopg2 保留给分析类工具的普通 SQL）
7. ~~`.env` 中 MCP_SERVER_URLS 指向内网地址，换环境即失效~~（2026-10-10 已清理）：本地 `.env` 已为空（安静降级不注册 MCP 工具），`.env.example` 的两个失效默认地址（公网/内网 IP 与 MCP_PROXY）改为留空并明牌降级语义；模型 Key 已配置（2026-10-07 真实模型双账号验收通过，原"Key 为空"状态解除）
8. ~~backend 业务与 frontend 自动化覆盖仍待补；alembic 迁移会建 teachers 等遗留表~~（2026-10-10 收口：五个零覆盖 service 测试补齐 + vitest 基建落地；历史迁移收敛后空库重建零遗留表，见"两个已知问题收口"节；组件级前端测试仍以浏览器 E2E 为准）
9. ~~ai 存量 6 个单元测试失败~~（2026-10-10 已解）：根因是本地 venv 没装 requirements.txt 里已声明的 pytest-asyncio（6 个失败全是 @pytest.mark.asyncio 异步测试，插件缺失即跳过报错），安装后 188 项全过——代码本身零问题，属环境未同步依赖
10. ~~掌握度层级树遇自环"包含"边递归爆栈~~（2026-10-05 已修）：笔记合并写入层漏剔除自环（主建图路径有剔除、追加合并路径没有），致 mastery/hierarchy 无限递归爆栈且被 try/except 静默吞掉——已清存量 9 条自环、storage_append 写入跳过自环、mastery 建树加 on_path 防环兜底
11. ~~本机代理软件间歇性 TLS 劫持 api.deepseek.com~~（2026-10-08 治本：ai LLMClient 两处 httpx 加 trust_env=False 绕过系统代理，实测不再复现；退避重试保留兜底）

## 下一步建议顺序

功能拓展第一批已落地（2026-10-11）：闪卡/日历周报/技能树 M1（见上节）→ 下一个从**题库覆盖缺口 M1**（纯只读视图）或**自组模拟考**起步；技能树 M2 专属拓扑布局视图待做。视频导入二期收尾：**待用户配 `VIDEO_VL_*` 后验证视频理解真实调用**、配 BILIBILI_COOKIE 后用带演示画面的真网课视频复验截图链路与 YouTube 代理链路 → 真实试卷 PDF 验证 OCR 拆题链路 → 卡点 Chat 页来源接入 → Judge 复核层实施（优先级最低）

### 全端交互/视觉巡检 + 第三批修复——P2 打磨清零（2026-10-09，同日续）
- [x] **文案与反馈去重**：做题提交后删除与判定横幅重复的 toast（横幅已完整覆盖对/错/AI 评分三态）；错题共性页解释性文案三处并一处（删统计口径卡与"单题是噪声"口号）；急救页删 tab 行重复流程解释（保留页头一处）；Chat 三模式描述黑话清零（"直答契约/讲义契约"→用户语言）
- [x] **交互补漏**：`?tab=` 切换回写 URL（PracticeHome/RescueCenter，刷新与分享不再丢 tab）；OcrPanel「重新上传」从只弹提示改为真的唤起文件选择框（原 File 引用未保留，无法静默重传，行为与文案对齐）；Dashboard `/auth/me` 失败时用户名兜底"学习者"不再停留"加载中..."；ReviewQueue 跳练习面板去掉硬编码 `module: '1'`（面板按 questionId 加载本不需要）；知识库导入「所属学科」改「关联课程」（单科平台语义对齐）
- [x] **一致性**：关系方向色（前置紫/后继绿/双向青）提升到 constants/knowledgeColors.ts，KnowledgeCard 与 SubgraphChart 共用（原后继 #10B981 vs #059669、双向 #06B6D4 vs #0ea5e9 漂移）；KnowledgeExplore 失败重试回到用户所选图（原 store 失败时清空图名，重试错加载默认图——store 记录 lastRequestedGraphName + retryLoadGraphData()）；Dashboard AI 分析说明文案精简
- [x] **令牌治理**：柔和对错色（--soft-right/--soft-wrong/--soft-right-bg）从 BrowsePanel 局部提升到 aly.scss 深浅双主题；粉 hover 底统一走 --accent-soft；粉描边浓度（0.45）保留局部值（设计决定，注释说明）
- [x] **死代码清理**：删除 WrongBook 死页与 FloatingLines/GooeyNav/StarBorder/BorderGlow/KnowledgeGraph3D/PagePlaceholder 六个零引用组件（共 7 文件）；rAF 常驻的 LetterGlitch 为登录/注册页专用（登录即卸载）保留
- [x] **加载语言统一**：ReviewQueue/StuckBook/RecordsPanel 加载态从 aly-empty 文字改为 aly-skeleton 骨架行，BrowsePanel 改骨架卡（与 GraphListPanel 同语言）
- E2E：vue-tsc 0 错误；浏览器实测 tab 回写（切"复习路径"URL 带 ?tab=path）与错题共性文案生效。已知边界：骨架屏视觉效果与 Chat 模式描述为代码级验证；图谱语义色硬编码组（档位/类型/关系线色，图例与图形一致）评估豁免不改

### 全端交互/视觉巡检 + 第二批修复——P1 清零（2026-10-09，同日续）
- [x] **明牌修复**：HomeHub 三处假「待接入」徽标摘除（三页早已 live），「今日待复习/未解决卡点」统计卡接真实接口（fetchReviewDue/fetchStuckPoints，失败安静降级 "--"）；Preferences「配置状态」假红绿灯撤除（前端无探测通道，静态布尔与事实相反且暴露 .env 变量名）改「功能依赖说明」诚实文案；学习计划空态双按钮收敛（"重新生成"只在有结果后出现）+ 黑话 hint 清理（"方向五落地后结构化生效"/"属 P2 规划"→用户语言）
- [x] **练习域健壮性**：Practice.vue 补 loading 骨架分支（原 loading 变量从未渲染）、普通模式拉题失败改独立错误态+重试（原伪装成"暂无题目"空态）、刷题流抽题失败同理；切题加请求序号守卫（连点上一题/下一题丢弃过期响应防错位）；flow 模式题头不再显示误导的"题目(1/1)"；上一题/下一题红色 danger 改中性 info；"ai分析与解惑"改"AI 分析与解惑"。**PracticeHome 课程卡三态统计恢复**（模块入口式改版时整体丢失，CHANGELOG 声称有实测无）——question-status 汇总"共/对/错/未做"一行，单课失败安静降级；顺带修学科列表无 loading 闪空态、button 嵌套 button
- [x] **知识域**：子图弹层"双击可再次查看"文案兑现——KnowledgeSubgraphOverlay 双击绑定从空函数接通 emit('drill') → KnowledgeExplore 复用 openSubgraph 重新以该节点为中心拉邻域；Chat 命中子图中心节点占位用真实 hitNode（原显示内部 ID）；删图谱失败如实报错（原 store 静默吞掉还弹"图谱已删除"成功提示，store 上抛 + 调用方区分取消/失败）；GraphListPanel 状态徽标英文 completed/pending 改中文、主名称改显示文件名（内部图名降为次级）
- [x] **主题适配**：GraphDetailPanel 整块硬编码深色（#1a1a2e 系）重写为 aly 令牌（浅色主题不再成"深色岛"），掌握度展示对齐主图档位口径（原 null 未学显示 0% + 恒蓝色条 → 未学明牌 + 绿/黄/红/灰档位色），z-index 100→20（不再浮在子图遮罩上），删除 Degree/ID 内部字段暴露与按钮下方重复解释；SubgraphChart 节点标签 #444 硬编码改读 --text-secondary 计算值（canvas 不能解析 CSS var）；KG2D 水球模式节点名/百分比 #fff 改读 --text-primary（浅色主题不可读），球下名字 CSS 同步
- [x] **破坏性操作防误触**：删除卡点、删除试卷加 ElMessageBox 确认（明牌后果："已入库的题目不受影响"）
- [x] **侧栏视觉**：底部主题/退出/收起按钮图文错位修复——button 的 UA 默认 text-align:center + .nav_label flex:1 导致文字在剩余空间居中（上方 RouterLink 导航项默认左对齐故正常），统一 text-align:left
- [x] **登录/注册页 aly 化**：黑底矩阵绿+白卡整体改为品牌粉字符雨 + 深色面板（aly 深色门面固定不随浅色主题）；LetterGlitch 组件配色参数化（textColor/fadeColor props，默认 aly 粉）
- E2E：vue-tsc 0 错误；浏览器实测——登录页粉调视觉 ✓、HomeHub 无徽标+统计真数（0 诚实显示）✓、练习首页三态统计行渲染 ✓、偏好页无红绿灯无黑话 ✓、学习计划空态单按钮 ✓、侧栏底部图文对齐 ✓。已知边界：子图双击钻取/GraphDetailPanel 浅色主题人工点验待做（链路为代码级+类型检查）；scope 徽标空胶囊为巡检时 HMR 未推送的旧页面（代码本有文字），复验时确认正常

### 全端交互/视觉巡检 + 第一批修复（2026-10-09，定位转向：交互逻辑与全端界面优化）
- [x] **全端巡检**：3 个代码审查代理（练习域/知识+AI 域/全局壳共 60+ 条发现）+ 浏览器实测（注册巡检号 uiaudit@test.com 造数据走查 15+ 视图），产出分级问题清单（P0×4 / P1×19 / P2×12，清单在会话记录）；核心学习动线（刷题流闭环/分类题库/错题分组/SM-2/急救 ROI）验证健康
- [x] **P0×4 修复**：① Dashboard 删整块 Mock 假数据（假学科进度/假"最新/记录"消息/接口失败回退 Mock），改真实三态（loading/失败重试/无课程空态引导建库）——冷启动不再穿帮；② quick/deep 停止按钮接通 AbortSignal（api/ai.ts 两函数加 signal 参数 + AbortError 静默，useChat 传 controller.signal），点停止流真正中断；③ ChatInput 删除"Add an image"死按钮（file input 无 change 处理的占位）及样式；④ 登录页 Sign up 死链接通 /register 并**把 Register.vue 从空壳实现为完整注册表单**（姓名/邮箱/密码/性别，成功落回登录页），登录/注册共享 auth-form.css（@import 引用，style src 相对路径在 Vite 下解析到项目根不可用），登录页文案中文化（邮箱/密码/登 录/标题"智教慧学·学生端"），Forgot password 死链删除
- [x] **时区修复**：后端两种时钟并存——created_at 走 DB func.now()（UTC）、SM-2 due_date 走 Python datetime.now()（本地），前端 `new Date()` 把 UTC 串按本地解析致全部时间显示差 8 小时（实测错题记录显示 08:29 实为 16:29）。新增 `utils/datetime.ts`（parseUtcIso/formatUtcDateTime/formatUtcDate，无时区标记按 UTC 解释），接入 RecordsPanel/StuckBook/MistakePatterns/PaperListPanel 四处 created_at 渲染；ReviewQueue forecast 用 Python 本地日期语义正确不动。**治本已于 2026-10-09 落地（后端统一时钟）**：consolidation_service 的 SM-2 调度 5 处 `datetime.now()` 改 `_utcnow()`（naive UTC），与 DateTime 列的 func.now() 同时钟（PG 服务器时区 Etc/UTC、SQLite CURRENT_TIMESTAMP 亦 UTC）；表现变化：到期/前瞻按 UTC 日切，"明天到期"= 入队/评分后整 24 小时对齐。
- [x] **内容范围残留清理**：Chat 快捷提问"TCP 三次握手"→"哈希冲突解决方法"；偏好目标 placeholder"408 目标 120 分"→"期末数据结构 90 分以上"
- E2E：vue-tsc 0 错误；浏览器实测——错题时间显示本地 16:29、Chat 无图片按钮且快捷提问无 TCP、偏好 placeholder 更新、Dashboard 显示真实"【为你推荐】"（假消息消失）、注册→登录全链路真实走通（reg-e2e@test.com 登录成功进 /student/home）、登录页中文渲染。已知边界：停止按钮的真实中断效果未在真实 LLM 流上点验（逻辑为标准 fetch abort）；注册页视觉仍为登录页同款黑底矩阵绿（登录页整体 aly 化列入巡检清单 P1 待做）；测试账号 uiaudit@test.com / reg-e2e@test.com 留库

### 四项推进——抽取并行化 / 卡点归并 / 卡点消费注入 / 图谱版本迁移（2026-10-09 已落地）
- [x] **抽取并行化**（改善项 1 顺手收益）：`_extract_all_chunks` 串行改并发（`KG_EXTRACT_CONCURRENCY` 可配默认 4，asyncio.Semaphore），按索引回填保证合并行为与串行完全一致，chunk 级进度回调保留；ai 5 项回归（保序/并发上限/失败占位不错位/进度/空清单）
- [x] **卡点归并 stuck distill**（planned.ts 最后的卡点 planned 摘牌）：ai `stuck_distill_agent`（同点多条归并为一条，保全部困惑点）+ backend `/stuck-points/distill/preview|confirm`（preview 按知识点分组同点 ≥2 条喂 ai、越权名字丢弃；confirm 校验 source_ids 归属+open 后旧条目 resolved + 新建归并条目，可追溯不删除）；StuckBook 加"归并同点卡点"按钮 + 确认弹层；真实模型冒烟 PASS（三条循环队列卡点归并覆盖全部要点）
- [x] **卡点消费注入**（方向三 3.1 消费口收口）：backend `_build_stuck_context` 三入口注入（quick/deep 按学生全部 open 卡点、agent 按解析图范围 kg_id 过滤与画像同纪律；2 秒预算失败降级、封顶 10 条、客户端伪造覆盖）→ ai `stuck_prompt` 拼进 quick/deep/agent 三模式 system prompt；真实模型冒烟 PASS（注入后循环队列回答直接针对性澄清"牺牲一格法为何 front==rear 表队空"）；ai 4 项 + backend 3 项回归
- [x] **图谱版本迁移**（改善项 7）：ai `migration.py` 三级配对（normalize 同名 → 新图别名 → BGE 向量 top-1 阈值 0.70，0.5~0.7 出建议不自动配对，章节节点不参与）+ Redis 缓存确认制；backend `/api/kg/migration/plan|confirm/{task_id}`（plan 校验源图为 base；confirm 单事务改写——配对对换 kg_node_uid+kg_id，未配对掌握度随课程换绑图身份（uid 渐进补齐），做题记录/卡点/试卷整表换绑，课程换绑，基准角色交接（新图 scope=base、旧图降 material））；GraphListPanel 加"版本迁移"弹层（选新图 → 配对预览勾选（向量对默认不勾）→ 执行）；backend 3 项 + ai 3 项回归（改写/角色交接/越权拒绝/JSONB 规避选择性建表）
- E2E：backend 全量 unittest OK、ai 全量 166 过（存量 6 失败不变）、vue-tsc 0 错误；两个真实模型冒烟 PASS。已知边界：版本迁移浏览器弹层人工点验待做；卡点注入的 agent 图范围过滤依赖 kg_id 记录（NULL 身份不注入）

### 章节子树污染治理——跨章收编拦截（2026-10-09，用户发现"树的题库出现链表题"）
- [x] **根因诊断**：笔记"二叉树的退化"（Chapter 节点）用"包含"边收编了第 2 章的"链表"（连带"存储密度"），加上"头结点"同名异义被 5.4 线索二叉树引用——题库按"章子树并集"归属时 4 道链表题（Q1/30/19/8）混进树模块；全图排查 26 个跨章共享知识点，其余均为合理引用（平衡二叉树第5/7章、栈/DFS/BFS 第3/6章等）
- [x] **止血（数据修复）**：删"二叉树的退化→包含→链表"与"5.4 线索二叉树→包含→头结点"两条边，实测链表/存储密度回归第2章、头结点剩第2/3章（第3章为链栈合理引用），题库归属自动恢复、题目零改动
- [x] **治本（合并写入层收编拦截）**：`storage_append.write_append` 新规则——合并引入的"包含"边若目标是基准图已有节点且源是 Chapter 类型则拦截跳过（annexation_blocked 计数随 confirm 响应透出，前端完成面板明牌展示）；"使用/应用"等引用语义与新知识点挂载不受限；并集归属不改（防藏题是验证过的正确决策，解法是不让污染发生）；决策记录 `docs/plans/智教慧学-图谱决策-章节子树收编拦截.md`
- [x] **存量体检工具**：`ai/scripts/audit_chapter_tree.py`（只读）列出被 ≥2 顶层章包含的知识点清单 + 合理/污染判读提示，实测跑通（26→24，链表/存储密度已消失）
- ai 新增 4 项回归（收编边拦截/新点挂载不拦/引用语义不拦/计数字段），既有别名合并回归 10 项全过（拦截未破坏既有行为）；vue-tsc 0 错误。已知边界：同名异义合并（头结点）是建图期问题，本拦截管不到，留改善项 6 延伸

### 改善项 2/3/5——图谱分级、基准库管理、构建可观测（2026-10-09 已落地）
- [x] **改善项 3 图谱分级标记**：alembic 011 `kg_graphs` 加 `scope`（base/material，默认 material）与 `quality_report` JSON 列；存量回填=课程绑定（courses.kg_id）的图标为 base（实测 1 张命中）；清单接口透出 scope + `?scope=` 过滤；`PUT /knowledge/graphs/{id}/scope` 改标记；**基准图误删保护**——删除 scope=base 的图返回 400 明牌"先改回资料图"；上传建图默认 material，可勾选"设为基准图"；笔记合并目标图下拉优先列 base 图（无 base 回退全量防死路）
- [x] **改善项 5 构建可观测 + 入口预检**：① 上传大小预检（backend 50MB 与前端对齐，绕过前端直传也拦截）；② **内容相关性门禁**——pipeline Step0 用 KG flash 档 LLM 判断文档前缀（2000 字符）是否学科教学材料，不相关终止构建（failed 明牌原因+误判出路），LLM 失败/超短文本安静放行（保险丝不卡死正常建图，CONTENT_GATE_ENABLED 可关）；③ **chunk 级构建进度**——pipeline 进度回调（gate/chunk/chapter/extract/merge 阶段）→ worker 写 Redis `kg:progress:{task_id}`（TTL 2h）→ 状态接口 processing 时透出 progress → 前端真进度条替换原 5%/60% 假进度；④ **构建质量报告**——PipelineResult 新增 pruned_nodes（graph_builder 记录剪枝前后差值）/chapter_coverage（挂章节知识点占比）/elapsed_seconds，完成轮询回写 `kg_graphs.quality_report`，`GET /kg/build/quality/{id}` 查询（旧图未采集 404 明牌）
- [x] **改善项 2 基准库管理（前端收口）**：GraphListPanel 从占位改真实——scope 分级徽标（点击切换基准/资料）+ 全部/基准/资料过滤 tabs + 点选图谱查看质量报告（失败切片红色明牌/覆盖率/耗时；旧图明牌"重新构建后可查看"）；ImportPanel 加"设为基准图"勾选（默认资料图，注释随勾选态变化）
- E2E：alembic 010→011 单 head 迁移实测（回填 1 张 base）✓；ai 新增 9 项、backend 新增 7 项回归全过（scope 过滤/修改/非法值/默认归一/质量保存、PUT 契约/base 删除 400/大小预检；门禁三分支/覆盖率/进度回调兜底），存量 6 失败不变；vue-tsc 0 错误。已知边界：内容门禁依赖 LLM 可用（不可用放行）；构建进度 Redis TTL 2h；浏览器端管理页人工点验待做（链路 API 级验证）
