# -*- coding: utf-8 -*-
"""评测模式求解器与 JSON 入口的离线测试。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent import TeachingAgent  # noqa: E402
from solver import solve  # noqa: E402


CASES = [
    ("初始空栈，依次压入 K、压入 M、弹出、压入 N、弹出、弹出。返回按时间顺序弹出的字符串数组。", ["M", "N", "K"]),
    ("容量为 3 的循环队列，初始为空且第一次写入槽 0。依次入队 4、入队 5、入队 6、出队两次、入队 7、入队 8。返回按槽编号 0 到 2 排列的整数数组。", [7, 8, 6]),
    ("对升序数组 [-3,0,0,0,6,9] 求 upper_bound(0)，即第一个严格大于 0 的元素下标。下标从 0 开始，返回整数。", 4),
    ("无向图边 A-B、A-C、B-D、C-E，从 A 做递归 DFS，邻居按字母升序。每个顶点处理完子树、即将回溯时才记录。返回记录顺序的字符串数组。", ["D", "B", "E", "C", "A"]),
    ("有向图 A→B 权重 0、A→C 权重 2、B→C 权重 0、B→D 权重 9、C→D 权重 4。按 B、C、D 顺序返回从 A 出发的最短距离整数数组。", [0, 0, 4]),
    ("从空树依次插入 6、3、9、2、5、7、10，删除根 6。两个子节点的删除规则是用右子树最小值替换节点，再删除该后继的原位置。返回最终前序遍历整数数组。", [7, 3, 2, 5, 9, 10]),
    ("求 KMP 模式 ababaca 的前缀函数：每个位置的值是到该位置为止的前缀子串的最长相等真前缀和真后缀长度。返回整数数组。", [0, 0, 1, 2, 3, 0, 1]),
    ("用权值 [1,3,6,9] 构建哈夫曼树。返回带权路径长度 WPL 整数。", 33),
    ("对数组 [7,2,5,2,9,1,5,3] 做归并排序，每次按长度平分。逆序对须满足 i<j 且 a[i]>a[j]。返回 [原左半内部逆序对数, 原右半内部逆序对数, 跨两半逆序对数, 总逆序对数]。", [4, 4, 7, 15]),
    ("最大堆层序数组 [12,10,10,8,7,6,5] 删除堆顶，用末尾元素补到根并向下调整。两个子节点值相等时优先和左子节点交换。返回最终层序整数数组。", [10, 8, 10, 5, 7, 6]),
    ("并查集初始为 1 至 5 五个单元素集合。依次合并 (1,2)、(2,3)、(4,5)，返回剩余集合个数整数。", 2),
]


class SolverTests(unittest.TestCase):
    def test_representative_answers(self) -> None:
        for question, expected in CASES:
            self.assertEqual(solve(question), expected, question)


class EvaluationModeTests(unittest.IsolatedAsyncioTestCase):
    async def test_evaluation_mode_returns_json(self) -> None:
        agent = TeachingAgent("", "", "http://model.invalid", "", "test")
        result = await agent.run(
            '初始空栈，依次压入 A、压入 B、弹出。返回弹出的字符串数组。\n'
            '请只输出一个 JSON 对象，格式为 {"answer": 值}，不要附带解释。',
            "eval-test",
        )
        self.assertEqual(json.loads(result.text), {"answer": ["B"]})
        await agent.close()


if __name__ == "__main__":
    unittest.main()
