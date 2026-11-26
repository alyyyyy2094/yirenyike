"""全章节 44 个小节验证规则：结构变式、独立复算与确定性。"""
import heapq
import itertools
import math
import unittest
from collections import deque

from app.services.learning_capabilities import CAPABILITIES, CAPABILITY_BY_NODE
from app.services.learning_verification_rules import generate_variants, has_verification_rule


def _answers(capability_id: str, count: int = 8, seed: str = "test"):
    return generate_variants(capability_id, count, f"{seed}:{capability_id}")


def _seq(values) -> str:
    return " ".join(str(value) for value in values)


def _kmp_next(pattern: str) -> list[int]:
    m = len(pattern)
    nxt = [0] * (m + 1)
    nxt[1] = 0
    j, k = 1, 0
    while j < m:
        if k == 0 or pattern[j - 1] == pattern[k - 1]:
            j += 1; k += 1; nxt[j] = k
        else:
            k = nxt[k]
    return nxt[1:m + 1]


def _parse_glist(text: str) -> tuple[int, int]:
    if not text.startswith("("):
        return 0, 1
    inner = text[1:-1]
    if not inner:
        return 1, 0
    parts, depth, start = [], 0, 0
    for index, char in enumerate(inner):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif char == "," and depth == 0:
            parts.append(inner[start:index]); start = index + 1
    parts.append(inner[start:])
    return 1 + max(_parse_glist(part)[0] for part in parts), len(parts)


def _post_from_pre_in(pre: list, ino: list) -> list:
    if not pre:
        return []
    root = pre[0]
    index = ino.index(root)
    return (_post_from_pre_in(pre[1:1 + index], ino[:index])
            + _post_from_pre_in(pre[1 + index:], ino[index + 1:]) + [root])


def _postfix_from_infix(infix: str) -> str:
    """独立用调度场算法把 + - * 中缀表达式转成后缀，用于核对生成器。"""
    precedence = {"+": 1, "-": 1, "*": 2}
    output, stack = [], []
    for char in infix:
        if char.isalpha():
            output.append(char)
        elif char == "(":
            stack.append(char)
        elif char == ")":
            while stack[-1] != "(":
                output.append(stack.pop())
            stack.pop()
        else:
            while stack and stack[-1] != "(" and precedence[stack[-1]] >= precedence[char]:
                output.append(stack.pop())
            stack.append(char)
    while stack:
        output.append(stack.pop())
    return "".join(output)


def _dfs_order(size: int, edges: list[tuple[int, int]]) -> list[int]:
    adjacency = {index: [] for index in range(1, size + 1)}
    for a, b in edges:
        adjacency[a].append(b); adjacency[b].append(a)
    for neighbors in adjacency.values():
        neighbors.sort()
    stack, seen, order = [1], set(), []
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node); order.append(node)
        for neighbor in reversed(adjacency[node]):
            if neighbor not in seen:
                stack.append(neighbor)
    return order


def _bfs_order(size: int, edges: list[tuple[int, int]]) -> list[int]:
    adjacency = {index: [] for index in range(1, size + 1)}
    for a, b in edges:
        adjacency[a].append(b); adjacency[b].append(a)
    for neighbors in adjacency.values():
        neighbors.sort()
    queue, seen, order = deque([1]), {1}, []
    while queue:
        node = queue.popleft(); order.append(node)
        for neighbor in adjacency[node]:
            if neighbor not in seen:
                seen.add(neighbor); queue.append(neighbor)
    return order


def _mst_weight(size: int, edges: list[tuple[int, int, int]]) -> int:
    parent = list(range(size + 1))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    total = 0
    for a, b, weight in sorted(edges, key=lambda item: item[2]):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra; total += weight
    return total


def _mst_first_edge(size: int, edges: list[tuple[int, int, int]]) -> tuple[int, int, int]:
    parent = list(range(size + 1))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for a, b, weight in sorted(edges, key=lambda item: item[2]):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
            return a, b, weight
    raise AssertionError("图不连通，Kruskal 无法选出边")


def _topological_orders(size: int, edges: list[tuple[int, int]]) -> list[list[int]]:
    orders = []
    for order in itertools.permutations(range(1, size + 1)):
        position = {node: index for index, node in enumerate(order)}
        if all(position[a] < position[b] for a, b in edges):
            orders.append(list(order))
    return orders


def _dijkstra(size: int, edges: list[tuple[int, int, int]], target: int) -> int:
    graph = {index: [] for index in range(1, size + 1)}
    for a, b, weight in edges:
        graph[a].append((b, weight)); graph[b].append((a, weight))
    distance = {index: float("inf") for index in range(1, size + 1)}
    distance[1] = 0
    queue = [(0, 1)]
    while queue:
        current, node = heapq.heappop(queue)
        if current != distance[node]:
            continue
        for neighbor, weight in graph[node]:
            if current + weight < distance[neighbor]:
                distance[neighbor] = current + weight
                heapq.heappush(queue, (distance[neighbor], neighbor))
    return int(distance[target])


def _insertion_pass(values: list[int], passes: int) -> list[int]:
    result = list(values)
    for index in range(1, min(passes + 1, len(result))):
        key = result[index]; position = index - 1
        while position >= 0 and result[position] > key:
            result[position + 1] = result[position]; position -= 1
        result[position + 1] = key
    return result


def _bubble_pass(values: list[int]) -> list[int]:
    result = list(values)
    for index in range(len(result) - 1):
        if result[index] > result[index + 1]:
            result[index], result[index + 1] = result[index + 1], result[index]
    return result


def _selection_pass(values: list[int]) -> list[int]:
    result = list(values)
    index = min(range(len(result)), key=lambda item: result[item])
    result[0], result[index] = result[index], result[0]
    return result


# 独立维护“场景 →（最适合算法，是否稳定）”，用于核对 8.8 的选型题。
_SORT_SCENARIO_ANSWERS = {
    "要求稳定，最坏时间复杂度 O(n log n)，允许 O(n) 额外空间": ("归并排序", True),
    "要求原地排序，平均时间复杂度 O(n log n)，不要求稳定": ("快速排序", False),
    "要求原地排序，最坏时间复杂度 O(n log n)，不要求稳定": ("堆排序", False),
    "序列基本有序，要求稳定，希望比较次数尽量少": ("直接插入排序", True),
    "关键字是固定位数的整数，要求稳定且时间复杂度 O(d(n+r))": ("基数排序", True),
    "要求稳定，最坏 O(n log n)，且需要外部排序场景下的多路合并": ("归并排序", True),
    "数据量很小，要求稳定且实现简单": ("直接插入排序", True),
    "要求平均 O(n log n)，希望划分过程原地进行，不要求稳定": ("快速排序", False),
}


class SectionRuleStructureTests(unittest.TestCase):
    def test_all_47_capabilities_have_rules(self):
        self.assertEqual(len(CAPABILITIES), 47)
        self.assertEqual(len({item.capability_id for item in CAPABILITIES}), 47)
        self.assertEqual(len({item.section_names[0] for item in CAPABILITIES}), 47)
        for item in CAPABILITIES:
            self.assertTrue(has_verification_rule(item.capability_id), item.capability_id)

    def test_aliases_are_unique(self):
        owners: dict[str, list[str]] = {}
        for item in CAPABILITIES:
            for name in item.node_names:
                owners.setdefault(name, []).append(item.capability_id)
        duplicates = {name: ids for name, ids in owners.items() if len(ids) > 1}
        self.assertEqual(duplicates, {})
        self.assertEqual(len(CAPABILITY_BY_NODE), sum(len(item.node_names) for item in CAPABILITIES))

    def test_each_rule_generates_six_structural_variants(self):
        for item in CAPABILITIES:
            variants = _answers(item.capability_id, 6, "structure")
            self.assertEqual(len(variants), 6, item.capability_id)
            self.assertEqual(len({variant.signature for variant in variants}), 6, item.capability_id)
            for variant in variants:
                self.assertEqual(set(variant.options), {"A", "B", "C", "D"})
                self.assertEqual(len(set(variant.options.values())), 4, (item.capability_id, variant.options))
                self.assertIn(variant.answer, variant.options)
                self.assertTrue(variant.description)
                self.assertTrue(variant.explanation)
                self.assertTrue(variant.source["rule_id"].endswith(".v1"))

    def test_generation_is_deterministic(self):
        for capability_id in ("section.1.4", "section.4.1", "section.6.6", "section.8.7"):
            first = _answers(capability_id, 4, "fixed")
            second = _answers(capability_id, 4, "fixed")
            self.assertEqual([item.signature for item in first], [item.signature for item in second])


class SectionRuleCorrectnessTests(unittest.TestCase):
    def test_concept_rules_target_and_options(self):
        concept_ids = [item.capability_id for item in CAPABILITIES
                       if item.capability_id in {
                           "section.1.1", "section.1.2", "section.1.3", "section.2.7",
                           "section.3.4", "section.7.5", "section.8.1",
                       }]
        for capability_id in concept_ids:
            for variant in _answers(capability_id, 8, "concept"):
                source = variant.source["instance"]
                self.assertIn(source["ask"], {"correct", "wrong"})
                self.assertEqual(variant.options[variant.answer], source["target"])
                self.assertIn(source["target"], variant.explanation)

    def test_list_insert_delete(self):
        for variant in _answers("section.2.1"):
            source = variant.source["instance"]
            values = source["values"]
            after = values[:source["insert_at"] - 1] + [source["insert_value"]] + values[source["insert_at"] - 1:]
            if source["ask"] == "after_insert":
                expected = after
            else:
                expected = after[:source["delete_at"] - 1] + after[source["delete_at"]:]
            self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_sequential_moves(self):
        for variant in _answers("section.2.2"):
            source = variant.source["instance"]
            expected = (source["length"] - source["position"] + 1
                        if source["operation"] == "insert" else source["length"] - source["position"])
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_singly_linked_list_order(self):
        for variant in _answers("section.2.3"):
            source = variant.source["instance"]
            expected = list(reversed(source["values"])) if source["method"] == "head" else list(source["values"])
            if source["ask"] == "head":
                self.assertEqual(int(variant.options[variant.answer]), expected[0])
            else:
                self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_doubly_linked_list_order(self):
        for variant in _answers("section.2.4"):
            source = variant.source["instance"]
            values = source["values"]
            if source["operation"] == "insert_after":
                index = values.index(source["target"])
                expected = values[:index + 1] + [source["new_value"]] + values[index + 1:]
            else:
                expected = [value for value in values if value != source["target"]]
            self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_circular_predecessor(self):
        for variant in _answers("section.2.5"):
            source = variant.source["instance"]
            values, index = source["values"], source["index"]
            if source["ask"] == "predecessor":
                expected = values[index - 1]
            else:
                expected = values[(index + 1) % len(values)]
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_static_linked_traversal(self):
        for variant in _answers("section.2.6"):
            source = variant.source["instance"]
            traversal, cursor = [], source["start"]
            while cursor != -1:
                traversal.append(source["values"][cursor])
                cursor = source["next"][cursor]
            if source["ask"] == "kth":
                self.assertEqual(int(variant.options[variant.answer]), traversal[source["position"] - 1])
            else:
                self.assertEqual(variant.options[variant.answer], _seq(traversal))

    def test_ordered_merge(self):
        for variant in _answers("section.2.8"):
            source = variant.source["instance"]
            left, right = source["left"], source["right"]
            merged, i, j = [], 0, 0
            while i < len(left) and j < len(right):
                if left[i] <= right[j]:
                    merged.append(left[i]); i += 1
                else:
                    merged.append(right[j]); j += 1
            merged.extend(left[i:]); merged.extend(right[j:])
            if source["ask"] == "merged":
                self.assertEqual(variant.options[variant.answer], _seq(merged))
            else:
                self.assertEqual(int(variant.options[variant.answer]), source["comparisons"])

    def test_stack_order(self):
        for variant in _answers("section.3.1"):
            source = variant.source["instance"]
            stack = []
            for action, value in source["operations"]:
                if action == "push":
                    stack.append(value)
                else:
                    stack.pop()
            self.assertEqual(stack, source["stack"])
            if "栈顶到栈底" in variant.description:
                self.assertEqual(variant.options[variant.answer], _seq(list(reversed(stack))))
            else:
                self.assertEqual(int(variant.options[variant.answer]), stack[-1])

    def test_infix_to_postfix_equivalence(self):
        values = {"A": 2, "B": 3, "C": 4, "D": 5, "E": 6}
        for variant in _answers("section.3.2"):
            source = variant.source["instance"]
            infix = source["infix"]
            postfix = _postfix_from_infix(infix)
            numeric = infix
            for letter, value in values.items():
                numeric = numeric.replace(letter, str(value))
            expected = eval(numeric)  # 生成器输出完全括号化的 + - * 表达式
            stack = []
            for token in postfix:
                if token.isalpha():
                    stack.append(values[token])
                else:
                    right = stack.pop(); left = stack.pop()
                    stack.append({"+": lambda a, b: a + b, "-": lambda a, b: a - b,
                                  "*": lambda a, b: a * b}[token](left, right))
            self.assertEqual(stack[0], expected)
            self.assertEqual(source["postfix"], postfix)
            if source["ask"] == "token":
                self.assertEqual(variant.options[variant.answer], postfix[source["position"] - 1])
            else:
                self.assertEqual(variant.options[variant.answer], postfix)

    def test_kmp_next(self):
        for variant in _answers("section.4.1"):
            source = variant.source["instance"]
            nxt = _kmp_next(source["pattern"])
            if source["ask"] == "entry":
                self.assertEqual(int(variant.options[variant.answer]), nxt[source["position"] - 1])
            else:
                self.assertEqual(variant.options[variant.answer], _seq(nxt))

    def test_matrix_index(self):
        for variant in _answers("section.4.2"):
            source = variant.source["instance"]
            if source["ask"] == "inverse":
                index, row = source["index"], 0
                while index >= (row + 1) * (row + 2) // 2:
                    row += 1
                column = index - row * (row + 1) // 2
                self.assertEqual(variant.options[variant.answer], f"a[{row}][{column}]")
            else:
                expected = source["i"] * (source["i"] + 1) // 2 + source["j"]
                self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_generalized_list(self):
        for variant in _answers("section.4.3"):
            source = variant.source["instance"]
            depth, length = _parse_glist(source["text"])
            self.assertEqual((depth, length), (source["depth"], source["length"]))
            expected = depth if source["ask"] == "depth" else length
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_tree_metrics(self):
        for variant in _answers("section.5.1"):
            source = variant.source["instance"]
            children = {int(key): value for key, value in source["children"].items()}
            leaves = [node for node in children if not children[node]]
            def height(node):
                return 1 if not children[node] else 1 + max(height(child) for child in children[node])
            expected = {"leaves": len(leaves), "degree": max(len(item) for item in children.values()),
                        "height": height(1)}[source["ask"]]
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_binary_tree_properties(self):
        for variant in _answers("section.5.2"):
            source = variant.source["instance"]
            kind = source["kind"]
            if kind == "n0":
                expected = source["n2"] + 1
            elif kind == "height":
                expected = math.ceil(math.log2(source["n"] + 1))
            elif kind == "level":
                expected = 2 ** (source["level"] - 1)
            elif kind == "full":
                expected = 2 ** source["height"] - 1
            elif kind == "parent":
                expected = source["index"] // 2
            else:
                expected = 2 * source["index"] + (1 if source["side"] == "right" else 0)
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_binary_tree_traversal(self):
        for variant in _answers("section.5.3"):
            source = variant.source["instance"]
            self.assertEqual(_post_from_pre_in(source["pre"], source["in"]), source["post"])
            expected = {"pre": source["pre"], "in": source["in"], "post": source["post"]}[source["mode"]]
            self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_threaded_count(self):
        for variant in _answers("section.5.4"):
            source = variant.source["instance"]
            self.assertEqual(int(variant.options[variant.answer]), source["n"] + 1)

    def test_tree_to_binary_conversion(self):
        for variant in _answers("section.5.5"):
            source = variant.source["instance"]
            parents = {int(key): value for key, value in source["parents"].items()}
            children = {int(key): value for key, value in source["children"].items()}
            node = source["node"]
            if source["ask"] == "left":
                expected = f"结点 {children[node][0]}" if children[node] else "无"
            elif node in parents:
                ordered = children[parents[node]]
                index = ordered.index(node)
                expected = f"结点 {ordered[index + 1]}" if index + 1 < len(ordered) else "无"
            else:
                expected = "无"
            self.assertEqual(variant.options[variant.answer], expected)

    def test_union_find(self):
        for variant in _answers("section.5.7"):
            source = variant.source["instance"]
            size = source["size"]
            parent = list(range(size))
            def find(x):
                while parent[x] != x:
                    parent[x] = parent[parent[x]]; x = parent[x]
                return x
            for a, b in source["operations"]:
                ra, rb = find(a), find(b)
                if ra != rb:
                    parent[rb] = ra
            if source["ask"] == "sets":
                expected = len({find(index) for index in range(size)})
            else:
                expected = find(source["target"])
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_graph_degrees(self):
        for variant in _answers("section.6.1"):
            source = variant.source["instance"]
            edges, size = source["edges"], source["size"]
            if source["ask"] == 0:
                expected = 2 * len(edges)
            elif source["ask"] == 1:
                vertex = source["vertex"]
                expected = sum(1 for a, b in edges if a == vertex or b == vertex)
            else:
                expected = len(edges)
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_graph_storage(self):
        for variant in _answers("section.6.2"):
            source = variant.source["instance"]
            edges, size = source["edges"], source["size"]
            if source["ask"] == 0:
                expected = 2 * len(edges)
            elif source["ask"] == 1:
                expected = size * size
            else:
                vertex = source["vertex"]
                expected = sum(1 for a, b in edges if a == vertex or b == vertex)
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_graph_traversal(self):
        for variant in _answers("section.6.3"):
            source = variant.source["instance"]
            expected = (_bfs_order(source["size"], source["edges"])
                        if source["method"] == "bfs" else _dfs_order(source["size"], source["edges"]))
            self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_minimum_spanning_tree(self):
        for variant in _answers("section.6.4"):
            source = variant.source["instance"]
            if source["ask"] == "first":
                a, b, weight = _mst_first_edge(source["size"], source["edges"])
                self.assertEqual(variant.options[variant.answer], f"{a}-{b}({weight})")
            else:
                self.assertEqual(int(variant.options[variant.answer]), _mst_weight(source["size"], source["edges"]))

    def test_dijkstra(self):
        for variant in _answers("section.6.5"):
            source = variant.source["instance"]
            expected = _dijkstra(source["size"], source["edges"], source["target"])
            if source["ask"] == "path":
                path = [int(item) for item in variant.options[variant.answer].split("→")]
                self.assertEqual(path[0], 1)
                self.assertEqual(path[-1], source["target"])
                self.assertEqual(len(set(path)), len(path))
                weights = {(a, b): weight for a, b, weight in source["edges"]}
                weights.update({(b, a): weight for a, b, weight in source["edges"]})
                total = 0
                for start, end in zip(path, path[1:]):
                    self.assertIn((start, end), weights)
                    total += weights[(start, end)]
                self.assertEqual(total, expected)
            else:
                self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_topological_order_options(self):
        for variant in _answers("section.6.6"):
            source = variant.source["instance"]
            edges = source["edges"]
            orders = _topological_orders(source["size"], edges)
            if source["ask"] == "ends":
                self.assertEqual(len(orders), 1, "首尾问法要求拓扑序列唯一")
                expected = f"首 {orders[0][0]}，尾 {orders[0][-1]}"
                self.assertEqual(variant.options[variant.answer], expected)
                continue
            def valid(text):
                order = [int(item) for item in text.split()]
                position = {node: index for index, node in enumerate(order)}
                return all(position[a] < position[b] for a, b in edges)
            self.assertTrue(valid(variant.options[variant.answer]), variant.options)
            for letter, value in variant.options.items():
                if letter != variant.answer:
                    self.assertFalse(valid(value), (variant.options, letter))

    def test_sequential_search_asl(self):
        for variant in _answers("section.7.1"):
            source = variant.source["instance"]
            expected = (source["n"] + 1) // 2 if source["ask"] == "success" else source["n"]
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_bst_comparisons(self):
        for variant in _answers("section.7.3"):
            source = variant.source["instance"]
            if source["ask"] == "root":
                self.assertEqual(int(variant.options[variant.answer]), source["keys"][0])
                continue
            tree = {}
            for key in source["keys"]:
                if not tree:
                    tree = {"key": key, "left": {}, "right": {}}
                    continue
                node = tree
                while True:
                    side = "left" if key < node["key"] else "right"
                    if not node[side]:
                        node[side] = {"key": key, "left": {}, "right": {}}
                        break
                    node = node[side]
            comparisons, node = 0, tree
            while node:
                comparisons += 1
                if source["target"] == node["key"]:
                    break
                node = node["left"] if source["target"] < node["key"] else node["right"]
            self.assertEqual(int(variant.options[variant.answer]), comparisons)

    def test_hash_linear_probing(self):
        for variant in _answers("section.7.4"):
            source = variant.source["instance"]
            size = source["size"]
            table = [None] * size
            collisions = 0
            for key in source["keys"]:
                index = key % size
                while table[index] is not None:
                    collisions += 1; index = (index + 1) % size
                table[index] = key
            if source["ask"] == "collisions":
                expected = collisions
            else:
                expected = table.index(source["target"])
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_insertion_sort_pass(self):
        for variant in _answers("section.8.2"):
            source = variant.source["instance"]
            expected = (sorted(source["values"]) if source["mode"] == "final"
                        else _insertion_pass(source["values"], source["passes"]))
            self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_bubble_sort_pass(self):
        for variant in _answers("section.8.3"):
            source = variant.source["instance"]
            expected = (sorted(source["values"]) if source["mode"] == "final"
                        else _bubble_pass(source["values"]))
            self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_selection_sort_pass(self):
        for variant in _answers("section.8.4"):
            source = variant.source["instance"]
            expected = (sorted(source["values"]) if source["mode"] == "final"
                        else _selection_pass(source["values"]))
            self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_merge_two_sorted(self):
        for variant in _answers("section.8.5"):
            source = variant.source["instance"]
            left, right = source["left"], source["right"]
            merged, i, j, comparisons = [], 0, 0, 0
            while i < len(left) and j < len(right):
                comparisons += 1
                if left[i] <= right[j]:
                    merged.append(left[i]); i += 1
                else:
                    merged.append(right[j]); j += 1
            merged.extend(left[i:]); merged.extend(right[j:])
            if source["ask"] == "comparisons":
                self.assertEqual(int(variant.options[variant.answer]), comparisons)
            else:
                self.assertEqual(variant.options[variant.answer], _seq(merged))

    def test_radix_first_pass(self):
        for variant in _answers("section.8.6"):
            source = variant.source["instance"]
            values = source["values"]
            expected = (sorted(values) if source["mode"] == "final"
                        else sorted(values, key=lambda value: value % 10))
            self.assertEqual(variant.options[variant.answer], _seq(expected))

    def test_external_sort(self):
        for variant in _answers("section.8.7"):
            source = variant.source["instance"]
            runs = math.ceil(source["records"] / source["memory"])
            passes = 0 if runs <= 1 else math.ceil(math.log(runs, source["ways"]))
            expected = runs if source["ask"] == "runs" else passes
            self.assertEqual(int(variant.options[variant.answer]), expected)

    def test_sorting_selection(self):
        for variant in _answers("section.8.8"):
            source = variant.source["instance"]
            algorithm, stable = _SORT_SCENARIO_ANSWERS[source["scenario"]]
            expected = ("稳定" if stable else "不稳定") if source["ask"] == "stability" else algorithm
            self.assertEqual(variant.options[variant.answer], expected)


if __name__ == "__main__":
    unittest.main()
