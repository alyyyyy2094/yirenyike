"""W14-AJ-B 开放需求能力缺口离线分析。

仅做只读分析与一致性验证：
- 通过原始 catalog 的稳定 id 引用 91 题中的 41 道 needs_semantic_extension；
- 分类标签只用于离线分析，不写入生产协议、不修改原始题库或既有实现；
- 人工分类、理论可支持性和实际验证结果明确分离；
- 不调用模型、不访问网络/数据库/浏览器。
"""
from __future__ import annotations

import importlib.util
import json
from collections import Counter
from pathlib import Path


def _load_catalog():
    path = Path(__file__).with_name("test_visual_w14_open_intent_catalog.py")
    spec = importlib.util.spec_from_file_location("w14_open_intent_catalog_gap_source", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


CATALOG_MODULE = _load_catalog()
ORIGINAL_CATALOG = CATALOG_MODULE.CATALOG
ORIGINAL_BY_ID = {entry["id"]: entry for entry in ORIGINAL_CATALOG}
ORIGINAL_CLASSIFICATION_COUNTS = CATALOG_MODULE.CLASSIFICATION_LABELS

CAPABILITIES = {
    "state_history_restore": "通用状态管理与历史回放",
    "dynamic_input_branch": "动态输入及分支执行",
    "generic_structure_view": "通用数据结构展示",
    "algo_rule_params": "算法规则及参数变化",
    "algo_new_logic": "完全不同的算法逻辑",
    "verify_independent": "算法正确性独立验证",
    "clarify_convention": "模糊需求及教学约定",
    "existing_reclassified": "现有机制已经能够表达但原始分类可能不准确",
}

RUNTIME_CAPABILITY_KEYS = (
    "state_history_restore",
    "dynamic_input_branch",
    "generic_structure_view",
)

ALGO_TAG_KEYS = ("algo_rule_params", "algo_new_logic", "existing_reclassified")

THEORETICAL_SUPPORT_VALUES = (
    "existing_mechanism_reclassified",
    "rule_parameter_extension",
    "new_algorithm_logic",
)

VERIFICATION_MODES = (
    "reuse_existing_oracle",
    "extend_family_oracle",
    "new_oracle",
)

ANALYSIS_META = {
    "manual_classification_source": "原始 catalog 人工标注，不等于自动生成成功率",
    "theoretical_support_source": "本文件按现有规格/引擎代码静态判断，不等于已实现",
    "actual_verification": {
        "status": "not_implemented_not_verified",
        "verified_capability_claims": 0,
        "model_calls": 0,
        "network_calls": 0,
        "database_calls": 0,
        "browser_calls": 0,
    },
    "runtime_public_equals_algorithm": False,
    "model_can_write_code_is_verified_capability": False,
}


def _gap(
    entry_id,
    *,
    family,
    actual_need,
    missing_capability,
    runtime_parts,
    algorithm_specific,
    verification_parts,
    verification_mode,
    tags,
    theoretical_support,
    minimal_change,
    basis,
    uncertainty,
    needs_clarification=False,
    clarification_note="",
):
    return {
        "id": entry_id,
        "family": family,
        "actual_need": actual_need,
        "missing_capability": tuple(missing_capability),
        "runtime_parts": tuple(runtime_parts),
        "algorithm_specific": tuple(algorithm_specific),
        "verification_parts": tuple(verification_parts),
        "verification_mode": verification_mode,
        "needs_clarification": bool(needs_clarification),
        "clarification_note": clarification_note,
        "minimal_change": minimal_change,
        "capability_tags": tuple(tags),
        "theoretical_support": theoretical_support,
        "basis": basis,
        "uncertainty": uncertainty,
        "actually_verified": False,
    }


GAP_ANALYSIS = [
    _gap(
        "arr_index_insert_unsupported",
        family="linear_sequence",
        actual_need="顺序表按指定下标插入 15 和删除指定位置元素，并实时显示数组与长度。",
        missing_capability=(
            "线性族只有端点 push/pop/peek，没有 insert_at/delete_at 动作",
            "动作参数不支持位置下标，也缺少元素后移/前移的逐步语义",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("按下标插入/删除时的边界判断、元素搬移方向与长度更新规则",),
        verification_parts=("每步序列与长度、越界拒绝保持原状、容量不变量",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_rule_params", "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="在现有线性规格增加带 index 参数的 insert_at/delete_at 动作及搬移不变量，不新增独立引擎。",
        basis="已有线性引擎的 items/size 状态可复用；缺口是动作规则而非新结构。",
        uncertainty="“位置 1”与“删除位置 2”是 0 基还是 1 基、删除的是插入前还是插入后位置，会影响预期终态。",
        needs_clarification=True,
        clarification_note="需确认下标基数和删除位置是在插入前还是插入后计数。",
    ),
    _gap(
        "arr_random_access_unsupported",
        family="linear_sequence",
        actual_need="顺序表按下标读取原值并把指定下标元素改为新值。",
        missing_capability=(
            "线性族缺少按 index 读取/修改的动作及其观察字段",
            "没有下标越界时的拒绝码与状态保持语义",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("随机访问下标合法性、只更新目标位置并保持顺序的规则",),
        verification_parts=("读取结果与目标元素一致、修改后仅目标位置变化、越界拒绝不改变状态",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_rule_params", "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="给线性族补充 read_at/update_at 动作、index/value 参数和越界拒绝码。",
        basis="顺序表的底层 items 已存在，按索引访问是现有结构的简单查询/更新扩展。",
        uncertainty="“下标 1”按常见 0 基应读 7，但题面未显式声明下标基数。",
        needs_clarification=True,
        clarification_note="需确认下标从 0 还是从 1 开始。",
    ),
    _gap(
        "arr_reverse_inplace_unsupported",
        family="linear_sequence",
        actual_need="顺序表原地逆置，逐步展示首尾指针交换过程。",
        missing_capability=(
            "线性族没有 reverse_step/双指针推进语义",
            "没有 left/right 指针或交换动作的可观察字段",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("双指针相向移动、交换终止条件和中间步状态规则",),
        verification_parts=("每步元素多重集守恒、指针推进方向、终态等于逆序、奇数/偶数中心处理",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="为数组类主题增加按步执行的逆置过程定义和指针/交换观察字段，不能只靠通用运行时推导。",
        basis="现有线性动画只按端点动作修改；逆置是多步过程算法，需独立步骤语义。",
        uncertainty="未规定指针相遇时是否记录一次“中间确认”步骤，逐步帧数可能有两类合理实现。",
    ),
    _gap(
        "arr_merge_sorted_unsupported",
        family="linear_sequence",
        actual_need="合并两个升序顺序表并展示双指针比较过程。",
        missing_capability=(
            "单个线性规格只能承载一个序列，缺少两个输入表与输出表",
            "没有 i/j 双指针、比较选择与剩余元素复制步骤",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("双指针比较、相等时选择哪一侧、尾部剩余元素复制规则",),
        verification_parts=("输出升序、输入多重集并集守恒、指针单调推进、每步比较记录",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增多序列合并规格或算法过程定义，保留两个输入与输出状态；运行时只需承载多视图和回放。",
        basis="当前线性族是单序列模型，无法在现有观察字段中自然表达两个游标和合并结果。",
        uncertainty="相等元素的先后约定未指定；虽然样例元素不相等，扩展示例会暴露稳定性差异。",
    ),
    _gap(
        "list_head_insert_chain",
        family="linear_sequence",
        actual_need="用单链表头插法从空表依次插入 A、B、C，支持删除表头并限制链长 5。",
        missing_capability=(
            "线性族只有逻辑 items，没有节点、next 指针、头指针等链式字段",
            "缺少头插建表与其结点连接过程语义",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("结点创建、next 指向旧表头、head 更新和链长限制规则",),
        verification_parts=("链长与容量、头插后的元素顺序、无环/可达性、删除表头后的结构完整性",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="为链式结构增加节点/next/head 状态模型与头插、删头动作；通用运行时负责展示和回放。",
        basis="题面教学目标是链式结点连接，不能用线性 items 冒充内部链结构。",
        uncertainty="若只考核外部序列而不展示节点，现有线性族可覆盖；但题面明确“单链表”教学。",
    ),
    _gap(
        "list_lifo_stack_chain",
        family="linear_sequence",
        actual_need="链式栈按后进先出演示入栈、出栈、查看栈顶，满栈和空栈拒绝。",
        missing_capability=(
            "缺少链式结点、栈顶指针和栈顶变化的结构字段",
            "线性栈的 LIFO 行为可复用，但无法展示链式栈顶指针连接",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("链式栈顶结点分配/释放、top 指针移动、满空拒绝规则",),
        verification_parts=("后进先出顺序、top 指针与链结构一致、容量和空栈拒绝不变量",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic",
              "verify_independent", "existing_reclassified"),
        theoretical_support="new_algorithm_logic",
        minimal_change="扩展现有栈语义族的链式存储模式与 top/node 字段，保留 LIFO 规则。",
        basis="可观察的 LIFO 行为已被线性族覆盖，但链式结点和栈顶指针是本题额外教学要求。",
        uncertainty="如果教学验收只核对 items/size，原人工分类可能偏严；当前按题面链式结构要求保留扩展项。",
    ),
    _gap(
        "list_queue_chain",
        family="linear_sequence",
        actual_need="用链表实现队列，队尾入队、队首出队并显示队列序列和长度。",
        missing_capability=(
            "缺少链表结点、head/rear 指针字段",
            "现有线性队列能表达 FIFO 序列，但不能展示链式队头/队尾连接",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("队尾链接/队首摘除时 head、rear 与节点指针维护规则",),
        verification_parts=("FIFO 顺序、队列长度、head/rear 边界、空队/满队拒绝、链可达性",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic",
              "verify_independent", "existing_reclassified"),
        theoretical_support="new_algorithm_logic",
        minimal_change="在现有线性队列行为上增加链式节点/指针视图和存储模式，运行时复用队列状态。",
        basis="题面 required_conditions 与 derivable_fields 只有序列和长度，外部行为已可由线性队列表达。",
        uncertainty="是否必须显示头尾指针或结点地址题面未明确；如果不要求内部结构，原始分类可调整。",
    ),
    _gap(
        "list_delete_value_chain",
        family="linear_sequence",
        actual_need="从单链表中删除所有值为 2 的结点，并展示删除及重连过程。",
        missing_capability=(
            "缺少按值查找、prev/curr 双指针和结点删除重连动作",
            "线性族没有“遍历删除所有匹配结点”的步骤语义",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("遍历、前驱链接、连续匹配结点删除、头结点删除规则",),
        verification_parts=("剩余多重集、链无悬挂/环路、每一步局部重连一致、无匹配时状态不变",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增链式按值删除过程与 prev/curr 观察字段；不要用一次隐藏批量删除替代教学步骤。",
        basis="值匹配本身简单，但链式重连和逐步过程需要独立节点语义。",
        uncertainty="“显示过程”是逐结点比较还是逐次删除未细化，影响步骤数但不改变最终链表。",
    ),
    _gap(
        "list_reverse_pointer_chain",
        family="linear_sequence",
        actual_need="单链表原地反转指针，展示 prev/curr/next 移动和 next 变化。",
        missing_capability=(
            "缺少 prev/curr/next 指针字段及指针反转步骤",
            "线性 items 反转不能证明结点 next 指针被重连",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("三指针重连顺序、头指针更新、空表/单结点边界",),
        verification_parts=("每步无环、结点集合守恒、next 指针与逻辑顺序一致、终态逆序",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="为链式结构增加指针反转过程状态与 next 观察字段；运行时只负责展示和回放。",
        basis="题面明确要求 prev/curr/next 指针变化，属于指针算法语义而非端点序列操作。",
        uncertainty="是否要求逐步帧包含临时断链瞬间（中间非法链状态）未声明，需约定观察时机。",
    ),
    _gap(
        "list_doubly_insert_chain",
        family="linear_sequence",
        actual_need="双向链表在节点 B 后插入 C，展示前驱和后继指针更新过程。",
        missing_capability=(
            "缺少双向节点 prev/next 模型与按节点插入动作",
            "题面未给出初始双向链表节点，无法确定插入前结构",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("B 的前驱/后继与 C 的双向指针重连顺序、头尾边界规则",),
        verification_parts=("双向指针一致、节点顺序、插入完成后无悬挂指针、原 B 后继保持可达",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_new_logic", "verify_independent", "clarify_convention"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增双向链表的 prev/next 字段与 insert_after 动作；运行时负责展示两向链接。",
        basis="现有线性族无双向指针概念；而且题面缺少初始节点，需补充 A<->B 等初态。",
        uncertainty="初始链表节点集合未指定，插入后前驱/后继的具体取值依赖该缺失前提。",
        needs_clarification=True,
        clarification_note="需补充初始双向链表节点（例如 A<->B）以及是否显示哨兵头结点。",
    ),
    _gap(
        "list_circular_traversal_chain",
        family="linear_sequence",
        actual_need="循环单链表从 A 出发循环访问一圈，回到起点 A 时停止。",
        missing_capability=(
            "缺少环指针/末结点 next 指向起点的结构字段",
            "缺少 visit_next 动作与“回到起点即停止”的终止状态",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("循环 next 连接、访问游标推进和起点终止判断规则",),
        verification_parts=("每个节点恰好访问一次、回到起点立即停止、无重复访问或无限循环",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="为链式结构增加循环模式与 visit_next 步骤语义，明确访问集合和终止条件。",
        basis="普通线性序列没有环回 next 指针，也没有“回到起点”终止语义。",
        uncertainty="“访问一圈”是否包含第二次看到 A 的终止事件未明确，影响最后一帧。",
    ),
    _gap(
        "stack_min_stack",
        family="linear_sequence",
        actual_need="栈在 push/pop 过程中支持 O(1) 返回当前最小值。",
        missing_capability=(
            "缺少 get_min 动作和 min_value 可观察字段",
            "线性栈只跟踪 items/size/last_result，没有维护最小值的规则",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("最小值随 push/pop 更新的辅助栈或重算策略及其复杂度约定",),
        verification_parts=("每步 min_value 等于独立计算的 items 最小值、空栈拒绝、弹出最小值后的恢复",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params", "verify_independent"),
        theoretical_support="rule_parameter_extension",
        minimal_change="在栈规格中增加 get_min 查询和 min_value 观察字段，并明确辅助最小值结构。",
        basis="底层仍是现有栈；新增的是派生查询和随栈变化的规则。",
        uncertainty="是否要求展示辅助最小栈内部节点、以及空栈 get_min 的拒绝码题面未明确。",
    ),
    _gap(
        "stack_bracket_match",
        family="linear_sequence",
        actual_need="扫描字符串 '([])'，用栈逐字符匹配括号，显示入栈出栈及最终是否匹配。",
        missing_capability=(
            "缺少字符输入、scan_next 扫描步骤和括号匹配状态",
            "没有 matched、当前字符、失配/剩余栈等结果字段",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("左右括号配对表、逐字符出栈比较、失配和结束后非空判断规则",),
        verification_parts=("每步栈内容与字符位置、匹配/失配结果、扫描结束后空栈判定",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="在栈语义之上定义输入字符串与逐字符匹配过程规格；不要为每种字符串输入写死状态。",
        basis="现有栈动作只有显式 push/pop，括号应用还包含扫描顺序和配对规则。",
        uncertainty="输入不匹配时的终止策略（立即停止还是继续扫描）题面未说明，可能产生不同轨迹。",
    ),
    _gap(
        "stack_rpn_eval",
        family="linear_sequence",
        actual_need="用栈求后缀表达式 '3 4 + 2 *' 的值，展示操作数入栈和运算符弹出计算过程。",
        missing_capability=(
            "缺少 token 扫描动作、运算符解析和二元运算步骤",
            "没有 result、当前 token、操作数弹出顺序等观察字段",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("token 分割、遇到运算符弹出两个数时的运算次序、非法表达式拒绝规则",),
        verification_parts=("每步栈变化、运算符覆写结果、最终结果 14、下溢/非法 token 拒绝",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增后缀表达式扫描与求值过程规格，复用栈状态模型；表达式解析规则属于算法层。",
        basis="现有线性栈只能手动压弹，不能表达 token 流和运算符归约。",
        uncertainty="题面未说明除零、非整数或多位数 token 的约定；样例本身只涉及加乘。",
    ),
    _gap(
        "queue_priority",
        family="linear_sequence",
        actual_need="优先队列按数值从小到大出队，插入 5、1、3 后依次取出 1、3、5。",
        missing_capability=(
            "现有队列族只支持 FIFO，缺少按优先级出队的动作与比较规则",
            "没有堆/有序容器内部状态或优先级 tie 约定",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch"),
        algorithm_specific=("优先级比较、最小元素选择、相等优先级次序以及底层堆/有序表更新规则",),
        verification_parts=("每次 dequeue_min 是当前最小元素、元素多重集守恒、出队顺序 1,3,5、tie 规则",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "algo_new_logic",
              "verify_independent", "clarify_convention"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增优先队列算法规格（堆或有序结构）及 dequeue_min 动作，不复用 FIFO 队列语义冒充。",
        basis="FIFO 与按优先级出队的转移规则不同；这是新的容器语义。",
        uncertainty="相等优先级的稳定次序、是否需要展示堆内部数组未说明。",
        needs_clarification=True,
        clarification_note="需确认相同优先级如何排序，以及是否要求展示堆/有序表的内部结构。",
    ),
    _gap(
        "queue_reverse",
        family="linear_sequence",
        actual_need="只用队列自身操作把 [1,2,3] 反转为 [3,2,1]，并展示每步队列状态。",
        missing_capability=(
            "缺少队列反转过程/步骤动作",
            "没有辅助队列或“只允许队列操作”的操作约束建模",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("用入队/出队循环或辅助队列实现反转的步骤序列与终止条件",),
        verification_parts=("每一步只使用允许的队列操作、终态逆序、中间队列状态与操作次数",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic",
              "verify_independent", "clarify_convention"),
        theoretical_support="new_algorithm_logic",
        minimal_change="将反转定义为受约束的多步过程规格，显式声明是否允许第二个队列或栈。",
        basis="反转不是现有队列的单个动作；需要算法过程层和操作约束。",
        uncertainty="“只用队列自身操作”是否允许辅助队列未说明；单队列实现反转的可行步骤取决于该约定。",
        needs_clarification=True,
        clarification_note="需明确是否允许使用第二个队列/辅助栈以及反转后的中间状态展示粒度。",
    ),
    _gap(
        "queue_compare_stack",
        family="linear_sequence",
        actual_need="同一输入 [1,2,3] 分别进入队列和栈，同步展示两种结构的 FIFO/LIFO 输出差异。",
        missing_capability=(
            "单个线性规格只能描述一个结构，缺少多实例组合与共享输入步骤",
            "现有机制缺少“同一动作同步驱动队列和栈两个视图”的编排",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("队列与栈各自的 FIFO/LIFO 状态规则已由现有线性族覆盖，新增的只是双实例同步编排",),
        verification_parts=("两个实例各自复用线性族独立预期、输入同步、输出序列分别为 FIFO 与 LIFO",),
        verification_mode="reuse_existing_oracle",
        tags=("state_history_restore", "generic_structure_view",
              "verify_independent", "existing_reclassified"),
        theoretical_support="existing_mechanism_reclassified",
        minimal_change="由统一运行时支持同一页多实例/多视图组合，无需新增第九个语义引擎或复制算法规则。",
        basis="队列和栈的算法行为都已可表达，原分类真正缺的是组合运行能力而非语义族。",
        uncertainty="若产品要求两结构共享同一份内部数组或联动指针，则会超出简单双实例组合。",
    ),
    _gap(
        "ring_dual_end",
        family="linear_sequence",
        actual_need="容量 4 的双端循环队列支持两端入队/出队并回绕，显示 head/tail。",
        missing_capability=(
            "环模式目前只允许 push_rear 和队首 pop/peek，不支持 push_front/pop_rear",
            "缺少双端插入删除时两端指针与 wrap_count 的更新规则",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("双端操作下 head/tail/count 的回绕更新、满队/空队拒绝和槽位覆盖规则",),
        verification_parts=("ring slots/head/tail/count/items 一致性、两端操作序列、wrap_count 单调",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params",
              "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="扩展环模式动作集合与双端指针更新规则，复用现有 ring 状态和槽位检查。",
        basis="ring 状态模型和一致性检查已经存在，缺的是双端动作分支。",
        uncertainty="题面未给初始元素、元素类型，也未说明 pop_rear 的 wrap_count 计数口径。",
        needs_clarification=True,
        clarification_note="需补充初始数据/元素类型，并约定双端操作时 wrap_count 如何计数。",
    ),
    _gap(
        "ring_overwrite_full",
        family="linear_sequence",
        actual_need="容量 3 的循环缓冲区满时覆盖最旧元素，入队 4 后变为 [2,3,4] 并记录覆盖次数。",
        missing_capability=(
            "现有环模式满容量固定拒绝 capacity_full，不支持覆盖写策略",
            "缺少 overwrite_count/覆盖旧元素的规则与观察字段",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("满时先推进 head 并覆盖 tail 槽、count 保持不变、覆盖计数规则",),
        verification_parts=("满队前后 items/slots/head/tail 一致性、被覆盖元素、覆盖计数单调",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params", "verify_independent"),
        theoretical_support="rule_parameter_extension",
        minimal_change="为 ring 模式增加满策略 overwrite 与 overwrite_count，保留现有拒绝模式默认行为。",
        basis="槽位、head、tail、wrap_count 已存在；变化集中在满容量分支。",
        uncertainty="覆盖次数是每次覆盖递增 1 还是每次入队递增未明确（本题每次满覆盖一次，二者等价）。",
    ),
    _gap(
        "ring_index_lookup",
        family="linear_sequence",
        actual_need="循环队列按逻辑序号 k 访问元素，并展示逻辑下标到物理下标的映射。",
        missing_capability=(
            "缺少按逻辑序号查询的动作及物理下标映射观察字段",
            "题面缺少容量、初始数据和元素类型",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("逻辑下标到物理槽位 (head+k)%capacity 的映射与越界拒绝规则",),
        verification_parts=("映射下标回到同一元素、越界 k 拒绝、slots/head/count 不变量",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_rule_params", "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="在 ring 状态上补充 access_at 查询动作及 logical/physical 下标字段，复用现有状态。",
        basis="环状态已经足够计算映射，缺少的是查询展示语义；不需要新的存储引擎。",
        uncertainty="k 的起点（0 基/1 基）、容量与初始数据均未给出，无法唯一确定演示轨迹。",
        needs_clarification=True,
        clarification_note="需补充容量、初始元素与 k 的下标起点。",
    ),
    _gap(
        "rec_fibonacci",
        family="recursion",
        actual_need="递归计算 Fibonacci(6)，展示两路递归调用与返回合并过程。",
        missing_capability=(
            "现有递归族只有固定步长单链帧，不支持一个函数调用两个子调用",
            "缺少调用树/分支帧与两子结果合并的状态模型",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("F(n)=F(n-1)+F(n-2) 的基例、两路调用展开顺序、返回相加和子问题重复策略",),
        verification_parts=("调用序列与调用树、每次返回结果、最终值 8、递归终止与深度边界",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增支持多分支递归调用栈/调用树的递归规格，不能把单链步长引擎硬塞成树形递归。",
        basis="现有 _RecursionEngine 每帧只有一个确定的 step；Fibonacci 每帧有两个子问题。",
        uncertainty="是否要求重复子问题完整展开或记忆化（本题要求展示两路调用，倾向完整展开）。",
    ),
    _gap(
        "rec_hanoi",
        family="recursion",
        actual_need="递归演示 3 个圆盘从 A 柱搬到 C 柱，打印每一步移动。",
        missing_capability=(
            "递归族只处理整数帧值，没有圆盘/柱子状态和移动序列",
            "缺少汉诺塔递归分解和每步移动合法性语义",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("三柱圆盘状态、递归三步分解、每次只能移动顶盘且不能大压小规则",),
        verification_parts=("共 7 次移动、每步移动合法、终态圆盘全部按序在 C、调用分解一致",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增汉诺塔专属对象状态与递归动作规格；通用运行时只承载步骤、回放和渲染。",
        basis="当前递归引擎的值/帧模型无法表达柱子与圆盘集合。",
        uncertainty="题面未规定打印格式和是否显示每次递归调用栈，可能影响教学字段。",
    ),
    _gap(
        "rec_fast_power",
        family="recursion",
        actual_need="递归快速幂计算 2^10，展示对数深度调用栈及偶数/奇数分支。",
        missing_capability=(
            "递归族只支持 sum/product 线性递减，没有指数减半和奇偶分支",
            "没有幂运算子结果平方及奇数次额外乘底数的规则",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("指数减半递归、偶数平方/奇数乘底数、基例 0 和深度边界规则",),
        verification_parts=("最终值 1024、调用深度约对数级、每步奇偶分支与返回结果一致",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增快速幂递归操作类型與分支返回规则；不改通用回放运行时语义。",
        basis="现有递归语义的 operation 仅 sum/product 且 step 固定，无法描述折半幂递归。",
        uncertainty="是否要求展示奇数分支的乘法中间值以及底数/指数类型范围未说明。",
    ),
    _gap(
        "tree_bst_insert",
        family="tree",
        actual_need="二叉搜索树按 5、3、7、2、4 的顺序自动定位插入，并支持查找 4，显示中序序列。",
        missing_capability=(
            "树族只支持指定父节点/孩子位插入，没有按键比较自动下降的 insert_key/search_key",
            "缺少 BST 有序性不变量和查找路径动作",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("键比较左右分支、插入新叶、查找路径、重复键策略和 BST 有序性规则",),
        verification_parts=("每步 BST 中序有序、查找路径与结果、节点数、插入/重复拒绝不变量",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_new_logic", "verify_independent", "clarify_convention"),
        theoretical_support="new_algorithm_logic",
        minimal_change="在树语义上增加 BST 模式及 insert_key/search_key 动作、比较路径字段。",
        basis="现有树引擎只接受 parent/side/label，不会根据键值决定位置；这是新的规则族。",
        uncertainty="重复键是拒绝还是忽略未规定，题面数据互异但接口约定仍模糊。",
        needs_clarification=True,
        clarification_note="需确认重复键的插入/查找行为。",
    ),
    _gap(
        "tree_avl_rotate",
        family="tree",
        actual_need="AVL 树依次插入 1、2、3 触发左旋，显示旋转前后结构与平衡因子。",
        missing_capability=(
            "缺少 BST 自动插入、节点高度/平衡因子和旋转动作",
            "现有树族没有旋转前后状态及平衡不变量",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("BST 插入路径、高度/平衡因子维护、LL/RR/LR/RL 旋转判定与子树重接规则",),
        verification_parts=("每步 BST 有序、AVL 平衡因子合法、旋转前后中序不变、旋转后根与子树正确",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增 AVL 专属树规则（高度、balance、rotation）和旋转步骤字段，复用树结构展示。",
        basis="AVL 的再平衡组合逻辑显著超出普通可编辑二叉树；不能靠提示词或通用运行时推导。",
        uncertainty="题面只要求单次左旋，是否需要显示每一步旋转指针重接或全部四种旋转未限定。",
    ),
    _gap(
        "tree_level_order_step",
        family="tree",
        actual_need="按层序遍历二叉树，一次高亮一个节点并展示待访问队列。",
        missing_capability=(
            "树族只有静态前中后序，没有逐层遍历动作与当前节点/队列字段",
            "题面没有给出具体二叉树结构",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("基于队列的层序访问顺序、左右孩子入队和每层/终止规则",),
        verification_parts=("层序访问序列、frontier 队列内容、每个节点恰好访问一次、完成后拒绝推进",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params",
              "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="在树语义中增加层序遍历模式、逐步 advance 状态和 queue 观察字段。",
        basis="树的节点状态可复用，缺的是遍历规则和过程字段；不是新树结构。",
        uncertainty="未提供初始树，无法给出唯一遍历序列；另外“一次高亮一个节点”的帧粒度也需确认。",
        needs_clarification=True,
        clarification_note="需补充初始二叉树结构以及是否按层批量展示。",
    ),
    _gap(
        "tournament_min_unsupported",
        family="tournament_tree",
        actual_need="最小锦标赛树以叶值 4、2、6 求最小值冠军，同值取最左。",
        missing_capability=(
            "锦标赛引擎固定 operation=max，缺少 min 分支",
            "最小冠军比较规则与独立属性检查没有参数化",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("min 比较规则与最左同值冠军选择",),
        verification_parts=("winner_value 为最小叶值、同值 winner_index 最左、叶值范围拒绝",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params", "verify_independent"),
        theoretical_support="rule_parameter_extension",
        minimal_change="为锦标赛语义增加 operation=min 的规则分派和对应独立检查。",
        basis="leaf 状态、更新/复位和冠军字段均可复用，仅比较方向改变。",
        uncertainty="题面对 min 的值域和更新规则未额外说明，假定与现 max 锦标赛一致。",
    ),
    _gap(
        "tournament_rightmost_tie",
        family="tournament_tree",
        actual_need="锦标赛树在同值时把最右出现位置选为冠军。",
        missing_capability=(
            "锦标赛引擎固定 tie=leftmost，拒绝 rightmost",
            "缺少按 tie 约定选择冠军下标和对应属性检查",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("相等叶值的 rightmost 冠军下标选择规则",),
        verification_parts=("winner_index 指向最右同值叶、更新后 tie 结论仍成立",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params",
              "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="将 tie 作为锦标赛规则参数支持 leftmost/rightmost，并调整独立冠军下标检查。",
        basis="叶值与冠军字段模型不变，只是同值下标选择策略改变。",
        uncertainty="未给任何叶值，无法生成具体演示轨迹；且教学约定本身可能需先确认再落规格。",
        needs_clarification=True,
        clarification_note="需补充演示叶值数据（以及更新操作），否则只能验证规则不能生成具体案例。",
    ),
    _gap(
        "tournament_bracket_progress",
        family="tournament_tree",
        actual_need="4 人淘汰赛逐轮展示比赛、晋级路径并统计比较次数。",
        missing_capability=(
            "锦标赛族只暴露叶值/冠军值/冠军下标，没有内部节点、轮次和晋级路径",
            "缺少 play_round 动作、逐场比较状态和比较次数",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("每轮配对、胜者晋级、内部节点构建和比较次数 n-1 规则",),
        verification_parts=("每轮胜者与上一轮一致、冠军唯一、比较次数、晋级路径与内部树结构",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic",
              "verify_independent", "clarify_convention"),
        theoretical_support="new_algorithm_logic",
        minimal_change="为锦标赛树增加内部节点/轮次状态模型与逐轮推进动作，复用叶子更新与冠军规则。",
        basis="当前锦标赛引擎是叶子到冠军的纯函数投影，没有中间轮次状态。",
        uncertainty="未给 4 位参赛者数据和初赛配对次序，无法确定具体晋级路径。",
        needs_clarification=True,
        clarification_note="需补充参赛者/叶值与首轮配对顺序。",
    ),
    _gap(
        "sorting_descending",
        family="sorting",
        actual_need="对序列 [1,3,2] 做降序排序并显示每趟中间结果。",
        missing_capability=(
            "排序族固定升序比较，缺少 order=descending 参数",
            "独立有序性检查与比较方向绑定在升序规则",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("降序比较方向、交换条件与 is_sorted 判定",),
        verification_parts=("终态为降序、记录多重集守恒、每步 is_sorted 与方向一致",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params",
              "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="给排序语义增加 order=ascending/descending 参数并参数化有序性检查。",
        basis="排序引擎已有记录/计数/步骤，缺口主要是比较方向；但题面未指定排序算法。",
        uncertainty="未指定使用插入、选择还是其他排序，即使是降序，不同算法的中间轨迹和计数也不同。",
        needs_clarification=True,
        clarification_note="需确认采用哪种排序算法以及是否要求稳定排序。",
    ),
    _gap(
        "sorting_bubble",
        family="sorting",
        actual_need="冒泡排序 [5,1,4,2]，相邻比较并把较大值冒到末尾，显示每趟状态。",
        missing_capability=(
            "排序族只支持 insertion/selection，拒绝 bubble",
            "缺少相邻比较、每趟收敛和交换计数的 bubble 规则",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("相邻元素比较交换、每趟边界缩短、提前结束或固定趟数规则",),
        verification_parts=("每趟序列、相邻交换合法性、比较/交换次数、终态有序与多重集守恒",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增 bubble 排序算法规则及对应步骤状态字段，与现有 insertion/selection 并列。",
        basis="冒泡虽是经典变体，但转移序列和趟状态与现有两种算法不同。",
        uncertainty="是否启用“本趟无交换则提前结束”的优化题面未说明，会影响比较次数。",
    ),
    _gap(
        "sorting_merge",
        family="sorting",
        actual_need="归并排序 [4,1,3,2]，展示拆分、左右子数组与合并过程。",
        missing_capability=(
            "排序族没有分治拆分子数组/递归范围状态",
            "缺少 merge 合并步骤和左右子数组观察字段",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("拆分边界、递归/迭代合并次序、双指针归并和稳定性规则",),
        verification_parts=("子数组有序性、合并后多重集与顺序、递归/合并步骤、稳定时相等键次序",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增归并排序过程规格（区间/子数组/合并段），复用数组记录模型；不能塞入原地单趟模型。",
        basis="归并排序的中间状态不是单个游标和 min_index，需要子区间与合并态。",
        uncertainty="采用自顶向下递归还是自底向上迭代、是否以原地方式展示未明确。",
    ),
    _gap(
        "sorting_quick",
        family="sorting",
        actual_need="快速排序 [6,3,8,1,5]，展示基准 pivot 与左右分区过程。",
        missing_capability=(
            "排序族没有 pivot/分区动作和左右区间状态",
            "缺少 pivot 选择、分区方案和递归子区间字段",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("pivot 选法、Lomuto/Hoare 分区过程、递归栈与子区间边界规则",),
        verification_parts=("每步分区不变量、pivot 最终位置、区间递归覆盖、终态有序和多重集守恒",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic",
              "verify_independent", "clarify_convention"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增快速排序过程规格及 pivot/分区/递归区间字段，明确选定一种教学分区方案。",
        basis="快速排序不是现有单游标记录交换模型，必须定义分区状态。",
        uncertainty="题面未指定 pivot 取首/尾/中位、分区算法以及是否展示递归栈。",
        needs_clarification=True,
        clarification_note="需确认 pivot 选择规则与分区方案（如首元素 Lomuto）。",
    ),
    _gap(
        "hash_chaining",
        family="hash_table",
        actual_need="容量 4 的哈希表用链地址法解决冲突，并显示每个桶的链表。",
        missing_capability=(
            "哈希族只支持 linear_probe，缺少 collision=chaining 与桶内链表结构",
            "题面未给键值数据和哈希函数",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("桶下标计算、桶内链表插入/查找/删除及同键更新规则",),
        verification_parts=("每个键在正确桶、桶内链内容与 size 一致、缺失删除拒绝、链结构合法",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params",
              "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="为哈希族增加 chaining 冲突策略和桶/链观察模型，与线性探测并列。",
        basis="表容量、键值操作和复位概念可复用，但桶结构替代单槽数组，需要新状态投影。",
        uncertainty="未指定键类型、值为字符串还是数字、哈希函数以及桶内顺序（头插/尾插）。",
        needs_clarification=True,
        clarification_note="需补充键值数据、哈希函数及桶内插入顺序约定。",
    ),
    _gap(
        "hash_quadratic_probe",
        family="hash_table",
        actual_need="容量 7 的哈希表冲突时用 (h+i^2)%cap 二次探测解决。",
        missing_capability=(
            "哈希族只支持 collision=linear_probe，缺少 quadratic_probe 与平方探测序列",
            "现有探测独立检查假设 probes 为线性连续序列，需按二次探测重新定义",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("二次探测公式、探测步进与满表循环终止、tombstone 继续查找规则",),
        verification_parts=("probes 序列精确符合公式、探测终止与满表拒绝、已存键可达性",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params", "verify_independent"),
        theoretical_support="rule_parameter_extension",
        minimal_change="将 collision 作为哈希规则参数，新增 quadratic_probe 探测序列与对应独立检查。",
        basis="哈希槽位、删除标记和操作模型可复用，变化集中在探测步进函数。",
        uncertainty="二次探测在表容量非素数时可能无法遍历全表，需明确失败判定；题面未给初始数据。",
    ),
    _gap(
        "hash_string_key",
        family="hash_table",
        actual_need="哈希表使用字符串键，按字符 ASCII 累加后取模 5，处理 'ab' 与 'ba' 的冲突。",
        missing_capability=(
            "哈希引擎键必须是非负整数，缺少字符串键类型",
            "缺少可配置哈希函数（ASCII 累加取模）及字符串编码约定",
        ),
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("字符串字符编码累加、取模映射、冲突处理与同键更新规则",),
        verification_parts=("'ab'/'ba' 桶映射一致、键值一致、冲突探测与查找结果、非法键拒绝",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
              "algo_rule_params", "verify_independent"),
        theoretical_support="rule_parameter_extension",
        minimal_change="为哈希语义增加 key_kind=string 与 hash=ascii_sum 策略，复用探测/删除流程。",
        basis="槽位与操作不变，新增的是键类型和哈希函数；无需新哈希引擎家族。",
        uncertainty="字符集（仅 ASCII/Unicode）、大小写是否敏感、值类型和删除策略未明示。",
    ),
    _gap(
        "hash_prefilled_initial",
        family="hash_table",
        actual_need="容量 5、初始已存 1->a 与 6->b 的哈希表，在此基础上删除 1 并查找 6，观察 tombstone 与探测。",
        missing_capability=(
            "哈希引擎 constructor 固定空表，initial_state 非空会被拒绝",
            "缺少从预填充键值对推导占用槽位和初始探测状态的能力",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("初始键按哈希/探测顺序填入槽位、size/tombstone/probe 初态推导规则",),
        verification_parts=("初始槽位与探测一致、删除 1 后查找 6 路径合法、prefilled 初态不被误判非法",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params", "verify_independent"),
        theoretical_support="rule_parameter_extension",
        minimal_change="允许哈希规格声明初始键值并推导/校验已占用槽位；复用现有探测与 tombstone 规则。",
        basis="运行状态模型支持 occupied/tombstone，限制来自构造器只接受空表；这是初态参数化问题。",
        uncertainty="预填充顺序是否影响插入位置（若有冲突则按顺序探测）题面未显式说明。",
    ),
    _gap(
        "graph_neighbor_descending",
        family="graph",
        actual_need="图遍历访问邻居时按降序处理（例如 A 依次处理 C、B），而非升序。",
        missing_capability=(
            "图引擎强制 neighbor_order=ascending 且校验邻接表必须升序",
            "缺少降序邻居访问规则及对应邻接表校验",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("邻居降序访问顺序及其对 frontier/visited 序列的影响",),
        verification_parts=("降序邻居访问序列、visited/frontier 可追踪、合法性检查与顺序一致",),
        verification_mode="extend_family_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_rule_params",
              "verify_independent", "clarify_convention"),
        theoretical_support="rule_parameter_extension",
        minimal_change="把 neighbor_order 扩展为 ascending/descending，邻接表校验与展开顺序随之参数化。",
        basis="图状态与 BFS/DFS 引擎可复用，差异是邻居枚举方向；属规则参数扩展。",
        uncertainty="题面只给 A 的邻居示例 C、B，没有完整图和起点，无法算出唯一遍历轨迹。",
        needs_clarification=True,
        clarification_note="需补充完整邻接表、起点以及 BFS/DFS 方式。",
    ),
    _gap(
        "graph_weighted_dijkstra",
        family="graph",
        actual_need="带权图求 A 到 D 的最短路径，边权 A-B=1、B-D=2、A-D=5，显示距离表与路径。",
        missing_capability=(
            "图族只支持无权 BFS/DFS，没有边权、距离数组、前驱和松弛步骤",
            "缺少优先选择最小暂定距离顶点与最短路径重建语义",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("Dijkstra 松弛、暂定距离选择顺序、前驱更新、不可达与负权拒绝规则",),
        verification_parts=("每步距离表、已确定集合、松弛后路径、A->D 最短距离 3 与路径 A-B-D",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic", "verify_independent"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增带权图最短路径算法规格（边权、距离、前驱、松弛步骤）；不能复用无权 BFS 状态。",
        basis="现有图引擎不存储边权/距离且不按距离优先级扩展，这是独立算法。",
        uncertainty="题面未说明是展示每轮选点还是只给最终结果；也未约定边权非负前提。",
    ),
    _gap(
        "graph_topological",
        family="graph",
        actual_need="对有向无环图做拓扑排序，显示入度 0 队列和输出序列。",
        missing_capability=(
            "图族只有 BFS/DFS，没有入度字段、零入度队列和拓扑输出动作",
            "题面未给出具体 DAG 顶点和边",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("入度计算与更新、零入度选择顺序、环检测与拓扑序列规则",),
        verification_parts=("输出为合法拓扑序、顶点恰好一次、入度更新正确、有环时拒绝",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic",
              "verify_independent", "clarify_convention"),
        theoretical_support="new_algorithm_logic",
        minimal_change="新增拓扑排序规格（indegree/zero_queue/output 和 advance 步骤），独立于无权遍历。",
        basis="拓扑排序依赖入度与删边更新，现有 frontier/visited 模型无法直接表达。",
        uncertainty="未给 DAG 数据，且零入度顶点同时有多个时的选取顺序未约定。",
        needs_clarification=True,
        clarification_note="需补充 DAG 顶点/边以及零入度队列的排序规则。",
    ),
    _gap(
        "graph_recursive_dfs_stack",
        family="graph",
        actual_need="递归 DFS 展示每个顶点递归调用栈的压入与返回，区别于迭代栈遍历。",
        missing_capability=(
            "图族只暴露 frontier/visited，没有递归调用栈/活动帧与 return 事件",
            "题面未给图结构及递归访问到的邻居顺序细节",
        ),
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("递归 DFS 邻接迭代、递归调用/回溯返回事件与已访问判定规则",),
        verification_parts=("递归调用栈帧变化、访问顺序、回溯后状态恢复、每个顶点仅访问一次",),
        verification_mode="new_oracle",
        tags=("state_history_restore", "generic_structure_view", "algo_new_logic",
              "verify_independent", "clarify_convention"),
        theoretical_support="new_algorithm_logic",
        minimal_change="在递归运行时语义上增加图的递归 DFS 过程规格及 call_stack/active_frame 字段。",
        basis="迭代 DFS 的 visited 顺序可能相同，但本题核心是递归调用栈与返回过程，需要新状态。",
        uncertainty="未给图、起点和邻接顺序，无法生成唯一教学轨迹。",
        needs_clarification=True,
        clarification_note="需补充图数据、起点与邻居访问顺序。",
    ),
]

assert len(GAP_ANALYSIS) == 41
GAP_IDS = [record["id"] for record in GAP_ANALYSIS]
GAP_BY_ID = {record["id"]: record for record in GAP_ANALYSIS}


def _holdout(
    entry_id,
    *,
    topic,
    prompt,
    coverage,
    classification,
    theoretical_support,
    runtime_parts,
    algorithm_specific,
    verification_parts,
    capability_tags,
    clarification=False,
    clarification_note="",
):
    return {
        "id": entry_id,
        "topic": topic,
        "prompt": prompt,
        "coverage": tuple(coverage),
        "manual_classification": classification,
        "theoretical_support": theoretical_support,
        "runtime_parts": tuple(runtime_parts),
        "algorithm_specific": tuple(algorithm_specific),
        "verification_parts": tuple(verification_parts),
        "capability_tags": tuple(capability_tags),
        "needs_clarification": bool(clarification),
        "clarification_note": clarification_note,
        "actually_verified": False,
        "independent_from_original_91": True,
    }


HOLDOUT_REQUIREMENTS = [
    _holdout(
        "holdout_shared_stack_spoken_01",
        topic="shared_stack",
        prompt="给共享栈做个演示，容量四，两个栈从两头往中间长，满了就拒绝，能复位。",
        coverage=("自然口语", "指定参数", "边界条件"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("共享槽位两端增长、top 指针与会合满栈拒绝规则",),
        verification_parts=("槽位布局、两端栈内容、容量会合拒绝、复位",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_shared_stack_initial_02",
        topic="shared_stack",
        prompt="共享栈容量 6，左栈初始 [1,2]，右栈初始 [9]；左压 3 后右压 8，再右弹，显示 slots、stack_a、stack_b、size_a、size_b 和 top_a、top_b。",
        coverage=("指定参数", "指定初始数据", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("非空初始共享槽布局推导及两端压弹更新规则",),
        verification_parts=("初始槽位、每次两端操作后的槽位/栈序列/size/top、弹出返回值",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_shared_stack_free_input_03",
        topic="shared_stack",
        prompt="做一个容量 5 的共享栈，初始为空，学生自由输入数字压入左栈或右栈，满栈拒绝且状态不变，并支持回退一步。",
        coverage=("自由输入", "边界条件", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("动态输入值校验、选择左右栈的规则与会合容量判断",),
        verification_parts=("任意输入序列状态一致、拒绝保持、回退后重放状态一致",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_shared_stack_boundary_04",
        topic="shared_stack",
        prompt="容量 1 的共享栈，先左压 A 成功，再右压 B 应拒绝；左弹后为空，再左弹也应拒绝。",
        coverage=("指定参数", "边界条件"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("容量 1 时相撞满栈与单栈空栈拒绝的边界规则",),
        verification_parts=("容量满拒绝、空栈拒绝、状态保持、复位",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_shared_stack_compound_05",
        topic="shared_stack",
        prompt="共享栈容量 7，A 栈初始 A、B，B 栈初始 X；依次执行 push_b C、pop_a、peek_b、reset，显示槽位和两端栈顶。",
        coverage=("指定参数", "指定初始数据", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("跨端连续操作时共享槽位与双栈状态的同步更新",),
        verification_parts=("每步槽位与 stack_a/stack_b 镜像一致、peek 不改状态、reset 复原",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_two_stack_queue_specified_06",
        topic="two_stack_queue",
        prompt="容量 6 的双栈队列初始为空，依次 enqueue 1、2、3，再 dequeue 两次，peek_front，显示 in_stack、out_stack、items 和 transfer_count。",
        coverage=("指定参数", "指定初始数据", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("out 栈为空时倒换 in 栈、FIFO 出队顺序与搬运次数规则",),
        verification_parts=("双栈内容、逻辑 items、倒换次数、FIFO 出队序列",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_two_stack_queue_spoken_07",
        topic="two_stack_queue",
        prompt="用两个栈拼一个队列，最多放五个人，来了就放进去，走的时候从最前面走，把倒腾次数也显示出来。",
        coverage=("自然口语", "指定参数"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("容量 5 下的入栈、倒换出栈与 FIFO 语义",),
        verification_parts=("容量边界、FIFO 顺序、倒换次数与双栈一致",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_two_stack_queue_free_input_08",
        topic="two_stack_queue",
        prompt="容量 4 的双栈队列初始空，学生自由输入入队值；出队时若出栈空要自动搬运，显示搬运次数，出队过程不能丢元素。",
        coverage=("自由输入", "指定参数", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("任意入队序列的倒换触发时机与搬运计数规则",),
        verification_parts=("任意输入下逻辑队列一致、每次倒换计数正确、无元素丢失",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_two_stack_queue_boundary_09",
        topic="two_stack_queue",
        prompt="容量 1 的双栈队列初始为空；先 dequeue 应拒绝且不能发生搬运，再 enqueue 5、dequeue 返回 5，最后一次 dequeue 仍应拒绝。",
        coverage=("指定参数", "边界条件"),
        classification="needs_semantic_extension",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("空队列拒绝不触发倒换、容量 1 搬运与出队边界规则",),
        verification_parts=("空拒绝搬运计数不变、容量 1 往返、元素返回与状态保持",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_rule_params", "verify_independent"),
    ),
    _holdout(
        "holdout_two_stack_queue_ambiguous_10",
        topic="two_stack_queue",
        prompt="做一个双栈实现队列的演示，能看出倒腾过程就行。",
        coverage=("自然口语", "部分含糊"),
        classification="needs_clarification",
        theoretical_support="existing_mechanism_reclassified",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("双栈队列的基本倒换规则可提出，但容量和初始数据缺失",),
        verification_parts=("澄清后应验证 FIFO、搬运次数、空满拒绝",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_rule_params", "verify_independent", "clarify_convention"),
        clarification=True,
        clarification_note="需确认容量、元素类型、初始数据和展示字段。",
    ),
    _holdout(
        "holdout_avl_left_rotation_11",
        topic="avl",
        prompt="AVL 树依次插入 10、20、30，发生左旋，显示每个节点的高度、平衡因子和中序序列。",
        coverage=("指定参数", "指定初始数据"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("BST 插入路径、高度/平衡因子更新与 RR 左旋指针重接规则",),
        verification_parts=("旋转前后中序不变、平衡因子合法、根节点和子树结构、旋转事件",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_avl_double_rotation_12",
        topic="avl",
        prompt="AVL 依次插入 30、10、20，触发左右双旋（LR），展示旋转前后结构和每个节点的平衡因子。",
        coverage=("指定参数", "指定初始数据", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("LR 双旋的两步重接顺序、首次失衡点选择与高度更新规则",),
        verification_parts=("双旋前后节点集合与中序不变、平衡因子合法、两步旋转中间状态",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_avl_spoken_free_13",
        topic="avl",
        prompt="做一个自平衡二叉搜索树小演示，插入 5、2、8、1、4 时自动旋转保持平衡，学生可以继续输入新键，重复键要提示且不破坏平衡。",
        coverage=("自然口语", "指定初始数据", "自由输入", "边界条件"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("动态键插入、四种旋转判定、重复键拒绝与平衡恢复规则",),
        verification_parts=("每步 BST/AVL 不变量、多旋转场景、重复键保持原状态、中序有序",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_avl_boundary_14",
        topic="avl",
        prompt="AVL 树初始只有节点 7，依次插入 6、5、4、3 触发右旋保持平衡；再插入重复键 4 必须拒绝且状态不变。",
        coverage=("指定参数", "指定初始数据", "边界条件"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("单链极端插入下的连续旋转、根节点变化与重复键拒收规则",),
        verification_parts=("每步平衡因子、连续旋转结构、重复键状态保持、最终中序",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_kmp_specified_15",
        topic="kmp",
        prompt="KMP 匹配：模式串 'ababc'，主串 'ababcababc'，显示 next 数组计算过程和每次滑动比较位置。",
        coverage=("指定参数", "指定初始数据", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("前缀函数/next 数组计算、失配时 j 回退、i 不回退的 KMP 匹配规则",),
        verification_parts=("next 数组逐元素值、每步 i/j 指针、匹配起始位置、失配回退合法性",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_kmp_spoken_16",
        topic="kmp",
        prompt="帮我演示 KMP 怎么用 next 数组避免主串回退，拿主串 'aaaaab' 和模式串 'aab' 走一遍。",
        coverage=("自然口语", "指定参数", "指定初始数据"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("重复前缀场景下的 next 回退链与主串指针保持规则",),
        verification_parts=("每步匹配/失配状态、next 回退轨迹、匹配结果与指针不倒退",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_kmp_free_input_17",
        topic="kmp",
        prompt="做一个 KMP 演示器，学生自由输入主串和模式串，逐步显示 j 的回退和最终匹配位置；输入为空或含非法字符时要提示。",
        coverage=("自由输入", "指定参数", "边界条件"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("任意文本/模式的 next 构造与匹配状态机、非法输入拒绝规则",),
        verification_parts=("任意输入与独立参考 KMP 结果一致、步骤指针合法、非法输入状态保持",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_kmp_boundary_18",
        topic="kmp",
        prompt="KMP 遇到模式串长度大于主串、模式串为空、或完全不匹配时都应返回 -1，不能越界或死循环。",
        coverage=("边界条件",),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("空模式/长模式/无匹配的提前终止与索引边界规则",),
        verification_parts=("三类边界的 -1 结果、无越界访问、终止性、原输入不被修改",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_dsu_specified_19",
        topic="dsu",
        prompt="并查集有元素 0 到 5，依次 union(0,1)、union(2,3)、union(1,3)，再 find(0) 并路径压缩，显示每一步 parent 数组。",
        coverage=("指定参数", "指定初始数据"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("集合代表选择、union 合并规则、find 查根与路径压缩更新规则",),
        verification_parts=("每步 parent 数组、连通分量、find 根、压缩后路径与复杂度",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_dsu_spoken_20",
        topic="dsu",
        prompt="用并查集合并几组朋友关系，查某个人属于哪一组时顺带压缩路径，把 parent 变化显示出来。",
        coverage=("自然口语", "部分含糊"),
        classification="needs_clarification",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("朋友关系合并与路径压缩规则可确定，但元素规模与操作序列缺失",),
        verification_parts=("澄清后验证 parent、分量代表、路径压缩与连通性",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_new_logic", "verify_independent", "clarify_convention"),
        clarification=True,
        clarification_note="需确认元素集合、union 顺序、展示字段和是否支持按秩合并。",
    ),
    _holdout(
        "holdout_dsu_free_input_21",
        topic="dsu",
        prompt="并查集容量 8，初始每个元素自成一类；学生自由输入 union(a,b) 和 find(x)，非法下标拒绝且状态不变。",
        coverage=("自由输入", "指定参数", "边界条件", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("任意并/查序列的代表更新、路径压缩与越界拒绝规则",),
        verification_parts=("任意操作序列 parent 一致、连通分量等价类、越界保持、find 代表正确",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_dsu_boundary_22",
        topic="dsu",
        prompt="并查集只有元素 0 和 1，union(0,0) 应保持原样，find(9) 应拒绝，重复 union(0,1) 不应改变 parent。",
        coverage=("指定参数", "边界条件"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("自合并、重复合并幂等与非法元素的拒绝规则",),
        verification_parts=("parent 不变、非法下标拒绝、重复合并无副作用、find 结果",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_trie_specified_23",
        topic="trie",
        prompt="字典树插入 'app'、'apple'、'ap'，支持查找完整单词和前缀查询 'apple'，显示每个节点的孩子与词尾标记。",
        coverage=("指定初始数据", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("字符路径创建、节点复用、词尾标记和前缀查询匹配规则",),
        verification_parts=("每个节点孩子映射、词尾集合、完整词/前缀查询结果、重复插入行为",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_trie_ambiguous_24",
        topic="trie",
        prompt="帮我做个字典树，能查前缀就行。",
        coverage=("自然口语", "部分含糊"),
        classification="needs_clarification",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("字典树字符路径和前缀查询规则可提出，但字符集与词表缺失",),
        verification_parts=("澄清后验证路径创建、前缀查找、词尾标记与节点结构",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent", "clarify_convention"),
        clarification=True,
        clarification_note="需确认字符集、插入词表、是否只支持小写字母和展示字段。",
    ),
    _holdout(
        "holdout_fenwick_specified_25",
        topic="fenwick",
        prompt="树状数组容量 8，初始全 0；依次 add(1,3)、add(4,5)、add(2,2)，查询区间 [1,4] 的和，显示每次更新影响的树节点。",
        coverage=("指定参数", "指定初始数据", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("lowbit 跳跃、点更新传播与区间前缀和相减规则",),
        verification_parts=("每步树数组值、区间和 8、点值更新、前缀和分解路径",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_heap_free_input_26",
        topic="heap",
        prompt="最大堆初始 [9,4,7,1]，学生可自由输入新值插入并执行 extract_max，显示上浮和下沉过程；空堆取出应拒绝。",
        coverage=("指定初始数据", "自由输入", "边界条件", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "dynamic_input_branch", "generic_structure_view"),
        algorithm_specific=("完全二叉树数组下标、sift-up/sift-down、堆序不变量与空堆拒绝规则",),
        verification_parts=("每步堆序、数组元素多重集、extract_max 结果、空堆拒绝与下标关系",),
        capability_tags=("state_history_restore", "dynamic_input_branch", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_huffman_specified_27",
        topic="huffman",
        prompt="哈夫曼树按权值 5、9、12、13、16、45 合并，显示每次取出最小两个结点、合并父结点和最终编码。",
        coverage=("指定初始数据", "复合需求"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("最小权值优先队列选择、合并结点、左右子树分配与编码路径规则",),
        verification_parts=("每次合并权值、森林节点、最终树结构、WPL/编码前缀性质",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
    _holdout(
        "holdout_kruskal_specified_28",
        topic="kruskal",
        prompt="带权无向图边 A-B=4、B-C=3、A-C=1、C-D=2、B-D=5，用 Kruskal 求最小生成树，显示选边顺序和并查集状态。",
        coverage=("指定参数", "指定初始数据", "复合需求", "边界条件"),
        classification="needs_semantic_extension",
        theoretical_support="new_algorithm_logic",
        runtime_parts=("state_history_restore", "generic_structure_view"),
        algorithm_specific=("按边权排序、并查集判环、选边/跳过与 MST 终止规则",),
        verification_parts=("选边顺序、并查集连通状态、总权值 6、无环且覆盖 4 个顶点",),
        capability_tags=("state_history_restore", "generic_structure_view",
                          "algo_new_logic", "verify_independent"),
    ),
]

assert len(HOLDOUT_REQUIREMENTS) >= 20

ARCHITECTURE_DIMENSIONS = (
    "new_topic_production_code",
    "algorithm_correctness_guarantee",
    "free_input_and_personalization",
    "runtime_state_determinism",
    "history_replay_and_restore",
    "error_attribution",
    "maintenance_complexity",
    "open_generalization_potential",
)

ARCHITECTURE_COMPARISON = {
    "new_topic_production_code": {
        "A": "每个新族/新模式都要新增生产引擎、规格字段、独立检查和测试；41 道缺口里多数只能靠继续加族或加模式覆盖。",
        "B": "运行时公共层一次建设后可复用，但每个新算法仍须提供算法逻辑、最小状态契约和独立验证；不能零专用代码。",
        "C": "每个主题都不必新增专用引擎，页面代码由模型生成；但安全沙箱、交互协议、验证器和失败重试成为新的通用生产代码。",
    },
    "algorithm_correctness_guarantee": {
        "A": "确定性最强：引擎规则和独立属性检查可被金样本/变异测试覆盖，但覆盖面受手工族清单限制。",
        "B": "取决于独立参考语义验证器；运行时只保证状态搬运，不能证明算法规则正确。未验证的生成算法代码仍有误实现风险。",
        "C": "最弱：浏览器检查只能验证观测结果与页面不崩，难以证明所有状态转移和边界语义正确，需要额外独立 oracle。",
    },
    "free_input_and_personalization": {
        "A": "较弱：参数化输入和展示受固定模式限制，个性化教学表达常需要继续加动作或字段。",
        "B": "较好：自由输入、分支、动态参数和呈现可由运行时统一承接；但教学叙事与主观表达质量仍未被离线测试证明。",
        "C": "最强：可自由生成页面、拖拽和动画；但可复现性、教学一致性和安全边界代价更高。",
    },
    "runtime_state_determinism": {
        "A": "强：状态由封闭引擎计算，同输入可复现。",
        "B": "可做到强，前提是算法逻辑完全由受控状态输出、输入/分支被记录且禁止隐藏随机/外部副作用；生成算法代码若不可控则下降。",
        "C": "弱：DOM/JS 自由代码、动画、异步和事件时序都会引入非确定性，需要额外交互协议才能收敛。",
    },
    "history_replay_and_restore": {
        "A": "现有规格引擎支持轨迹；但跨主题回放与撤销/恢复仍依赖各主题/页面适配。",
        "B": "这是运行时最直接的收益：统一快照、前进/回退/复位/恢复和断点恢复可按序号重放；仍需处理可变对象隔离和分支输入记录。",
        "C": "通常由各生成页面自行实现，恢复语义难以统一，容易只恢复 DOM 外观而丢失状态与分支。",
    },
    "error_attribution": {
        "A": "容易归因：规格/引擎错误、页面错误和测试错误在封闭结构中可分。",
        "B": "可分离页面错误、状态契约错误、算法逻辑错误与验证器/规格错误，但需要显式观测边界和独立诊断码，否则生成代码错误会模糊归因。",
        "C": "最难：页面、算法、测试和浏览器副作用混在一起，只能得到现象级诊断，精确归因需要额外独立验证层。",
    },
    "maintenance_complexity": {
        "A": "低单族复杂度、高边际复杂度：族越多，语义分派、规格字段和独立检查越难维护。",
        "B": "若公共层保持薄，边际复杂度可下降；风险是运行时本身变成新协议/新框架叠层，且每个算法仍要维护验证器。",
        "C": "单主题代码可很少，但通用验证、安全沙箱、兼容性和生成不稳定性的维护成本高。",
    },
    "open_generalization_potential": {
        "A": "主要覆盖已显式建模的族；对完全未见算法、多结构组合和自由交互扩展慢。",
        "B": "对常见可离散化的数据结构算法泛化潜力较高，但不自动覆盖自由画布、主观教学表达和连续参数图表；仍需算法语义和验证。",
        "C": "对开放界面和自由交互潜力最高，但可靠教学正确性与可回放性需额外约束，不能仅凭浏览器检查宣称泛化成功。",
    },
}

ARCHITECTURE_BOUNDARIES = {
    "unified_runtime_cannot_solve_alone": (
        "运行时公共能力只负责状态容器、单步/回退/复位/恢复、动态输入/分支调度和展示；"
        "它不能自行定义算法转移规则、不能替代独立语义 oracle、不能证明生成代码正确，"
        "也不能自动决定题意歧义或教学约定。"
    ),
    "unified_runtime_new_complexity": (
        "可能引入状态契约设计、可变对象快照隔离、分支/自由输入重放、跨主题渲染抽象、"
        "算法代码沙箱、验证器与运行时职责边界、性能与帧上限等新复杂度；"
        "若运行时同时承担算法语义，会退化为新的通用引擎。"
    ),
    "route_b_not_assumed_best": (
        "B 不是预设有结论的赢家：在开放泛化与状态回放上理论上占优，"
        "但算法正确性依赖独立验证，且自由输入/多分支会提高运行时状态契约复杂度；"
        "若新主题多、验证器难写，A 的封闭模型仍可能更可靠，C 在非算法性强交互主题上也可能更合适。"
    ),
}

UNKNOWN_MEASUREMENTS = (
    "真实模型生成算法代码的首次正确率未知",
    "真实令牌数、耗时和人民币费用未知，未做付费调用",
    "真实浏览器下统一运行时的状态确定性与恢复成功率未知",
    "开放泛化到未见过主题的覆盖率未知；91 题人工标注不能推算总体",
    "个性化教学表达质量与学生教学收益未知",
    "复杂算法（AVL/KMP/图最短路径）在统一状态契约下的性能与帧规模未知",
)

PRIORITY_PUBLIC_CAPABILITIES = (
    {
        "capability": "通用状态容器、不可变快照与确定性历史回放",
        "reason": "41/41 缺口都需要单步/回退/复位/恢复，且这是算法正确性验证和错误归因的基础；先把状态与渲染解耦，才能避免每族重复实现历史逻辑。",
    },
    {
        "capability": "动态输入与分支执行（带输入记录和拒绝态保持）",
        "reason": "多数缺口包含学生自由输入、参数切换或条件分支；统一收集输入、记录步骤参数并在非法分支保持状态，能显著减少各主题专用交互补丁。",
    },
    {
        "capability": "通用结构展示与可访问控件协议",
        "reason": "数组、链、树、图、栈槽等呈现需求跨主题重复；统一渲染/高亮/控件选择器能降低前端边际成本，同时为确定性浏览器用例提供稳定入口。",
    },
)


def _tag_counts(records):
    occurrences = Counter()
    unique_by_tag = {}
    for tag in CAPABILITIES:
        ids = {record["id"] for record in records if tag in record["capability_tags"]}
        unique_by_tag[tag] = sorted(ids)
        occurrences[tag] = sum(1 for record in records if tag in record["capability_tags"])
    return occurrences, unique_by_tag


def _pairwise_intersections(records):
    result = {}
    tags = list(CAPABILITIES)
    for i, left in enumerate(tags):
        for right in tags[i + 1:]:
            left_ids = {r["id"] for r in records if left in r["capability_tags"]}
            right_ids = {r["id"] for r in records if right in r["capability_tags"]}
            result[f"{left}&{right}"] = len(left_ids & right_ids)
    return result


def _theoretical_support_counts(records):
    return dict(sorted(Counter(record["theoretical_support"] for record in records).items()))


def gap_statistics():
    occurrences, unique_by_tag = _tag_counts(GAP_ANALYSIS)
    pairwise = _pairwise_intersections(GAP_ANALYSIS)
    algorithm_entries = [
        r["id"] for r in GAP_ANALYSIS
        if set(r["capability_tags"]) & {"algo_rule_params", "algo_new_logic"}
    ]
    algorithm_specific_entries = [
        r["id"] for r in GAP_ANALYSIS if r["algorithm_specific"]
    ]
    verification_entries = [
        r["id"] for r in GAP_ANALYSIS if "verify_independent" in r["capability_tags"]
    ]
    runtime_only = [
        r["id"] for r in GAP_ANALYSIS
        if not r["algorithm_specific"]
        and "verify_independent" not in r["capability_tags"]
        and not (set(r["capability_tags"]) & set(ALGO_TAG_KEYS))
    ]
    runtime_parts_entries = [
        r["id"] for r in GAP_ANALYSIS
        if set(r["runtime_parts"]) & set(RUNTIME_CAPABILITY_KEYS)
    ]
    return {
        "total_unique_questions": len({r["id"] for r in GAP_ANALYSIS}),
        "total_tag_assignments": sum(len(r["capability_tags"]) for r in GAP_ANALYSIS),
        "per_tag_occurrence": dict(sorted(occurrences.items())),
        "per_tag_unique_questions": {
            tag: len(ids) for tag, ids in sorted(unique_by_tag.items())
        },
        "coverage_unique_union": len({r["id"] for r in GAP_ANALYSIS}),
        "pairwise_intersections": pairwise,
        "theoretical_support_counts": _theoretical_support_counts(GAP_ANALYSIS),
        "entries_requiring_new_or_extended_algorithm_logic": len(algorithm_entries),
        "entries_requiring_any_algorithm_specific_part": len(algorithm_specific_entries),
        "entries_requiring_independent_verification": len(verification_entries),
        "entries_with_runtime_public_parts": len(runtime_parts_entries),
        "runtime_only_resolved_entries": len(runtime_only),
        "needs_clarification_entries": sum(1 for r in GAP_ANALYSIS if r["needs_clarification"]),
        "runtime_public_equals_algorithm": False,
        "actual_verified_entries": sum(1 for r in GAP_ANALYSIS if r["actually_verified"]),
    }


def holdout_statistics():
    return {
        "total": len(HOLDOUT_REQUIREMENTS),
        "by_topic": dict(sorted(Counter(r["topic"] for r in HOLDOUT_REQUIREMENTS).items())),
        "by_coverage": dict(sorted(
            Counter(tag for r in HOLDOUT_REQUIREMENTS for tag in r["coverage"]).items()
        )),
        "by_manual_classification": dict(sorted(
            Counter(r["manual_classification"] for r in HOLDOUT_REQUIREMENTS).items()
        )),
        "by_theoretical_support": dict(sorted(
            Counter(r["theoretical_support"] for r in HOLDOUT_REQUIREMENTS).items()
        )),
        "separate_from_original_91": True,
        "actually_verified": sum(1 for r in HOLDOUT_REQUIREMENTS if r["actually_verified"]),
    }


def summary():
    return {
        "source_catalog": {
            "total": len(ORIGINAL_CATALOG),
            "manual_classification_counts": dict(Counter(
                entry["classification"] for entry in ORIGINAL_CATALOG
            )),
            "manual_expressible": sum(
                1 for entry in ORIGINAL_CATALOG
                if entry["classification"] in ("existing_direct", "existing_parameterized")
            ),
            "automatic_generation_success_rate": None,
        },
        "gap_analysis": gap_statistics(),
        "holdout": holdout_statistics(),
        "architecture_dimensions": list(ARCHITECTURE_DIMENSIONS),
        "priority_public_capabilities": [
            item["capability"] for item in PRIORITY_PUBLIC_CAPABILITIES
        ],
        "analysis_meta": ANALYSIS_META,
        "unknown_measurements": list(UNKNOWN_MEASUREMENTS),
    }


def test_gap_analysis_covers_exactly_41_unique_needs_semantic_extension_entries():
    assert len(GAP_ANALYSIS) == 41
    assert len(GAP_IDS) == len(set(GAP_IDS)) == 41
    original_gap_ids = {
        entry["id"] for entry in ORIGINAL_CATALOG
        if entry["classification"] == "needs_semantic_extension"
    }
    assert set(GAP_IDS) == original_gap_ids
    assert len(original_gap_ids) == 41
    assert all(record_id in ORIGINAL_BY_ID for record_id in GAP_IDS)


def test_gap_records_reference_real_catalog_entries_and_match_metadata():
    for record in GAP_ANALYSIS:
        entry = ORIGINAL_BY_ID[record["id"]]
        assert entry["classification"] == "needs_semantic_extension"
        assert record["family"] == entry["expected_family"]
        assert record["actually_verified"] is False
        assert "prompt" not in record
        assert record["actual_need"].strip()
        assert record["actual_need"] != entry["prompt"]


def test_gap_records_have_complete_analysis_fields_and_rationale():
    required_text_fields = (
        "actual_need",
        "missing_capability",
        "runtime_parts",
        "algorithm_specific",
        "verification_parts",
        "minimal_change",
        "capability_tags",
        "theoretical_support",
        "basis",
        "uncertainty",
    )
    for record in GAP_ANALYSIS:
        for field in required_text_fields:
            assert record[field], (record["id"], field)
        assert record["verification_mode"] in VERIFICATION_MODES
        assert record["theoretical_support"] in THEORETICAL_SUPPORT_VALUES
        assert len(set(record["capability_tags"])) == len(record["capability_tags"])
        assert record["minimal_change"].strip()
        assert record["basis"].strip()
        assert record["uncertainty"].strip()
        if record["needs_clarification"]:
            assert record["clarification_note"].strip()
        else:
            assert record["clarification_note"] == ""


def test_capability_tags_are_consistent_with_analysis_dimensions():
    for record in GAP_ANALYSIS:
        tags = set(record["capability_tags"])
        assert tags
        assert tags <= set(CAPABILITIES)
        assert set(record["runtime_parts"]) <= set(RUNTIME_CAPABILITY_KEYS)
        runtime_tags = tags & set(RUNTIME_CAPABILITY_KEYS)
        assert runtime_tags == set(record["runtime_parts"])
        assert ("algo_rule_params" in tags or "algo_new_logic" in tags
                or "existing_reclassified" in tags)
        assert "verify_independent" in tags
        assert bool(record["verification_parts"])
        assert bool(record["algorithm_specific"])
        assert ("clarify_convention" in tags) == record["needs_clarification"]
        if "clarify_convention" in tags:
            assert record["clarification_note"].strip()
        has_new_logic = "algo_new_logic" in tags
        has_rule_params = "algo_rule_params" in tags
        has_existing = "existing_reclassified" in tags
        if has_existing and not (has_new_logic or has_rule_params):
            expected_support = "existing_mechanism_reclassified"
        elif has_new_logic:
            expected_support = "new_algorithm_logic"
        elif has_rule_params:
            expected_support = "rule_parameter_extension"
        else:
            expected_support = None
        assert record["theoretical_support"] == expected_support
        if record["verification_mode"] == "reuse_existing_oracle":
            assert has_existing and not has_new_logic
        elif record["verification_mode"] == "extend_family_oracle":
            assert has_rule_params or has_existing
        else:
            assert has_new_logic or has_rule_params or has_existing


def test_gap_statistics_and_pairwise_intersections_are_consistent():
    stats = gap_statistics()
    assert stats["total_unique_questions"] == 41
    assert stats["coverage_unique_union"] == 41
    assert stats["total_tag_assignments"] == sum(len(r["capability_tags"]) for r in GAP_ANALYSIS)
    assert sum(stats["per_tag_occurrence"].values()) == stats["total_tag_assignments"]
    assert sum(stats["per_tag_unique_questions"].values()) == stats["total_tag_assignments"]
    assert set(stats["per_tag_occurrence"]) == set(CAPABILITIES)
    assert all(value >= 1 for value in stats["per_tag_occurrence"].values())
    assert stats["per_tag_occurrence"] == stats["per_tag_unique_questions"]
    # 唯一题目数是集合去重，不能把各标签题目数相加当覆盖率。
    assert sum(stats["per_tag_unique_questions"].values()) > stats["coverage_unique_union"]
    recomputed = _pairwise_intersections(GAP_ANALYSIS)
    assert stats["pairwise_intersections"] == recomputed
    for left in CAPABILITIES:
        for right in CAPABILITIES:
            if left == right:
                continue
            key = f"{left}&{right}" if list(CAPABILITIES).index(left) < list(CAPABILITIES).index(right) else f"{right}&{left}"
            value = recomputed[key]
            assert 0 <= value <= min(
                stats["per_tag_unique_questions"][left],
                stats["per_tag_unique_questions"][right],
            )
    assert sum(stats["theoretical_support_counts"].values()) == 41


def test_manual_classification_theoretical_support_and_actual_verification_are_separated():
    assert ANALYSIS_META["runtime_public_equals_algorithm"] is False
    assert ANALYSIS_META["actual_verification"]["status"] == "not_implemented_not_verified"
    assert ANALYSIS_META["actual_verification"]["verified_capability_claims"] == 0
    assert len(ORIGINAL_CATALOG) == 91
    manifest_counts = dict(Counter(entry["classification"] for entry in ORIGINAL_CATALOG))
    assert manifest_counts == {
        "existing_direct": 9,
        "existing_parameterized": 25,
        "needs_semantic_extension": 41,
        "needs_clarification": 10,
        "needs_open_generation": 6,
    }
    stats = gap_statistics()
    assert stats["actual_verified_entries"] == 0
    assert stats["runtime_only_resolved_entries"] == 0
    assert stats["entries_requiring_any_algorithm_specific_part"] == 41
    assert stats["entries_requiring_independent_verification"] == 41
    assert stats["entries_requiring_new_or_extended_algorithm_logic"] == 40
    assert stats["entries_with_runtime_public_parts"] == 41
    assert stats["runtime_public_equals_algorithm"] is False
    assert len(HOLDOUT_REQUIREMENTS) >= 20
    for record in GAP_ANALYSIS + HOLDOUT_REQUIREMENTS:
        assert record["actually_verified"] is False
        assert record["runtime_parts"]
        assert record["algorithm_specific"]
        assert record["verification_parts"]


def test_holdout_ids_prompts_and_topics_are_independent_from_original_catalog():
    original_ids = set(ORIGINAL_BY_ID)
    original_prompts = {entry["prompt"] for entry in ORIGINAL_CATALOG}
    holdout_ids = [record["id"] for record in HOLDOUT_REQUIREMENTS]
    holdout_prompts = [record["prompt"] for record in HOLDOUT_REQUIREMENTS]
    assert len(HOLDOUT_REQUIREMENTS) >= 20
    assert len(holdout_ids) == len(set(holdout_ids))
    assert set(holdout_ids).isdisjoint(original_ids)
    assert len(holdout_prompts) == len(set(holdout_prompts))
    assert set(holdout_prompts).isdisjoint(original_prompts)
    assert set(GAP_IDS).isdisjoint(set(holdout_ids))
    for record in HOLDOUT_REQUIREMENTS:
        assert record["independent_from_original_91"] is True
        assert record["prompt"].strip()
        assert record["topic"].strip()
        assert record["coverage"]
        assert record["capability_tags"]
        assert set(record["capability_tags"]) <= set(CAPABILITIES)
        assert record["manual_classification"] in ("needs_semantic_extension", "needs_clarification")
        if record["needs_clarification"]:
            assert record["manual_classification"] == "needs_clarification"
            assert record["clarification_note"].strip()
        else:
            assert record["manual_classification"] == "needs_semantic_extension"


def test_holdout_coverage_includes_required_families_and_prompt_varieties():
    stats = holdout_statistics()
    required_topics = {"shared_stack", "two_stack_queue", "avl", "kmp", "dsu"}
    assert required_topics <= set(stats["by_topic"])
    extra_topics = set(stats["by_topic"]) - required_topics
    assert len(extra_topics) >= 2
    assert stats["by_topic"]["shared_stack"] >= 3
    assert stats["by_topic"]["two_stack_queue"] >= 3
    assert stats["by_topic"]["avl"] >= 3
    assert stats["by_topic"]["kmp"] >= 3
    assert stats["by_topic"]["dsu"] >= 3
    coverage = set(stats["by_coverage"])
    assert {
        "自然口语", "指定参数", "指定初始数据", "自由输入",
        "复合需求", "边界条件", "部分含糊",
    } <= coverage
    assert stats["by_manual_classification"].get("needs_clarification", 0) >= 2
    assert stats["separate_from_original_91"] is True
    assert stats["actually_verified"] == 0
    assert stats["total"] >= 20


def test_architecture_comparison_covers_all_dimensions_and_marks_unknowns():
    assert set(ARCHITECTURE_DIMENSIONS) == set(ARCHITECTURE_COMPARISON)
    assert len(ARCHITECTURE_DIMENSIONS) >= 8
    for dimension in ARCHITECTURE_DIMENSIONS:
        row = ARCHITECTURE_COMPARISON[dimension]
        assert set(row) == {"A", "B", "C"}
        assert all(isinstance(row[route], str) and row[route].strip() for route in row)
    assert "不是预设" in ARCHITECTURE_BOUNDARIES["route_b_not_assumed_best"]
    assert "不能自行" in ARCHITECTURE_BOUNDARIES["unified_runtime_cannot_solve_alone"]
    assert len(UNKNOWN_MEASUREMENTS) >= 5
    assert all(isinstance(item, str) and item.strip() for item in UNKNOWN_MEASUREMENTS)
    assert ANALYSIS_META["actual_verification"]["model_calls"] == 0
    assert ANALYSIS_META["actual_verification"]["network_calls"] == 0
    assert ANALYSIS_META["actual_verification"]["database_calls"] == 0
    assert ANALYSIS_META["actual_verification"]["browser_calls"] == 0
    assert len(PRIORITY_PUBLIC_CAPABILITIES) == 3
    assert all(item["capability"].strip() and item["reason"].strip()
               for item in PRIORITY_PUBLIC_CAPABILITIES)


def test_summary_is_json_serializable_and_uses_separate_denominators():
    data = summary()
    text = json.dumps(data, ensure_ascii=False)
    assert "gap_analysis" in text and "holdout" in text
    assert data["source_catalog"]["total"] == 91
    assert data["source_catalog"]["manual_expressible"] == 34
    assert data["source_catalog"]["automatic_generation_success_rate"] is None
    assert data["gap_analysis"]["total_unique_questions"] == 41
    assert data["gap_analysis"]["runtime_only_resolved_entries"] == 0
    assert data["gap_analysis"]["entries_requiring_independent_verification"] == 41
    assert data["gap_analysis"]["runtime_public_equals_algorithm"] is False
    assert data["holdout"]["total"] == len(HOLDOUT_REQUIREMENTS)
    assert data["holdout"]["separate_from_original_91"] is True
    assert data["holdout"]["total"] != data["gap_analysis"]["total_unique_questions"]
    assert data["analysis_meta"]["actual_verification"]["model_calls"] == 0
    assert data["analysis_meta"]["actual_verification"]["network_calls"] == 0
    assert data["analysis_meta"]["actual_verification"]["database_calls"] == 0
    assert data["analysis_meta"]["actual_verification"]["browser_calls"] == 0
