"""复算具体题面，覆盖常见问法和口径冲突。"""
import unittest

from app.services.learning_problem_answer import answer_problem


class SpecificProblemTests(unittest.TestCase):
    def test_hash_uses_given_order_and_distinguishes_divisor_from_table_length(self):
        wrap = answer_problem("表长 7，线性探测，依次插入关键字 26、12、62，62 在哪？")
        self.assertEqual(wrap["status"], "answered")
        self.assertIn("62 写入下标 **0**", wrap["reply"])
        self.assertIn("下标 6 已被 12 占用", wrap["reply"])
        other_modulus = answer_problem(
            "表长 7，H(key)=key mod 5，线性探测，依次插入 5、10、15，共发生几次冲突？")
        self.assertIn("共 3 次冲突", other_modulus["reply"])
        self.assertIn("key mod 5", other_modulus["reply"])
        per_key = answer_problem("表长7，线性探测，依次插入26、12、62。最后一个关键字冲突几次？")
        self.assertIn("插入 62 时发生 **1 次冲突**", per_key["reply"])

    def test_queue_answers_the_requested_step_and_holds_state_on_empty_or_full(self):
        answer = answer_problem("循环队列容量 2，操作：\n入队 A、入队 B、入队 C、出队。\n第 3 步后 count 为几？")
        self.assertIn("**count = 2**", answer["reply"])
        self.assertIn("队满，跳过入队 C", answer["reply"])
        head = answer_problem("循环队列容量 2，依次出队、入队 A。第 1 步后队头元素是啥？")
        self.assertIn("**队头元素 = 空**", head["reply"])
        self.assertIn("队空，跳过出队", head["reply"])

    def test_kmp_distinguishes_a_next_value_from_a_hint(self):
        result = answer_problem("模式串 P='ABABA'，请问 next［5］ 为什么是 2？")
        self.assertIn("**next[5] = 3**", result["reply"])
        self.assertIn("「AB」，长度 2", result["reply"])
        hint = answer_problem("KMP 模式串 ABABA，求 next[5]。别告诉我答案。")
        self.assertEqual(hint["status"], "hint")
        self.assertIn("ABAB", hint["reply"])
        self.assertNotIn("= 3", hint["reply"])

    def test_conflicting_rule_and_invalid_data_do_not_fall_back_to_a_guess(self):
        cases = (
            "哈希表长7，H(key)=(key+1) mod 7，线性探测，依次插入 26、12、62，问 62 的下标",
            "哈希表长 7，二次探测，依次插入 26、12、62，62 落在哪？",
            "表长 7，线性探测，依次插入 26、A、62，共发生几次冲突？",
            "循环队列容量3，采用空一槽法，依次入队1、2、3。最后 count 是多少？",
            "循环队列容量3，操作为入队1、清空、出队。第3步后 count 是多少？",
            "KMP 的模式串 P=ABABA，从0开始，求 next[0]",
            "KMP 的模式串 P=ABABA，求 next[8]",
        )
        for question in cases:
            with self.subTest(question=question):
                self.assertEqual(answer_problem(question)["status"], "unsupported")

    def test_only_a_missing_condition_can_resume_the_question(self):
        first = answer_problem("线性探测，依次插入26、12、62，问62的下标？只给提示。")
        self.assertEqual(first["missing"], "hash_size")
        self.assertIsNone(answer_problem("讲讲哈希表", first))
        self.assertEqual(answer_problem("表长是 7", first)["status"], "hint")
        queue = answer_problem("循环队列容量 3，第 4 步后 rear 是多少？")
        self.assertEqual(queue["missing"], "queue_operations")
        fixed = answer_problem("操作为入队1、入队2、出队、入队4", queue)
        self.assertIn("**rear = 0**", fixed["reply"])
        kmp = answer_problem("求 KMP 的 next[4]")
        self.assertIn("**next[4] = 2**", answer_problem("模式串是 ABABA", kmp)["reply"])

    def test_hash_colloquial_insertions_and_requested_scope(self):
        variants = (
            "哈希表有 7 个槽，线性探测，先插 26 再插 12 和 62，62 存哪？",
            "哈希表 7 格，线性探测，先插 26，接着插 12，最后插 62。62写哪？",
        )
        for prompt in variants:
            with self.subTest(prompt=prompt):
                result = answer_problem(prompt)
                self.assertEqual(result["parts"], ["关键字 62 的落点"])
                self.assertIn("探测顺序为 6 → 0", result["reply"])
        reference = "表长 7，线性探测，依次插入 26、12、62、20，"
        prefix = answer_problem(reference + "插入到62为止共发生几次冲突？")
        self.assertIn("插入至 62 的累计冲突共 **2 次**", prefix["reply"])
        self.assertNotIn("插入 20", prefix["reply"])
        before = answer_problem(reference + "插入62之前共冲突几次？")
        self.assertIn("累计冲突共 **1 次**", before["reply"])
        count = answer_problem(reference + "前3次插入共发生几次冲突？")
        self.assertIn("前 3 次插入的累计冲突共 **2 次**", count["reply"])
        combined = answer_problem(reference + "20 落在哪？以及整组插入共发生几次冲突？")
        self.assertEqual(combined["parts"], ["关键字 20 的落点", "整组插入的冲突次数"])
        self.assertIn("20 写入下标 **1**", combined["reply"])
        self.assertIn("**共 4 次冲突", combined["reply"])

    def test_queue_covers_all_steps_and_keeps_fields_attached_to_their_step(self):
        initial = "循环队列容量4，依次入队 A、入队 B、出队、入队 C、入队 D。"
        result = answer_problem(initial + "第2步和第3步后的 count 分别是多少？")
        self.assertEqual(result["parts"], ["第 2 步 count", "第 3 步 count"])
        self.assertIn("第 2 步后，**count = 2**", result["reply"])
        self.assertIn("第 3 步后，**count = 1**", result["reply"])
        result = answer_problem(initial + "第3步后 front 和第5步后 rear 各是多少？")
        self.assertEqual(result["parts"], ["第 3 步 front", "第 5 步 rear"])
        self.assertIn("第 3 步后，**front = 1**", result["reply"])
        self.assertIn("第 5 步后，**rear = 0**", result["reply"])
        invalid = answer_problem(initial + "第2、8步的 count 分别是多少？")
        self.assertEqual(invalid["status"], "unsupported")
        self.assertNotIn("count = 2", invalid["reply"])
        compact = answer_problem(initial + "第2步和3步后的 count 分别是多少？")
        self.assertEqual(compact["parts"], ["第 2 步 count", "第 3 步 count"])
        colloquial = answer_problem(initial + "第二、三步后的元素个数呢？")
        self.assertEqual(colloquial["parts"], ["第 2 步 count", "第 3 步 count"])

    def test_kmp_answers_compact_and_grouped_indices_without_expanding_requested_scope(self):
        compact = answer_problem("KMP 的模式串 P=ABABACA，算一下 next5")
        self.assertEqual(compact["parts"], ["next[5]"])
        self.assertIn("**next[5] = 3**", compact["reply"])
        self.assertNotIn("整个 next 数组", compact["reply"])
        group = answer_problem("KMP 的模式串 P=BABABBA，求 next[3]、[5] 和 next[6]。")
        self.assertEqual(group["parts"], ["next[3]", "next[5]", "next[6]"])
        self.assertIn("**next[3] = 1**", group["reply"])
        self.assertIn("**next[5] = 3**", group["reply"])
        self.assertIn("**next[6] = 4**", group["reply"])
        colloquial = answer_problem("模式串 P=BABABBA，求 next 的第三、五项。")
        self.assertEqual(colloquial["parts"], ["next[3]", "next[5]"])

    def test_followup_reuses_only_givens_and_preserves_or_changes_hint_preference(self):
        first = answer_problem("KMP 的模式串 P=ABABACA，为什么 next[6] 是 2？")
        more = answer_problem("那 KMP 的 next[5] 呢？", first)
        self.assertTrue(more["_continued"])
        self.assertEqual(more["parts"], ["next[5]"])
        self.assertIn("**next[5] = 3**", more["reply"])
        changed = answer_problem("那换成模式串 AAAAA，next[5] 呢？", first)
        self.assertNotIn("_continued", changed)
        self.assertIn("**next[5] = 4**", changed["reply"])
        hint = answer_problem("那 next[4] 呢？只给提示，不要直接给答案。", first)
        self.assertEqual(hint["status"], "hint")
        self.assertNotIn("= 2", hint["reply"])
        next_hint = answer_problem("那 next[5] 呢？", hint)
        self.assertEqual(next_hint["status"], "hint")
        direct = answer_problem("那 next[5] 呢？这次给答案。", hint)
        self.assertIn("**next[5] = 3**", direct["reply"])
