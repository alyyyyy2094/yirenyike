from app.exam_pipeline.models import ParsedQuestion
from app.exam_pipeline.source_fidelity import preserve_source


def test_original_option_is_not_silently_corrected():
    q=ParsedQuestion(no='13',type='single_choice',content='查找次数',options=['A. 1','B. 2','C. 3','D. 4'])
    preserve_source([q],'一、选择题\n13. 查找次数？\nA. 1 B. 2 C. 3 D. 14\n二、填空题\n1. 栈')
    assert q.options[-1]=='D. 14'
    assert '填空' not in q.content


def test_subquestion_keeps_shared_matrix_and_frequency():
    matrix='|0|7|∞|\n|∞|0|8|'
    q=ParsedQuestion(no='四2(2)',type='Q_A',content='求最短路径')
    preserve_source([q],f'四、综合题\n1. 字母频率0.1，0.2\n2. 图G的矩阵：\n{matrix}\n(1)画图\n(2)求最短路径\n五、算法题\n1. 链表')
    assert matrix in q.content
    assert '字母频率' not in q.content
    assert '链表' not in q.content


def test_same_number_different_sections_not_confused():
    questions=[ParsedQuestion(no='1'),ParsedQuestion(no='二1'),ParsedQuestion(no='未知题')]
    preserve_source(questions,'一、选择题\n1. 栈\n二、填空题\n1. 队列')
    assert questions[0].content=='栈'
    assert questions[1].content=='队列'
    assert questions[2].content==''


def test_source_graph_description_is_kept():
    q=ParsedQuestion(no='三4',content='如下图遍历')
    preserve_source([q],'三、问答题\n4. 求DFS\n【图1：无向边A-B、B-D、D-E】')
    assert 'D-E' in q.content


def test_latex_invalid_json_escape_is_repaired_without_partial_paper():
    import asyncio
    from test_exam_extraction import FakeLLM
    from app.exam_pipeline.extractor import PaperExtractor
    raw=r'{"questions":[{"no":"2","type":"填空","content":"$n^3\log n$","score":2}]}'
    question=asyncio.run(PaperExtractor(llm_client=FakeLLM(raw)).extract('试卷'))[0]
    assert r'\log' in question.content


def test_json_with_embedded_code_fence_not_mistaken_for_outer_fence():
    import asyncio,json
    from test_exam_extraction import FakeLLM
    from app.exam_pipeline.extractor import PaperExtractor
    code='```c\nif(n<0) return 1;\n```'
    raw=json.dumps({'questions':[{'no':'二(3)','type':'填空','content':code}]})
    question=asyncio.run(PaperExtractor(llm_client=FakeLLM(raw)).extract('二、填空题\n3、'+code))[0]
    assert question.content==code


def test_flattened_subquestion_number_does_not_attach_wrong_parent():
    q=ParsedQuestion(no='四(2)',content='给出每个字母的哈夫曼编码（4分）。')
    preserve_source([q],'四、综合题\n1. 字母P、Q频率0.1、0.2。(1)画树(2)给出每个字母的哈夫曼编码（4分）。\n2. 邻接矩阵，求最短路径')
    assert '频率' in q.content
    assert '邻接矩阵' not in q.content


def test_paraphrased_flattened_subquestion_uses_unique_source_hint():
    q=ParsedQuestion(no='四(2)',content='请给出字母对应的编码。',knowledge_hint='哈夫曼编码')
    preserve_source([q],'四、综合题\n1. 字母P、Q频率0.1、0.2。(1)画树(2)给出每个字母的哈夫曼编码（4分）。\n2. 邻接矩阵，求最短路径')
    assert '频率' in q.content and '邻接矩阵' not in q.content


def test_vertex_letters_inside_options_not_taken_as_option_labels():
    q=ParsedQuestion(no='9',type='single_choice')
    preserve_source([q],'一、选择题\n9. 遍历顺序？\nA. D、A、C  B. F、E、D  C. D、C、B  D. F、A、C')
    assert q.content=='遍历顺序？'
    assert q.options==['A. D、A、C','B. F、E、D','C. D、C、B','D. F、A、C']
