"""Phase 3 三个验证规则族的程序复算与结构变式单测。"""
import heapq
import unittest

from app.services.learning_verification_rules import (
    generate_variants,
    has_verification_rule,
    instance_content,
    rule_meta,
)


def _simulate_queue(instance):
    source = instance.source["instance"]
    capacity = source["capacity"]
    queue = [None] * capacity
    front = rear = count = 0
    for action, value in source["operations"]:
        if action == "enqueue":
            if count == capacity:
                continue
            queue[rear] = value
            rear = (rear + 1) % capacity
            count += 1
        else:
            if count == 0:
                continue
            front = (front + 1) % capacity
            count -= 1
    ask = source["ask"]
    if ask == "count":
        return str(count)
    if ask == "front":
        return str(queue[front] if count else "空")
    values = [queue[(front + i) % capacity] for i in range(count)] if count else []
    return " ".join(str(v) for v in values) if values else "空"


def _huffman_wpl(weights):
    heap = [(w, i) for i, w in enumerate(weights)]
    heapq.heapify(heap)
    seq = len(weights)
    total = 0
    while len(heap) > 1:
        left, _ = heapq.heappop(heap)
        right, _ = heapq.heappop(heap)
        total += left + right
        heapq.heappush(heap, (left + right, seq))
        seq += 1
    return total


def _binary_exit(array, target):
    low, high = 0, len(array) - 1
    steps = 0
    while low <= high:
        mid = (low + high) // 2
        steps += 1
        if array[mid] == target:
            return low, high, steps
        if array[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return low, high, steps


class VerificationRuleTests(unittest.TestCase):
    def test_all_rules_generate_structural_variants(self):
        for capability in ("queue.circular_counter", "tree.huffman_wpl", "search.binary_exit"):
            self.assertTrue(has_verification_rule(capability))
            rule_id, version = rule_meta(capability)
            variants = generate_variants(capability, 6, f"test:{capability}")
            self.assertEqual(len(variants), 6)
            self.assertEqual(len({item.signature for item in variants}), 6)
            for item in variants:
                self.assertEqual(item.rule_id, rule_id)
                self.assertEqual(item.rule_version, version)
                self.assertEqual(set(item.options), {"A", "B", "C", "D"})
                self.assertIn(item.answer, item.options)
                self.assertGreaterEqual(len(set(item.options.values())), 4)
                content = instance_content(item)
                self.assertEqual(content["question_type"], "single_choice")
                self.assertTrue(content["variant_id"].startswith("rule:"))
                self.assertEqual(content["question_answer"], item.answer)

    def test_generation_is_deterministic(self):
        first = generate_variants("tree.huffman_wpl", 4, "fixed-seed")
        second = generate_variants("tree.huffman_wpl", 4, "fixed-seed")
        self.assertEqual([item.signature for item in first], [item.signature for item in second])

    def test_queue_answers_from_independent_simulation(self):
        for item in generate_variants("queue.circular_counter", 8, "queue-check"):
            source = item.source["instance"]
            expected = _simulate_queue(item)
            self.assertEqual(item.options[item.answer], expected, source)

    def test_huffman_answers_from_independent_solver(self):
        for item in generate_variants("tree.huffman_wpl", 8, "huffman-check"):
            source = item.source["instance"]
            if source["ask"] == "first_merge":
                left, right = heapq.nsmallest(2, source["weights"])
                expected = f"{left}+{right}={left + right}"
            else:
                expected = str(_huffman_wpl(source["weights"]))
            self.assertEqual(item.options[item.answer], expected)

    def test_binary_answers_from_independent_simulation(self):
        for item in generate_variants("search.binary_exit", 8, "binary-check"):
            source = item.source["instance"]
            low, high, steps = _binary_exit(source["array"], source["target"])
            if source["ask"] == "comparisons":
                self.assertEqual(int(item.options[item.answer]), steps)
            else:
                self.assertEqual(item.options[item.answer], f"low={low}, high={high}")
                self.assertGreater(low, high)

    def test_near_miss_options_are_present(self):
        queue = generate_variants("queue.circular_counter", 1, "near-queue")[0]
        self.assertGreater(len(set(queue.options.values())), 2)
        huffman = generate_variants("tree.huffman_wpl", 1, "near-huffman")[0]
        values = set(huffman.options.values())
        self.assertTrue(any(value in values for value in (
            str(2 * len(huffman.source["instance"]["weights"]) - 1),
            str(sum(huffman.source["instance"]["weights"])),
        )))
        binary = generate_variants("search.binary_exit", 1, "near-binary")[0]
        values = set(binary.options.values())
        self.assertTrue(any("low=" in value and "high=" in value and value != binary.options[binary.answer] for value in values))


if __name__ == "__main__":
    unittest.main()
