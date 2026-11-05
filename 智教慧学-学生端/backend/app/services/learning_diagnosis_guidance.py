"""中序诊断的可复算事实与暂定核验方向；不由选项推断真实思路。"""
from app.schemas.learning_diagnosis import DiagnosisContent
from app.services.learning_inorder_guidance import inorder_problem


def diagnosis_choices(scope, evidence, focus_id, remediation_context=None):
    if scope != 'binary_tree.inorder':
        return []
    facts = []
    for index, item in enumerate(evidence):
        root, _, options, expected = inorder_problem(item, item)
        selected = options[item['answer']]
        position, reference_position = selected.index(root) + 1, expected.index(root) + 1
        text = (f'证据{index+1}：选择{item["answer"]}（' + ' '.join(selected) + f'），参考{item["reference_answer"]}（'
                + ' '.join(expected) + f'）；根节点{root}在所选序列第{position}位，在参考序列第{reference_position}位。')
        if not item['correct']:
            different = next(i for i, pair in enumerate(zip(selected, expected)) if pair[0] != pair[1])
            text += f'首个不同位置为第{different+1}位：所选{selected[different]}，参考{expected[different]}。'
        text += '本次使用过帮助。' if item['assisted'] else '本次未记录使用本题帮助。'
        facts.append((item, text))
    if not facts or facts[-1][0]['evidence_id'] != focus_id:
        raise ValueError('诊断事实必须止于请求焦点')
    focus = facts[-1][0]
    summary = f'本窗口共{len(facts)}次已提交作答，{sum(not e["correct"] for e in evidence)}次错误。' + facts[-1][1]
    summary += '选项结果不足以确认思考过程或长期掌握程度。'
    if remediation_context:
        summary += '最近两道不同结构的已同步作答均错误，且至少一次已使用帮助；可考虑先做短程补习核验，困难原因仍不确定。'
    common = dict(summary=summary, verification_needs=['请口述每棵子树“左子树、根、右子树”的递归顺序，并逐步演示自己的排序依据。'])
    collect = dict(choice_id='collect', **common, status='insufficient_evidence', hypotheses=[],
        next_action='collect_evidence', suggestion='先说明自己的分步过程，再核验与参考不同的位置；本次不确定困难原因。')
    if focus['correct']:
        collect['suggestion'] = '本次选择正确，受助情况以回执为准；不能据此断言已经独立掌握。继续原安排，必要时说明分步依据。'
        return [collect]
    hypotheses = [dict(statement=text + '可能需要核验中序规则的逐步应用；也可能是选项误读或操作失误，不能据此确定原因。',
        supporting_evidence_ids=[item['evidence_id']], uncertainty='仅有选项和帮助记录，没有学生推演过程，需要口述核验。',
        confidence='low') for item, text in facts if not item['correct']][-2:]
    choices = [dict(choice_id='review', **common, status='hypotheses', hypotheses=hypotheses,
        next_action='review_rule', suggestion='先回顾每棵子树按左、根、右递归访问的规则，再解释所选序列与参考的首个不同位置。'),
        dict(choice_id='demonstrate', **common, status='hypotheses', hypotheses=hypotheses,
        next_action='practice_with_help', suggestion='先逐步演示左子树完成后访问父节点、右子树完成后不重复访问的过程；补习练习不计独立通过，之后返回原活动继续验证。'), collect]
    for choice in choices:
        DiagnosisContent.model_validate({key:choice[key] for key in DiagnosisContent.model_fields if key in choice})
    return choices
