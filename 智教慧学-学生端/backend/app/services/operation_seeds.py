"""结构操作交互题种子题（M1）——迁移 019 内置入库，测试直接引用做校验器回归。

6 道种子题（栈 3 / 队列 3）均可通过 validate_question_payload 状态机走通验证
（见 tests/test_operation_machine.py）；values_pool 含干扰项时学生可选到错误入值。
course_id=None = 通用题（不限课程，拍板记录四）。
"""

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
