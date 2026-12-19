"""P4 算法演示与绘图参数方法组；由 P4TeachingRuntime 组合。"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from pydantic import ValidationError

from app.services import learning_interactive_examples as interactive
from app.services.learning_examples.catalog import get_example, select_example
from app.services.learning_goal_focus import METHOD_NAMES
from app.services.learning_method_support import SUPPORTS
from app.services.learning_tool_service import ExampleInput
from app.services.learning_tool_topics import algorithm_id, method_id, topic_from_message as _topic_from_message
from app.services.teaching_runtime.p3.runtime import RuntimeGraphState
from app.services.teaching_runtime.p4.checkpoint_coaching import checkpoint_review_from_message
from app.services.teaching_runtime.p4.common import (
    _DATA_DECLARATION, _DRAW_REQUEST, _QUICK_PIVOT, _QUICK_PIVOT_VALUE, _QUICK_VARIANT, _REUSE_GRAPH,
    drawing_from_wait_prompt as _drawing_from_wait_prompt,
)
from app.services.teaching_runtime.p4.decisions import TeachingDecision, WaitDirective
from app.services.teaching_runtime.p4.intent import LONGER_ARRAY, PROCESS_REQUEST, presentation_request
from app.services.teaching_runtime.p4.preflight import (
    GRAPH_ALGORITHMS, bfs_drawing_check_from_message, binary_search_arguments,
    circular_queue_check_from_message, graph_algorithm_check_from_message, graph_data_supplied,
    graph_edges_supplied, graph_input_question, integer_array, shortest_path_check_from_message,
    stack_operations_from_message,
)
from app.services.teaching_runtime.p4.state import TeachingState, dump_state, set_capability
from app.services.teaching_runtime.p4.turn_context import REFERENCE_REQUEST, example_reference


class DemoMixin:
    @staticmethod
    def _example_hint(algorithm: str) -> str:
        hints = {
            "bfs": "先写下当前队首，再核对它的邻点里哪些已入过队。只把还没发现的邻点按题目指定顺序放到队尾。",
            "stack": "从空栈开始，只在右端操作。每次出栈划掉右端一个元素，做完再查看右端。",
            "circular_queue": "把这一步的操作和队列是否满或空分开判断。只有操作成功，才移动相应指针并检查是否回绕。",
            "tree_inorder": "先找到当前子树最左侧还没处理的节点。回到父节点前，先确认左子树是否已经处理完。",
            "tree_traversal": "把这棵树分成根、左子树和右子树，先按题目指定的遍历规则判断根在三者中的位置。",
            "shortest_path": "先比较当前已知距离，再对本轮选中点的邻边检查是否需要更新距离。",
            "binary_search": "先按题目的区间与取整规则计算中点，再比较目标值，确定该缩掉哪一半。",
            "quick_partition": "先找到题目给的枢轴，核对当前左右边界各自要满足的条件。",
            "huffman": "每一轮先在还没合并的节点里找最小的两项，合并之后再把新权值放回候选。",
        }
        return hints.get(algorithm, "先写出当前状态，再只做一步操作。对照题目的规则检查哪些量应该改变，哪些应该原样保留。")


    @staticmethod
    def _reused_example(state: RuntimeGraphState, *, allow_missing: bool = False) -> dict[str, Any] | None:
        action = state.get("current_action") or {}
        if not action.get("reuse_example"):
            return None
        teaching = TeachingState.model_validate(state["teaching"])
        if not teaching.example_arguments:
            if allow_missing:
                return None
            raise ValueError("这段对话还没有可复用的例子，请补充原题或图。")
        arguments = dict(teaching.example_arguments)
        previous_algorithm = arguments.get("algorithm")
        topic = _topic_from_message(str(action.get("instruction") or ""))
        requested_method = method_id(action.get("method")) or topic.get("method")
        requested_algorithm = algorithm_id(requested_method)
        if requested_algorithm and requested_algorithm != previous_algorithm:
            if requested_algorithm == "topological" and previous_algorithm == "critical_path":
                edges = list(dict.fromkeys(tuple(edge[:2]) for edge in arguments.get("weighted_edges", [])))
                return {"algorithm": "topological", "edges": edges}
            if {previous_algorithm, requested_algorithm} != {"bfs", "dfs"}:
                if allow_missing:
                    return None
                raise ValueError("这个方法不能直接沿用原例的数据格式，请提供符合新方法的题目或图。")
            arguments["algorithm"] = requested_algorithm
            if requested_algorithm == "dfs":
                arguments.setdefault("directed", False)
            elif arguments.pop("directed", False) and action.get("directed") is not False:
                if allow_missing:
                    return None
                raise ValueError("原图是有向图，当前 BFS 只支持无向图。请确认是否按无向边重新演算。")
        if arguments.get("algorithm") == "shortest_path" and requested_method in {"dijkstra", "floyd", "floyd_each"}:
            arguments["path_method"] = "floyd" if requested_method.startswith("floyd") else "dijkstra"
            if requested_method == "floyd_each":
                arguments["floyd_view"] = "matrix"
            elif requested_method == "dijkstra":
                arguments.pop("floyd_view", None)
        if (start := action.get("start")) is not None:
            start = str(start).upper()
            edges = arguments.get("edges") or arguments.get("weighted_edges") or []
            vertices = {point for edge in edges for point in edge[:2]}
            if start not in vertices:
                if allow_missing:
                    return None
                raise ValueError("这个起点不在原图中，请从图里的顶点选择一个起点。")
            arguments["start"] = start
        if action.get("directed") is not None:
            if arguments.get("algorithm") in {"dfs", "shortest_path"}:
                arguments["directed"] = action["directed"]
            elif action["directed"] and arguments.get("algorithm") == "bfs":
                if allow_missing:
                    return None
                raise ValueError("当前 BFS 演算只支持无向图，请确认题目要求。")
        return arguments


    async def _demo_turn(self, turn, state: RuntimeGraphState, message: str) -> RuntimeGraphState:
        if state.get("visual_spec"):
            try:
                visual = self._visual_spec_arguments(state)
            except ValueError as exc:
                return await self._apply_decision(turn, state, self._visual_error_wait(str(exc)))
            if visual is not None:
                return await self._demo_from_arguments(turn, state, visual)
        is_chat = turn.conversation_id.startswith("chat-")
        action = state.get("current_action") or {}
        original = str(action.get("source_message") or (turn.input or {}).get("message") or message)
        previous = TeachingState.model_validate(state["teaching"])
        if is_chat and previous.topic.get("method") and not _topic_from_message(original).get("method") and (
            PROCESS_REQUEST.search(original) or LONGER_ARRAY.search(original)
        ):
            message = original
            state["current_action"] = {**action, "method": previous.topic["method"]}
        topic = await self._remember_topic(turn, state, message) if is_chat else self._active_topic(state, message)
        teaching = TeachingState.model_validate(state["teaching"])
        task_method = (state.get("task_context") or {}).get("method")
        algorithm = topic.get("algorithm", "")
        from app.services.visual_fit import conflicts
        if conflicts(original, {"algorithm": algorithm}) == ["structure_scope"]:
            # 结构不同，禁止从单结构目录补入预设例题或复用上一题参数。
            return await self._generic_demo(turn, state, {"topic": original[:160]})
        presentation = presentation_request(original)
        supplied = self._problem_data_supplied(message, topic_algorithm=algorithm)
        explicit_reuse = self._explicit_reuse(state, original)
        if explicit_reuse or presentation == "alternate" or (presentation and REFERENCE_REQUEST.search(original)):
            state["current_action"] = {**(state.get("current_action") or {}), "reuse_example": True,
                                       "method": _topic_from_message(original).get("method") or action.get("method")}
        reuse = not supplied or explicit_reuse
        can_reference = is_chat and not state.get("hints_only") and (
            (state.get("current_action") or {}).get("reuse_example") or presentation
        )
        if can_reference and not await self._independent_check(turn.stu_id, state["course_id"], state=state):
            parameters, previous_format = example_reference(await self._recent_chat_turns(turn), teaching, original)
            if parameters:
                try:
                    validated = ExampleInput.model_validate(parameters)
                except ValidationError:
                    previous_format = ""
                else:
                    algorithm = algorithm or validated.algorithm
                    teaching.example_arguments = validated.model_dump(mode="json", exclude_unset=True)
                    state["teaching"] = dump_state(teaching)
            if presentation == "alternate" and (algorithm or teaching.example_arguments.get("algorithm")) == "merge_sort_full":
                presentation = "table" if previous_format == "process" else "process"

        requires_reference = bool((state.get("current_action") or {}).get("reuse_example"))
        if requires_reference and not teaching.example_arguments and not self._problem_data_supplied(
            original, topic_algorithm=algorithm,
        ):
            return await self._clarify_example_reference(turn, state, original)

        process = algorithm == "merge_sort_full" and presentation != "table" and (
            presentation == "process" or bool(PROCESS_REQUEST.search(f"{original} {message}"))
        )
        state["demo_expectation"] = {"algorithm": algorithm, "method": topic.get("method"), "recursive_merge": process}
        if algorithm == "merge_sort_full" and presentation in {"table", "process"}:
            state["demo_expectation"]["presentation"] = presentation
        try:
            base = teaching.example_arguments
            changes = interactive.spoken_change(original, base, comparison_only=False) if base and (
                _REUSE_GRAPH.search(original) or action.get("reuse_example")
            ) else {}
            if changes and (not algorithm or algorithm == base.get("algorithm")):
                return await self._demo_from_arguments(turn, state, {**base, **changes})
            if algorithm and (process or presentation == "table" or LONGER_ARRAY.search(original) or (
                algorithm in {"merge_sort_full", "heap_sort", "radix_sort_full", "selection_sort"}
                and integer_array(original) is not None
            )):
                example = select_example(algorithm=algorithm, capability="demo", seed=0)
                args = dict(base) if base.get("algorithm") == algorithm else dict(example.arguments if example else {})
                values = integer_array(original)
                if values is not None and args.get("values") is not None:
                    args["values"] = values
                    args.pop("pivot_index", None)
                elif LONGER_ARRAY.search(original) and args.get("values"):
                    minimum = len(args["values"]) + 1
                    if minimum > 12:
                        raise ValueError("当前数组已达到 12 项演算上限，请指定要对照的局部区间")
                    args["values"] = [8, 3, 11, 1, 6, 4, 10, 2, 9, 5, 12, 7][:min(12, max(8, minimum))]
                    state["demo_expectation"]["min_values"] = minimum
                if args.get("values"):
                    state["demo_expectation"]["recursive_merge"] = algorithm == "merge_sort_full" and presentation != "table"
                    return await self._demo_from_arguments(turn, state, args)
            visual = self._reused_example(state) if reuse else None
            if visual is None and supplied and algorithm == "binary_search":
                visual = binary_search_arguments(message)
            variant = _QUICK_VARIANT.search(message)
            if (variant or supplied) and (
                topic.get("algorithm") == "quick_partition" or task_method == "quick_partition"
                or (visual or {}).get("algorithm") == "quick_partition"
            ):
                name = variant[0].casefold() if variant else "挖坑法"
                if re.search(r"hoare|三路|three[ -]way", name):
                    return await self._generic_demo(turn, state, topic, visual)
                scheme = "lomuto" if name == "lomuto" else "pit" if name in {"挖坑法", "填坑法"} else "swap"
                sample = get_example(str(state.get("example_id") or "")) or select_example(
                    algorithm="quick_partition", capability="demo",
                )
                args = dict(visual if (visual or {}).get("algorithm") == "quick_partition"
                            else sample.arguments if sample else {})
                if values := integer_array(message):
                    args["values"] = values
                    args.pop("pivot_index", None)
                elif supplied and (visual or {}).get("algorithm") != "quick_partition":
                    raise ValueError("请补齐快排数组，例如 [5, 3, 8, 4, 2]")
                values = args.get("values") or []
                if pivot := _QUICK_PIVOT.search(message):
                    args["pivot_index"] = int(pivot[1])
                elif pivot := _QUICK_PIVOT_VALUE.search(message):
                    if int(pivot[1]) not in values:
                        raise ValueError("指定枢轴不在数组中")
                    args["pivot_index"] = values.index(int(pivot[1]))
                elif re.search(r"(?:尾|末|最后一个)元素", message):
                    args["pivot_index"] = len(values) - 1
                elif re.search(r"(?:首|第一个)元素", message):
                    args["pivot_index"] = 0
                if not 2 <= len(values) <= 12 or any(not -99 <= value <= 99 for value in values):
                    raise ValueError("快排数组需要 2–12 个 -99 到 99 的整数")
                if not 0 <= args.get("pivot_index", 0) < len(values):
                    raise ValueError("枢轴下标超出数组范围，下标从 0 开始")
                args.update(algorithm="quick_partition", partition_scheme=scheme)
                return await self._demo_from_arguments(turn, state, args)
        except ValueError as exc:
            if supplied:
                return await self._problem_data_wait(turn, state, message, str(exc))
            return await self._apply_decision(turn, state, self._visual_error_wait(str(exc)))
        if visual is not None:
            return await self._demo_from_arguments(turn, state, visual)
        selected_id = str(state.get("example_id") or "").strip()
        if selected_id and not supplied:
            spec = get_example(selected_id)
            if spec is not None and spec.supports_demo:
                args = dict(spec.arguments)
                args["mode"] = "demonstrate"
                args.pop("challenge", None)
                return await self._demo_from_arguments(turn, state, args, example_id=spec.id)
        drawing = self._explicit_arguments(message, algorithm=algorithm)
        if not supplied and not drawing:
            drawing = _drawing_from_wait_prompt(message)
        if drawing:
            return await self._demo_from_arguments(turn, state, drawing)
        if supplied and (algorithm in GRAPH_ALGORITHMS - {"kruskal"}
                         or algorithm in {"binary_search", "quick_partition", "circular_queue", "stack"}):
            return await self._problem_data_wait(turn, state, message)
        method = topic.get("method") if is_chat else (state.get("current_action") or {}).get("method")
        if is_chat and topic.get("algorithm") and _DRAW_REQUEST.search(f"{original} {message}"):
            spec = select_example(algorithm=topic["algorithm"], capability="demo")
            if spec is not None and spec.input_kind == "graph":
                return await self._demo_from_arguments(turn, state, spec.arguments, example_id=spec.id)
        if method not in SUPPORTS:
            normalized = re.sub(r"\s+", "", message).casefold()
            names = ((key, re.sub(r"\s+", "", METHOD_NAMES.get(key, key)).casefold()) for key in SUPPORTS)
            candidates = [(key, len(label)) for key, label in names if label in normalized]
            method = next((key for key in SUPPORTS if re.search(
                rf"(?<![a-z0-9_]){key}(?![a-z0-9_])", normalized,
            )), None)
            if not method and candidates:
                method = max(candidates, key=lambda item: item[1])[0]
        if is_chat and supplied:
            # 明确给了数据但上面的确定性解析器没有接住时，固定题面会替换学生的输入。
            return await self._generic_demo(turn, state, topic)
        if method in SUPPORTS:
            state = {**state, "explicit_command": True}
            return await self._decision_state(turn, state, self._tool_decision(
                "demonstrate_method", {"method": method}, state))
        if is_chat and not any(topic.values()):
            request = re.sub(r"请|帮我|给我|演示|演练|逐步|一个|算法|流程图|流程|过程|例子|一下|一遍|怎么|如何|[\s。？?！!]", "", message)
            if len(request) >= 2:
                return await self._generic_demo(turn, state, topic)
            return await self._apply_decision(turn, state, TeachingDecision(
                kind="wait", strategy="clarify",
                wait=WaitDirective(kind="clarification", prompt="你想演示哪个知识点？可以直接说方法或贴题面。",
                                   expected_fields=["topic"], allow_free_text=True,
                                   binding={"capability": "demo"}),
            ))
        spec = select_example(
            section_code=topic.get("section_code") or None,
            method=topic.get("method") or None,
            algorithm=topic.get("algorithm") or None,
            capability="demo",
            exclude=[str(teaching.capability_state.get("last_example_id") or "")],
        )
        if spec is None and (topic.get("algorithm") or not is_chat):
            spec = select_example(algorithm=topic.get("algorithm") or None, capability="demo")
        if spec is None:
            if is_chat:
                return await self._generic_demo(turn, state, topic)
            return await self._apply_decision(turn, state, self._capability_choice(
                state, "demo", prompt="你想演示哪个知识点？可以选随机示例，或自己画/粘贴数据。"))
        args = dict(spec.arguments)
        args["mode"] = "demonstrate"
        set_capability(teaching, "demo", capability_state={"last_example_id": spec.id})
        state["teaching"] = dump_state(teaching)
        return await self._demo_from_arguments(turn, state, args, example_id=spec.id)


    @staticmethod
    def _explicit_reuse(state: RuntimeGraphState, message: str) -> bool:
        text = unicodedata.normalize("NFKC", message)
        if "[" in text or graph_edges_supplied(text) or _DATA_DECLARATION.search(text):
            return False
        return bool(_REUSE_GRAPH.search(message) or (state.get("current_action") or {}).get("reuse_example"))


    @staticmethod
    def _problem_data_supplied(message: str, *, topic_algorithm: str) -> bool:
        if re.search(r"[\[［【]", message):
            return True
        if topic_algorithm in GRAPH_ALGORITHMS:
            return graph_data_supplied(unicodedata.normalize("NFKC", message))
        return bool(_DATA_DECLARATION.search(message))


    async def _clarify_example_reference(self, turn, state, original):
        prompt = "我没有找到可核验的原例。请贴出原始数据，或回复「用示例」让我选一个新例子。"
        if not self._remaining(state)["model_calls"]:
            return await self._problem_data_wait(turn, state, original, prompt, input_mode="example_reference")
        return await self._coordinator_decision(turn, {
            **state, "steps": int(state.get("steps", 0)) + 1,
            "last_observation": {"kind": "demo_reference_unavailable", "text": original, "prompt": prompt},
        }, model_attempts=1)

    async def _problem_data_wait(self, turn, state: RuntimeGraphState, message: str,
                                 detail: str = "", *, input_mode: str = "problem_data") -> RuntimeGraphState:
        topic = self._active_topic(state, message)
        algorithm = topic.get("algorithm", "")
        if not detail and algorithm in GRAPH_ALGORITHMS:
            detail = graph_input_question(message, algorithm)
        if not detail and algorithm == "binary_search":
            detail = "请提供升序整数数组和目标值，例如「[1, 3, 5, 7]，目标是 7」"
        if not detail:
            detail = "请补全题面的数据，或明确说「用示例」让我选一题"
        return await self._apply_decision(turn, {**state, "message": message}, TeachingDecision(
            kind="wait", strategy="clarify",
            wait=WaitDirective(kind="clarification", prompt=f"{detail.rstrip('。')}。",
                               expected_fields=["problem_data"],
                               binding={"capability": state.get("capability"), "input_mode": input_mode},
                               allow_free_text=True),
        ))


    async def _generic_demo(self, turn, state: RuntimeGraphState, topic: dict[str, str],
                            example: dict[str, Any] | None = None) -> RuntimeGraphState:
        if state.get("hints_only") or await self._independent_check(turn.stu_id, state["course_id"], state=state):
            return self._finish_with_artifact(
                state, "当前只提供提示。可以在完成独立作答后查看完整演示。", "teaching_response", {},
            )
        return await self._coordinator_decision(turn, {
            **state, "steps": int(state.get("steps", 0)) + 1,
            "last_observation": {"kind": "process_demo_request", "topic": topic.get("topic") or self._topic_label(topic, ""),
                                 "example": example or {},
                                 "instruction": "按学生指定的算法和变体使用 demonstrate_process。"},
        })


    async def _demo_from_arguments(self, turn, state: RuntimeGraphState,
                                   arguments: dict[str, Any], *,
                                   example_id: str | None = None) -> RuntimeGraphState:
        from app.services.visual_fit import conflicts
        original = str((state.get("current_action") or {}).get("source_message")
                       or (turn.input or {}).get("message") or "")
        if conflicts(original, arguments):
            return await self._generic_demo(turn, state, {"topic": original[:160]})
        args = dict(arguments)
        args["mode"] = "demonstrate"
        args.pop("prediction", None)
        args.pop("challenge", None)
        state = {**state, "explicit_command": True}
        if example_id:
            teaching = TeachingState.model_validate(state["teaching"])
            set_capability(teaching, "demo", capability_state={"last_example_id": example_id})
            state["teaching"] = dump_state(teaching)
            method = self._active_topic(state, str(state.get("message") or "")).get("method")
            if args.get("algorithm") == "shortest_path" and method in {"floyd", "floyd_each"}:
                args["path_method"] = "floyd"
        expected = dict(state.get("demo_expectation") or {})
        expected.setdefault("algorithm", args.get("algorithm"))
        expected["parameters"] = interactive.public_parameters(args)
        state["demo_expectation"] = expected
        decision = self._tool_decision("simulate_example", args, state)
        return await self._decision_state(turn, state, decision)


    def _visual_spec_arguments(self, state: RuntimeGraphState) -> dict[str, Any] | None:
        raw = state.get("visual_spec")
        if not isinstance(raw, dict) or not raw:
            return None
        from pydantic import TypeAdapter
        from app.schemas.visual_spec import (
            ArraySpec, GraphSpec, LinearSpec, StringSpec, TreeSpec, WeightSpec,
            validate_visual_spec,
        )

        adapter = TypeAdapter(GraphSpec | TreeSpec | LinearSpec | ArraySpec | WeightSpec | StringSpec)
        try:
            spec = adapter.validate_python(raw)
        except ValidationError as exc:
            raise ValueError("画布输入格式不正确") from exc
        result = validate_visual_spec(spec)
        if not result.ok:
            raise ValueError("；".join(result.errors) or "画布输入不完整")
        return dict(result.arguments) if result.arguments else None


    def _visual_error_wait(self, message: str) -> TeachingDecision:
        return TeachingDecision(
            kind="wait", strategy="clarify", rationale="画布输入不合法，先修正再执行。",
            expected_observation="学生修正画布数据。",
            wait=WaitDirective(
                kind="clarification",
                prompt=f"画布输入还不能执行：{message[:180]}。请修正后重试，或换一个随机示例。",
                expected_fields=["visual_spec"], allow_free_text=True,
                options=[{"id": "random_example", "label": "换一个随机示例（推荐）",
                          "recommended": True, "description": "从预置题池重新抽一道"}],
                binding={"capability": "practice", "input_mode": "canvas"},
            ),
        )


    def _explicit_arguments(self, message: str, *, algorithm: str = "") -> dict[str, Any] | None:
        """抽取学生明确写出的数据；缺数据不补造。"""
        queue_check = circular_queue_check_from_message(message)
        if queue_check and queue_check.checkpoint is None:
            return {"algorithm": "circular_queue", "capacity": queue_check.capacity,
                    "operations": queue_check.operations, "mode": "demonstrate"}
        stack_operations = stack_operations_from_message(message)
        if stack_operations:
            return {"algorithm": "stack", "stack_operations": stack_operations,
                    "mode": "demonstrate"}
        graph_draw = graph_algorithm_check_from_message(message, algorithm_hint=algorithm)
        if graph_draw:
            arguments: dict[str, Any] = {"algorithm": graph_draw.algorithm}
            if graph_draw.weighted_edges is not None:
                arguments["weighted_edges"] = [list(edge) for edge in graph_draw.weighted_edges]
            if graph_draw.edges is not None:
                arguments["edges"] = [list(edge) for edge in graph_draw.edges]
            if graph_draw.start:
                arguments["start"] = graph_draw.start
            if graph_draw.algorithm == "dfs":
                arguments["directed"] = graph_draw.directed
            return arguments
        shortest = (shortest_path_check_from_message(message + (" 最短路径 演算" if algorithm == "shortest_path" else ""))
                    if algorithm in {"", "shortest_path"} else None)
        if shortest:
            return {"algorithm": "shortest_path",
                    "weighted_edges": [list(edge) for edge in shortest.weighted_edges],
                    "start": shortest.start, "target_vertex": shortest.target,
                    "path_method": "floyd" if _topic_from_message(message)["method"] in {"floyd", "floyd_each"} else "dijkstra",
                    "directed": shortest.directed}
        bfs_draw = (bfs_drawing_check_from_message(message + (" BFS 演算" if algorithm == "bfs" else ""))
                    if algorithm in {"", "bfs"} else None)
        if bfs_draw:
            arguments = {"algorithm": "bfs",
                         "edges": [list(edge) for edge in bfs_draw.edges],
                         "start": bfs_draw.start}
            if bfs_draw.late_marking:
                arguments["comparison"] = "late_marking"
            return arguments
        return None


    async def _explicit_drawing_decision(self, turn, state: RuntimeGraphState,
                                         message: str) -> RuntimeGraphState | None:
        queue_check = circular_queue_check_from_message(message)
        if queue_check:
            if queue_check.checkpoint is not None or queue_check.old_capacity is not None:
                return self._finish_circular_queue(state, queue_check)
            arguments = self._explicit_arguments(message)
            if arguments:
                state = {**state, "explicit_command": True}
                return await self._decision_state(turn, state, self._tool_decision(
                    "simulate_example", arguments, state))
        review = checkpoint_review_from_message(message)
        if review is not None:
            return self._finish_checkpoint_review(state, review)
        arguments = self._explicit_arguments(message)
        if arguments:
            state = {**state, "explicit_command": True}
            return await self._decision_state(turn, state, self._tool_decision(
                "simulate_example", arguments, state))
        return None


