"""结构操作交互题种子题（M1/M3）——迁移 019/020 内置入库，测试直接引用做校验器回归。

题面设计原则（2026-10-11 拍板，回应"期望序列不可推导=猜谜"缺陷）：
**模拟执行型题面**——description 明示完整操作序列（"依次执行 push A → …"），
学生照题面精确执行并观察结构变化（教材"画出依次操作后结果"的数字化），
expected 与题面一一对应，零猜测；错步=执行错误（点错按钮/选错值/选错位号）。

OPERATION_SEEDS / TREE_SEEDS 的 description 文本在 SEED_DESCRIPTIONS（迁移 021
统一 UPDATE 补写——019/020 已应用的库与新库都走同一补写路径，不改历史迁移）。
"""

SEED_DESCRIPTIONS = {
    1: "空栈依次执行：push A → push B → push C → pop → push D。按题面顺序操作，画布会实时展示每一步后的栈变化——注意 pop 弹出的是栈顶 C，D 会落在 C 原来的位置。",
    2: "当前栈中（自底向上）是 A、B。依次执行：pop → pop → push C。体会「先入后出」：A 最先入栈却不是第一个出栈的，把每次弹出的元素按顺序记下来。",
    3: "栈容量只有 2。依次执行：push A → push B → pop → push C。注意入满后再入会「栈满」——先退一个才能再进，观察 top 指针的移动。",
    4: "空队依次执行：enqueue A → enqueue B → dequeue → enqueue C。出队走队头（front），入队排队尾（rear）——注意 A 出队后它原来的位置就空了。",
    5: "当前队列（自 front 向 rear）是 A、B、C。依次执行：dequeue → dequeue → enqueue D。体会「先入先出」：A 最先入队所以最先出队——对比栈的「先入后出」感受方向差异。",
    6: "当前队列是 A、B、C（容量 4）。依次执行：dequeue → enqueue D → dequeue。前面腾出的空位线性队列不会再利用（假溢出）——观察队列整体向数组后段挤压。",
    7: "对这棵二叉树执行前序遍历（根 → 左 → 右）：按访问顺序依次点击节点。先访问根 A，再递归整棵左子树，最后递归整棵右子树。",
    8: "对这棵二叉树执行中序遍历（左 → 根 → 右）：按访问顺序依次点击节点。最小的 D 在最左下角，根 A 被左子树隔在中间——中序也叫「投影法」。",
    9: "对这棵二叉树执行后序遍历（左 → 右 → 根）：按访问顺序依次点击节点。根 A 一定是最后一个被访问的。",
}

OPERATION_SEEDS = [
    {
        "id": 1, "course_id": None, "structure_type": "stack", "title": "基础出入栈",
        "initial_state": {"type": "stack", "slots": [None, None, None, None], "top": -1},
        "expected_ops": [
            {"op": "push", "value": "A"}, {"op": "push", "value": "B"}, {"op": "push", "value": "C"},
            {"op": "pop"}, {"op": "push", "value": "D"},
        ],
        "values_pool": ["A", "B", "C", "D", "E"], "hint": "出栈弹的是栈顶；C 出去后 D 落在 C 原来的位置。",
        "difficulty": 1, "kg_node_name": "栈", "enabled": True,
    },
    {
        "id": 2, "course_id": None, "structure_type": "stack", "title": "先入后出",
        "initial_state": {"type": "stack", "slots": ["A", "B", None], "top": 1},
        "expected_ops": [{"op": "pop"}, {"op": "pop"}, {"op": "push", "value": "C"}],
        "values_pool": ["C", "D"], "hint": "A 先入却后出——把两次出栈弹出的元素按顺序记下来。",
        "difficulty": 1, "kg_node_name": "栈", "enabled": True,
    },
    {
        "id": 3, "course_id": None, "structure_type": "stack", "title": "栈满与退栈",
        "initial_state": {"type": "stack", "slots": [None, None], "top": -1},
        "expected_ops": [
            {"op": "push", "value": "A"}, {"op": "push", "value": "B"}, {"op": "pop"}, {"op": "push", "value": "C"},
        ],
        "values_pool": ["A", "B", "C"], "hint": "容量只有 2：入满后再入会栈满，先退一个才能再进。",
        "difficulty": 2, "kg_node_name": "栈", "enabled": True,
    },
    {
        "id": 4, "course_id": None, "structure_type": "queue", "title": "基础出入队",
        "initial_state": {"type": "queue", "slots": [None, None, None, None, None], "front": 0, "rear": 0},
        "expected_ops": [
            {"op": "enqueue", "value": "A"}, {"op": "enqueue", "value": "B"},
            {"op": "dequeue"}, {"op": "enqueue", "value": "C"},
        ],
        "values_pool": ["A", "B", "C", "D"], "hint": "出队走队头（front），入队排队尾（rear）。",
        "difficulty": 1, "kg_node_name": "队列", "enabled": True,
    },
    {
        "id": 5, "course_id": None, "structure_type": "queue", "title": "先入先出",
        "initial_state": {"type": "queue", "slots": ["A", "B", "C", None, None], "front": 0, "rear": 3},
        "expected_ops": [
            {"op": "dequeue"}, {"op": "dequeue"}, {"op": "enqueue", "value": "D"},
        ],
        "values_pool": ["D", "E"], "hint": "A 最先入队所以最先出队——对比栈的「先入后出」体会两者的方向差。",
        "difficulty": 1, "kg_node_name": "队列", "enabled": True,
    },
    {
        "id": 6, "course_id": None, "structure_type": "queue", "title": "出队后的空位",
        "initial_state": {"type": "queue", "slots": ["A", "B", "C", None], "front": 0, "rear": 3},
        "expected_ops": [
            {"op": "dequeue"}, {"op": "enqueue", "value": "D"}, {"op": "dequeue"},
        ],
        "values_pool": ["D"], "hint": "前面腾出的空位线性队列不会再利用（假溢出）——观察队列整体向数组后段挤压。",
        "difficulty": 2, "kg_node_name": "队列", "enabled": True,
    },
]

# 树遍历种子题（M3，alembic 020 内置）：期望序列必须 === 树本身算出的遍历序（校验器强制）
TREE_SEEDS = [
    {
        "id": 7, "course_id": None, "structure_type": "tree_traversal", "title": "前序遍历",
        "initial_state": {
            "type": "tree_traversal", "traversal": "preorder",
            "tree": {
                "value": "A",
                "left": {"value": "B",
                         "left": {"value": "D", "left": None, "right": None},
                         "right": {"value": "E", "left": None, "right": None}},
                "right": {"value": "C",
                          "left": {"value": "F", "left": None, "right": None},
                          "right": {"value": "G", "left": None, "right": None}},
            },
        },
        "expected_ops": [
            {"op": "pick", "value": "A"}, {"op": "pick", "value": "B"}, {"op": "pick", "value": "D"},
            {"op": "pick", "value": "E"}, {"op": "pick", "value": "C"}, {"op": "pick", "value": "F"},
            {"op": "pick", "value": "G"},
        ],
        "values_pool": None, "hint": "前序 = 根 → 左 → 右：先访问根 A，再递归左子树，最后递归右子树。",
        "difficulty": 2, "kg_node_name": "二叉树", "enabled": True,
    },
    {
        "id": 8, "course_id": None, "structure_type": "tree_traversal", "title": "中序遍历",
        "initial_state": {
            "type": "tree_traversal", "traversal": "inorder",
            "tree": {
                "value": "A",
                "left": {"value": "B",
                         "left": {"value": "D", "left": None, "right": None},
                         "right": {"value": "E", "left": None, "right": None}},
                "right": {"value": "C", "left": None, "right": None},
            },
        },
        "expected_ops": [
            {"op": "pick", "value": "D"}, {"op": "pick", "value": "B"}, {"op": "pick", "value": "E"},
            {"op": "pick", "value": "A"}, {"op": "pick", "value": "C"},
        ],
        "values_pool": None, "hint": "中序 = 左 → 根 → 右：最小值在最左下角，根 A 被左子树隔在中间。",
        "difficulty": 2, "kg_node_name": "二叉树", "enabled": True,
    },
    {
        "id": 9, "course_id": None, "structure_type": "tree_traversal", "title": "后序遍历",
        "initial_state": {
            "type": "tree_traversal", "traversal": "postorder",
            "tree": {
                "value": "A",
                "left": {"value": "B",
                         "left": {"value": "D", "left": None, "right": None},
                         "right": None},
                "right": {"value": "C",
                          "left": {"value": "E", "left": None, "right": None},
                          "right": None},
            },
        },
        "expected_ops": [
            {"op": "pick", "value": "D"}, {"op": "pick", "value": "B"}, {"op": "pick", "value": "E"},
            {"op": "pick", "value": "C"}, {"op": "pick", "value": "A"},
        ],
        "values_pool": None, "hint": "后序 = 左 → 右 → 根：根 A 一定是最后一个被访问的。",
        "difficulty": 3, "kg_node_name": "二叉树", "enabled": True,
    },
]
