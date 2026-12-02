"""微知识点试点目录：只登记有教材和验证规则的细目标，不创建任务。"""
from __future__ import annotations

from dataclasses import dataclass

from app.schemas.learning_agent_contracts import Anchor
from app.services.learning_verification_rules import (
    has_verification_rule,
    method_rule_id,
    rule_meta,
)


@dataclass(frozen=True)
class MicroTopic:
    id: str
    label: str
    section_code: str
    section_name: str
    capability_id: str
    method: str
    description: str
    misconceptions: tuple[dict[str, str], ...] = ()

    @property
    def verification_rule(self) -> str | None:
        rule = method_rule_id(self.capability_id, self.method)
        if rule:
            return rule
        # 队列/KMP 使用微知识点方法别名，不在 METHOD_CAPABILITIES 里；
        # 只要能力本身登记了验证规则，就允许落到能力级规则。
        if has_verification_rule(self.capability_id):
            try:
                return rule_meta(self.capability_id)[0]
            except KeyError:
                return None
        return None

    @property
    def can_verify(self) -> bool:
        return bool(self.verification_rule)

    def public(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "section_code": self.section_code,
            "section_name": self.section_name,
            "capability_id": self.capability_id,
            "method": self.method,
            "description": self.description,
            "misconceptions": list(self.misconceptions),
            "can_teach": True,
            "can_verify": self.can_verify,
            "verification_rule": self.verification_rule,
        }

    def to_anchor(self, section_uid: str, section_name: str | None = None) -> Anchor:
        return Anchor(
            anchor_id=f"anchor:micro:{self.id.replace('.', '_')}",
            level="micro_topic",
            label=self.label,
            section_uid=section_uid,
            section_name=section_name or self.section_name,
            method=self.method,
            micro_topic_id=self.id,
            can_teach=True,
            can_verify=self.can_verify,
            resource_refs=[f"section:{section_uid}"],
            verification_rule=self.verification_rule,
            question_tags=[self.method],
            confidence="medium",
            source="micro_topic_pilot",
        )


MICRO_TOPICS: tuple[MicroTopic, ...] = (
    MicroTopic(
        id="bfs.discovery",
        label="BFS 入队标记",
        section_code="6.3",
        section_name="6.3 图的遍历",
        capability_id="section.6.3",
        method="bfs",
        description="区分“已发现”和“已出队”，避免同一顶点重复入队。",
        misconceptions=(
            {"id": "bfs.mark_on_dequeue", "claim": "把“出队”当成标记时机，导致同一顶点重复入队"},
            {"id": "bfs.mark_on_visit", "claim": "把“访问”与“发现”混为一谈，漏掉入队标记"},
        ),
    ),
    MicroTopic(
        id="queue.circular_wrap",
        label="循环队列指针回绕",
        section_code="3.3",
        section_name="3.3 循环队列",
        capability_id="queue.circular_counter",
        method="circular_queue",
        description="判断 front/rear/count 在入队、出队和回绕时如何变化。",
        misconceptions=(
            {"id": "queue.rear_plus_one", "claim": "只把 rear 加一，忘记对容量取模"},
            {"id": "queue.count_ignored", "claim": "只看 front/rear，不维护 count，空满判断混淆"},
        ),
    ),
    MicroTopic(
        id="quick_partition.equal",
        label="快排相等元素停位",
        section_code="8.3",
        section_name="8.3 快速排序",
        capability_id="section.8.3",
        method="quick_partition",
        description="用挖坑法或 Lomuto 划分时，相等元素应停在哪一侧。",
        misconceptions=(
            {"id": "quick.equal_stops_wrong_side", "claim": "相等元素停错一侧，导致划分区间与枢轴位置不一致"},
            {"id": "quick.pivot_moved", "claim": "把枢轴当成普通元素交换，忘记最后归位"},
        ),
    ),
    MicroTopic(
        id="kmp.next",
        label="KMP next 数组",
        section_code="4.1",
        section_name="4.1 串",
        capability_id="section.4.1",
        method="kmp_next",
        description="按教材口径推导 next 数组，并处理失配后的跳转。",
        misconceptions=(
            {"id": "kmp.next_shifted", "claim": "next 数组整体错位，把 next[0] 当成 -1 或 0 混用"},
            {"id": "kmp.fallback_wrong", "claim": "失配后只回退一位，没有沿 next 继续跳转"},
        ),
    ),
    MicroTopic(
        id="dfs.discovery",
        label="DFS 访问与回溯次序",
        section_code="6.3",
        section_name="6.3 图的遍历",
        capability_id="section.6.3",
        method="dfs",
        description="区分顶点第一次被发现、访问和回溯出栈的时刻。",
        misconceptions=(
            {"id": "dfs.visit_on_pop", "claim": "把出栈当成访问时机，序列按栈序展开"},
            {"id": "dfs.neighbor_order_lost", "claim": "没有按题面声明的邻接顺序展开"},
        ),
    ),
    MicroTopic(
        id="dijkstra.relax",
        label="Dijkstra 松弛与已确定集合",
        section_code="6.5",
        section_name="6.5 最短路径",
        capability_id="section.6.5",
        method="dijkstra",
        description="每次确定一个顶点后，用它的邻边松弛更短的绕行路径。",
        misconceptions=(
            {"id": "dijkstra.no_relax", "claim": "没有用当前顶点松弛邻点的距离"},
            {"id": "dijkstra.pick_largest", "claim": "每次选了当前距离最大的未确定顶点"},
            {"id": "dijkstra.stale_pred", "claim": "距离更新了但前驱没有同步更新"},
        ),
    ),
    MicroTopic(
        id="floyd.round",
        label="Floyd 逐轮矩阵更新",
        section_code="6.5",
        section_name="6.5 最短路径",
        capability_id="section.6.5",
        method="floyd",
        description="按中间顶点逐轮放宽矩阵单元，并保留不可达状态。",
        misconceptions=(
            {"id": "floyd.skip_round", "claim": "没有按中间顶点逐轮放宽矩阵"},
            {"id": "floyd.transpose", "claim": "把矩阵的行和列写反了"},
            {"id": "floyd.infinity", "claim": "把不可达当成 0 或普通数值参与比较"},
        ),
    ),
    MicroTopic(
        id="inorder.order",
        label="中序左根右次序",
        section_code="5.3",
        section_name="5.3 二叉树的遍历",
        capability_id="section.5.3",
        method="inorder",
        description="中序先走完左子树，再访问根，最后走右子树。",
        misconceptions=(
            {"id": "inorder.root_first", "claim": "先访问根，把中序写成了先序"},
            {"id": "inorder.skip_right", "claim": "访问完根后漏掉右子树"},
        ),
    ),
    MicroTopic(
        id="prim.selection",
        label="Prim 候选边与成环判断",
        section_code="6.4",
        section_name="6.4 最小生成树",
        capability_id="section.6.4",
        method="prim",
        description="候选边必须一端在树内、一端在树外，避免选到成环边。",
        misconceptions=(
            {"id": "prim.cycle_edge", "claim": "选了两端都已入树的边"},
            {"id": "prim.ignore_update", "claim": "新顶点入树后没有更新候选边"},
        ),
    ),
    MicroTopic(
        id="critical_path.ve_vl",
        label="关键路径 ve/vl 方向",
        section_code="6.6",
        section_name="6.6 拓扑排序与关键路径",
        capability_id="section.6.6",
        method="critical_path",
        description="ve 从源点正向取最大，vl 从汇点反向取最小。",
        misconceptions=(
            {"id": "critical_path.vl_forward", "claim": "vl 也按正向取最大计算"},
            {"id": "critical_path.length_only", "claim": "只算了工期，没有核对关键活动"},
        ),
    ),
    MicroTopic(
        id="huffman_code.prefix",
        label="哈夫曼编码左右分支",
        section_code="5.6",
        section_name="5.6 哈夫曼树与哈夫曼编码",
        capability_id="tree.huffman_wpl",
        method="huffman_code",
        description="固定左 0、右 1，再从根到叶读出编码。",
        misconceptions=(
            {"id": "huffman_code.branch_swapped", "claim": "左右分支的 0/1 约定写反"},
            {"id": "huffman_code.length_wpl", "claim": "把编码长度和 WPL 混为一谈"},
        ),
    ),
    MicroTopic(
        id="heap_sort.sift",
        label="堆排序建堆与取顶调整",
        section_code="8.4",
        section_name="8.4 选择排序",
        capability_id="section.8.4",
        method="heap_sort",
        description="先建大根堆，每次取走堆顶后沿较大的孩子向下调整。",
        misconceptions=(
            {"id": "heap_sort.no_sift", "claim": "取走堆顶后没有向下调整"},
            {"id": "heap_sort.min_heap", "claim": "建成了小根堆而不是大根堆"},
            {"id": "heap_sort.wrong_child", "claim": "下沉时选了较小的孩子交换"},
        ),
    ),
    MicroTopic(
        id="merge_sort.pass",
        label="二路归并逐趟合并",
        section_code="8.5",
        section_name="8.5 归并排序",
        capability_id="section.8.5",
        method="merge_sort_full",
        description="从长度 1 开始，每趟合并相邻两个有序段，长度翻倍。",
        misconceptions=(
            {"id": "merge_sort.wrong_pass", "claim": "没有按归并长度逐趟扩大"},
            {"id": "merge_sort.merge_without_copy", "claim": "合并时直接覆盖，丢失未比较元素"},
            {"id": "merge_sort.lose_tail", "claim": "一个区间用完后漏掉另一个区间的尾部"},
        ),
    ),
    MicroTopic(
        id="radix_sort.digit",
        label="基数排序按位分配收集",
        section_code="8.6",
        section_name="8.6 基数排序",
        capability_id="section.8.6",
        method="radix_sort_full",
        description="从最低位开始，按位分配后按桶顺序收集，再处理高位。",
        misconceptions=(
            {"id": "radix_sort.high_first", "claim": "从高位而不是低位开始分配"},
            {"id": "radix_sort.unstable", "claim": "同一个桶内改变了原有相对顺序"},
            {"id": "radix_sort.wrong_digit", "claim": "取错了当前位的数字"},
        ),
    ),
    MicroTopic(
        id="hash_chain.collision",
        label="链地址法同槽冲突",
        section_code="7.4",
        section_name="7.4 哈希表",
        capability_id="section.7.4",
        method="hash_chain",
        description="同槽关键字用链保存，头插时新元素在链首，不能覆盖原链。",
        misconceptions=(
            {"id": "hash_chain.overwrite_slot", "claim": "同槽新关键字覆盖了原有链"},
            {"id": "hash_chain.no_mod", "claim": "槽号没有对表长取模"},
            {"id": "hash_chain.tail_order", "claim": "同槽插入顺序与题面约定相反"},
        ),
    ),
    MicroTopic(
        id="hash_quadratic.path",
        label="二次探测找空槽",
        section_code="7.4",
        section_name="7.4 哈希表",
        capability_id="section.7.4",
        method="hash_quadratic",
        description="探测位置按首址加 k² 再对表长取模，撞到已占槽不能覆盖。",
        misconceptions=(
            {"id": "hash_quadratic.linear", "claim": "把二次探测当成了线性探测"},
            {"id": "hash_quadratic.repeat_same", "claim": "每次从首址重新开始，没有累加平方项"},
            {"id": "hash_quadratic.overwrite", "claim": "撞到已占槽时直接覆盖"},
        ),
    ),
    MicroTopic(
        id="hash_double.step",
        label="双重散列步长",
        section_code="7.4",
        section_name="7.4 哈希表",
        capability_id="section.7.4",
        method="hash_double",
        description="第二散列决定步长，步长应随关键字变化并与表长互质。",
        misconceptions=(
            {"id": "hash_double.step_one", "claim": "第二散列固定成 1"},
            {"id": "hash_double.zero_step", "claim": "第二散列算出 0，探测原地打转"},
            {"id": "hash_double.overwrite", "claim": "撞到已占槽时直接覆盖"},
        ),
    ),
    MicroTopic(
        id="hash_rehash.resize",
        label="再散列扩容与重插",
        section_code="7.4",
        section_name="7.4 哈希表",
        capability_id="section.7.4",
        method="hash_rehash",
        description="扩容到更大的质数表长后，旧关键字全部按新表长重插。",
        misconceptions=(
            {"id": "hash_rehash.old_capacity", "claim": "扩容后仍按旧表长计算槽号"},
            {"id": "hash_rehash.non_prime", "claim": "新表长没有取质数"},
            {"id": "hash_rehash.lose_keys", "claim": "只重插了部分旧关键字"},
        ),
    ),
    MicroTopic(
        id="avl_rotate.balance",
        label="AVL 旋转类型与平衡",
        section_code="7.3",
        section_name="7.3 树形结构的查找",
        capability_id="section.7.3",
        method="avl_rotate",
        description="找最小失衡子树，外侧单旋、内侧双旋，并更新高度。",
        misconceptions=(
            {"id": "avl_rotate.wrong_type", "claim": "把单旋和双旋的类型判错"},
            {"id": "avl_rotate.value_only", "claim": "只交换了结点值，没有改父子指针"},
            {"id": "avl_rotate.no_height", "claim": "旋转后没有更新高度/平衡因子"},
        ),
    ),
    MicroTopic(
        id="doubly_insert.pointers",
        label="双链表插入指针",
        section_code="2.4",
        section_name="2.4 双链表",
        capability_id="section.2.4",
        method="doubly_insert",
        description="新结点同时接上前驱和后继，后继的 prev 也要更新。",
        misconceptions=(
            {"id": "doubly_insert.one_direction", "claim": "只改 next，没有同步改 prev"},
            {"id": "doubly_insert.order", "claim": "先改后继的 prev，导致旧链提前断开"},
            {"id": "doubly_insert.tail", "claim": "表尾插入仍去改不存在的后继"},
        ),
    ),
    MicroTopic(
        id="doubly_delete.pointers",
        label="双链表删除指针",
        section_code="2.4",
        section_name="2.4 双链表",
        capability_id="section.2.4",
        method="doubly_delete",
        description="前驱 next 指向后继，后继 prev 指向前驱，再释放被删结点。",
        misconceptions=(
            {"id": "doubly_delete.one_direction", "claim": "只改 next，没有同步改 prev"},
            {"id": "doubly_delete.wrong_node", "claim": "删除的是前驱或后继，不是目标结点"},
            {"id": "doubly_delete.no_release", "claim": "删除后没有把被删结点的指针置空/释放"},
        ),
    ),
    MicroTopic(
        id="doubly_links.pointers",
        label="双链表插入删除综合指针",
        section_code="2.4",
        section_name="2.4 双链表",
        capability_id="section.2.4",
        method="doubly_links",
        description="中间结点改四条指针，表头/表尾按边界少改一条。",
        misconceptions=(
            {"id": "doubly_links.boundary", "claim": "表头/表尾边界仍按中间结点更新"},
            {"id": "doubly_links.order", "claim": "插入和删除的更新顺序混用，提前断链"},
            {"id": "doubly_links.length", "claim": "操作后链表长度与预期不符"},
        ),
    ),
    MicroTopic(
        id="shell_sort.gap",
        label="希尔排序增量与分组",
        section_code="8.2",
        section_name="8.2 插入排序",
        capability_id="section.8.2",
        method="shell_sort",
        description="增量折半缩小到 1，每趟对相隔增量的子序列做插入排序。",
        misconceptions=(
            {"id": "shell_sort.no_shrink", "claim": "增量没有逐趟缩小"},
            {"id": "shell_sort.group_not_sorted", "claim": "只比较相邻元素，没有按增量分组"},
            {"id": "shell_sort.missing_one", "claim": "最后一趟没有用增量 1"},
        ),
    ),
    MicroTopic(
        id="binary_insert.position",
        label="折半插入排序找位置",
        section_code="8.2",
        section_name="8.2 插入排序",
        capability_id="section.8.2",
        method="binary_insert",
        description="在已排序前缀中折半查找，low 为插入位置，再后移元素。",
        misconceptions=(
            {"id": "binary_insert.boundary", "claim": "折半边界写错，插入位置偏移"},
            {"id": "binary_insert.no_shift", "claim": "找到位置后没有后移元素"},
            {"id": "binary_insert.wrong_prefix", "claim": "只在未排序区间折半"},
        ),
    ),
    MicroTopic(
        id="btree_insert.split",
        label="B 树插入与分裂",
        section_code="7.3",
        section_name="7.3 树形结构的查找",
        capability_id="section.7.3",
        method="btree_order",
        description="结点超过 m−1 个关键字时分裂，中位关键字提升到父结点。",
        misconceptions=(
            {"id": "btree_insert.late_split", "claim": "结点超过上限才分裂，分裂时机偏晚"},
            {"id": "btree_insert.wrong_promote", "claim": "提升的不是中位关键字"},
            {"id": "btree_insert.children_lost", "claim": "内部结点分裂时没有重新分配孩子"},
        ),
    ),
    MicroTopic(
        id="bplus_insert.split",
        label="B+ 树插入与分裂",
        section_code="7.3",
        section_name="7.3 树形结构的查找",
        capability_id="section.7.3",
        method="bplus_order",
        description="叶子分裂后右叶首关键字复制到父结点，内部结点分裂时中位关键字上移。",
        misconceptions=(
            {"id": "bplus_insert.no_copy", "claim": "叶子分裂没有复制右叶首关键字到父结点"},
            {"id": "bplus_insert.remove_leaf", "claim": "把叶子分裂当成 B 树，把中位关键字从叶子移走"},
            {"id": "bplus_insert.internal_keep", "claim": "内部结点分裂时把中位关键字同时留在子结点"},
        ),
    ),
    MicroTopic(
        id="preorder.order",
        label="先序遍历根左右",
        section_code="5.3",
        section_name="5.3 二叉树的遍历",
        capability_id="section.5.3",
        method="preorder",
        description="先访问根，再递归左子树，最后右子树。",
        misconceptions=(
            {"id": "preorder.left_first", "claim": "先访问左子树再访问根"},
            {"id": "preorder.skip_right", "claim": "访问完左子树后漏掉右子树"},
            {"id": "preorder.confuse_inorder", "claim": "把先序和中序混为一谈"},
        ),
    ),
    MicroTopic(
        id="postorder.order",
        label="后序遍历左右根",
        section_code="5.3",
        section_name="5.3 二叉树的遍历",
        capability_id="section.5.3",
        method="postorder",
        description="先左子树，再右子树，最后根。",
        misconceptions=(
            {"id": "postorder.root_first", "claim": "根提前访问，把后序写成先序"},
            {"id": "postorder.swap_children", "claim": "先右子树再左子树"},
            {"id": "postorder.skip_root", "claim": "写完左右子树后漏掉根"},
        ),
    ),
    MicroTopic(
        id="levelorder.order",
        label="层次遍历队列",
        section_code="5.3",
        section_name="5.3 二叉树的遍历",
        capability_id="section.5.3",
        method="levelorder",
        description="用队列保存待访问节点，按层从左到右。",
        misconceptions=(
            {"id": "levelorder.use_stack", "claim": "用栈而不是队列，退化成深度优先"},
            {"id": "levelorder.reverse", "claim": "同一层从右到左访问"},
            {"id": "levelorder.duplicate", "claim": "入队时没有标记，节点重复出现"},
        ),
    ),
    MicroTopic(
        id="preorder_iterative.stack",
        label="先序非递归栈顺序",
        section_code="5.3",
        section_name="5.3 二叉树的遍历",
        capability_id="section.5.3",
        method="preorder_iterative",
        description="访问根后先压右孩子、再压左孩子，利用栈后进先出。",
        misconceptions=(
            {"id": "preorder_iterative.push_left_first", "claim": "先压左孩子再压右孩子"},
            {"id": "preorder_iterative.pop_without_visit", "claim": "出栈后没有立即访问"},
            {"id": "preorder_iterative.empty_stack", "claim": "空栈时继续出栈或漏掉右子树"},
        ),
    ),
    MicroTopic(
        id="inorder_iterative.stack",
        label="中序非递归左链入栈",
        section_code="5.3",
        section_name="5.3 二叉树的遍历",
        capability_id="section.5.3",
        method="inorder_iterative",
        description="沿左链一路入栈，出栈访问后转向右子树。",
        misconceptions=(
            {"id": "inorder_iterative.partial_left", "claim": "没有沿左链一路入栈"},
            {"id": "inorder_iterative.no_right", "claim": "出栈访问后没有转向右子树"},
            {"id": "inorder_iterative.repush", "claim": "右子树处理时重复压入已访问节点"},
        ),
    ),
    MicroTopic(
        id="postorder_iterative.flag",
        label="后序非递归访问标记",
        section_code="5.3",
        section_name="5.3 二叉树的遍历",
        capability_id="section.5.3",
        method="postorder_iterative",
        description="用 last 或访问标记判断右子树是否处理完，再访问根。",
        misconceptions=(
            {"id": "postorder_iterative.no_last", "claim": "没有记录 last，右子树重复处理"},
            {"id": "postorder_iterative.root_early", "claim": "左子树处理完就访问根"},
            {"id": "postorder_iterative.lost_right", "claim": "右子树没有入栈或整段丢失"},
        ),
    ),
    MicroTopic(
        id="threaded_inorder.successor",
        label="中序线索化后继",
        section_code="5.4",
        section_name="5.4 线索二叉树",
        capability_id="section.5.4",
        method="threaded_inorder",
        description="右指针为空时指向后继，否则后继是右子树最左节点。",
        misconceptions=(
            {"id": "threaded_inorder.right_child", "claim": "把右孩子直接当成中序后继"},
            {"id": "threaded_inorder.null_successor", "claim": "右孩子为空时仍返回空，没有使用线索"},
            {"id": "threaded_inorder.head", "claim": "带头结点时把第一个节点或头结点混用"},
        ),
    ),
    MicroTopic(
        id="floyd_each.matrix",
        label="Floyd 逐轮矩阵单元",
        section_code="6.5",
        section_name="6.5 最短路径",
        capability_id="section.6.5",
        method="floyd_each",
        description="第 k 轮允许经过 k，比较直达与绕行后更新矩阵单元。",
        misconceptions=(
            {"id": "floyd_each.skip_update", "claim": "漏掉某轮的矩阵更新"},
            {"id": "floyd_each.transpose", "claim": "行列写反"},
            {"id": "floyd_each.infinity", "claim": "把不可达当成 0 参与比较"},
        ),
    ),
    MicroTopic(
        id="bracket_match.stack",
        label="括号匹配栈",
        section_code="3.2",
        section_name="3.2 栈的应用",
        capability_id="section.3.2",
        method="bracket_match",
        description="左括号入栈，右括号与栈顶同类型左括号匹配后出栈。",
        misconceptions=(
            {"id": "bracket_match.pop_empty", "claim": "栈空时仍弹出"},
            {"id": "bracket_match.wrong_type", "claim": "不检查括号类型就匹配"},
            {"id": "bracket_match.left_over", "claim": "扫描结束后没有检查栈是否为空"},
        ),
    ),
    MicroTopic(
        id="expression_eval.stack",
        label="后缀表达式求值栈",
        section_code="3.2",
        section_name="3.2 栈的应用",
        capability_id="section.3.2",
        method="expression_eval",
        description="遇数字入栈，遇运算符先弹右操作数再弹左操作数。",
        misconceptions=(
            {"id": "expression_eval.operand_order", "claim": "运算符操作数左右顺序反了"},
            {"id": "expression_eval.prefix_mix", "claim": "把后缀当成前缀读"},
            {"id": "expression_eval.leftover", "claim": "结束时栈里还有多个值"},
        ),
    ),
    MicroTopic(
        id="number_base_out.remainder",
        label="十进制转其他进制",
        section_code="3.2",
        section_name="3.2 栈的应用",
        capability_id="section.3.2",
        method="number_base_out",
        description="除基取余，最后把余数倒序读出。",
        misconceptions=(
            {"id": "number_base_out.forward", "claim": "余数正序拼接"},
            {"id": "number_base_out.wrong_base", "claim": "除基时用了错误基数"},
            {"id": "number_base_out.missing_zero", "claim": "商为 0 时漏掉最后一位或前导零"},
        ),
    ),
    MicroTopic(
        id="number_base_in.weight",
        label="其他进制转十进制",
        section_code="3.2",
        section_name="3.2 栈的应用",
        capability_id="section.3.2",
        method="number_base_in",
        description="按位权展开：最高位权为 n−1，逐位乘基数幂后求和。",
        misconceptions=(
            {"id": "number_base_in.forward_weight", "claim": "位权方向写反"},
            {"id": "number_base_in.wrong_base", "claim": "用了错误的基数计算幂"},
            {"id": "number_base_in.accumulate", "claim": "累计求和时漏位或重复"},
        ),
    ),
    MicroTopic(
        id="sparse_triple.entry",
        label="稀疏矩阵三元组",
        section_code="4.2",
        section_name="4.2 数组与特殊矩阵的压缩存储",
        capability_id="section.4.2",
        method="sparse_triple",
        description="只存非零元素的行、列、值，按行优先排列。",
        misconceptions=(
            {"id": "sparse_triple.row_major", "claim": "没有按行优先顺序记录"},
            {"id": "sparse_triple.zero_stored", "claim": "把零元素也存进三元组"},
            {"id": "sparse_triple.row_col_swap", "claim": "行列写反"},
        ),
    ),
    MicroTopic(
        id="sparse_cross.links",
        label="稀疏矩阵十字链表",
        section_code="4.2",
        section_name="4.2 数组与特殊矩阵的压缩存储",
        capability_id="section.4.2",
        method="sparse_cross",
        description="每个非零元素同时挂到所在行链表和列链表。",
        misconceptions=(
            {"id": "sparse_cross.one_direction", "claim": "只挂行链表或只挂列链表"},
            {"id": "sparse_cross.wrong_row", "claim": "行号或列号挂错"},
            {"id": "sparse_cross.order", "claim": "同一链表内没有按列/行递增"},
        ),
    ),
    MicroTopic(
        id="multiway_merge.source",
        label="多路归并取最小队首",
        section_code="8.5",
        section_name="8.5 归并排序",
        capability_id="section.8.5",
        method="multiway_merge",
        description="每步比较所有非空路的队首，取全局最小。",
        misconceptions=(
            {"id": "multiway_merge.first_list", "claim": "只按第一路取"},
            {"id": "multiway_merge.skip_empty", "claim": "没有跳过空路"},
            {"id": "multiway_merge.order", "claim": "输出没有保持非降序"},
        ),
    ),
    MicroTopic(
        id="replacement_selection.run",
        label="置换—选择生成归并段",
        section_code="8.7",
        section_name="8.7 外部排序",
        capability_id="section.8.7",
        method="replacement_selection",
        description="输出不小于段尾的元素留在当前段，否则进入下一段。",
        misconceptions=(
            {"id": "replacement_selection.small_output", "claim": "把小于段尾的值留在当前段"},
            {"id": "replacement_selection.no_pending", "claim": "没有把不满足阈值的元素挂起"},
            {"id": "replacement_selection.run_count", "claim": "归并段数量或平均长度算错"},
        ),
    ),
    MicroTopic(
        id="loser_tree.compare",
        label="败者树冠军与比较次数",
        section_code="8.7",
        section_name="8.7 外部排序",
        capability_id="section.8.7",
        method="loser_tree",
        description="内部结点存败者，冠军在根；更新叶子只需重走一条路径。",
        misconceptions=(
            {"id": "loser_tree.winner_loser", "claim": "把败者记成冠军"},
            {"id": "loser_tree.full_rebuild", "claim": "更新时整树重建，比较次数偏多"},
            {"id": "loser_tree.leaf_index", "claim": "更新了错误的叶子"},
        ),
    ),
    MicroTopic(
        id="huffman_decode.code",
        label="哈夫曼解码码表匹配",
        section_code="5.6",
        section_name="5.6 哈夫曼树与哈夫曼编码",
        capability_id="tree.huffman_wpl",
        method="huffman_decode",
        description="从左到右逐位读，命中前缀码字就输出字符并清空当前码串。",
        misconceptions=(
            {"id": "huffman_decode.greedy_too_long", "claim": "没有及时在第一个完整码字处截断"},
            {"id": "huffman_decode.branch_swapped", "claim": "左右分支 0/1 与编码时相反"},
            {"id": "huffman_decode.tail", "claim": "末尾残余码字没有处理"},
        ),
    ),
    MicroTopic(
        id="tree.forest.traversal.order",
        label="一般树与森林遍历",
        section_code="5.5",
        section_name="5.5 树、森林与二叉树的转换",
        capability_id="tree.forest.traversal",
        method="tree.forest.traversal",
        description="先访问根，再按从左到右依次遍历每个孩子；森林逐棵树处理。",
        misconceptions=(
            {"id": "tree.forest.traversal.child_order", "claim": "没有按从左到右的孩子顺序"},
            {"id": "tree.forest.traversal.skip_leaf", "claim": "漏掉叶子孩子"},
            {"id": "tree.forest.traversal.forest_root", "claim": "森林遍历时漏掉后一棵树的根"},
        ),
    ),
    MicroTopic(
        id="graph.bfs.unweighted_shortest_path.layer",
        label="BFS 无权最短路分层",
        section_code="6.5",
        section_name="6.5 最短路径",
        capability_id="graph.bfs.unweighted_shortest_path",
        method="graph.bfs.unweighted_shortest_path",
        description="起点距离 0，邻点距离为当前顶点加一；入队即标记。",
        misconceptions=(
            {"id": "graph.bfs.unweighted_shortest_path.skip_layer", "claim": "距离跳过一层"},
            {"id": "graph.bfs.unweighted_shortest_path.count_dequeue", "claim": "按出队次数累加距离"},
            {"id": "graph.bfs.unweighted_shortest_path.revisit", "claim": "没有在入队时标记，重复更新距离"},
        ),
    ),
    MicroTopic(
        id="bfs.front",
        label="BFS 下一次出队",
        section_code="6.3",
        section_name="6.3 图的遍历",
        capability_id="section.6.3",
        method="bfs",
        description="BFS 下一次出队的是当前队首，而不是最近入队的节点。",
        misconceptions=(
            {"id": "bfs.front_confusion", "claim": "把队尾或最近入队节点当成了队首"},
            {"id": "bfs.skip_front", "claim": "跳过当前队首，直接处理下一个未访问节点"},
        ),
    ),
    MicroTopic(
        id="bfs.order",
        label="BFS 邻接处理顺序",
        section_code="6.3",
        section_name="6.3 图的遍历",
        capability_id="section.6.3",
        method="bfs",
        description="按题面声明的邻接顺序处理邻点，并在入队时立即标记。",
        misconceptions=(
            {"id": "bfs.ignores_neighbor_order", "claim": "没有按题面给定的邻接顺序处理邻点"},
            {"id": "bfs.order_marks_late", "claim": "把入队标记推迟，导致访问顺序变化"},
        ),
    ),
    MicroTopic(
        id="queue.full",
        label="循环队列判满",
        section_code="3.3",
        section_name="3.3 循环队列",
        capability_id="queue.circular_counter",
        method="circular_queue",
        description="队满时入队失败，不能更新 rear 和 count。",
        misconceptions=(
            {"id": "queue.updates_when_full", "claim": "队满时仍按入队成功更新 rear 和 count"},
            {"id": "queue.full_rear_only", "claim": "只移动 rear，没有同步 count"},
        ),
    ),
    MicroTopic(
        id="queue.empty",
        label="循环队列判空",
        section_code="3.3",
        section_name="3.3 循环队列",
        capability_id="queue.circular_counter",
        method="circular_queue",
        description="队空时出队失败，不能移动 front 和 count。",
        misconceptions=(
            {"id": "queue.updates_when_empty", "claim": "队空时仍按出队成功移动 front 和 count"},
            {"id": "queue.empty_front_only", "claim": "只移动 front，没有同步 count"},
        ),
    ),
    MicroTopic(
        id="queue.state_update",
        label="循环队列成功操作后的状态更新",
        section_code="3.3",
        section_name="3.3 循环队列",
        capability_id="queue.circular_counter",
        method="circular_queue",
        description="成功入队/出队后 front、rear、count 都要同步更新，rear 回绕取模。",
        misconceptions=(
            {"id": "queue.front_not_updated", "claim": "成功出队后 front 没有移动"},
            {"id": "queue.count_not_updated", "claim": "成功操作后 count 没有更新"},
            {"id": "queue.rear_not_wrapped", "claim": "成功入队后 rear 没有按容量取模"},
        ),
    ),
)

MICRO_TOPIC_BY_ID = {item.id: item for item in MICRO_TOPICS}


def public_micro_topics() -> list[dict]:
    return [item.public() for item in MICRO_TOPICS]


def micro_topics_for(section_name: str, method: str = "") -> list[MicroTopic]:
    return [
        item for item in MICRO_TOPICS
        if item.section_name == section_name and (not method or item.method == method)
    ]


def misconceptions_for(section_code: str, method: str = "") -> list[dict[str, str]]:
    for item in MICRO_TOPICS:
        if item.section_code == section_code and (not method or item.method == method):
            return list(item.misconceptions)
    return []
