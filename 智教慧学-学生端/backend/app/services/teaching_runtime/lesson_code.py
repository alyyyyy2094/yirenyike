"""教学视图引用的已审核伪代码模板；不执行模型生成代码。"""
from __future__ import annotations

CODE_VERSION = "2026-12-14"

_TEMPLATES: dict[str, dict] = {
    "quick_partition.pit": {
        "label": "挖坑法一趟划分",
        "lines": (
            "pivot = A[low]              # 保存枢轴，low 处成为空位",
            "while low < high:",
            "    while low < high and A[high] >= pivot: high -= 1",
            "    A[low] = A[high]        # 右端小值填入左坑",
            "    while low < high and A[low] <= pivot: low += 1",
            "    A[high] = A[low]        # 左端大值填入右坑",
            "A[low] = pivot              # 枢轴归位",
        ),
    },
    "quick_partition.swap": {
        "label": "交换法一趟划分",
        "lines": (
            "pivot = A[low]              # 左端枢轴",
            "while low < high:",
            "    while low < high and A[high] >= pivot: high -= 1",
            "    while low < high and A[low] <= pivot: low += 1",
            "    if low < high: swap(A[low], A[high])",
            "swap(A[0], A[low])          # 枢轴归位",
        ),
    },
    "quick_partition.lomuto": {
        "label": "Lomuto 一趟划分",
        "lines": (
            "pivot = A[high]             # 右端枢轴",
            "i = low",
            "for j in range(low, high):",
            "    if A[j] <= pivot:",
            "        swap(A[i], A[j]); i += 1",
            "swap(A[i], A[high])         # 枢轴归位",
        ),
    },
    "quick_sort.pit": {
        "label": "完整快速排序（挖坑法）",
        "lines": (
            "def quick_sort(A, low, high):",
            "    if low >= high: return",
            "    pivot = A[low]",
            "    # 一趟挖坑划分，得到枢轴位置 p",
            "    quick_sort(A, low, p - 1)",
            "    quick_sort(A, p + 1, high)",
        ),
    },
    "bfs": {
        "label": "广度优先遍历",
        "lines": (
            "queue = [start]; visited = {start}",
            "while queue:",
            "    u = queue.pop(0)",
            "    visit(u)",
            "    for v in neighbors(u):",
            "        if v not in visited:",
            "            visited.add(v); queue.append(v)",
        ),
    },
    "dfs": {
        "label": "深度优先遍历",
        "lines": (
            "def dfs(u, path):",
            "    if u in visited: return",
            "    visited.add(u); visit(u)",
            "    for v in neighbors(u):",
            "        dfs(v, path + [u])",
        ),
    },
    "dijkstra": {
        "label": "Dijkstra 单源最短路",
        "lines": (
            "dist[start] = 0; prev = {}",
            "while 未确定顶点非空:",
            "    u = 距离最小的未确定顶点",
            "    标记 u 已确定",
            "    for (v, w) in neighbors(u):",
            "        if dist[u] + w < dist[v]:",
            "            dist[v] = dist[u] + w; prev[v] = u",
            "按 prev 回溯得到最短路径",
        ),
    },
    "binary_search": {
        "label": "折半查找",
        "lines": (
            "low, high = 0, len(A) - 1",
            "while low <= high:",
            "    mid = (low + high) // 2",
            "    if A[mid] == target: return mid",
            "    if A[mid] < target: low = mid + 1",
            "    else: high = mid - 1",
            "return -1",
        ),
    },
    "stack": {
        "label": "栈",
        "lines": (
            "stack = []",
            "push(x): stack.append(x)",
            "top = stack[-1]",
            "pop(): if stack: stack.pop()",
        ),
    },
    "queue": {
        "label": "普通队列",
        "lines": (
            "queue = []",
            "enqueue(x): queue.append(x)",
            "dequeue(): if queue: return queue.pop(0)",
        ),
    },
    "circular_queue": {
        "label": "循环队列",
        "lines": (
            "slots = [None] * capacity; front = rear = count = 0",
            "if count == capacity: 队满",
            "slots[rear] = x; rear = (rear + 1) % capacity; count += 1",
            "if count == 0: 队空",
            "front = (front + 1) % capacity; count -= 1",
        ),
    },
    "linked_list": {
        "label": "单链表遍历",
        "lines": (
            "p = head",
            "while p != NULL:",
            "    visit(p.value)",
            "    p = p.next",
        ),
    },
    "tree_inorder": {
        "label": "中序遍历",
        "lines": (
            "def inorder(node):",
            "    if node is None: return",
            "    inorder(node.left)",
            "    visit(node)",
            "    inorder(node.right)",
        ),
    },
    "tree_traversal": {
        "label": "二叉树遍历对照",
        "lines": (
            "先序：根 → 左子树 → 右子树",
            "中序：左子树 → 根 → 右子树",
            "后序：左子树 → 右子树 → 根",
            "层次：逐层从左到右访问",
        ),
    },
    "tree_iterative": {
        "label": "非递归遍历",
        "lines": (
            "stack = []; p = root",
            "while p or stack:",
            "    while p: stack.append(p); p = p.left",
            "    p = stack.pop(); visit(p)",
            "    p = p.right",
        ),
    },
    "bst": {
        "label": "二叉排序树",
        "lines": (
            "def insert(root, key):",
            "    if root is None: return Node(key)",
            "    if key < root.key: root.left = insert(root.left, key)",
            "    else: root.right = insert(root.right, key)",
            "查找：比较 key 与当前结点后走向左/右子树",
        ),
    },
    "avl_rotate": {
        "label": "AVL 平衡旋转",
        "lines": (
            "插入后更新高度与平衡因子",
            "LL：右旋",
            "RR：左旋",
            "LR：先左旋再右旋",
            "RL：先右旋再左旋",
        ),
    },
    "heap_sort": {
        "label": "堆排序",
        "lines": (
            "建大根堆：自底向上 sift_down",
            "for end in range(n - 1, 0, -1):",
            "    swap(A[0], A[end])",
            "    sift_down(A, 0, end - 1)",
        ),
    },
    "bubble_sort": {
        "label": "冒泡排序",
        "lines": (
            "for end in range(n - 1, 0, -1):",
            "    for i in range(end):",
            "        if A[i] > A[i + 1]: swap(A[i], A[i + 1])",
            "    # 末尾元素就位",
        ),
    },
    "insertion_sort": {
        "label": "直接插入排序",
        "lines": (
            "for i in range(1, n):",
            "    key = A[i]; j = i - 1",
            "    while j >= 0 and A[j] > key: A[j + 1] = A[j]; j -= 1",
            "    A[j + 1] = key",
        ),
    },
    "selection_sort": {
        "label": "简单选择排序",
        "lines": (
            "for start in range(n - 1):",
            "    在未排序区找最小元素",
            "    交换到 A[start]",
        ),
    },
    "shell_sort": {
        "label": "希尔排序",
        "lines": (
            "gap = n // 2",
            "while gap > 0:",
            "    各组内插入排序",
            "    gap //= 2",
        ),
    },
    "binary_insert": {
        "label": "折半插入排序",
        "lines": (
            "for i in range(1, n):",
            "    在有序前缀中折半找位置",
            "    元素后移并插入",
        ),
    },
    "merge_sort_full": {
        "label": "二路归并排序",
        "lines": (
            "width = 1",
            "while width < n:",
            "    两两归并相邻子表",
            "    width *= 2",
        ),
    },
    "radix_sort_full": {
        "label": "基数排序",
        "lines": (
            "for place in 0..d-1:",
            "    按当前位分配到 10 个桶",
            "    按桶号顺序收集",
        ),
    },
    "prim": {
        "label": "Prim 最小生成树",
        "lines": (
            "从 start 开始，lowcost 记录各点最短边",
            "每步选 lowcost 最小的未加入顶点",
            "    用新顶点更新邻边",
            "重复直到全部加入",
        ),
    },
    "kruskal": {
        "label": "Kruskal 最小生成树",
        "lines": (
            "按权值升序排列所有边",
            "for 每条边:",
            "    if 两端不在同一集合: 选入",
            "    else: 跳过（成环）",
        ),
    },
    "topological": {
        "label": "拓扑排序",
        "lines": (
            "计算各顶点入度",
            "queue = 所有入度为 0 的顶点",
            "while queue:",
            "    u = queue.pop(0); 输出 u",
            "    邻点入度减 1，为 0 则入队",
        ),
    },
    "critical_path": {
        "label": "关键路径",
        "lines": (
            "按拓扑序求事件最早发生时间 ve",
            "按逆拓扑序求最迟发生时间 vl",
            "关键活动：ve == vl",
            "输出关键路径",
        ),
    },
    "kmp_next": {
        "label": "KMP 匹配",
        "lines": (
            "next[0] = -1; i = 0; j = -1",
            "while i < m - 1:",
            "    if j == -1 or P[i] == P[j]: i += 1; j += 1; next[i] = j",
            "    else: j = next[j]",
            "匹配：比较 T[i] 与 P[j]",
            "失配：j = next[j]",
        ),
    },
    "hash_trace": {
        "label": "散列表演算",
        "lines": (
            "h(key) = key % capacity",
            "插入：按探测方式寻找空槽",
            "同槽头插或记录探测路径",
        ),
    },
    "huffman": {
        "label": "哈夫曼编码",
        "lines": (
            "按权值建立小根堆",
            "每次取两个最小权值合并",
            "新节点权值 = 左 + 右",
            "自底向上生成编码",
        ),
    },
    "complexity_growth": {
        "label": "复杂度增长对照",
        "lines": (
            "O(log n)：每次规模折半",
            "O(n)：线性扫描",
            "O(n log n)：分治每层合并",
            "O(n²)：两层嵌套循环",
        ),
    },
}

_LINE_BY_LABEL = {
    "quick_partition.pit": {
        "保存枢轴": 0,
        "右指针继续左移": 2,
        "右指针停位": 2,
        "写回左侧": 3,
        "左指针继续右移": 4,
        "左指针停位": 4,
        "写回右侧": 5,
        "枢轴归位": 6,
    },
    "quick_partition.swap": {
        "选定枢轴": 0,
        "右指针停位": 2,
        "左指针停位": 3,
        "交换两端": 4,
        "枢轴归位": 5,
    },
    "quick_partition.lomuto": {
        "选定枢轴": 0,
        "交换元素": 4,
        "枢轴归位": 5,
    },
    "quick_sort.pit": {
        "开始": 0,
        "保存枢轴": 2,
        "写回左侧": 3,
        "写回右侧": 3,
        "枢轴归位": 3,
        "进入左区间": 4,
        "进入右区间": 5,
        "单元素区间": 1,
        "空区间": 1,
        "区间完成": 5,
    },
    "bfs": {
        "初始化": 0,
        "出队访问": 2,
        "入队标记": 5,
        "无法到达": 1,
    },
    "dfs": {
        "访问": 2,
        "回溯": 3,
    },
    "dijkstra": {
        "初始化": 0,
        "确定顶点": 2,
        "松弛": 5,
        "路径": 7,
    },
    "binary_search": {
        "初始区间": 0,
        "比较中点": 2,
        "命中": 3,
        "丢弃左半区": 4,
        "丢弃右半区": 5,
        "未找到": 6,
    },
    "stack": {
        "入栈": 1,
        "查看栈顶": 2,
        "出栈": 3,
    },
    "queue": {
        "入队": 1,
        "出队": 2,
    },
    "circular_queue": {
        "队满": 1,
        "入队": 2,
        "队空": 3,
        "出队": 4,
    },
    "tree_traversal": {
        "先序": 0,
        "中序": 1,
        "后序": 2,
        "层次": 3,
    },
    "kruskal": {
        "选入": 2,
        "跳过": 3,
    },
}


def _text_line(name: str, text: str) -> int | None:
    """没有独立 label/action 的算法按步骤文本映射到已审核代码行。"""
    if name == "binary_search":
        if "查找成功" in text:
            return 3
        if "丢弃左半区" in text:
            return 4
        if "丢弃右半区" in text:
            return 5
        if "区间为空" in text:
            return 6
        return 2 if "mid=" in text else 0
    if name == "stack":
        if "入栈" in text:
            return 1
        if "出栈" in text:
            return 3
        return 0
    if name == "queue":
        return 2 if "移出" in text or "出队" in text else 1
    if name == "circular_queue":
        if "队满" in text:
            return 1
        if "队空" in text:
            return 3
        if "移出" in text:
            return 4
        return 2
    if name == "linked_list":
        return 2 if "访问" in text else 1
    if name == "doubly_linked":
        return 0
    if name == "tree_inorder":
        return 3 if "访问" in text else 2
    if name in {"tree_traversal"}:
        if text.startswith("先序"):
            return 0
        if text.startswith("中序"):
            return 1
        if text.startswith("后序"):
            return 2
        if text.startswith("层次"):
            return 3
        return 0
    if name == "tree_iterative":
        if "栈" in text or "入栈" in text:
            return 2
        return 3
    if name == "bst":
        if "查找" in text or "找到" in text:
            return 4
        return 1
    if name == "avl_rotate":
        if "LL" in text:
            return 1
        if "RR" in text:
            return 2
        if "LR" in text:
            return 3
        if "RL" in text:
            return 4
        return 0
    if name == "heap_sort":
        if "建大根堆" in text or "建堆" in text:
            return 0
        return 2
    if name == "bubble_sort":
        if "初始" in text:
            return 0
        return 2
    if name == "insertion_sort":
        if "初始" in text:
            return 0
        return 2
    if name == "selection_sort":
        if "初始" in text:
            return 0
        return 2
    if name == "shell_sort":
        return 2
    if name == "binary_insert":
        return 1
    if name == "merge_sort_full":
        return 2
    if name == "radix_sort_full":
        return 1
    if name == "prim":
        return 2 if "加入顶点" in text else 1
    if name == "kruskal":
        return 3 if "跳过" in text or "成环" in text else 2
    if name == "topological":
        if "入度" in text and "0" in text:
            return 1
        if "输出" in text or "加入拓扑" in text:
            return 3
        return 4
    if name == "critical_path":
        return 2 if "关键" in text else 1
    if name == "kmp_next":
        if "失配" in text or "回退" in text:
            return 5
        if "相同" in text or "匹配" in text:
            return 4
        return 2
    if name == "hash_trace":
        return 1
    if name == "huffman":
        return 1 if "合并" in text else 0
    if name == "complexity_growth":
        return 0
    return None


def template(name: str, *, line: int | None = None) -> dict | None:
    """返回前端只读代码块；模板不存在或行号越界时返回 None。"""
    data = _TEMPLATES.get(name)
    if not data:
        return None
    result = {"template": name, "version": CODE_VERSION, "label": data["label"],
              "lines": list(data["lines"])}
    if line is not None and 0 <= line < len(data["lines"]):
        result["line"] = line
    return result


def line_for(name: str, label: str) -> int | None:
    return _LINE_BY_LABEL.get(name, {}).get(label)


def step_line(name: str, step: dict, index: int) -> int | None:
    """为通用 steps 视图的每一步给出已审核模板中的行号；无法匹配时返回 None。"""
    data = _TEMPLATES.get(name)
    if not data:
        return None
    label = str(step.get("label") or step.get("action") or "")
    line = line_for(name, label)
    if line is None:
        line = _text_line(name, str(step.get("text") or ""))
    if line is None:
        return None
    return line if 0 <= line < len(data["lines"]) else None
