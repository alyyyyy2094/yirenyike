"""用独立松弛基准验证最短路，并拒绝缺失、冲突及负环条件。"""
import math
import random
import unittest

from app.services.learning_problem_answer import answer_problem
from app.services.learning_shortest_path import answer_shortest_path, solve_graph


EXAMPLE = "最短路径 Dijkstra\n有向图\n边：A-B:4,A-C:1,C-B:2,B-D:1,C-D:5\n起点：A\n终点：D"


class ShortestPathTests(unittest.TestCase):
    def test_weighted_problem_is_not_routed_to_bfs_drawing(self):
        answer = answer_problem("画出这题的图并给出解法\n" + EXAMPLE)
        self.assertEqual(answer["status"], "answered")
        self.assertEqual(answer["method"], "dijkstra")
        self.assertEqual(answer["trace"][-1]["distances"]["D"], 4)
        self.assertIn("A → C → B → D", answer["reply"])
        self.assertIn("min(6, 3+1)=4", answer["reply"])
        self.assertEqual(answer["graph"]["edges"][0]["weight"], 4)
        self.assertTrue(answer["graph"]["directed"])

    def test_own_round_is_checked_against_same_trace(self):
        value = answer_shortest_path(EXAMPLE + "\n核对第2轮：dist[B]=4,dist[D]=6")
        self.assertIn("不一致，本轮应为 3", value["reply"])
        self.assertIn("dist[D]=6：一致", value["reply"])

    def test_missing_conditions_are_not_guessed(self):
        for message, field in (
            (EXAMPLE.replace("有向图\n", ""), "direction"),
            (EXAMPLE.replace("起点：A", "起点：X"), "start"),
            (EXAMPLE.replace("A-C:1", "A-C"), "weights"),
            (EXAMPLE.replace("A-C:1", "A-C:未知"), "edges"),
            (EXAMPLE.replace("有向图", "无向图").replace("A-B:4", "A->B:4"), "direction"),
            (EXAMPLE.replace("Dijkstra", "Dijkstra Floyd"), "method"),
        ):
            with self.subTest(field=field):
                result = answer_shortest_path(message)
                self.assertEqual(result["status"], "clarify")
                self.assertEqual(result["missing"], field)

    def test_weighted_bfs_negative_dijkstra_and_negative_cycles_rejected(self):
        for text, expected in (
            (EXAMPLE.replace("Dijkstra", "BFS"), "带权图"),
            (EXAMPLE.replace("A-C:1", "A-C:-1"), "负权边"),
            ("Floyd 最短路径\n有向图\n边：A-B:1,B-C:-3,C-A:1\n起点：A", "负环"),
        ):
            result = answer_shortest_path(text)
            self.assertEqual(result["status"], "unsupported")
            self.assertIn(expected, result["reply"])

    def test_unreachable_and_unweighted_paths(self):
        answer = answer_shortest_path("BFS 最短路径\n无向无权图\n边：A-B,B-C,D-E\n起点：A\n终点：E")
        self.assertEqual(answer["trace"][-1]["distances"]["C"], 2)
        self.assertIsNone(answer["trace"][-1]["distances"]["E"])
        self.assertIn("A 到 E：不可达", answer["reply"])
        self.assertIsNone(answer_shortest_path("讲讲 Dijkstra 的具体解法"))

    def test_floyd_full_matrix_and_negative_edges_without_negative_cycle(self):
        value = answer_shortest_path("Floyd 最短路径\n有向图\n边：A-B:4,A-C:1,C-B:-2\n起点：A\n终点：B")
        self.assertEqual(value["status"], "answered")
        self.assertEqual(value["trace"][0]["distances"], value["trace"][0]["matrix"]["A"])
        self.assertEqual(value["trace"][0]["distances"]["B"], 4)
        self.assertEqual(value["trace"][-1]["matrix"]["A"]["B"], -1)
        self.assertIn("A → C → B", value["reply"])

    def test_random_graphs_match_independent_bellman_ford(self):
        randomizer = random.Random(20261118)
        nodes = list("ABCDE")
        for directed in (True, False):
            for _ in range(40):
                edges = [dict(source=a, target=b, weight=randomizer.randrange(0, 10))
                         for a in nodes for b in nodes if a != b and randomizer.random() < .3]
                expected = dict.fromkeys(nodes, math.inf)
                expected["A"] = 0
                arcs = [(e["source"], e["target"], e["weight"]) for e in edges]
                if not directed:
                    arcs += [(b, a, w) for a, b, w in arcs.copy()]
                for _ in range(len(nodes) - 1):
                    for a, b, w in arcs:
                        expected[b] = min(expected[b], expected[a] + w)
                for method in ("dijkstra", "floyd"):
                    distances, routes, _ = solve_graph(nodes, edges, "A", method, directed)
                    self.assertEqual(distances, expected)
                    for target, route in routes.items():
                        if route:
                            self.assertEqual(route[0], "A")
                            self.assertEqual(route[-1], target)
                            self.assertLessEqual(len(route), len(nodes))
