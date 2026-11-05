"""审核提示与双专题复算讲解；模型只能选择关注方向，不能改写步骤事实。"""
import re
from app.services.learning_inorder_guidance import inorder_choices


HINTS = {
    'binary_tree.inorder': (
        ('left', '先确认左侧递归', '先暂时遮住候选序列，只看当前子树：它的左子树是否已经处理完？还没有时，应先继续哪一次递归？'),
        ('return', '区分返回与访问', '把“返回父节点”和“访问父节点”分开记录：刚处理完的是左子树还是右子树？父节点在这之前是否已经被访问过？'),
        ('empty', '确认递归停止条件', '遇到没有孩子的节点时，分别检查它的左右子树。递归到空子树时应做什么？回到这个实际节点后，下一步又是什么？'),
    ),
    'stack.lifo': (
        ('top', '只看当前栈顶', '先画出当前栈，明确哪一端是栈顶。下一次出栈能取走哪一个位置？能否跳过压在上面的元素？'),
        ('step', '一次只处理一个操作', '把每一步分成“操作前、执行操作、操作后”三栏。先只处理当前一步，再用更新后的栈处理下一步，避免把两个时刻的状态写在一起。'),
        ('order', '核对入栈顺序与目标', '同时记录尚未入栈的元素和当前栈顶。若下一个目标尚未入栈，可以继续入栈；若它已被其他元素压住，想想能否直接取出它。'),
    ),
}


def _state(stack):
    return '［' + '，'.join(map(str, stack)) + '］（栈底到栈顶）' if stack else '空栈'


def _step(lines, stack, output, value=None):
    before = _state(stack)
    if value is None:
        if not stack:
            raise ValueError('不能空栈出栈')
        value = stack.pop()
        output.append(value)
        action = f'出栈 {value}'
    else:
        stack.append(value)
        action = f'入栈 {value}'
    lines.append(f'{len(lines)+1}. 操作前：{before}；执行{action}；操作后：{_state(stack)}；已出栈：' + ('、'.join(map(str, output)) or '无') + '。')


def _sequence(text):
    if not re.fullmatch(r'\s*\d+(?:[\s、，,]+\d+)*\s*', text):
        raise ValueError('序列格式不在已审核范围')
    values = [int(v) for v in re.findall(r'\d+', text)]
    if not 1 <= len(values) <= 12 or any(v > 999 for v in values):
        raise ValueError('序列规模超出已审核范围')
    return values


def _options(source):
    if len(source['options']) != 4:
        raise ValueError('必须有四个选项')
    options = {}
    for letter, text in zip('ABCD', source['options']):
        match = re.fullmatch(r'([A-D])[.、]\s*(.+)', text)
        if not match or match[1] != letter:
            raise ValueError('选项标签不一致')
        options[letter] = _sequence(match[2])
    if len({tuple(v) for v in options.values()}) != 4:
        raise ValueError('选项必须唯一')
    return options


def _permutation_trace(inputs, target):
    stack, output, lines, cursor = [], [], [], 0
    for wanted in target:
        # 目标已被压住时立即停下，避免把后续入栈说成必要步骤。
        while (not stack or stack[-1] != wanted) and wanted not in stack and cursor < len(inputs):
            _step(lines, stack, output, inputs[cursor])
            cursor += 1
        if not stack or stack[-1] != wanted:
            return False, lines, f'下一目标为 {wanted}，当前栈顶为 {stack[-1]}；{wanted} 被压在它下面。不能越过栈顶直接取出它；继续入栈也不能让它成为下一次出栈元素。'
        _step(lines, stack, output)
    return True, lines, '该序列可按上述栈顶操作完成。'


def stack_explanation(source, receipt):
    """只解析审核池的两种明确题干；参考答案不符或格式未知时拒绝生成。"""
    options = _options(source)
    reference = receipt['reference_answer']
    if reference not in options or receipt['correct'] != (receipt['answer'] == reference):
        raise ValueError('回执不一致')
    body = source['body']
    explicit = re.fullmatch(r'初始栈为空，依次执行：(.+)。请选择实际出栈顺序。', body)
    if explicit:
        stack, output, lines = [], [], []
        operations = explicit[1].split('；')
        if not 1 <= len(operations) <= 24:
            raise ValueError('操作数超出已审核范围')
        for operation in operations:
            match = re.fullmatch(r'入栈 (\d{1,3})', operation)
            if match:
                _step(lines, stack, output, int(match[1]))
            elif operation == '出栈':
                _step(lines, stack, output)
            else:
                raise ValueError('未知栈操作')
        if [k for k, value in options.items() if value == output] != [reference]:
            raise ValueError('复算的出栈结果与参考答案不符')
        conclusion = '实际出栈顺序为 ' + '、'.join(map(str, output)) + f'，对应 {reference}。'
    else:
        permutation = re.fullmatch(r'设元素 (.+) 依次进栈（进栈与出栈可交替进行），下列出栈序列中不可能得到的是？', body)
        if not permutation:
            raise ValueError('题干不在已审核的栈讲解范围')
        inputs = _sequence(permutation[1])
        if len(set(inputs)) != len(inputs) or any(sorted(v) != sorted(inputs) for v in options.values()):
            raise ValueError('出栈序列必须是入栈元素的排列')
        traces = {k: _permutation_trace(inputs, value) for k, value in options.items()}
        if [k for k, (valid, _, _) in traces.items() if not valid] != [reference]:
            raise ValueError('复算的不可能序列与参考答案不符')
        _, lines, block = traces[reference]
        conclusion = f'按 {reference} 项要求模拟：{block} 因而该项不可能，其余各项均已通过栈顶模拟。'
    prefix = f'本次选择 {receipt["answer"]}，与参考答案' + ('一致' if receipt['correct'] else f' {reference} 不一致') + '。以下是本题参考解法；状态均按栈底到栈顶记录。'
    text = prefix + '\n' + '\n'.join(lines) + '\n' + conclusion
    if len(text) > 3000:
        raise ValueError('讲解长度超出范围')
    return text


def guidance_choices(scope, permission, source, materials, receipt):
    """引用仅绑定已授权的本题/先前资料；未提交提示不读取回执或答案。"""
    if permission == 'hints_only' and scope in HINTS:
        citation = (materials[0] if materials else source)['resource_id']
        return [dict(choice_id=key, title=title, text=text, citation_resource_ids=[citation]) for key, title, text in HINTS[scope]]
    if permission == 'reference_allowed' and scope == 'binary_tree.inorder':
        return inorder_choices(source, receipt)
    if permission == 'reference_allowed' and scope == 'stack.lifo':
        text = stack_explanation(source, receipt)
        parts = text.splitlines()
        brief = '\n'.join([parts[0] + '这里仅列最后两步及关键结论。', *parts[-3:]])
        return [dict(choice_id=key, title=title, text=body, citation_resource_ids=[source['resource_id']])
                for key, title, body in (('trace', '逐步核对所有操作前后与结论', text), ('key', '只核对最后两步与关键结论', brief))]
    return []
