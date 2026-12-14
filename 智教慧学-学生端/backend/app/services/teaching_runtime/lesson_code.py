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
}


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
