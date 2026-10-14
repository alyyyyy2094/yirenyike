from app.exam_pipeline.native_evidence import reconcile_code, reconcile_split_word
from app.exam_pipeline.visual_ocr import mark_formula_review

CODE = 'LinkList *Demo(LinkList *L)\n{ // L 是无头结点的单链表\nLinkList *q,*p;\nif(L&&L->next)\n{ q=L; L=L->next; p=L;\nwhile(p->next) p=p->next;\np->next=q; q->next=NULL;\n}\nreturn(L);'


def test_only_native_page_braces_restored_without_semantic_completion():
    draft = '8. 求功能\n```c\n' + CODE + '\n}\n```'
    native = '8. 求功能\n' + CODE + '\n集美图文\n-18-'
    repaired = reconcile_code(draft, native)
    assert repaired.count('}') == 1
    assert 'return(L);' in repaired
    assert reconcile_code(draft, '') == draft
    assert reconcile_code(draft, native + '\n' + native) == draft


def test_different_source_tokens_are_never_repaired():
    draft = '```c\n' + CODE + '\n}\n```'
    assert reconcile_code(draft, CODE.replace('q->next=NULL', 'q->next=L')) == draft
    assert reconcile_code(draft, CODE + '\n}') == draft


def test_plain_complexity_question_does_not_claim_unread_formula():
    assert '公式需原图核验' not in mark_formula_review('1. 求算法时间复杂度。\n2. 对数是什么？')
    assert '公式需原图核验' in mark_formula_review('1. 求 $n^3$ 的数量级。')


def test_cross_page_close_is_inside_code_and_no_extra_brace_is_added():
    from app.exam_pipeline.source_structure import normalize_source_layout
    draft = '三、简答题\n8. 求功能\n```c\n'+CODE+'\n}\n```\n-17-\n【原卷页：10】\n}\n四、算法题\n1. 写算法'
    repaired = normalize_source_layout(reconcile_code(draft, CODE+'\n集美图文\n-18-'))
    assert repaired.count('}') == 2
    assert '\n}\n```\n四、' in repaired


def test_split_word_review_removed_only_with_both_pages_evidence():
    before = '该队列只设一个队尾指针，不设队首指针，试编写下'
    draft = '7. '+before+'【待核对】\n\n-18-'
    assert '待核对' not in reconcile_split_word(draft, before, '列各种运算的算法：')
    assert reconcile_split_word(draft, '', '列各种运算的算法：') == draft
    assert reconcile_split_word(draft, before, '') == draft


def test_local_continuation_requires_matching_modes_and_failure_is_safe(monkeypatch):
    from app.exam_pipeline.native_evidence import read_split_continuation
    from app.exam_pipeline import alphabet_ocr
    monkeypatch.setattr(alphabet_ocr, 'alphabet_text', lambda *args: '列各种运算的算法：\n（1）插入结点')
    assert read_split_continuation(['test'], b'').startswith('列')
    monkeypatch.setattr(alphabet_ocr, 'alphabet_text', lambda *args: '列各种运算的算法：' if args[-1] == 6 else '其它不一致的文字')
    assert read_split_continuation(['test'], b'') == ''
    def unavailable(*args):
        raise OSError('不可用')
    monkeypatch.setattr(alphabet_ocr, 'alphabet_text', unavailable)
    assert read_split_continuation(['test'], b'') == ''
