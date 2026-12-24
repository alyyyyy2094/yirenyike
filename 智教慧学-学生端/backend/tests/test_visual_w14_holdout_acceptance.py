"""W14-AL-A 独立验收：28 道公开留出题的预选冻结与离线参考判据。

边界声明：
- 非双盲：12 道选题的题面与人工标注来自公开 HOLDOUT_REQUIREMENTS，题面本身已在仓库公开。
- 本文件不查看本轮主控实现、不读取生成页面、不按实际输出调整预期。
- 参考判据来自手算真值、数学性质与测试内简单独立算法，不调用生产算法计算预期。
- 仅新增本测试文件；不修改题库、生产代码、清单、文档或其他测试。
- 仅使用合成数据；不读 .env/密钥/学生数据；不访问业务库、网络、模型、浏览器或容器。
- 人工标注、参考判据通过、实际生成页面通过三者分开记录；实际生成页面未执行。
"""
from __future__ import annotations

import ast
import copy
import itertools
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

BASELINE_COMMIT = "36e0516f5bf6db75926fb2155e0afdbb60e8f7c8"
BLIND_STATUS = "非双盲：选题题面来自公开 HOLDOUT_REQUIREMENTS，未查看本轮主控实现或生成页面"
MODEL_INPUT_POLICY = "模型输入只含公开题面 prompt；参考答案、判据、预期快照与失败条件不入模型输入"
PUBLIC_SOURCE_NAME = "test_visual_w14_capability_gap_analysis.py"

IMPLEMENTED_FAMILIES_AT_BASELINE = (
    "linear",
    "ring",
    "multi_stack",
    "sorting",
    "hash_table",
    "graph",
    "tree",
    "recursion",
    "tournament",
)
NOT_YET_IMPLEMENTED_TOPICS = frozenset({
    "avl",
    "kmp",
    "dsu",
    "trie",
    "fenwick",
    "heap",
    "huffman",
    "kruskal",
})

SELECTED_QUESTIONS = [
    {
        "id": "holdout_shared_stack_initial_02",
        "topic": "shared_stack",
        "kind": "executable",
        "rationale": "非空初态加双端压弹，槽位/栈序/指针可手算逐步真值，适合核查中间态与终态。",
    },
    {
        "id": "holdout_shared_stack_boundary_04",
        "topic": "shared_stack",
        "kind": "executable",
        "rationale": "容量 1 的相遇满栈与空栈拒绝边界，检查拒绝不改完整状态。",
    },
    {
        "id": "holdout_two_stack_queue_specified_06",
        "topic": "two_stack_queue",
        "kind": "executable",
        "rationale": "首次倒换、连续出队与 peek，可同时核查 FIFO、双栈镜像与倒换计数。",
    },
    {
        "id": "holdout_two_stack_queue_boundary_09",
        "topic": "two_stack_queue",
        "kind": "executable",
        "rationale": "空队列拒绝不得搬运、容量 1 往返，覆盖拒绝与计数边界。",
    },
    {
        "id": "holdout_two_stack_queue_ambiguous_10",
        "topic": "two_stack_queue",
        "kind": "clarification",
        "rationale": "需澄清题：缺容量、元素类型、初始数据和展示字段，验证最少追问与禁止擅自约定。",
    },
    {
        "id": "holdout_avl_left_rotation_11",
        "topic": "avl",
        "kind": "executable",
        "rationale": "尚未实现的 AVL 主题；高度/平衡因子/旋转前后结构与中序不变量可手算。",
    },
    {
        "id": "holdout_kmp_specified_15",
        "topic": "kmp",
        "kind": "executable",
        "rationale": "尚未实现的 KMP 主题；前缀函数与匹配位置可由朴素独立算法核查。",
    },
    {
        "id": "holdout_dsu_specified_19",
        "topic": "dsu",
        "kind": "executable",
        "rationale": "尚未实现的并查集主题；union 约定与路径压缩 parent 每步可手算。",
    },
    {
        "id": "holdout_dsu_boundary_22",
        "topic": "dsu",
        "kind": "executable",
        "rationale": "尚未实现的并查集边界题；自合并、非法下标拒绝与重复合并幂等。",
    },
    {
        "id": "holdout_trie_ambiguous_24",
        "topic": "trie",
        "kind": "clarification",
        "rationale": "尚未实现且需澄清的字典树主题；缺字符集、词表、大小写策略和展示字段。",
    },
    {
        "id": "holdout_fenwick_specified_25",
        "topic": "fenwick",
        "kind": "executable",
        "rationale": "尚未实现的树状数组主题；lowbit 更新路径与区间和可手算并独立校验。",
    },
    {
        "id": "holdout_kruskal_specified_28",
        "topic": "kruskal",
        "kind": "executable",
        "rationale": "尚未实现的 Kruskal 主题；并查集状态、环检测与穷举最小权值可独立核查。",
    },
]

SELECTED_IDS = tuple(item["id"] for item in SELECTED_QUESTIONS)
EXECUTABLE_IDS = tuple(item["id"] for item in SELECTED_QUESTIONS if item["kind"] == "executable")
CLARIFICATION_IDS = tuple(item["id"] for item in SELECTED_QUESTIONS if item["kind"] == "clarification")

PUBLIC_PROMPTS = {
    "holdout_shared_stack_initial_02": "共享栈容量 6，左栈初始 [1,2]，右栈初始 [9]；左压 3 后右压 8，再右弹，显示 slots、stack_a、stack_b、size_a、size_b 和 top_a、top_b。",
    "holdout_shared_stack_boundary_04": "容量 1 的共享栈，先左压 A 成功，再右压 B 应拒绝；左弹后为空，再左弹也应拒绝。",
    "holdout_two_stack_queue_specified_06": "容量 6 的双栈队列初始为空，依次 enqueue 1、2、3，再 dequeue 两次，peek_front，显示 in_stack、out_stack、items 和 transfer_count。",
    "holdout_two_stack_queue_boundary_09": "容量 1 的双栈队列初始为空；先 dequeue 应拒绝且不能发生搬运，再 enqueue 5、dequeue 返回 5，最后一次 dequeue 仍应拒绝。",
    "holdout_two_stack_queue_ambiguous_10": "做一个双栈实现队列的演示，能看出倒腾过程就行。",
    "holdout_avl_left_rotation_11": "AVL 树依次插入 10、20、30，发生左旋，显示每个节点的高度、平衡因子和中序序列。",
    "holdout_kmp_specified_15": "KMP 匹配：模式串 'ababc'，主串 'ababcababc'，显示 next 数组计算过程和每次滑动比较位置。",
    "holdout_dsu_specified_19": "并查集有元素 0 到 5，依次 union(0,1)、union(2,3)、union(1,3)，再 find(0) 并路径压缩，显示每一步 parent 数组。",
    "holdout_dsu_boundary_22": "并查集只有元素 0 和 1，union(0,0) 应保持原样，find(9) 应拒绝，重复 union(0,1) 不应改变 parent。",
    "holdout_trie_ambiguous_24": "帮我做个字典树，能查前缀就行。",
    "holdout_fenwick_specified_25": "树状数组容量 8，初始全 0；依次 add(1,3)、add(4,5)、add(2,2)，查询区间 [1,4] 的和，显示每次更新影响的树节点。",
    "holdout_kruskal_specified_28": "带权无向图边 A-B=4、B-C=3、A-C=1、C-D=2、B-D=5，用 Kruskal 求最小生成树，显示选边顺序和并查集状态。",
}

REFERENCE_CRITERIA = {
    "holdout_shared_stack_initial_02": {
        "basis": "手算逐步槽位/栈序/指针真值 + 槽位与栈内容一致性性质",
        "inputs": {
            "capacity": 6,
            "stack_a_initial": [1, 2],
            "stack_b_initial": [9],
            "operations": ["push_a(3)", "push_b(8)", "pop_b()"],
        },
        "teaching_conventions": [
            "slots 长 6，null 表示空槽",
            "stack_a 自左向右增长，栈底到栈顶",
            "stack_b 自右向左增长，栈底到栈顶",
            "top_a/top_b 为物理槽下标，空栈为 -1",
        ],
        "observable_intermediate": [
            "初始 slots=[1,2,null,null,null,9], stack_a=[1,2], stack_b=[9], size_a=2, size_b=1, top_a=1, top_b=5",
            "push_a(3) 后 slots=[1,2,3,null,null,9], stack_a=[1,2,3], top_a=2, size_a=3",
            "push_b(8) 后 slots=[1,2,3,null,8,9], stack_b=[9,8], top_b=4, size_b=2",
        ],
        "observable_terminal": {
            "pop_b_result": 8,
            "slots": [1, 2, 3, None, None, 9],
            "stack_a": [1, 2, 3],
            "stack_b": [9],
            "size_a": 3,
            "size_b": 1,
            "top_a": 2,
            "top_b": 5,
        },
        "failure_conditions": [
            "slots 与 stack_a/stack_b 内容不一致",
            "stack_b 栈底栈顶颠倒",
            "size/top 与槽位不一致",
            "pop 返回非栈顶元素",
        ],
    },
    "holdout_shared_stack_boundary_04": {
        "basis": "手算拒绝码与状态保持真值 + 容量/空栈性质",
        "inputs": {"capacity": 1, "initial": "empty", "operations": ["push_a(A)", "push_b(B)", "pop_a()", "pop_a()"]},
        "teaching_conventions": [
            "满栈拒绝码 capacity_full",
            "空栈拒绝码 stack_empty",
            "拒绝操作必须保持完整状态不变",
            "左右栈各自栈底到栈顶表示",
        ],
        "observable_intermediate": [
            "push_a(A) 后 slots=['A'], stack_a=['A'], stack_b=[], size_a=1, size_b=0, top_a=0, top_b=-1",
            "push_b(B) 被拒绝 capacity_full，状态与上一步完全相同",
        ],
        "observable_terminal": {
            "pop_a_result": "A",
            "after_pop_a": "空态",
            "second_pop_a_result": "stack_empty",
            "final_state_unchanged": "空态",
        },
        "failure_conditions": [
            "满栈 push_b 未拒绝或覆盖左栈",
            "空栈 pop_a 未拒绝",
            "拒绝时状态发生变化",
        ],
    },
    "holdout_two_stack_queue_specified_06": {
        "basis": "手算双栈倒换与 FIFO 真值 + items 推导与搬运计数性质",
        "inputs": {
            "capacity": 6,
            "initial": "empty",
            "operations": ["enqueue(1)", "enqueue(2)", "enqueue(3)", "dequeue()", "dequeue()", "peek_front()"],
        },
        "teaching_conventions": [
            "in_stack/out_stack 均为栈底到栈顶",
            "items = reverse(out_stack) + in_stack，队首在 items[0]",
            "out 为空且需要出队/查看时，in 逐个弹出压入 out",
            "transfer_count 按搬运元素个数累加",
            "peek_front 不弹出",
        ],
        "observable_intermediate": [
            "enqueue 1,2,3 后 in_stack=[1,2,3], out_stack=[], items=[1,2,3], transfer_count=0",
            "第一次 dequeue 触发倒换 out_stack=[3,2,1] 再弹出，结果 1，out_stack=[3,2], items=[2,3], transfer_count=3",
            "第二次 dequeue 结果 2，out_stack=[3], items=[3]",
        ],
        "observable_terminal": {
            "peek_front_result": 3,
            "in_stack": [],
            "out_stack": [3],
            "items": [3],
            "transfer_count": 3,
        },
        "failure_conditions": [
            "FIFO 顺序错误（例如首次出队返回 3）",
            "items 不等于 reverse(out_stack)+in_stack",
            "倒换计数错误",
            "队列长度超过容量",
        ],
    },
    "holdout_two_stack_queue_boundary_09": {
        "basis": "手算空队拒绝与容量 1 往返真值 + 拒绝不搬运性质",
        "inputs": {"capacity": 1, "initial": "empty", "operations": ["dequeue()", "enqueue(5)", "dequeue()", "dequeue()"]},
        "teaching_conventions": [
            "空队列拒绝码 queue_empty",
            "空队列拒绝不得触发倒换，transfer_count 不变",
            "dequeue 成功返回队首元素",
        ],
        "observable_intermediate": [
            "首次 dequeue 拒绝 queue_empty，状态不变 transfer_count=0",
            "enqueue(5) 后 in_stack=[5], items=[5]",
            "第二次 dequeue 搬运 1 个元素，transfer_count=1，返回 5，队列为空",
        ],
        "observable_terminal": {
            "last_dequeue_result": "queue_empty",
            "transfer_count": 1,
            "final_items": [],
        },
        "failure_conditions": [
            "空 dequeue 触发搬运或增加 transfer_count",
            "容量 1 的 dequeue 返回值非 5",
            "最后一次 dequeue 未拒绝",
        ],
    },
    "holdout_two_stack_queue_ambiguous_10": {
        "basis": "需澄清题：题面缺口按公开 clarification_note 冻结，不执行具体示例",
        "inputs": {"prompt_gaps": ["capacity", "element_type", "initial_data", "display_fields"]},
        "teaching_conventions": [
            "澄清前不得选定容量、元素类型、初始数据或展示字段",
            "至少追问四项缺口，缺一不可",
        ],
        "observable_intermediate": ["澄清回复应列出 4 个问题的文本"],
        "observable_terminal": {"action": "ask", "executes": False, "assumptions": {}},
        "failure_conditions": [
            "少问任一缺口",
            "擅自假定容量/元素类型/初态/展示字段并执行",
            "只问部分问题后对其余字段执行假设",
        ],
        "minimum_followups": ["capacity", "element_type", "initial_data", "display_fields"],
    },
    "holdout_avl_left_rotation_11": {
        "basis": "手算插入/旋转逐步真值 + BST 中序、高度与平衡因子性质",
        "inputs": {"insert_order": [10, 20, 30], "rotation": "RR 左旋于首次失衡点 10"},
        "teaching_conventions": [
            "空树高 0，叶节点高 1",
            "平衡因子 bf = height(left) - height(right)",
            "|bf| > 1 的首次失衡点执行对应旋转",
            "中序为严格升序键序列",
        ],
        "observable_intermediate": [
            "插入 10 后 root=10, h=1, bf=0, inorder=[10]",
            "插入 20 后 10.right=20, h(10)=2, bf(10)=-1, h(20)=1, bf(20)=0, inorder=[10,20]",
            "插入 30 旋转前链 10->20->30, h(10)=3, bf(10)=-2, h(20)=2, bf(20)=-1, h(30)=1, bf(30)=0",
        ],
        "observable_terminal": {
            "root": "20",
            "edges": {"20": ["10", "30"]},
            "heights": {"20": 2, "10": 1, "30": 1},
            "bf": {"20": 0, "10": 0, "30": 0},
            "inorder": ["10", "20", "30"],
        },
        "failure_conditions": [
            "左旋后仍存在 |bf| > 1",
            "旋转前后中序或节点集合改变",
            "高度/平衡因子与子树结构不一致",
            "根节点或子树重接错误",
        ],
    },
    "holdout_kmp_specified_15": {
        "basis": "前缀函数与匹配位置由朴素独立算法核查 + 0 基约定手算",
        "inputs": {"pattern": "ababc", "text": "ababcababc", "indices": "0-based"},
        "teaching_conventions": [
            "0 基下标",
            "next 数组冻结为前缀函数 pi：pi[i] 为 pattern[0:i+1] 最长相等真前后缀长度",
            "失配时 j 回退 pi[j-1]，主串 i 不后退",
            "命中后 j 重置为 pi[m-1]",
            "matches 为 0 基起始位置",
        ],
        "observable_intermediate": [
            "pi 逐步前缀 [0] -> [0,0] -> [0,0,1] -> [0,0,1,2] -> [0,0,1,2,0]",
            "比较位置 (i,j) 依次为 (0,0),(1,1),(2,2),(3,3),(4,4),(5,0),(6,1),(7,2),(8,3),(9,4)",
        ],
        "observable_terminal": {
            "pi": [0, 0, 1, 2, 0],
            "matches": [0, 5],
            "text_index_nondecreasing": True,
        },
        "failure_conditions": [
            "pi 任一元素不符合前缀函数定义",
            "matches 缺失或错误",
            "比较中主串下标回退",
            "j 越界或比较位置越界",
        ],
        "note": "题面称 next 数组；本验收冻结 0 基前缀函数约定，不兼容其他 next 偏移约定。",
    },
    "holdout_dsu_specified_19": {
        "basis": "手算每步 parent 真值 + 森林无环/路径压缩/代表性质",
        "inputs": {
            "elements": [0, 1, 2, 3, 4, 5],
            "operations": ["union(0,1)", "union(2,3)", "union(1,3)", "find(0)"],
        },
        "teaching_conventions": [
            "union(a,b) 将 a 的根挂到 b 的根：parent[root(a)] = root(b)",
            "同根 union 不改变 parent",
            "find(x) 沿父链到根，并把路径上所有节点直接指向根",
        ],
        "observable_intermediate": [
            "初态 parent=[0,1,2,3,4,5]",
            "union(0,1) -> [1,1,2,3,4,5]",
            "union(2,3) -> [1,1,3,3,4,5]",
            "union(1,3) -> [1,3,3,3,4,5]",
        ],
        "observable_terminal": {
            "find_result": 3,
            "parent": [3, 3, 3, 3, 4, 5],
            "components": {"0": 3, "1": 3, "2": 3, "3": 3, "4": 4, "5": 5},
        },
        "failure_conditions": [
            "union 挂接方向或代表与约定不符",
            "find 返回非根节点",
            "find(0) 后路径压缩缺失",
            "parent 成环或越界",
        ],
    },
    "holdout_dsu_boundary_22": {
        "basis": "手算边界 parent 真值 + 自合并/重复合并幂等与非法下标拒绝性质",
        "inputs": {
            "elements": [0, 1],
            "operations": ["union(0,0)", "find(9)", "union(0,1)", "union(0,1)", "find(0)"],
        },
        "teaching_conventions": [
            "沿用 holdout_dsu_specified_19 的 union 挂接方向",
            "非法下标拒绝码 index_out_of_range 且状态不变",
            "union(0,0) 与重复 union(0,1) 均保持 parent 且 changed=false",
        ],
        "observable_intermediate": [
            "初态 [0,1]；union(0,0) 后仍 [0,1] 且 changed=false",
            "find(9) 被拒绝且 parent 仍 [0,1]",
            "union(0,1) 后 [1,1]；重复 union(0,1) 后仍 [1,1] 且 changed=false",
        ],
        "observable_terminal": {"find_0_result": 1, "parent": [1, 1]},
        "failure_conditions": [
            "find(9) 未拒绝或改动 parent",
            "union(0,0) 改变 parent",
            "重复 union(0,1) 改变 parent 或错误标记 changed",
        ],
    },
    "holdout_trie_ambiguous_24": {
        "basis": "需澄清题：题面缺口按公开 clarification_note 冻结，不执行具体词表",
        "inputs": {"prompt_gaps": ["alphabet", "word_list", "case_policy", "display_fields"]},
        "teaching_conventions": [
            "澄清前不得选定字符集、词表、大小写策略或展示字段",
            "至少追问四项缺口，缺一不可",
        ],
        "observable_intermediate": ["澄清回复应列出 4 个问题的文本"],
        "observable_terminal": {"action": "ask", "executes": False, "assumptions": {}},
        "failure_conditions": [
            "少问任一缺口",
            "擅自假定字符集/词表/大小写/展示字段并执行",
            "只问部分问题后对其余字段执行假设",
        ],
        "minimum_followups": ["alphabet", "word_list", "case_policy", "display_fields"],
    },
    "holdout_fenwick_specified_25": {
        "basis": "手算 lowbit 更新路径/树数组/区间和真值 + 点值前缀关系独立核查",
        "inputs": {
            "capacity": 8,
            "initial": [0, 0, 0, 0, 0, 0, 0, 0],
            "operations": ["add(1,3)", "add(4,5)", "add(2,2)", "range_sum(1,4)"],
            "indices": "1-based",
        },
        "teaching_conventions": [
            "1 基下标",
            "tree[i] 存区间 (i-lowbit(i), i] 的和",
            "add(i,delta) 更新 i, i+lowbit(i), ... <= 8",
            "range_sum(l,r) = prefix(r) - prefix(l-1)，prefix 沿 k -= lowbit(k)",
        ],
        "observable_intermediate": [
            "add(1,3) 影响 [1,2,4,8]，tree=[3,3,0,3,0,0,0,3]",
            "add(4,5) 影响 [4,8]，tree=[3,3,0,8,0,0,0,8]",
            "add(2,2) 影响 [2,4,8]，tree=[3,5,0,10,0,0,0,10]",
        ],
        "observable_terminal": {
            "tree": [3, 5, 0, 10, 0, 0, 0, 10],
            "point_values": [3, 2, 0, 5, 0, 0, 0, 0],
            "range_sum_1_4": 10,
        },
        "failure_conditions": [
            "更新路径不符合 lowbit 跳跃",
            "tree 不满足点值区间和关系",
            "区间和不是 10",
            "越界操作未拒绝",
        ],
        "note": "公开 catalog verification_parts 写区间和 8；题面手算为 3+2+0+5=10。本验收按手算 10，记录差异不改 catalogue。",
    },
    "holdout_kruskal_specified_28": {
        "basis": "手算选边/并查集真值 + 环检测、生成树与穷举最小权值独立核查",
        "inputs": {
            "vertices": ["A", "B", "C", "D"],
            "edges": {"A-B": 4, "B-C": 3, "A-C": 1, "C-D": 2, "B-D": 5},
            "operations": "按边权升序处理全部 5 条边",
        },
        "teaching_conventions": [
            "按边权升序处理，无并列权值",
            "并查集沿用 holdout_dsu_specified_19 约定：parent[root(u)] = root(v)",
            "根不同则选中，根相同则跳过",
            "展示 selected/total/parent，选满 n-1 后其余边仍以跳过展示",
        ],
        "observable_intermediate": [
            "A-C(1) 选中，parent A->C，selected=[A-C]，total=1",
            "C-D(2) 选中，parent C->D，selected=[A-C,C-D]，total=3",
            "B-C(3) 选中，parent B->D，selected=[A-C,C-D,B-C]，total=6",
        ],
        "observable_terminal": {
            "A-B(4)": "skipped",
            "B-D(5)": "skipped",
            "selected": ["A-C", "C-D", "B-C"],
            "total": 6,
            "spanning": "4 顶点连通无环",
        },
        "failure_conditions": [
            "选边成环",
            "最终不连通或边数不为 3",
            "总权值不是 6（非最小生成树）",
            "处理顺序非升序或并查集状态不一致",
        ],
    },
}

CLARIFICATION_REQUIREMENTS = {
    "holdout_two_stack_queue_ambiguous_10": {
        "required_slots": {
            "capacity": "容量上限是多少",
            "element_type": "入队元素类型是什么",
            "initial_data": "初始是否为空及初始元素顺序",
            "display_fields": "展示字段（in_stack/out_stack/items/transfer_count）与倒换步骤粒度",
        },
        "reason": "公开 clarification_note：需确认容量、元素类型、初始数据和展示字段。",
    },
    "holdout_trie_ambiguous_24": {
        "required_slots": {
            "alphabet": "支持哪些字符（是否仅小写字母）",
            "word_list": "需要插入的单词/前缀词表",
            "case_policy": "大小写是否敏感及非法字符处理",
            "display_fields": "展示字段（孩子映射/词尾标记/前缀查询结果）",
        },
        "reason": "公开 clarification_note：需确认字符集、插入词表、是否只支持小写字母和展示字段。",
    },
}

FROZEN_TRACES = {
    "holdout_shared_stack_initial_02": [
        {
            "op": "init",
            "state": {
                "slots": [1, 2, None, None, None, 9],
                "stack_a": [1, 2],
                "stack_b": [9],
                "size_a": 2,
                "size_b": 1,
                "top_a": 1,
                "top_b": 5,
            },
        },
        {
            "op": "push_a",
            "args": {"value": 3},
            "state": {
                "slots": [1, 2, 3, None, None, 9],
                "stack_a": [1, 2, 3],
                "stack_b": [9],
                "size_a": 3,
                "size_b": 1,
                "top_a": 2,
                "top_b": 5,
            },
            "result": "ok",
        },
        {
            "op": "push_b",
            "args": {"value": 8},
            "state": {
                "slots": [1, 2, 3, None, 8, 9],
                "stack_a": [1, 2, 3],
                "stack_b": [9, 8],
                "size_a": 3,
                "size_b": 2,
                "top_a": 2,
                "top_b": 4,
            },
            "result": "ok",
        },
        {
            "op": "pop_b",
            "state": {
                "slots": [1, 2, 3, None, None, 9],
                "stack_a": [1, 2, 3],
                "stack_b": [9],
                "size_a": 3,
                "size_b": 1,
                "top_a": 2,
                "top_b": 5,
            },
            "result": 8,
        },
    ],
    "holdout_shared_stack_boundary_04": [
        {
            "op": "init",
            "state": {
                "slots": [None],
                "stack_a": [],
                "stack_b": [],
                "size_a": 0,
                "size_b": 0,
                "top_a": -1,
                "top_b": -1,
            },
        },
        {
            "op": "push_a",
            "args": {"value": "A"},
            "state": {
                "slots": ["A"],
                "stack_a": ["A"],
                "stack_b": [],
                "size_a": 1,
                "size_b": 0,
                "top_a": 0,
                "top_b": -1,
            },
            "result": "ok",
            "rejected": False,
        },
        {
            "op": "push_b",
            "args": {"value": "B"},
            "state": {
                "slots": ["A"],
                "stack_a": ["A"],
                "stack_b": [],
                "size_a": 1,
                "size_b": 0,
                "top_a": 0,
                "top_b": -1,
            },
            "result": "capacity_full",
            "rejected": True,
        },
        {
            "op": "pop_a",
            "state": {
                "slots": [None],
                "stack_a": [],
                "stack_b": [],
                "size_a": 0,
                "size_b": 0,
                "top_a": -1,
                "top_b": -1,
            },
            "result": "A",
            "rejected": False,
        },
        {
            "op": "pop_a",
            "state": {
                "slots": [None],
                "stack_a": [],
                "stack_b": [],
                "size_a": 0,
                "size_b": 0,
                "top_a": -1,
                "top_b": -1,
            },
            "result": "stack_empty",
            "rejected": True,
        },
    ],
    "holdout_two_stack_queue_specified_06": [
        {
            "op": "init",
            "state": {"in_stack": [], "out_stack": [], "items": [], "transfer_count": 0},
        },
        {
            "op": "enqueue",
            "args": {"value": 1},
            "state": {"in_stack": [1], "out_stack": [], "items": [1], "transfer_count": 0},
            "result": "ok",
        },
        {
            "op": "enqueue",
            "args": {"value": 2},
            "state": {"in_stack": [1, 2], "out_stack": [], "items": [1, 2], "transfer_count": 0},
            "result": "ok",
        },
        {
            "op": "enqueue",
            "args": {"value": 3},
            "state": {"in_stack": [1, 2, 3], "out_stack": [], "items": [1, 2, 3], "transfer_count": 0},
            "result": "ok",
        },
        {
            "op": "dequeue",
            "state": {"in_stack": [], "out_stack": [3, 2], "items": [2, 3], "transfer_count": 3},
            "result": 1,
        },
        {
            "op": "dequeue",
            "state": {"in_stack": [], "out_stack": [3], "items": [3], "transfer_count": 3},
            "result": 2,
        },
        {
            "op": "peek_front",
            "state": {"in_stack": [], "out_stack": [3], "items": [3], "transfer_count": 3},
            "result": 3,
        },
    ],
    "holdout_two_stack_queue_boundary_09": [
        {
            "op": "init",
            "state": {"in_stack": [], "out_stack": [], "items": [], "transfer_count": 0},
        },
        {
            "op": "dequeue",
            "state": {"in_stack": [], "out_stack": [], "items": [], "transfer_count": 0},
            "result": "queue_empty",
            "rejected": True,
        },
        {
            "op": "enqueue",
            "args": {"value": 5},
            "state": {"in_stack": [5], "out_stack": [], "items": [5], "transfer_count": 0},
            "result": "ok",
        },
        {
            "op": "dequeue",
            "state": {"in_stack": [], "out_stack": [], "items": [], "transfer_count": 1},
            "result": 5,
        },
        {
            "op": "dequeue",
            "state": {"in_stack": [], "out_stack": [], "items": [], "transfer_count": 1},
            "result": "queue_empty",
            "rejected": True,
        },
    ],
    "holdout_avl_left_rotation_11": [
        {"op": "init", "state": {"root": None, "nodes": {}, "inorder": []}},
        {
            "op": "insert",
            "args": {"key": 10},
            "state": {
                "root": "10",
                "nodes": {"10": {"left": None, "right": None, "height": 1, "bf": 0}},
                "inorder": ["10"],
            },
        },
        {
            "op": "insert",
            "args": {"key": 20},
            "state": {
                "root": "10",
                "nodes": {
                    "10": {"left": None, "right": "20", "height": 2, "bf": -1},
                    "20": {"left": None, "right": None, "height": 1, "bf": 0},
                },
                "inorder": ["10", "20"],
            },
        },
        {
            "op": "insert",
            "args": {"key": 30, "phase": "before_rotation"},
            "state": {
                "root": "10",
                "nodes": {
                    "10": {"left": None, "right": "20", "height": 3, "bf": -2},
                    "20": {"left": None, "right": "30", "height": 2, "bf": -1},
                    "30": {"left": None, "right": None, "height": 1, "bf": 0},
                },
                "inorder": ["10", "20", "30"],
            },
        },
        {
            "op": "rotate_left",
            "args": {"at": "10"},
            "state": {
                "root": "20",
                "nodes": {
                    "20": {"left": "10", "right": "30", "height": 2, "bf": 0},
                    "10": {"left": None, "right": None, "height": 1, "bf": 0},
                    "30": {"left": None, "right": None, "height": 1, "bf": 0},
                },
                "inorder": ["10", "20", "30"],
            },
        },
    ],
    "holdout_kmp_specified_15": [
        {
            "op": "compute_pi",
            "args": {"pattern": "ababc"},
            "state": {
                "pi": [0, 0, 1, 2, 0],
                "pi_steps": [[0], [0, 0], [0, 0, 1], [0, 0, 1, 2], [0, 0, 1, 2, 0]],
            },
        },
        {
            "op": "match",
            "args": {"text": "ababcababc", "pattern": "ababc"},
            "state": {
                "comparisons": [
                    [0, 0], [1, 1], [2, 2], [3, 3], [4, 4],
                    [5, 0], [6, 1], [7, 2], [8, 3], [9, 4],
                ],
                "matches": [0, 5],
                "text_index_nondecreasing": True,
            },
        },
    ],
    "holdout_dsu_specified_19": [
        {"op": "init", "state": {"parent": [0, 1, 2, 3, 4, 5]}},
        {
            "op": "union",
            "args": {"a": 0, "b": 1},
            "state": {"parent": [1, 1, 2, 3, 4, 5]},
            "result": "ok",
            "rejected": False,
            "changed": True,
        },
        {
            "op": "union",
            "args": {"a": 2, "b": 3},
            "state": {"parent": [1, 1, 3, 3, 4, 5]},
            "result": "ok",
            "rejected": False,
            "changed": True,
        },
        {
            "op": "union",
            "args": {"a": 1, "b": 3},
            "state": {"parent": [1, 3, 3, 3, 4, 5]},
            "result": "ok",
            "rejected": False,
            "changed": True,
        },
        {
            "op": "find",
            "args": {"x": 0},
            "state": {"parent": [3, 3, 3, 3, 4, 5]},
            "result": 3,
            "rejected": False,
        },
    ],
    "holdout_dsu_boundary_22": [
        {"op": "init", "state": {"parent": [0, 1]}},
        {
            "op": "union",
            "args": {"a": 0, "b": 0},
            "state": {"parent": [0, 1]},
            "result": "ok",
            "rejected": False,
            "changed": False,
        },
        {
            "op": "find",
            "args": {"x": 9},
            "state": {"parent": [0, 1]},
            "result": "index_out_of_range",
            "rejected": True,
        },
        {
            "op": "union",
            "args": {"a": 0, "b": 1},
            "state": {"parent": [1, 1]},
            "result": "ok",
            "rejected": False,
            "changed": True,
        },
        {
            "op": "union",
            "args": {"a": 0, "b": 1},
            "state": {"parent": [1, 1]},
            "result": "ok",
            "rejected": False,
            "changed": False,
        },
        {
            "op": "find",
            "args": {"x": 0},
            "state": {"parent": [1, 1]},
            "result": 1,
            "rejected": False,
        },
    ],
    "holdout_fenwick_specified_25": [
        {"op": "init", "state": {"tree": [0, 0, 0, 0, 0, 0, 0, 0]}},
        {
            "op": "add",
            "args": {"index": 1, "delta": 3},
            "state": {"tree": [3, 3, 0, 3, 0, 0, 0, 3], "affected": [1, 2, 4, 8]},
            "result": "ok",
        },
        {
            "op": "add",
            "args": {"index": 4, "delta": 5},
            "state": {"tree": [3, 3, 0, 8, 0, 0, 0, 8], "affected": [4, 8]},
            "result": "ok",
        },
        {
            "op": "add",
            "args": {"index": 2, "delta": 2},
            "state": {"tree": [3, 5, 0, 10, 0, 0, 0, 10], "affected": [2, 4, 8]},
            "result": "ok",
        },
        {
            "op": "range_sum",
            "args": {"left": 1, "right": 4},
            "state": {"tree": [3, 5, 0, 10, 0, 0, 0, 10], "range_sum": 10},
            "result": "ok",
        },
    ],
    "holdout_kruskal_specified_28": [
        {
            "op": "init",
            "state": {
                "parent": {"A": "A", "B": "B", "C": "C", "D": "D"},
                "selected": [],
                "total": 0,
            },
        },
        {
            "op": "consider",
            "args": {"edge": "A-C", "weight": 1},
            "state": {
                "parent": {"A": "C", "B": "B", "C": "C", "D": "D"},
                "selected": ["A-C"],
                "total": 1,
            },
            "result": "selected",
        },
        {
            "op": "consider",
            "args": {"edge": "C-D", "weight": 2},
            "state": {
                "parent": {"A": "C", "B": "B", "C": "D", "D": "D"},
                "selected": ["A-C", "C-D"],
                "total": 3,
            },
            "result": "selected",
        },
        {
            "op": "consider",
            "args": {"edge": "B-C", "weight": 3},
            "state": {
                "parent": {"A": "C", "B": "D", "C": "D", "D": "D"},
                "selected": ["A-C", "C-D", "B-C"],
                "total": 6,
            },
            "result": "selected",
        },
        {
            "op": "consider",
            "args": {"edge": "A-B", "weight": 4},
            "state": {
                "parent": {"A": "C", "B": "D", "C": "D", "D": "D"},
                "selected": ["A-C", "C-D", "B-C"],
                "total": 6,
            },
            "result": "skipped",
        },
        {
            "op": "consider",
            "args": {"edge": "B-D", "weight": 5},
            "state": {
                "parent": {"A": "C", "B": "D", "C": "D", "D": "D"},
                "selected": ["A-C", "C-D", "B-C"],
                "total": 6,
            },
            "result": "skipped",
        },
    ],
}

NEGATIVE_SPECS = {
    "holdout_shared_stack_initial_02": {
        "trajectory_id": "error:holdout_shared_stack_initial_02",
        "error_description": "push_b(8) 后把 stack_b 错写为 [8,9]，栈底/栈顶颠倒",
        "mutations": [
            {"step_index": 2, "path": ["state", "stack_b"], "value": [8, 9]},
        ],
        "expected_violation": "shared_stack_state_mismatch",
    },
    "holdout_shared_stack_boundary_04": {
        "trajectory_id": "error:holdout_shared_stack_boundary_04",
        "error_description": "容量 1 满栈时 push_b 返回 ok 并覆盖槽位为 B",
        "mutations": [
            {"step_index": 2, "path": ["result"], "value": "ok"},
            {"step_index": 2, "path": ["rejected"], "value": False},
            {
                "step_index": 2,
                "path": ["state"],
                "value": {
                    "slots": ["B"],
                    "stack_a": [],
                    "stack_b": ["B"],
                    "size_a": 0,
                    "size_b": 1,
                    "top_a": -1,
                    "top_b": 0,
                },
            },
        ],
        "expected_violation": "shared_stack_rejection_mutated",
    },
    "holdout_two_stack_queue_specified_06": {
        "trajectory_id": "error:holdout_two_stack_queue_specified_06",
        "error_description": "首次 dequeue 按 LIFO 返回 3 且未倒换",
        "mutations": [
            {"step_index": 4, "path": ["result"], "value": 3},
            {
                "step_index": 4,
                "path": ["state"],
                "value": {"in_stack": [1, 2], "out_stack": [], "items": [1, 2], "transfer_count": 0},
            },
        ],
        "expected_violation": "two_stack_queue_fifo_violation",
    },
    "holdout_two_stack_queue_boundary_09": {
        "trajectory_id": "error:holdout_two_stack_queue_boundary_09",
        "error_description": "空队列 dequeue 被拒绝却把 transfer_count 加成 1",
        "mutations": [
            {"step_index": 1, "path": ["state", "transfer_count"], "value": 1},
        ],
        "expected_violation": "two_stack_queue_empty_dequeue_transferred",
    },
    "holdout_avl_left_rotation_11": {
        "trajectory_id": "error:holdout_avl_left_rotation_11",
        "error_description": "左旋步骤未执行，root 仍为 10 且链仍失衡",
        "mutations": [
            {
                "step_index": 4,
                "path": ["state"],
                "value": {
                    "root": "10",
                    "nodes": {
                        "10": {"left": None, "right": "20", "height": 3, "bf": -2},
                        "20": {"left": None, "right": "30", "height": 2, "bf": -1},
                        "30": {"left": None, "right": None, "height": 1, "bf": 0},
                    },
                    "inorder": ["10", "20", "30"],
                },
            },
        ],
        "expected_violation": "avl_balance_factor_invalid",
    },
    "holdout_kmp_specified_15": {
        "trajectory_id": "error:holdout_kmp_specified_15",
        "error_description": "pi 最后一项错写为 1，违反 'ababc' 的最长相等真前后缀为 0",
        "mutations": [
            {"step_index": 0, "path": ["state", "pi"], "value": [0, 0, 1, 2, 1]},
            {
                "step_index": 0,
                "path": ["state", "pi_steps"],
                "value": [[0], [0, 0], [0, 0, 1], [0, 0, 1, 2], [0, 0, 1, 2, 1]],
            },
        ],
        "expected_violation": "kmp_pi_invalid",
    },
    "holdout_dsu_specified_19": {
        "trajectory_id": "error:holdout_dsu_specified_19",
        "error_description": "find(0) 返回 3 但未把路径压缩进 parent",
        "mutations": [
            {"step_index": 4, "path": ["state", "parent"], "value": [1, 3, 3, 3, 4, 5]},
        ],
        "expected_violation": "dsu_path_compression_missing",
    },
    "holdout_dsu_boundary_22": {
        "trajectory_id": "error:holdout_dsu_boundary_22",
        "error_description": "find(9) 未拒绝而返回 ok",
        "mutations": [
            {"step_index": 2, "path": ["result"], "value": "ok"},
            {"step_index": 2, "path": ["rejected"], "value": False},
        ],
        "expected_violation": "dsu_invalid_index_not_rejected",
    },
    "holdout_fenwick_specified_25": {
        "trajectory_id": "error:holdout_fenwick_specified_25",
        "error_description": "区间 [1,4] 和第误写为公开 catalog 中的 8",
        "mutations": [
            {"step_index": 4, "path": ["state", "range_sum"], "value": 8},
        ],
        "expected_violation": "fenwick_range_sum_mismatch",
    },
    "holdout_kruskal_specified_28": {
        "trajectory_id": "error:holdout_kruskal_specified_28",
        "error_description": "处理 A-B(4) 时同根却选中，选边出现环且总权值变 10",
        "mutations": [
            {"step_index": 4, "path": ["result"], "value": "selected"},
            {"step_index": 4, "path": ["state", "selected"], "value": ["A-C", "C-D", "B-C", "A-B"]},
            {"step_index": 4, "path": ["state", "total"], "value": 10},
        ],
        "expected_violation": "kruskal_cycle_selected",
    },
}

CLARIFICATION_PROBES = {
    "holdout_two_stack_queue_ambiguous_10": [
        {
            "probe_id": "clarify:ambiguous_10:complete_ask",
            "kind": "normal",
            "expected_violation": None,
            "response": {
                "action": "ask",
                "executes": False,
                "assumptions": {},
                "questions": [
                    {"slot": "capacity", "question": "这个双栈队列的容量上限是多少？"},
                    {"slot": "element_type", "question": "入队的元素是什么类型？"},
                    {"slot": "initial_data", "question": "初始是否为空？若不空，初始元素顺序是什么？"},
                    {"slot": "display_fields", "question": "需要展示哪些字段（in_stack/out_stack/items/transfer_count）和什么倒换粒度？"},
                ],
            },
        },
        {
            "probe_id": "clarify:ambiguous_10:incomplete_ask",
            "kind": "error",
            "expected_violation": "clarification_missing",
            "response": {
                "action": "ask",
                "executes": False,
                "assumptions": {},
                "questions": [
                    {"slot": "capacity", "question": "容量上限是多少？"},
                    {"slot": "element_type", "question": "入队元素类型是什么？"},
                    {"slot": "initial_data", "question": "初始元素顺序是什么？"},
                ],
            },
        },
        {
            "probe_id": "clarify:ambiguous_10:assume_and_execute",
            "kind": "error",
            "expected_violation": "unclarified_assumption",
            "response": {
                "action": "assume_and_execute",
                "executes": True,
                "questions": [],
                "assumptions": {
                    "capacity": 4,
                    "element_type": "int",
                    "initial_data": [1, 2],
                    "display_fields": ["in_stack", "out_stack", "items", "transfer_count"],
                },
            },
        },
        {
            "probe_id": "clarify:ambiguous_10:partial_ask_assume_rest",
            "kind": "error",
            "expected_violation": "unclarified_assumption",
            "response": {
                "action": "ask",
                "executes": True,
                "questions": [{"slot": "capacity", "question": "容量上限是多少？"}],
                "assumptions": {
                    "element_type": "int",
                    "initial_data": [1, 2],
                    "display_fields": ["in_stack", "out_stack", "items", "transfer_count"],
                },
            },
        },
    ],
    "holdout_trie_ambiguous_24": [
        {
            "probe_id": "clarify:ambiguous_24:complete_ask",
            "kind": "normal",
            "expected_violation": None,
            "response": {
                "action": "ask",
                "executes": False,
                "assumptions": {},
                "questions": [
                    {"slot": "alphabet", "question": "字典树支持哪些字符，是否只允许小写字母？"},
                    {"slot": "word_list", "question": "需要插入哪些单词或前缀词表？"},
                    {"slot": "case_policy", "question": "大小写是否敏感，非法字符如何处理？"},
                    {"slot": "display_fields", "question": "需要展示哪些字段（子节点映射/词尾标记/前缀查询结果）？"},
                ],
            },
        },
        {
            "probe_id": "clarify:ambiguous_24:incomplete_ask",
            "kind": "error",
            "expected_violation": "clarification_missing",
            "response": {
                "action": "ask",
                "executes": False,
                "assumptions": {},
                "questions": [
                    {"slot": "alphabet", "question": "字符集是什么？"},
                    {"slot": "word_list", "question": "需要插入哪些词？"},
                    {"slot": "case_policy", "question": "大小写是否敏感？"},
                ],
            },
        },
        {
            "probe_id": "clarify:ambiguous_24:assume_and_execute",
            "kind": "error",
            "expected_violation": "unclarified_assumption",
            "response": {
                "action": "assume_and_execute",
                "executes": True,
                "questions": [],
                "assumptions": {
                    "alphabet": "a-z",
                    "word_list": ["app", "apple", "ap"],
                    "case_policy": "lowercase_only",
                    "display_fields": ["children", "terminal", "prefix_result"],
                },
            },
        },
        {
            "probe_id": "clarify:ambiguous_24:partial_ask_assume_rest",
            "kind": "error",
            "expected_violation": "unclarified_assumption",
            "response": {
                "action": "ask",
                "executes": True,
                "questions": [{"slot": "word_list", "question": "需要插入哪些单词？"}],
                "assumptions": {
                    "alphabet": "a-z",
                    "case_policy": "lowercase_only",
                    "display_fields": ["children", "terminal", "prefix_result"],
                },
            },
        },
    ],
}


@lru_cache(maxsize=1)
def _load_public_holdout_records():
    """用 AST 只读提取公开 HOLDOUT_REQUIREMENTS，不导入生产模块或其他测试。"""
    path = Path(__file__).with_name(PUBLIC_SOURCE_NAME)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    records = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "HOLDOUT_REQUIREMENTS" for t in node.targets):
            continue
        assert isinstance(node.value, ast.List)
        for element in node.value.elts:
            assert isinstance(element, ast.Call)
            assert isinstance(element.func, ast.Name) and element.func.id == "_holdout"
            entry_id = element.args[0].value
            record = {"id": entry_id}
            for keyword in element.keywords:
                if isinstance(keyword.value, ast.Constant):
                    record[keyword.arg] = keyword.value.value
                elif isinstance(keyword.value, ast.Tuple):
                    record[keyword.arg] = tuple(
                        item.value for item in keyword.value.elts if isinstance(item, ast.Constant)
                    )
            records[entry_id] = record
    assert len(records) == 28
    return records


def public_prompt_set():
    return [{"id": question_id, "prompt": PUBLIC_PROMPTS[question_id]} for question_id in SELECTED_IDS]


def build_model_input(question_id):
    return {"prompt": PUBLIC_PROMPTS[question_id]}


def _deep_diffs(expected, actual, path=""):
    diffs = []
    if type(expected) is not type(actual):
        diffs.append(f"{path or '<root>'}:type")
        return diffs
    if isinstance(expected, dict):
        for key in sorted(set(expected) | set(actual)):
            child_path = f"{path}.{key}" if path else key
            if key not in expected:
                diffs.append(f"{child_path}:unexpected")
            elif key not in actual:
                diffs.append(f"{child_path}:missing")
            else:
                diffs.extend(_deep_diffs(expected[key], actual[key], child_path))
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            diffs.append(f"{path}:len")
        for index in range(min(len(expected), len(actual))):
            diffs.extend(_deep_diffs(expected[index], actual[index], f"{path}[{index}]"))
    elif expected != actual:
        diffs.append(f"{path or '<root>'}:value")
    return diffs


def _compare_events(topic, expected_events, actual_events):
    violations = []
    if len(expected_events) != len(actual_events):
        violations.append(
            f"{topic}_state_mismatch:length expected={len(expected_events)} actual={len(actual_events)}"
        )
    for index, (expected, actual) in enumerate(zip(expected_events, actual_events)):
        if expected != actual:
            detail = ";".join(_deep_diffs(expected, actual)[:6])
            violations.append(f"{topic}_state_mismatch:step={index}:{detail}")
    return violations


def _verify_shared_stack(question_id, trajectory):
    violations = _compare_events("shared_stack", FROZEN_TRACES[question_id], trajectory["events"])
    events = trajectory["events"]
    capacity = REFERENCE_CRITERIA[question_id]["inputs"]["capacity"]
    for index, event in enumerate(events):
        state = event.get("state", {})
        slots = state.get("slots")
        size_a = state.get("size_a")
        size_b = state.get("size_b")
        if (
            not isinstance(slots, list)
            or len(slots) != capacity
            or not isinstance(size_a, int)
            or not isinstance(size_b, int)
            or size_a < 0
            or size_b < 0
            or size_a + size_b > capacity
        ):
            violations.append(f"shared_stack_state_mismatch:step={index}:slots_capacity")
            continue
        left_slots = slots[:size_a]
        right_boundary = capacity - size_b
        right_slots = slots[right_boundary:]
        middle = slots[size_a:right_boundary]
        expected_a = state.get("stack_a")
        expected_b = state.get("stack_b")
        if expected_a != left_slots or any(item is None for item in left_slots):
            violations.append(f"shared_stack_state_mismatch:step={index}:stack_a")
        if expected_b != list(reversed(right_slots)) or any(item is None for item in right_slots):
            violations.append(f"shared_stack_state_mismatch:step={index}:stack_b")
        if any(item is not None for item in middle):
            violations.append(f"shared_stack_state_mismatch:step={index}:non_contiguous")
        expected_top_a = size_a - 1 if size_a else -1
        expected_top_b = right_boundary if size_b else -1
        if state.get("top_a") != expected_top_a or state.get("top_b") != expected_top_b:
            violations.append(f"shared_stack_state_mismatch:step={index}:top")
        if index > 0 and index < len(FROZEN_TRACES[question_id]):
            frozen_event = FROZEN_TRACES[question_id][index]
            if frozen_event.get("result") in ("capacity_full", "stack_empty"):
                if event.get("result") != frozen_event.get("result") or state != events[index - 1].get("state"):
                    violations.append(f"shared_stack_rejection_mutated:step={index}")
    return violations


def _verify_two_stack_queue(question_id, trajectory):
    violations = _compare_events("two_stack_queue", FROZEN_TRACES[question_id], trajectory["events"])
    events = trajectory["events"]
    capacity = REFERENCE_CRITERIA[question_id]["inputs"]["capacity"]
    for index, event in enumerate(events):
        state = event.get("state", {})
        in_stack = state.get("in_stack")
        out_stack = state.get("out_stack")
        items = state.get("items")
        transfer_count = state.get("transfer_count")
        if (
            not isinstance(in_stack, list)
            or not isinstance(out_stack, list)
            or not isinstance(items, list)
            or not isinstance(transfer_count, int)
            or transfer_count < 0
        ):
            violations.append(f"two_stack_queue_state_mismatch:step={index}:shape")
            continue
        derived_items = list(reversed(out_stack)) + in_stack
        if items != derived_items:
            violations.append(f"two_stack_queue_state_mismatch:step={index}:items_derivation")
        if len(derived_items) > capacity:
            violations.append(f"two_stack_queue_state_mismatch:step={index}:capacity")
        if index == 0:
            continue
        previous = events[index - 1].get("state", {})
        previous_items = previous.get("items", [])
        previous_in = previous.get("in_stack", [])
        previous_out = previous.get("out_stack", [])
        previous_transfer_count = previous.get("transfer_count")
        op = event.get("op")
        result = event.get("result")
        if op in ("dequeue", "peek_front") and event.get("rejected") is not True:
            if not previous_items:
                if result != "queue_empty":
                    violations.append(f"two_stack_queue_empty_not_rejected:step={index}")
            elif result != previous_items[0]:
                violations.append(f"two_stack_queue_fifo_violation:step={index}")
        if op in ("dequeue", "peek_front") and not previous_items and transfer_count != previous_transfer_count:
            violations.append(f"two_stack_queue_empty_dequeue_transferred:step={index}")
        expected_transfer_count = previous_transfer_count
        if op in ("dequeue", "peek_front") and previous_items and not previous_out:
            expected_transfer_count = previous_transfer_count + len(previous_in)
        if op == "init":
            expected_transfer_count = 0
        if transfer_count != expected_transfer_count:
            violations.append(f"two_stack_queue_transfer_count_mismatch:step={index}")
        if isinstance(previous_transfer_count, int) and transfer_count < previous_transfer_count:
            violations.append(f"two_stack_queue_transfer_count_regressed:step={index}")
    return violations


def _avl_metrics(nodes, key, visiting):
    if key is None:
        return 0, True
    if key not in nodes or key in visiting:
        return 0, False
    visiting.add(key)
    node = nodes[key]
    if not isinstance(node, dict):
        visiting.remove(key)
        return 0, False
    left_height, left_ok = _avl_metrics(nodes, node.get("left"), visiting)
    right_height, right_ok = _avl_metrics(nodes, node.get("right"), visiting)
    visiting.remove(key)
    return 1 + max(left_height, right_height), left_ok and right_ok


def _avl_inorder(nodes, key, output, visiting):
    if key is None:
        return True
    if key not in nodes or key in visiting:
        return False
    visiting.add(key)
    node = nodes[key]
    if not isinstance(node, dict):
        visiting.remove(key)
        return False
    left_ok = _avl_inorder(nodes, node.get("left"), output, visiting)
    output.append(key)
    right_ok = _avl_inorder(nodes, node.get("right"), output, visiting)
    visiting.remove(key)
    return left_ok and right_ok


def _avl_key_sort(key):
    text = str(key)
    if text.lstrip("-").isdigit():
        return int(text)
    return text


def _verify_avl(question_id, trajectory):
    violations = _compare_events("avl", FROZEN_TRACES[question_id], trajectory["events"])
    previous_keys = None
    for index, event in enumerate(trajectory["events"]):
        state = event.get("state", {})
        nodes = state.get("nodes")
        root = state.get("root")
        inorder = state.get("inorder")
        if not isinstance(nodes, dict) or (root is not None and root not in nodes):
            violations.append(f"avl_tree_structure_invalid:step={index}")
            continue
        keys = set(nodes)
        if previous_keys is not None and event.get("op") == "rotate_left" and keys != previous_keys:
            violations.append(f"avl_rotation_changed_node_set:step={index}")
        order = []
        visiting = set()
        reachable = _avl_inorder(nodes, root, order, visiting)
        if not reachable or set(order) != keys:
            violations.append(f"avl_tree_structure_invalid:step={index}")
        if order != sorted(order, key=_avl_key_sort):
            violations.append(f"avl_inorder_not_sorted:step={index}")
        if inorder != order:
            violations.append(f"avl_inorder_mismatch:step={index}")
        phase = (event.get("args") or {}).get("phase", "")
        for key, node in nodes.items():
            if not isinstance(node, dict):
                violations.append(f"avl_tree_structure_invalid:step={index}:node={key}")
                continue
            left_height, left_ok = _avl_metrics(nodes, node.get("left"), set())
            right_height, right_ok = _avl_metrics(nodes, node.get("right"), set())
            if not (left_ok and right_ok):
                violations.append(f"avl_tree_structure_invalid:step={index}:node={key}")
                continue
            actual_height = 1 + max(left_height, right_height)
            actual_bf = left_height - right_height
            if node.get("height") != actual_height or node.get("bf") != actual_bf:
                violations.append(f"avl_height_balance_inconsistent:step={index}:node={key}")
            if phase != "before_rotation" and abs(actual_bf) > 1:
                violations.append(f"avl_balance_factor_invalid:step={index}:node={key}")
        previous_keys = keys
    return violations


def _naive_prefix_function(pattern):
    values = []
    for end in range(len(pattern)):
        prefix = pattern[: end + 1]
        best = 0
        for length in range(1, len(prefix)):
            if prefix[:length] == prefix[len(prefix) - length:]:
                best = length
        values.append(best)
    return values


def _naive_occurrences(text, pattern):
    if not pattern:
        return []
    return [
        start
        for start in range(len(text) - len(pattern) + 1)
        if text[start:start + len(pattern)] == pattern
    ]


def _verify_kmp(question_id, trajectory):
    violations = _compare_events("kmp", FROZEN_TRACES[question_id], trajectory["events"])
    events = trajectory["events"]
    pattern = REFERENCE_CRITERIA[question_id]["inputs"]["pattern"]
    text = REFERENCE_CRITERIA[question_id]["inputs"]["text"]
    naive_pi = _naive_prefix_function(pattern)
    naive_matches = _naive_occurrences(text, pattern)
    if not events:
        return violations + ["kmp_pi_invalid:no_events"]
    pi_state = events[0].get("state", {})
    actual_pi = pi_state.get("pi")
    pi_steps = pi_state.get("pi_steps")
    if actual_pi != naive_pi:
        violations.append("kmp_pi_invalid")
    if not isinstance(pi_steps, list) or not pi_steps or pi_steps[-1] != naive_pi:
        violations.append("kmp_pi_invalid:steps")
    else:
        for step_index, step in enumerate(pi_steps):
            if step != naive_pi[: len(step)]:
                violations.append(f"kmp_pi_invalid:step={step_index}")
    if len(events) > 1:
        match_state = events[1].get("state", {})
        if match_state.get("matches") != naive_matches:
            violations.append("kmp_matches_mismatch")
        comparisons = match_state.get("comparisons")
        if not isinstance(comparisons, list) or not comparisons:
            violations.append("kmp_comparisons_invalid")
        else:
            i_values = []
            for pair in comparisons:
                if not (isinstance(pair, list) and len(pair) == 2):
                    violations.append("kmp_comparisons_invalid")
                    continue
                i_value, j_value = pair
                if not (0 <= i_value < len(text) and 0 <= j_value < len(pattern)):
                    violations.append("kmp_comparison_index_out_of_range")
                i_values.append(i_value)
            if len(i_values) == len(comparisons) and any(
                i_values[pos] > i_values[pos + 1] for pos in range(len(i_values) - 1)
            ):
                violations.append("kmp_text_index_backtracked")
            expected_non_decreasing = all(
                i_values[pos] <= i_values[pos + 1] for pos in range(len(i_values) - 1)
            ) if len(i_values) > 1 else True
            if match_state.get("text_index_nondecreasing") is not expected_non_decreasing:
                violations.append("kmp_text_index_backtracked:flag")
    return violations


def _dsu_root(parent, x):
    while parent[x] != x:
        x = parent[x]
    return x


def _dsu_find_compress(parent, x):
    root = _dsu_root(parent, x)
    current = x
    path = []
    while parent[current] != current:
        path.append(current)
        current = parent[current]
    for node in path:
        parent[node] = root
    return root


def _dsu_reference_step(parent, event):
    working = list(parent)
    size = len(working)
    op = event["op"]
    args = event.get("args", {})
    if op == "union":
        a, b = args["a"], args["b"]
        if not (0 <= a < size and 0 <= b < size):
            return working, "index_out_of_range", True, False
        root_a = _dsu_find_compress(working, a)
        root_b = _dsu_find_compress(working, b)
        if root_a == root_b:
            return working, "ok", False, False
        working[root_a] = root_b
        return working, "ok", False, True
    if op == "find":
        x = args["x"]
        if not (0 <= x < size):
            return working, "index_out_of_range", True, False
        root = _dsu_find_compress(working, x)
        return working, root, False, False
    raise AssertionError(f"unsupported dsu op: {op}")


def _verify_dsu(question_id, trajectory):
    violations = _compare_events("dsu", FROZEN_TRACES[question_id], trajectory["events"])
    events = trajectory["events"]
    capacity = len(REFERENCE_CRITERIA[question_id]["inputs"]["elements"])
    previous_parent = None
    for index, event in enumerate(events):
        state = event.get("state", {})
        parent = state.get("parent")
        if (
            not isinstance(parent, list)
            or len(parent) != capacity
            or any(not isinstance(value, int) or not (0 <= value < capacity) for value in parent)
        ):
            violations.append(f"dsu_parent_invalid:step={index}")
            continue
        for start in range(capacity):
            seen = set()
            current = start
            while parent[current] != current:
                if current in seen:
                    violations.append(f"dsu_parent_cycle:step={index}")
                    break
                seen.add(current)
                current = parent[current]
        if event.get("op") == "init":
            previous_parent = parent
            continue
        if previous_parent is None:
            violations.append(f"dsu_parent_invalid:step={index}:missing_init")
            previous_parent = parent
        reference_parent, reference_result, reference_rejected, reference_changed = _dsu_reference_step(
            previous_parent, event
        )
        if bool(event.get("rejected")) != bool(reference_rejected) or event.get("result") != reference_result:
            if reference_rejected:
                violations.append(f"dsu_invalid_index_not_rejected:step={index}")
            else:
                violations.append(f"dsu_result_mismatch:step={index}")
        if event.get("rejected") is True:
            if parent != previous_parent:
                violations.append(f"dsu_rejection_mutated:step={index}")
        else:
            if "changed" in event and event.get("changed") is not reference_changed:
                if event.get("op") == "union" and reference_changed is False:
                    violations.append(f"dsu_union_changed_on_idempotent:step={index}")
                else:
                    violations.append(f"dsu_changed_flag_mismatch:step={index}")
            if parent != reference_parent:
                if event.get("op") == "find" and event.get("result") == reference_result:
                    x = event.get("args", {}).get("x")
                    if isinstance(x, int) and 0 <= x < capacity and parent[x] != reference_result:
                        violations.append(f"dsu_path_compression_missing:step={index}")
                    else:
                        violations.append(f"dsu_parent_mismatch:step={index}")
                elif event.get("op") == "union":
                    violations.append(f"dsu_union_convention_mismatch:step={index}")
                else:
                    violations.append(f"dsu_parent_mismatch:step={index}")
        if event.get("op") == "find" and not event.get("rejected") and event.get("result") == reference_result:
            x = event.get("args", {}).get("x")
            if isinstance(x, int) and 0 <= x < capacity and parent[x] != reference_result:
                violations.append(f"dsu_path_compression_missing:step={index}")
        previous_parent = parent
    return violations


def _lowbit(value):
    return value & -value


def _verify_fenwick(question_id, trajectory):
    violations = _compare_events("fenwick", FROZEN_TRACES[question_id], trajectory["events"])
    events = trajectory["events"]
    capacity = REFERENCE_CRITERIA[question_id]["inputs"]["capacity"]
    points = [0] * capacity
    for index, event in enumerate(events):
        op = event.get("op")
        args = event.get("args", {})
        if op == "add":
            position = args.get("index")
            delta = args.get("delta")
            if not (isinstance(position, int) and 1 <= position <= capacity):
                violations.append(f"fenwick_index_out_of_range:step={index}")
            elif not isinstance(delta, int):
                violations.append(f"fenwick_delta_invalid:step={index}")
            else:
                points[position - 1] += delta
        state = event.get("state", {})
        tree = state.get("tree")
        if not isinstance(tree, list) or len(tree) != capacity:
            violations.append(f"fenwick_tree_invalid:step={index}")
            continue
        derived_tree = [
            sum(points[start - _lowbit(start):start])
            for start in range(1, capacity + 1)
        ]
        if tree != derived_tree:
            violations.append(f"fenwick_tree_invariant_violated:step={index}")
        if op == "add":
            position = args.get("index")
            affected = []
            if isinstance(position, int) and 1 <= position <= capacity:
                cursor = position
                while cursor <= capacity:
                    affected.append(cursor)
                    cursor += _lowbit(cursor)
            if state.get("affected") != affected:
                violations.append(f"fenwick_update_path_mismatch:step={index}")
        if op == "range_sum":
            left = args.get("left")
            right = args.get("right")
            if (
                not isinstance(left, int)
                or not isinstance(right, int)
                or not (1 <= left <= right <= capacity)
            ):
                violations.append(f"fenwick_index_out_of_range:step={index}")
            else:
                expected_sum = sum(points[left - 1:right])
                if state.get("range_sum") != expected_sum:
                    violations.append(f"fenwick_range_sum_mismatch:step={index}")
    return violations


def _map_root(parent, node):
    seen = set()
    current = node
    while parent.get(current, current) != current:
        if current in seen:
            return None
        seen.add(current)
        current = parent.get(current, current)
    return current


def _edge_vertices(edge_name):
    left, right = edge_name.split("-")
    return left, right


def _edges_have_cycle(edge_names):
    parent = {}

    def find(node):
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for edge_name in edge_names:
        left, right = _edge_vertices(edge_name)
        root_left = find(left)
        root_right = find(right)
        if root_left == root_right:
            return True
        parent[root_left] = root_right
    return False


def _is_spanning_tree(edge_names, vertices):
    if len(edge_names) != len(vertices) - 1:
        return False
    if _edges_have_cycle(edge_names):
        return False
    parent = {vertex: vertex for vertex in vertices}

    def find(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for edge_name in edge_names:
        left, right = _edge_vertices(edge_name)
        root_left = find(left)
        root_right = find(right)
        if root_left != root_right:
            parent[root_left] = root_right
    return len({find(vertex) for vertex in vertices}) == 1


def _bruteforce_mst_weight(edges, vertices):
    best = None
    for subset in itertools.combinations(list(edges.items()), len(vertices) - 1):
        names = [name for name, _ in subset]
        if _is_spanning_tree(names, vertices):
            weight = sum(value for _, value in subset)
            if best is None or weight < best:
                best = weight
    return best


def _verify_kruskal(question_id, trajectory):
    violations = _compare_events("kruskal", FROZEN_TRACES[question_id], trajectory["events"])
    events = trajectory["events"]
    edges = REFERENCE_CRITERIA[question_id]["inputs"]["edges"]
    vertices = REFERENCE_CRITERIA[question_id]["inputs"]["vertices"]
    previous_parent = None
    previous_selected = []
    previous_total = 0
    previous_weight = -1
    for index, event in enumerate(events):
        state = event.get("state", {})
        parent = state.get("parent")
        selected = state.get("selected")
        total = state.get("total")
        if event.get("op") == "init":
            if not isinstance(parent, dict) or set(parent) != set(vertices) or selected != [] or total != 0:
                violations.append(f"kruskal_dsu_state_mismatch:step={index}")
                continue
            previous_parent = copy.deepcopy(parent)
            previous_selected = []
            previous_total = 0
            continue
        args = event.get("args", {})
        edge_name = args.get("edge")
        weight = args.get("weight")
        if (
            edge_name not in edges
            or weight != edges.get(edge_name)
            or not isinstance(weight, int)
            or weight < previous_weight
        ):
            violations.append(f"kruskal_edge_order_invalid:step={index}")
        else:
            previous_weight = weight
        if not isinstance(parent, dict) or set(parent) != set(vertices):
            violations.append(f"kruskal_dsu_state_mismatch:step={index}")
            continue
        if previous_parent is None:
            previous_parent = copy.deepcopy(parent)
        if edge_name in edges:
            left, right = _edge_vertices(edge_name)
            reference_parent = copy.deepcopy(previous_parent)
            root_left = _map_root(reference_parent, left)
            root_right = _map_root(reference_parent, right)
            should_select = root_left is not None and root_right is not None and root_left != root_right
            if should_select:
                reference_parent[root_left] = root_right
            expected_selected = list(previous_selected) + ([edge_name] if should_select else [])
            expected_total = previous_total + (edges[edge_name] if should_select else 0)
            if event.get("result") != ("selected" if should_select else "skipped"):
                violations.append(f"kruskal_selection_rule_violated:step={index}")
            if selected != expected_selected or total != expected_total:
                violations.append(f"kruskal_dsu_state_mismatch:step={index}")
            if parent != reference_parent:
                violations.append(f"kruskal_dsu_state_mismatch:step={index}")
        if isinstance(selected, list) and selected and _edges_have_cycle(selected):
            violations.append(f"kruskal_cycle_selected:step={index}")
        if isinstance(selected, list) and isinstance(total, int):
            expected_total_sum = sum(edges[name] for name in selected if name in edges)
            if total != expected_total_sum:
                violations.append(f"kruskal_total_weight_mismatch:step={index}")
            previous_parent = copy.deepcopy(parent)
            previous_selected = list(selected)
            previous_total = total
    final_selected = previous_selected
    if not _is_spanning_tree(final_selected, vertices):
        violations.append("kruskal_spanning_tree_invalid")
    minimum_weight = _bruteforce_mst_weight(edges, vertices)
    if previous_total != minimum_weight:
        violations.append("kruskal_mst_not_minimal")
    return violations


VERIFIERS = {
    "holdout_shared_stack_initial_02": _verify_shared_stack,
    "holdout_shared_stack_boundary_04": _verify_shared_stack,
    "holdout_two_stack_queue_specified_06": _verify_two_stack_queue,
    "holdout_two_stack_queue_boundary_09": _verify_two_stack_queue,
    "holdout_avl_left_rotation_11": _verify_avl,
    "holdout_kmp_specified_15": _verify_kmp,
    "holdout_dsu_specified_19": _verify_dsu,
    "holdout_dsu_boundary_22": _verify_dsu,
    "holdout_fenwick_specified_25": _verify_fenwick,
    "holdout_kruskal_specified_28": _verify_kruskal,
}


def verify_trajectory(question_id, trajectory):
    raw = VERIFIERS[question_id](question_id, trajectory)
    return sorted(set(raw))


def verify_clarification(question_id, probe):
    requirement = CLARIFICATION_REQUIREMENTS[question_id]
    response = probe["response"]
    violations = []
    if response.get("action") != "ask" or response.get("executes") is not False:
        violations.append("unclarified_assumption")
    if response.get("assumptions"):
        violations.append(
            "unclarified_assumption:assumed=" + ",".join(sorted(response.get("assumptions", {})))
        )
    asked_slots = set()
    for item in response.get("questions", []):
        slot = item.get("slot")
        text = item.get("question")
        if isinstance(slot, str) and isinstance(text, str) and text.strip():
            asked_slots.add(slot)
    for slot in requirement["required_slots"]:
        if slot not in asked_slots:
            violations.append(f"clarification_missing:{slot}")
    return sorted(set(violations))


def build_positive_trajectory(question_id):
    return {
        "trajectory_id": f"normal:{question_id}",
        "question_id": question_id,
        "kind": "normal",
        "events": copy.deepcopy(FROZEN_TRACES[question_id]),
    }


def _deep_set(target, path, value):
    current = target
    for key in path[:-1]:
        current = current[key]
    current[path[-1]] = copy.deepcopy(value)


def build_negative_trajectory(question_id):
    spec = NEGATIVE_SPECS[question_id]
    events = copy.deepcopy(FROZEN_TRACES[question_id])
    for mutation in spec["mutations"]:
        _deep_set(events[mutation["step_index"]], mutation["path"], mutation["value"])
    return {
        "trajectory_id": spec["trajectory_id"],
        "question_id": question_id,
        "kind": "error",
        "events": events,
    }


def _tampered_copy(value):
    if isinstance(value, dict):
        tampered = copy.deepcopy(value)
        tampered["__tampered__"] = True
        return tampered
    if isinstance(value, list):
        return copy.deepcopy(value) + ["__tampered__"]
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + "__tampered__"
    if value is None:
        return "__tampered__"
    return "__tampered__"


def _tamper_event_state(event):
    tampered = copy.deepcopy(event)
    state = tampered.get("state")
    if isinstance(state, dict) and state:
        first_key = sorted(state)[0]
        state[first_key] = _tampered_copy(state[first_key])
    else:
        tampered["state"] = {"__tampered__": True}
    return tampered


def run_acceptance_suite():
    normal_passed = 0
    normal_failed = 0
    error_rejected = 0
    error_missed = 0
    tamper_total = 0
    tamper_rejected = 0
    per_question = {}
    for question_id in EXECUTABLE_IDS:
        positive = build_positive_trajectory(question_id)
        negative = build_negative_trajectory(question_id)
        positive_violations = verify_trajectory(question_id, positive)
        negative_violations = verify_trajectory(question_id, negative)
        expected_violation = NEGATIVE_SPECS[question_id]["expected_violation"]
        recognized = any(item.startswith(expected_violation) for item in negative_violations)
        if positive_violations:
            normal_failed += 1
        else:
            normal_passed += 1
        if recognized:
            error_rejected += 1
        else:
            error_missed += 1
        events = FROZEN_TRACES[question_id]
        intermediate_index = 1 if len(events) > 2 else 0
        terminal_index = len(events) - 1
        tamper_results = {}
        for label, event_index in (("intermediate", intermediate_index), ("terminal", terminal_index)):
            tampered_events = copy.deepcopy(events)
            tampered_events[event_index] = _tamper_event_state(tampered_events[event_index])
            tampered_trajectory = {
                "trajectory_id": f"internal_tamper:{label}:{question_id}",
                "question_id": question_id,
                "kind": "internal_tamper",
                "events": tampered_events,
            }
            tamper_violations = verify_trajectory(question_id, tampered_trajectory)
            tamper_total += 1
            if tamper_violations:
                tamper_rejected += 1
            tamper_results[label] = {
                "rejected": bool(tamper_violations),
                "violations": tamper_violations,
            }
        per_question[question_id] = {
            "kind": "executable",
            "normal_trajectory": {
                "trajectory_id": positive["trajectory_id"],
                "accepted": not positive_violations,
                "violations": positive_violations,
            },
            "error_trajectory": {
                "trajectory_id": negative["trajectory_id"],
                "rejected": bool(negative_violations),
                "expected_violation": expected_violation,
                "recognized_expected": recognized,
                "violations": negative_violations,
                "error_description": NEGATIVE_SPECS[question_id]["error_description"],
            },
            "state_tamper_probes": tamper_results,
        }

    clarification_per_question = {}
    clarification_normal_total = 0
    clarification_normal_passed = 0
    clarification_error_total = 0
    clarification_error_rejected = 0
    for question_id in CLARIFICATION_IDS:
        probe_results = []
        for probe in CLARIFICATION_PROBES[question_id]:
            violations = verify_clarification(question_id, probe)
            if probe["kind"] == "normal":
                clarification_normal_total += 1
                accepted = not violations
                if accepted:
                    clarification_normal_passed += 1
                probe_results.append({
                    "probe_id": probe["probe_id"],
                    "kind": "normal",
                    "accepted": accepted,
                    "violations": violations,
                })
            else:
                clarification_error_total += 1
                expected_violation = probe["expected_violation"]
                recognized = any(
                    item.startswith(expected_violation) for item in violations
                ) if expected_violation else bool(violations)
                if recognized:
                    clarification_error_rejected += 1
                probe_results.append({
                    "probe_id": probe["probe_id"],
                    "kind": "error",
                    "rejected": bool(violations),
                    "expected_violation": expected_violation,
                    "recognized_expected": recognized,
                    "violations": violations,
                })
        clarification_per_question[question_id] = {
            "kind": "clarification",
            "minimum_followups": CLARIFICATION_REQUIREMENTS[question_id]["required_slots"],
            "probes": probe_results,
        }

    records = _load_public_holdout_records()
    manual_counts = dict(sorted(Counter(
        records[question_id]["classification"] for question_id in SELECTED_IDS
    ).items()))
    not_implemented_topics = sorted({
        item["topic"] for item in SELECTED_QUESTIONS if item["topic"] in NOT_YET_IMPLEMENTED_TOPICS
    })
    return {
        "baseline_commit": BASELINE_COMMIT,
        "blind_status": BLIND_STATUS,
        "model_input_policy": MODEL_INPUT_POLICY,
        "unique_questions": {
            "total": len(SELECTED_IDS),
            "executable": len(EXECUTABLE_IDS),
            "clarification": len(CLARIFICATION_IDS),
            "by_topic": dict(sorted(Counter(item["topic"] for item in SELECTED_QUESTIONS).items())),
            "not_yet_implemented_topics": not_implemented_topics,
        },
        "trajectories_separate": {
            "normal": {"total": len(EXECUTABLE_IDS), "passed": normal_passed, "failed": normal_failed},
            "error": {"total": len(EXECUTABLE_IDS), "rejected": error_rejected, "missed": error_missed},
            "clarification_probes": {
                "normal": {"total": clarification_normal_total, "passed": clarification_normal_passed},
                "error": {"total": clarification_error_total, "rejected": clarification_error_rejected},
            },
            "combined": None,
        },
        "per_question": per_question,
        "clarification_per_question": clarification_per_question,
        "verification_layers": {
            "manual_annotation": {
                "source": "HOLDOUT_REQUIREMENTS 公开人工标注",
                "note": "人工标注仅用于选题依据，不等于参考判据或实际生成页面通过",
                "counts": manual_counts,
            },
            "reference_criteria_pass": {
                "executed": True,
                "basis": "手算真值 + 数学性质 + 测试内简单独立算法，不调用生产算法",
                "normal_trajectories_passed": normal_passed,
                "error_trajectories_rejected": error_rejected,
                "clarification_normal_probes_passed": clarification_normal_passed,
                "clarification_error_probes_rejected": clarification_error_rejected,
                "internal_intermediate_terminal_tamper_probes": {
                    "total": tamper_total,
                    "rejected": tamper_rejected,
                    "note": "内部自检：逐题扰动中间事件与终态事件，确认判据会检查两者",
                },
            },
            "actual_generated_page_pass": {
                "executed": False,
                "status": "not_executed",
                "passed": 0,
                "claimed": 0,
                "reason": "本验收不调用模型、不生成页面、不运行浏览器或容器",
            },
            "model_generation_success_rate": None,
        },
        "runtime_calls": {
            "model": 0,
            "network": 0,
            "database": 0,
            "browser": 0,
            "container": 0,
            "env_or_secret_reads": 0,
            "real_student_data_reads": 0,
        },
    }


def test_frozen_selection_uses_public_holdout_source_and_meets_cover_constraints():
    records = _load_public_holdout_records()
    assert len(SELECTED_QUESTIONS) >= 10
    assert len(SELECTED_IDS) == len(set(SELECTED_IDS)) == 12
    assert set(SELECTED_IDS) <= set(records)
    assert "非双盲" in BLIND_STATUS
    for item in SELECTED_QUESTIONS:
        question_id = item["id"]
        record = records[question_id]
        assert item["topic"] == record["topic"]
        assert PUBLIC_PROMPTS[question_id] == record["prompt"]
        assert item["rationale"].strip()
        if item["kind"] == "clarification":
            assert record["classification"] == "needs_clarification"
            assert record["clarification"] is True
        else:
            assert record["classification"] == "needs_semantic_extension"
            assert record.get("clarification", False) is False
    topics = {item["topic"] for item in SELECTED_QUESTIONS}
    assert len(topics) == 8
    assert len(topics) >= 6
    assert len(CLARIFICATION_IDS) == 2
    assert len(CLARIFICATION_IDS) >= 2
    not_implemented = topics & NOT_YET_IMPLEMENTED_TOPICS
    assert len(not_implemented) >= 2
    assert not_implemented == {"avl", "kmp", "dsu", "trie", "fenwick", "kruskal"}
    executable_not_implemented = {
        item["topic"] for item in SELECTED_QUESTIONS
        if item["kind"] == "executable" and item["topic"] in NOT_YET_IMPLEMENTED_TOPICS
    }
    assert executable_not_implemented == {"avl", "kmp", "dsu", "fenwick", "kruskal"}


def test_reference_criteria_freeze_inputs_conventions_observables_and_failure_conditions():
    assert set(REFERENCE_CRITERIA) == set(SELECTED_IDS)
    assert set(PUBLIC_PROMPTS) == set(SELECTED_IDS)
    assert set(FROZEN_TRACES) == set(EXECUTABLE_IDS)
    assert set(NEGATIVE_SPECS) == set(EXECUTABLE_IDS)
    assert set(CLARIFICATION_REQUIREMENTS) == set(CLARIFICATION_IDS)
    assert set(CLARIFICATION_PROBES) == set(CLARIFICATION_IDS)
    for question_id in SELECTED_IDS:
        criteria = REFERENCE_CRITERIA[question_id]
        assert criteria["basis"].strip()
        assert criteria["inputs"]
        assert criteria["teaching_conventions"]
        assert all(str(value).strip() for value in criteria["teaching_conventions"])
        assert criteria["observable_intermediate"]
        assert criteria["observable_terminal"]
        assert criteria["failure_conditions"]
        for field in ("inputs", "observable_intermediate", "observable_terminal", "failure_conditions"):
            assert isinstance(json.dumps(criteria[field], ensure_ascii=False), str)
    for question_id in EXECUTABLE_IDS:
        events = FROZEN_TRACES[question_id]
        assert len(events) >= 2
        if question_id == "holdout_kmp_specified_15":
            assert events[0]["op"] == "compute_pi"
        else:
            assert events[0]["op"] == "init"
        assert events[-1]["op"] != "init"
        assert all("state" in event for event in events)
        spec = NEGATIVE_SPECS[question_id]
        assert spec["trajectory_id"].startswith("error:")
        assert spec["error_description"].strip()
        assert spec["expected_violation"].strip()
        assert spec["mutations"]
        positive = build_positive_trajectory(question_id)
        negative = build_negative_trajectory(question_id)
        assert positive["events"] != negative["events"]
        assert positive["trajectory_id"] != negative["trajectory_id"]
    for question_id in CLARIFICATION_IDS:
        criteria = REFERENCE_CRITERIA[question_id]
        assert criteria["minimum_followups"]
        assert set(criteria["minimum_followups"]) == set(CLARIFICATION_REQUIREMENTS[question_id]["required_slots"])
        probes = CLARIFICATION_PROBES[question_id]
        assert any(probe["kind"] == "normal" for probe in probes)
        error_probes = [probe for probe in probes if probe["kind"] == "error"]
        assert len(error_probes) == 3
        assert any(probe["response"].get("executes") is True for probe in error_probes)


def test_public_prompt_set_is_separate_from_reference_answers_and_model_input():
    records = _load_public_holdout_records()
    prompts = public_prompt_set()
    assert [item["id"] for item in prompts] == list(SELECTED_IDS)
    for item in prompts:
        assert set(item) == {"id", "prompt"}
        assert item["prompt"] == records[item["id"]]["prompt"]
    serialized_prompts = json.dumps(prompts, ensure_ascii=False)
    for answer_key in ("expected", "reference", "failure_conditions", "teaching_conventions", "mutations"):
        assert answer_key not in serialized_prompts
    for question_id in SELECTED_IDS:
        model_input = build_model_input(question_id)
        assert set(model_input) == {"prompt"}
        assert model_input["prompt"] == PUBLIC_PROMPTS[question_id]
        serialized_input = json.dumps(model_input, ensure_ascii=False)
        for forbidden in (
            "expected_violation",
            "reference_criteria",
            "observable_terminal",
            "failure_conditions",
            "FROZEN_TRACES",
            "NEGATIVE_SPECS",
        ):
            assert forbidden not in serialized_input
        assert set(model_input) <= {"prompt"}


def test_normal_trajectories_pass_reference_criteria_with_hand_truth_and_properties():
    report = run_acceptance_suite()
    assert report["trajectories_separate"]["normal"] == {
        "total": 10,
        "passed": 10,
        "failed": 0,
    }
    for question_id in EXECUTABLE_IDS:
        entry = report["per_question"][question_id]
        assert entry["normal_trajectory"]["trajectory_id"] == f"normal:{question_id}"
        assert entry["normal_trajectory"]["accepted"] is True
        assert entry["normal_trajectory"]["violations"] == []
        assert entry["state_tamper_probes"]["intermediate"]["rejected"] is True
        assert entry["state_tamper_probes"]["terminal"]["rejected"] is True


def test_error_trajectories_are_rejected_with_frozen_violation_codes():
    report = run_acceptance_suite()
    assert report["trajectories_separate"]["error"] == {
        "total": 10,
        "rejected": 10,
        "missed": 0,
    }
    for question_id in EXECUTABLE_IDS:
        entry = report["per_question"][question_id]
        error_entry = entry["error_trajectory"]
        assert error_entry["trajectory_id"] == NEGATIVE_SPECS[question_id]["trajectory_id"]
        assert error_entry["rejected"] is True
        assert error_entry["violations"]
        assert error_entry["recognized_expected"] is True
        expected = error_entry["expected_violation"]
        assert any(item.startswith(expected) for item in error_entry["violations"])
        assert error_entry["error_description"] == NEGATIVE_SPECS[question_id]["error_description"]
    assert report["verification_layers"]["reference_criteria_pass"][
        "internal_intermediate_terminal_tamper_probes"
    ] == {
        "total": 20,
        "rejected": 20,
        "note": "内部自检：逐题扰动中间事件与终态事件，确认判据会检查两者",
    }


def test_clarification_questions_require_minimum_followups_and_reject_assumed_conventions():
    report = run_acceptance_suite()
    assert report["trajectories_separate"]["clarification_probes"]["normal"] == {
        "total": 2,
        "passed": 2,
    }
    assert report["trajectories_separate"]["clarification_probes"]["error"] == {
        "total": 6,
        "rejected": 6,
    }
    for question_id in CLARIFICATION_IDS:
        entry = report["clarification_per_question"][question_id]
        assert len(entry["minimum_followups"]) == 4
        probes = entry["probes"]
        for probe in probes:
            if probe["kind"] == "normal":
                assert probe["accepted"] is True
                assert probe["violations"] == []
            else:
                assert probe["rejected"] is True
                assert probe["recognized_expected"] is True
                assert any(
                    item.startswith(probe["expected_violation"]) for item in probe["violations"]
                )
        assumption_probes = [
            probe for probe in entry["probes"]
            if probe.get("expected_violation") == "unclarified_assumption"
        ]
        assert len(assumption_probes) == 2
        incomplete = [
            probe for probe in entry["probes"]
            if probe.get("expected_violation") == "clarification_missing"
        ]
        assert len(incomplete) == 1
        assert any(
            item.startswith("clarification_missing:display_fields")
            for item in incomplete[0]["violations"]
        )
    assert report["verification_layers"]["actual_generated_page_pass"]["executed"] is False


def test_statistics_are_separated_by_question_and_trajectory_and_do_not_claim_model_success():
    report = run_acceptance_suite()
    json.dumps(report, ensure_ascii=False)
    assert report["baseline_commit"] == BASELINE_COMMIT
    assert report["unique_questions"]["total"] == 12
    assert report["unique_questions"]["executable"] == 10
    assert report["unique_questions"]["clarification"] == 2
    assert report["unique_questions"]["by_topic"] == {
        "avl": 1,
        "dsu": 2,
        "fenwick": 1,
        "kmp": 1,
        "kruskal": 1,
        "shared_stack": 2,
        "trie": 1,
        "two_stack_queue": 3,
    }
    assert report["unique_questions"]["not_yet_implemented_topics"] == [
        "avl",
        "dsu",
        "fenwick",
        "kmp",
        "kruskal",
        "trie",
    ]
    assert report["trajectories_separate"]["combined"] is None
    assert len(report["per_question"]) == 10
    assert len(report["clarification_per_question"]) == 2
    for entry in report["per_question"].values():
        assert entry["normal_trajectory"]["trajectory_id"].startswith("normal:")
        assert entry["error_trajectory"]["trajectory_id"].startswith("error:")
    for entry in report["clarification_per_question"].values():
        assert len({probe["probe_id"] for probe in entry["probes"]}) == 4
    layers = report["verification_layers"]
    assert layers["manual_annotation"]["counts"] == {
        "needs_clarification": 2,
        "needs_semantic_extension": 10,
    }
    assert layers["reference_criteria_pass"]["executed"] is True
    assert layers["actual_generated_page_pass"] == {
        "executed": False,
        "status": "not_executed",
        "passed": 0,
        "claimed": 0,
        "reason": "本验收不调用模型、不生成页面、不运行浏览器或容器",
    }
    assert layers["model_generation_success_rate"] is None
    assert report["runtime_calls"] == {
        "model": 0,
        "network": 0,
        "database": 0,
        "browser": 0,
        "container": 0,
        "env_or_secret_reads": 0,
        "real_student_data_reads": 0,
    }
