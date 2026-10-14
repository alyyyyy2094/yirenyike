from app.exam_pipeline.numeric_ocr import reconcile_lists


def test_numeric_list_single_difference_corrected_only_after_agreement():
    source='三、问答题\n2、节点{35，20，15，72，98，115，28，60，6}\n3、数组{35，20，15，72，98，115，28，60，6}'
    read='2.(35,20,16.72,98.115.28,60.6)'
    result=reconcile_lists(source,read,read)
    assert '2、节点{35，20，16，72' in result
    assert '3、数组{35，20，15，72' in result


def test_conflicts_or_multiple_differences_not_guessed():
    source='2、节点{35，20，15，72，98，115，28，60，6}'
    first='2.(35,20,16.72,98.115.28,60.6)'
    other='2.(36,20,16.72,98.115.28,60.6)'
    assert reconcile_lists(source,first,other)==source
    assert reconcile_lists(source,other,other)==source


def test_incomplete_duplicate_and_ambiguous_lists_are_not_changed():
    source='2、节点{35，20，15，72，98，115，28，60，6}'
    complete='2.(35,20,16.72,98.115.28,60.6)'
    incomplete='2.(35,20,16.72,98.115)'
    assert reconcile_lists(source,incomplete,incomplete)==source
    assert reconcile_lists(source,complete+'\n'+complete,complete)==source
    duplicate=source+'\n三、另一节\n'+source
    assert reconcile_lists(duplicate,complete,complete)==duplicate
    two=source+'与{35，20，15，72，98，115，28，60，6}'
    assert reconcile_lists(two,complete,complete)==two
    unrelated=source.replace('节点','概率')
    assert reconcile_lists(unrelated,complete,complete)==unrelated


def test_float_and_equal_lists_are_not_changed():
    source='2、数组{0.35，0.20，0.15，0.72，0.98，0.115}'
    read='2.(35,20,16.72,98.115.28,60.6)'
    assert reconcile_lists(source,read,read)==source
    equal='2、节点{35，20，16，72，98，115，28，60，6}'
    assert reconcile_lists(equal,read,read)==equal


def test_repeated_question_number_without_another_list_does_not_block_match():
    source='二、填空\n2、求时间复杂度\n三、问答\n2、节点{35，20，15，72，98，115，28，60，6}'
    read='2.(35,20,16.72,98.115.28,60.6)'
    assert '节点{35，20，16' in reconcile_lists(source,read,read)
