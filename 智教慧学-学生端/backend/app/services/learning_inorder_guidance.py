"""审核题干的中序遍历复算；区分空子树、实际访问与向父节点返回。"""
import re

LABEL = r'[A-Za-z][A-Za-z0-9]{0,15}'


def parse_tree(body):
    lines = body.splitlines()
    if not 2 <= len(lines) <= 13:
        raise ValueError('树规模或题干格式超出审核范围')
    header = re.fullmatch(rf'根节点为 ({LABEL}) 的二叉树如下。请选择其中序遍历序列。', lines[0])
    if not header:
        raise ValueError('未知中序题干格式')
    root, nodes = header[1], {}
    for line in lines[1:]:
        match = re.fullmatch(rf'({LABEL})：左孩子 ({LABEL}|空)，右孩子 ({LABEL}|空)', line)
        if not match or match[1] in nodes:
            raise ValueError('节点格式错误或重复定义')
        nodes[match[1]] = tuple(None if value == '空' else value for value in match.groups()[1:])
    validate_tree(root, nodes)
    return root, nodes


def validate_tree(root, nodes):
    """验证有根二叉树，供审核题干和学生树结构复用。"""
    if root not in nodes:
        raise ValueError('根节点未定义')
    parents = {name: 0 for name in nodes}
    for children in nodes.values():
        for child in children:
            if child is not None:
                if child not in parents:
                    raise ValueError('孩子节点未定义')
                parents[child] += 1
    if parents[root] != 0 or any(count != 1 for name, count in parents.items() if name != root):
        raise ValueError('根必须无父节点，其他节点必须只有一个父节点')
    visited = set()

    def check(name):
        if name is None:
            return
        if name in visited:
            raise ValueError('树存在环或共享孩子')
        visited.add(name)
        for child in nodes[name]:
            check(child)

    check(root)
    if visited != nodes.keys():
        raise ValueError('存在根不可达的节点')


def inorder_problem(source, receipt):
    """统一核对树、四个选项及回执，供辅导与诊断共用。"""
    root, nodes = parse_tree(source['body'])
    def ordered(name):
        return [] if name is None else ordered(nodes[name][0]) + [name] + ordered(nodes[name][1])
    sequence = ordered(root)
    if len(source['options']) != 4:
        raise ValueError('必须有四个选项')
    options = {}
    for letter, text in zip('ABCD', source['options']):
        match = re.fullmatch(rf'{letter}[.、]\s*({LABEL}(?:\s+{LABEL})*)', text)
        if not match:
            raise ValueError('未知选项格式')
        option = match[1].split()
        if len(option) != len(nodes) or set(option) != nodes.keys():
            raise ValueError('选项必须恰好包含本树所有节点')
        options[letter] = option
    reference = receipt['reference_answer']
    if len({tuple(v) for v in options.values()}) != 4 or [k for k, value in options.items() if value == sequence] != [reference]:
        raise ValueError('复算序列与唯一参考答案不符')
    if receipt['answer'] not in options or receipt['correct'] != (receipt['answer'] == reference):
        raise ValueError('回执与参考答案不一致')
    return root, nodes, options, sequence


def inorder_choices(source, receipt):
    root, nodes, _, expected = inorder_problem(source, receipt)
    events, empty_events, returns, sequence = [], [], [], []

    def visit(name, parent=None, side=None):
        for direction, child in zip(('左', '右'), nodes[name]):
            if child is None:
                text = f'{name} 的{direction}子树为空，递归立即返回 {name}，不访问空子树。'
                events.append(text)
                empty_events.append(text)
            else:
                events.append(f'在 {name} 处递归处理{direction}子树，进入实际孩子 {child}。')
                visit(child, name, direction)
            if direction == '左':
                sequence.append(name)
                events.append(f'{name} 的左子树已处理完，{name} 尚未访问：现在访问 {name}；当前访问序列为 ' + ' '.join(sequence) + '。')
        if parent is None:
            events.append(f'根 {name} 的左右子树均已处理完，结束整棵树的遍历。')
        else:
            state = f'{parent} 尚未访问，接下来应访问 {parent}' if side == '左' else f'{parent} 已访问，不重复访问'
            text = f'{name} 的左右子树均已处理完，返回父节点 {parent}；刚完成 {parent} 的{side}子树，{state}。'
            events.append(text)
            returns.append(text)

    visit(root)
    reference = receipt['reference_answer']
    if sequence != expected:
        raise ValueError('递归事件与中序结果不一致')
    prefix = f'本次选择 {receipt["answer"]}，与参考答案' + ('一致' if receipt['correct'] else f' {reference} 不一致') + '。以下为本题参考解法。'
    conclusion = '完整中序序列为 ' + ' '.join(sequence) + f'，对应 {reference}。'
    choices = []
    for key, title, lines in (('trace', '完整递归与访问过程', events), ('empty', '只检查空子树如何返回', empty_events), ('return', '只检查返回父节点后是否访问', returns)):
        text = prefix + title + '：\n' + '\n'.join(f'{i+1}. {line}' for i, line in enumerate(lines)) + '\n' + conclusion
        if len(text) > 3000:
            raise ValueError('复算讲解长度超出范围')
        choices.append(dict(choice_id=key, title=title, text=text, citation_resource_ids=[source['resource_id']]))
    return choices
