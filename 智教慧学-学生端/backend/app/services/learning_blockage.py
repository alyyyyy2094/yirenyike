"""受阻事实条件共用层；支持考虑补习，不确认困难原因。"""
from app.services.learning_topics import variant


def synced_wrong_pair(attempts, effect_keys):
    return len(attempts) == 2 and all(a.status == 'synced' and a.correct is False and
        all(a.effects.get(k) == 'success' for k in ('grading', *effect_keys)) for a in attempts) and any(a.assisted for a in attempts)


def remediation_context(attempts, resources, effect_keys):
    if not synced_wrong_pair(attempts, effect_keys) or len(resources) != 2:
        return None
    if resources[0].id == resources[1].id or not all(variant(r) for r in resources) or variant(resources[0]) == variant(resources[1]):
        return None
    if any(a.answer not in ('A', 'B', 'C', 'D') or a.answer == r.content['question_answer'] for a, r in zip(attempts, resources)):
        return None
    return dict(rule_version='repeated-errors-after-help.v1', evidence_ids=[a.id for a in attempts],
        assisted_evidence_ids=[a.id for a in attempts if a.assisted])
