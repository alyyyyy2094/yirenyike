from app.exam_pipeline.alphabet_ocr import mark_alphabet_disagreement


def test_model_deleted_duplicate_is_marked_not_reconstructed_from_partial_local_text():
    model = '3.由8个字母a,b,c,d,e,f,g,h组成，计算编码。'
    first = '3.由8个字母8，b，c,，d，e,，d,f,g，h组成'
    second = '3.由8个字母3，b，c,，d，e，d,f,g,h组成'
    result = mark_alphabet_disagreement(model, first, second)
    assert '本地两模式均读到9项' in result and '字母序列需原图核验' in result
    assert 'a,b,c,d,e,f,g,h' in result


def test_no_mark_when_modes_disagree_or_lists_are_ambiguous():
    model = '字母a,b,c,d,e,f,g,h组成'
    assert mark_alphabet_disagreement(model, model, '字母a,b,c,d,e,d,f,g,h组成') == model
    assert mark_alphabet_disagreement(model + model, model, model) == model + model
