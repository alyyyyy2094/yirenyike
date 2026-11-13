"""全章节通用学习任务的能力描述注册表。

这里登记“知识点/小节 + 可观察动作 + 方法限制 + 练习筛选 + 验证规则”；
它不是固定 TOPICS，不直接创建任务、不写资源、不调用模型。新增能力必须走审核，
不能按名字临时猜测，也不能为单个样例手写题包。

2026-11-08 扩展：八章 47 个小节各一条 `section.<code>` 能力；3.3/5.6/7.2
继续复用既有三条专业规则，其余 44 个小节使用 `section.<code>.v1` 规则族。
旧 `binary_tree.inorder`/`stack.lifo` 仍由旧 TOPICS 路径处理，不走本注册表。
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Capability:
    """一条可复用的能力描述；规则族通过 verification_rule 接入。"""

    capability_id: str
    version: str
    node_names: tuple[str, ...]
    section_names: tuple[str, ...]
    action: str
    method: str
    action_keywords: tuple[str, ...]
    method_keywords: tuple[str, ...]
    wrong_action_keywords: tuple[str, ...] = ()
    near_miss_keywords: tuple[str, ...] = ()
    practice_node_names: tuple[str, ...] = ()
    practice_keywords: tuple[str, ...] = ()
    practice_exclude_keywords: tuple[str, ...] = ()
    verification_rule: str | None = None
    method_required: bool = False
    reviewed: bool = True


CORE_CAPABILITIES: tuple[Capability, ...] = (
    Capability(
        capability_id="queue.circular_counter",
        version="v1",
        node_names=("循环队列",),
        section_names=("3.3 队列的定义与实现",),
        action="推演入队/出队后的计数、队头与队尾",
        method="用 count/size 记录元素个数的计数器方案",
        action_keywords=("入队", "出队", "计数", "队头", "队尾", "元素个数", "推演", "状态"),
        method_keywords=("计数器", "count", "size", "记录元素个数", "单独计数"),
        wrong_action_keywords=("顺序队列", "链队列", "优先队列"),
        near_miss_keywords=("留空一格", "牺牲一个", "牺牲单元", "假溢出", "假上溢", "队满条件"),
        practice_node_names=("循环队列",),
        practice_keywords=("元素个数", "计数器", "count", "size"),
        practice_exclude_keywords=("牺牲一个", "牺牲单元", "留空一格", "假溢出", "假上溢", "队满条件"),
        verification_rule="queue.circular_counter.v1",
        method_required=True,
    ),
    Capability(
        capability_id="tree.huffman_wpl",
        version="v1",
        node_names=("哈夫曼树",),
        section_names=("5.6 哈夫曼树与哈夫曼编码",),
        action="计算哈夫曼树的带权路径长度 WPL",
        method="按哈夫曼合并过程复算 WPL",
        action_keywords=("WPL", "带权路径长度", "加权路径长度", "权值"),
        method_keywords=("哈夫曼算法", "合并"),
        wrong_action_keywords=("哈夫曼编码", "前缀码", "总结点数"),
        near_miss_keywords=("哈夫曼编码", "前缀码", "总结点数"),
        practice_node_names=("哈夫曼树",),
        practice_keywords=("WPL", "带权路径长度", "加权路径长度"),
        practice_exclude_keywords=("总结点数",),
        verification_rule="tree.huffman_wpl.v1",
        method_required=False,
    ),
    Capability(
        capability_id="search.binary_exit",
        version="v1",
        node_names=("折半查找",),
        section_names=("7.2 线性表上的查找",),
        action="判断折半查找失败时 low/high 的退出边界",
        method="闭区间 low<=high 循环，退出时 low>high",
        action_keywords=("失败", "退出", "边界", "low", "high", "查找不到", "不存在"),
        method_keywords=("闭区间", "low<=high", "low <= high", "二分"),
        wrong_action_keywords=("插入排序", "折半插入", "成功", "平均查找长度"),
        near_miss_keywords=("顺序查找", "成功", "平均查找长度", "折半插入", "插入排序"),
        practice_node_names=("折半查找",),
        practice_keywords=("失败", "退出", "边界", "low", "high", "查找不到", "不存在"),
        practice_exclude_keywords=("成功", "平均查找长度", "插入排序", "折半插入"),
        verification_rule="search.binary_exit.v1",
        method_required=False,
    ),
)


@dataclass(frozen=True)
class _SectionSpec:
    code: str
    title: str
    aliases: tuple[str, ...]
    practice_nodes: tuple[str, ...]
    action: str
    method: str
    near_miss_keywords: tuple[str, ...] = ()
    goal_aliases: tuple[str, ...] = ()


_SECTION_SPECS: tuple[_SectionSpec, ...] = (
    _SectionSpec("1.1", "数据结构的基本概念", ("数据", "数据元素", "数据项"),
                 ("数据", "数据元素", "数据项", "逻辑结构"),
                 "辨析数据、数据元素、数据项与数据结构的概念", "按数据结构基本定义判断"),
    _SectionSpec("1.2", "逻辑结构与存储结构", ("存储结构", "树形结构", "线性结构", "图形结构"),
                 ("图形结构", "存储结构", "树形结构", "线性结构", "逻辑结构"),
                 "区分逻辑结构与存储结构", "按逻辑关系与计算机表示判断"),
    _SectionSpec("1.3", "算法及其特性", ("算法", "有穷性", "确定性", "可行性", "健壮性"),
                 ("健壮性", "可行性", "有穷性", "确定性", "算法"),
                 "判断算法应满足的基本特性", "按有穷性、确定性、可行性、输入、输出判断"),
    _SectionSpec("1.4", "时间复杂度", ("时间复杂度", "渐近时间复杂度", "最坏时间复杂度",
                                      "最好时间复杂度", "平均时间复杂度"),
                 ("平均时间复杂度", "时间复杂度", "最坏时间复杂度", "最好时间复杂度", "渐近时间复杂度"),
                 "分析代码段的时间复杂度", "只保留最高阶项并忽略常数因子",
                 ("空间复杂度",)),
    _SectionSpec("1.5", "空间复杂度", ("空间复杂度", "原地工作", "递归调用栈"),
                 ("原地工作", "快速排序", "深度优先搜索", "空间复杂度", "递归调用栈"),
                 "分析代码段的额外空间复杂度", "只统计辅助空间，不计输入本身",
                 ("时间复杂度",)),
    _SectionSpec("2.1", "线性表的定义与基本运算", (),
                 ("删除", "按值查找", "插入", "线性表", "链表", "顺序表"),
                 "推演线性表插入/删除后的元素序列", "位置从 1 开始，插入后移、删除前移"),
    _SectionSpec("2.2", "顺序表", ("顺序表插入运算", "顺序表删除运算", "顺序表按值查找"),
                 ("随机存取", "顺序表", "顺序表删除运算", "顺序表按值查找", "顺序表插入运算"),
                 "计算顺序表插入/删除的元素移动次数", "插入移动 n-i+1 个，删除移动 n-i 个"),
    _SectionSpec("2.3", "单链表", ("单链表插入删除运算", "头插法建表", "尾插法建表"),
                 ("单链表", "单链表插入删除运算", "头插法建表", "头结点", "尾插法建表"),
                 "推演单链表头插/尾插后的结点顺序", "头插逆序、尾插保序"),
    _SectionSpec("2.4", "双链表", ("双链表插入", "双链表删除"),
                 ("双链表", "双链表删除", "双链表插入"),
                 "推演双链表插入/删除后的结点顺序", "同时维护前驱与后继指针"),
    _SectionSpec("2.5", "循环链表", ("循环单链表", "循环双链表", "尾指针"),
                 ("尾指针", "循环单链表", "循环双链表"),
                 "判断循环链表中结点的前驱/后继", "首尾相连，没有 NULL 结尾"),
    _SectionSpec("2.6", "静态链表", ("静态链表", "游标"),
                 ("游标", "静态链表"),
                 "按 next 下标推演静态链表的遍历顺序", "用数组下标代替指针，-1 表示结束"),
    _SectionSpec("2.7", "顺序表与链表的比较", ("存储密度", "顺序存取"),
                 ("存储密度", "链表", "随机存取", "顺序存取", "顺序表"),
                 "比较顺序表与链表的存取、插入和存储开销", "从随机存取、移动次数和存储密度判断"),
    _SectionSpec("2.8", "线性表的应用：有序表合并", ("有序表合并",),
                 ("归并排序", "有序表合并", "线性表"),
                 "推演两个有序表的归并结果与比较次数", "每次取两表当前较小者，最后接剩余部分"),
    _SectionSpec("3.1", "栈的定义与实现", ("顺序栈", "链栈", "共享栈"),
                 ("共享栈", "后进先出", "栈", "链栈", "顺序栈"),
                 "推演顺序栈入栈/出栈后的栈内容", "后进先出，只在栈顶操作",
                 ("先进先出",)),
    _SectionSpec("3.2", "栈的应用", ("中缀转后缀", "括号匹配", "数制转换", "表达式求值"),
                 ("中缀转后缀", "括号匹配", "数制转换", "表达式求值", "递归"),
                 "把中缀表达式转换为后缀表达式", "按运算符优先级和括号出栈"),
    _SectionSpec("3.4", "栈与队列的比较", ("先进先出",),
                 ("先进先出", "后进先出", "栈", "队列"),
                 "比较栈与队列的存取规则和应用", "栈后进先出，队列先进先出",
                 ("后进先出",)),
    _SectionSpec("3.5", "队列与栈的综合应用", ("递归与非递归转换",),
                 ("广度优先搜索", "栈", "深度优先搜索", "递归与非递归转换", "队列"),
                 "用队列/栈推演图或树的访问顺序", "BFS 用队列，DFS 用栈/递归"),
    _SectionSpec("4.1", "串", ("KMP算法", "子串", "模式匹配"),
                 ("KMP算法", "串", "串的存储结构", "子串", "模式匹配"),
                 "计算模式串的 next 数组", "next[j] 为最长相等前后缀长度加 1"),
    _SectionSpec("4.2", "数组与特殊矩阵的压缩存储", ("对称矩阵", "稀疏矩阵", "三元组表"),
                 ("三元组表", "十字链表", "对称矩阵", "数组", "稀疏矩阵"),
                 "计算压缩存储中的下标映射", "按行优先先数完前 i 行，再数本行前面的元素"),
    _SectionSpec("4.3", "广义表", ("原子", "取表头", "取表尾", "子表"),
                 ("原子", "取表头", "取表尾", "头尾链表表示法", "子表", "广义表"),
                 "计算广义表的深度和长度", "深度看括号嵌套，长度只看最外层元素"),
    _SectionSpec("5.1", "树的定义与基本术语", ("树的性质", "森林", "空树"),
                 ("树", "树的性质", "树的深度", "根结点", "森林", "空树", "结点的度"),
                 "计算树的叶结点数、度或高度", "叶结点无孩子，度取最大结点度，高度取最大层数"),
    _SectionSpec("5.2", "二叉树的定义、性质与存储", ("二叉链表", "完全二叉树", "满二叉树"),
                 ("二叉树", "二叉链表", "完全二叉树", "满二叉树", "顺序存储"),
                 "应用二叉树性质计算结点数、高度或编号", "n0=n2+1；第 i 层最多 2^(i-1)；孩子 2i/2i+1"),
    _SectionSpec("5.3", "二叉树的遍历", ("先序遍历", "后序遍历", "层次遍历", "中序遍历"),
                 ("中序遍历", "二叉树遍历", "先序遍历", "后序遍历", "层次遍历"),
                 "推演二叉树的先序/中序/后序遍历序列", "先序根左右，中序左根右，后序左右根",
                 goal_aliases=("树的遍历", "树遍历", "二叉树遍历")),
    _SectionSpec("5.4", "线索二叉树", ("中序线索二叉树", "线索"),
                 ("中序线索二叉树", "线索", "线索二叉树"),
                 "计算二叉树空指针域或线索条数", "n 个结点有 n+1 个空指针域"),
    _SectionSpec("5.5", "树、森林与二叉树的转换", ("双亲表示法", "孩子兄弟表示法", "孩子表示法",
                                                   "树转换为二叉树", "森林转换为二叉树"),
                 ("双亲表示法", "孩子兄弟表示法", "孩子表示法", "树转换为二叉树", "森林转换为二叉树"),
                 "判断左孩子右兄弟表示中的孩子/兄弟关系", "左孩子=第一个孩子，右孩子=下一个兄弟"),
    _SectionSpec("5.7", "并查集", ("按秩合并", "路径压缩"),
                 ("Kruskal算法", "并查集", "按秩合并", "路径压缩"),
                 "模拟 union/find 后的集合根或集合个数", "union 合并不同集合，find 沿父指针找根"),
    _SectionSpec("6.1", "图的定义与基本术语", ("完全图", "无向图", "有向图", "生成树", "连通图", "度"),
                 ("图", "完全图", "度", "无向图", "有向图", "生成树", "连通图"),
                 "计算图的度数、边数或连通性", "无向图度数和等于边数的 2 倍"),
    _SectionSpec("6.2", "图的存储结构", ("邻接矩阵", "邻接表", "逆邻接表", "邻接多重表"),
                 ("十字链表", "逆邻接表", "邻接多重表", "邻接矩阵", "邻接表"),
                 "计算邻接矩阵/邻接表的空间与表结点数", "邻接矩阵 O(n^2)，无向图非零元 2E"),
    _SectionSpec("6.3", "图的遍历", ("图的遍历", "访问标记数组", "DFS生成树"),
                 ("DFS生成树", "图的遍历", "广度优先搜索", "深度优先搜索", "访问标记数组"),
                 "推演 BFS/DFS 的顶点访问序列", "BFS 用队列逐层，DFS 用栈/递归深入"),
    _SectionSpec("6.4", "最小生成树", ("最小生成树", "Prim算法", "切分定理"),
                 ("Kruskal算法", "Prim算法", "切分定理", "并查集", "最小生成树"),
                 "计算最小生成树的权值和", "每次选最小且不成回路的边，直到 n-1 条",
                 ("最短路径",)),
    _SectionSpec("6.5", "最短路径", ("Dijkstra算法", "Floyd算法", "松弛操作", "贪心策略", "BFS"),
                 ("BFS", "Dijkstra算法", "Floyd算法", "松弛操作", "贪心策略"),
                 "计算单源最短路径长度", "每次选当前距离最小的未访问顶点并松弛邻边",
                 ("最小生成树",)),
    _SectionSpec("6.6", "拓扑排序与关键路径", ("AOE网", "AOV网", "关键活动", "关键路径"),
                 ("AOE网", "AOV网", "关键活动", "关键路径", "拓扑排序"),
                 "判断合法拓扑序列或关键路径长度", "拓扑序列中每条边从前指向后"),
    _SectionSpec("7.1", "查找的基本概念", ("平均查找长度", "查找表", "静态查找表", "动态查找表"),
                 ("关键字", "动态查找表", "平均查找长度", "查找", "查找表", "静态查找表"),
                 "计算顺序查找的平均查找长度", "成功 ASL=(n+1)/2，失败 ASL=n"),
    _SectionSpec("7.3", "树形结构的查找", ("B树", "平衡二叉树", "红黑树"),
                 ("B+树", "B树", "二叉排序树", "平衡二叉树", "红黑树"),
                 "计算二叉排序树的查找比较次数", "左小右大，比较次数等于查找路径结点数"),
    _SectionSpec("7.4", "哈希表", ("开放定址法", "散列函数", "链地址法", "除留余数法"),
                 ("冲突", "哈希表", "开放定址法", "散列函数", "链地址法", "除留余数法"),
                 "计算哈希表线性探测的冲突次数或存储下标", "H(key)=key mod m，冲突后线性探测"),
    _SectionSpec("7.5", "查找结构小结", ("AVL树", "有序数组"),
                 ("AVL树", "B+树", "二叉排序树", "哈希表", "有序数组"),
                 "比较有序数组、二叉排序树、AVL、B+树和哈希表的适用场景",
                 "从查找复杂度、范围查询、插入删除和冲突判断"),
    _SectionSpec("8.1", "排序的基本概念", ("内部排序", "稳定排序"),
                 ("内部排序", "外部排序", "排序", "稳定排序"),
                 "判断排序算法的稳定性与复杂度", "稳定排序保持相等元素相对次序"),
    _SectionSpec("8.2", "插入排序", ("希尔排序", "折半插入排序", "直接插入排序"),
                 ("哨兵", "希尔排序", "折半插入排序", "折半查找", "直接插入排序"),
                 "推演直接插入排序某趟后的序列", "每趟把当前元素插入前面已排序部分"),
    _SectionSpec("8.3", "交换排序", ("冒泡排序", "分治", "划分", "枢轴"),
                 ("冒泡排序", "分治", "划分", "快速排序", "枢轴"),
                 "推演冒泡排序一趟或快速排序划分结果", "相邻逆序交换，或按枢轴划分"),
    _SectionSpec("8.4", "选择排序", ("优先队列", "大顶堆", "简单选择排序"),
                 ("优先队列", "堆", "堆排序", "大顶堆", "简单选择排序"),
                 "推演简单选择排序一趟后的序列", "每趟选最小元素放到未排序区首位"),
    _SectionSpec("8.5", "归并排序", ("二路归并",),
                 ("二路归并", "多路归并", "归并排序", "败者树"),
                 "推演归并排序合并两个有序段的结果", "每次取两段当前较小者，最后接剩余部分"),
    _SectionSpec("8.6", "基数排序", ("分配—收集", "最低位优先法"),
                 ("分配—收集", "基数排序", "最低位优先法"),
                 "推演基数排序第一趟分配—收集后的序列", "先按个位稳定分配到 0～9 号桶再收集"),
    _SectionSpec("8.7", "外部排序", ("最佳归并树", "置换—选择排序"),
                 ("外部排序", "多路归并", "最佳归并树", "置换—选择排序", "败者树"),
                 "计算初始归并段个数或归并趟数", "初始段数=⌈N/M⌉，归并趟数=⌈log_k(段数)⌉"),
    _SectionSpec("8.8", "排序算法总结与选型", (),
                 ("基数排序", "堆排序", "归并排序", "快速排序", "直接插入排序"),
                 "根据稳定性、复杂度和空间约束选择排序算法",
                 "从稳定性、时间复杂度、额外空间和数据类型四个维度选型"),
)


def _section_capability(spec: _SectionSpec) -> Capability:
    section_name = f"{spec.code} {spec.title}"
    node_names = (section_name, spec.title) + tuple(
        item for item in spec.aliases if item not in {section_name, spec.title}
    )
    return Capability(
        capability_id=f"section.{spec.code}",
        version="v1",
        node_names=node_names,
        section_names=(section_name,),
        action=spec.action,
        method=spec.method,
        action_keywords=(spec.title, *spec.aliases),
        method_keywords=(),
        wrong_action_keywords=(),
        near_miss_keywords=spec.near_miss_keywords,
        practice_node_names=(*spec.practice_nodes, section_name),
        practice_keywords=(),
        practice_exclude_keywords=(),
        verification_rule=f"section.{spec.code}.v1",
        method_required=False,
        reviewed=True,
    )


SECTION_CAPABILITIES: tuple[Capability, ...] = tuple(_section_capability(spec) for spec in _SECTION_SPECS)
CAPABILITIES: tuple[Capability, ...] = CORE_CAPABILITIES + SECTION_CAPABILITIES
CAPABILITY_BY_ID = {item.capability_id: item for item in CAPABILITIES}
CAPABILITY_BY_NODE = {name: item for item in CAPABILITIES for name in item.node_names}
CAPABILITY_BY_SECTION = {name: item for item in CAPABILITIES for name in item.section_names}
# 只识别学生原话中的小节别称，不用来关联图节点、习题或持久来源。
SECTION_GOAL_ALIASES = {f"{spec.code} {spec.title}": spec.goal_aliases for spec in _SECTION_SPECS if spec.goal_aliases}


def capability_for_node(node_name: str | None) -> Capability | None:
    """按图谱节点名取能力；同名只允许一条审核描述。"""
    if not node_name:
        return None
    return CAPABILITY_BY_NODE.get(node_name)


def capability_for_id(capability_id: str | None) -> Capability | None:
    if not capability_id:
        return None
    return CAPABILITY_BY_ID.get(capability_id)


def capability_for_section(section_name: str | None) -> Capability | None:
    """按小节标题回退取能力；只用于已唯一确定小节的目标。"""
    if not section_name:
        return None
    return CAPABILITY_BY_SECTION.get(section_name)


def descriptors_for_text(text: str) -> list[Capability]:
    """按节点名在文本中出现的位置召回能力；只做确定性匹配，不问模型。

    取“最长命中名”优先：例如“图的最短路径算法”同时包含 1.3 的“算法”和
    6.5 的“最短路径”，应落到更具体的 6.5，而不是判成多目标歧义。
    多个能力命中同一最长名称时才保留为歧义，交学生确认。
    """
    lowered = (text or "").lower()
    best_length = 0
    result: list[Capability] = []
    seen: set[str] = set()
    for item in CAPABILITIES:
        for name in item.node_names:
            if not name or name.lower() not in lowered:
                continue
            length = len(name)
            if length > best_length:
                best_length = length
                result = [item]
                seen = {item.capability_id}
            elif length == best_length and item.capability_id not in seen:
                result.append(item)
                seen.add(item.capability_id)
    return result


def practice_match(text: str | None, capability: Capability | None) -> bool:
    """题目文本是否符合该能力的练习口径；近邻方法优先排除。"""
    if not text:
        return False
    lowered = text.lower()
    if capability is not None:
        if any(word.lower() in lowered for word in capability.practice_exclude_keywords):
            return False
        if capability.practice_keywords:
            return any(word.lower() in lowered for word in capability.practice_keywords)
    return True
