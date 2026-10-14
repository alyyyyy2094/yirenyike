from app.exam_pipeline.source_structure import assemble_source_questions
from app.exam_pipeline.source_fidelity import split_source_options
import pytest
from app.exam_pipeline.models import ParsedQuestion
from app.exam_pipeline.source_structure import normalize_source_layout


def test_fenced_program_questions_are_not_lost_but_numbered_steps_stay_code():
    text='三、求下列程序段的时间复杂度。\n```c\n1. x=0;\nfor(i=0;i<n;i++) x++;\n```\n```c\n2. int i;\nx++;\n```\n3. x=n;'
    rows=assemble_source_questions(text,[])
    assert [q.no for q in rows]==['三1','三2','三3']
    assert 'for(i=0;i<n;i++)' in rows[0].content
    assert all(q.content.startswith('求下列程序段的时间复杂度。') for q in rows)
    nested='三、程序段\n1.解释算法：\n```c\n2. x=0;\n```'
    assert len(assemble_source_questions(nested,[]))==1


def test_cross_page_assignment_stays_inside_code_with_page_provenance():
    text='二、填空题\n8.复杂度？\n```c\nfor(i=0;i<n;i++)\nfor(j=0;j<n;j++)\n```\n-4-\n【原卷页：5】\nA[i][j]=0;\n9.下一题。'
    row=assemble_source_questions(text,[])[0]
    assert row.content.index('A[i][j]=0;') < row.content.index('```',row.content.index('```')+3)
    assert '-4-' not in row.content and '【原卷页：5】' in row.content


def test_two_choice_groups_keep_original_labels_and_do_not_share_single_answer():
    text='一、选择题\n5.回答（1）和（2）。\n（1）A.甲 B.乙 C.丙 D.丁\n（2）A.戊 B.己 C.庚 D.辛'
    row=assemble_source_questions(text,[])[0]
    assert row.type=='Q_A' and not row.options
    assert 'D.丁' in row.content and 'D.辛' in row.content and '复合选择题' in row.content


def test_complete_choice_with_code_is_not_marked_as_clipped():
    row=assemble_source_questions('一、选择题\n4.复杂度为（）。\n```c\nx++;\n```\nA.1 B.2 C.3 D.4',[])[0]
    assert '题干完整性需原图核验' not in row.content


def test_parent_score_and_nested_context_are_preserved():
    text = '''【原卷页：3】
三、简答题（共1小题，每小题6分）
21、回答队列问题，状态如下：
| 0 | 1 | 7 |
| a1 | a2 | a0 |
(1)叙述原理。
(2)(a)画出入队后的队列。
(b)判断是否溢出。
'''
    rows = assemble_source_questions(text, [])
    assert len(rows) == 1 and rows[0].score == 6
    assert '(b)判断' in rows[0].content and '| a1 | a2 | a0 |' in rows[0].content
    assert '【原卷页：3】' in rows[0].content


def test_multiple_papers_do_not_collide_or_inherit_headers():
    text = '''一、单项选择题（每小题2分）
1.第一套？
A.甲 B.乙 C.丙 D.丁
四、应用题
26.（12分）画树。
(1)画图。(2)编码。
2023 数据结构
《数据结构》课程（期末）
| 题号 | 一 | 二 |
一、选择题（每小题2分）
1.第二套？
A 甲
B 乙
C 丙
D 丁
'''
    rows = assemble_source_questions(text, [])
    assert [q.no for q in rows] == ['卷1·一1', '卷1·四26', '卷2·一1']
    assert sum(q.score for q in rows) == 16
    assert '2023' not in rows[1].content
    assert len(rows[-1].options) == 4


def test_matrix_follows_options_as_shared_condition():
    content, options = split_source_options('矩阵求度？\nA.1 B.2 C.3 D.4,4,2,2\n\n$$M=四行矩阵$$')
    assert options[-1] == 'D.4,4,2,2'
    assert '$$M=' in content
    assert len(options) == 4


def test_source_conflict_is_flagged_without_deleting_duplicate_letter():
    text = '三、综合应用题\n3.(10分)仅由8个字母a,b,c,d,e,d,f,g,h组成，频率为5,23,3,6,10,11,36,4。'
    row = assemble_source_questions(text, [])[0]
    assert 'a,b,c,d,e,d,f,g,h' in row.content
    assert '原题内容冲突，需原图核验' in row.content


def test_title_and_body_score_conflict_remains_visible():
    row = assemble_source_questions('三、应用题（23题19分，共40分）\n23.(10分)求散列表。', [])[0]
    assert row.score == 10 and '原题分值冲突' in row.content


def test_code_numbering_is_not_a_question_and_character_tree_is_guarded():
    rows = assemble_source_questions('四、应用题\n1.(8分)算法：\n```c\n2.执行循环\n```\n```text\n 1\n / \\\n2  3\n```\n2.(12分)求复杂度。', [])
    assert len(rows) == 2 and sum(q.score for q in rows) == 20
    assert '2.执行循环' in rows[0].content
    assert '字符图需原图核验' in rows[0].content


def test_declared_missing_question_fails_and_multiple_choice_type_is_retained():
    with pytest.raises(ValueError, match='不返回缺题结果'):
        assemble_source_questions('一、选择题（共2小题，每小题2分）\n1.仅有一题。', [])
    row = assemble_source_questions('一、多项选择题（共1小题，每小题2分）\n1.请选择。\nA.甲 B.乙 C.丙 D.丁', [])[0]
    assert row.type == 'multiple_choice' and len(row.options) == 4


def test_bold_section_and_inline_space_options_from_real_rerun():
    text = '## 一、选择题（共1小题，每小题2分）\n1、题干。\nA 甲 B 乙 C 丙 D 丁\n**二、填空题（共1小题，每小题2分）**\n2、填空______。'
    rows = assemble_source_questions(text, [])
    assert len(rows) == 2 and rows[1].type == 'fill_blank'
    assert rows[0].options == ['A 甲', 'B 乙', 'C 丙', 'D 丁']


def test_formula_review_prefix_does_not_hide_original_score():
    row = assemble_source_questions('三、综合题（23题19分）\n23.【公式需原图核验：底数未知】\n(10分)求H(key)。', [])[0]
    assert row.score == 10 and '原题分值冲突' in row.content


def test_clipped_choice_conditions_are_marked_without_guessing():
    text = '一、选择题（共2小题，每小题2分）\n3、下列哪一个出栈序列\nA 甲 B 乙 C 丙 D 丁\n4、当前rear和front的值\n当删除后为（）。\nA 甲 B 乙 C 丙 D 丁'
    rows = assemble_source_questions(text, [])
    assert all('题干完整性需原图核验' in q.content for q in rows)
    assert 'rear=3' not in rows[1].content


def test_same_number_across_sections_keeps_scoped_hints_and_shared_subquestion_hint():
    text = '一、选择题\n1.栈的顺序？\nA.甲 B.乙 C.丙 D.丁\n**二、简答题**\n1.描述链表。'
    hints = [ParsedQuestion(no='一1',type='single_choice',content='栈',knowledge_hint='栈'),
             ParsedQuestion(no='二1(1)',type='Q_A',content='链表',knowledge_hint='链表'),
             ParsedQuestion(no='二1(2)',type='Q_A',content='链表',knowledge_hint='链表')]
    assert [q.knowledge_hint for q in assemble_source_questions(text,hints)] == ['栈','链表']
    hints[-1].knowledge_hint = '排序'
    assert assemble_source_questions(text,hints)[1].knowledge_hint == ''


def test_renumbered_hint_requires_same_section_complete_stem():
    body='设有一个带头结点的单链表，请写出删除全部重复元素的算法。'
    row=assemble_source_questions('三、算法题\n4.'+body,
        [ParsedQuestion(no='三1',type='Q_A',content=body,knowledge_hint='单链表')])[0]
    assert row.no == '三4' and row.knowledge_hint == '单链表'


def test_multiple_paper_scopes_preserve_hints_without_cross_paper_borrowing():
    text='一、简答题\n1.说明栈的原理。\n一、简答题\n1.说明链表原理。'
    hints=[ParsedQuestion(no='卷1·一1',type='Q_A',content='说明栈的原理。',knowledge_hint='栈'),
           ParsedQuestion(no='卷2·一1',type='Q_A',content='说明链表原理。',knowledge_hint='链表')]
    assert [q.knowledge_hint for q in assemble_source_questions(text,hints)]==['栈','链表']
