import asyncio
from types import SimpleNamespace
import pytest
from app.exam_pipeline import visual_ocr
from app.engines.llm.client import ChatResponse


def test_visual_pages_keep_order_and_use_existing_client(monkeypatch,tmp_path):
    monkeypatch.setattr(visual_ocr,'settings',SimpleNamespace(VIDEO_VL_API_KEY='test',VIDEO_VL_BASE_URL='test',VIDEO_VL_MODEL_NAME='test',OCR_OUTPUT_DIR=str(tmp_path),EXAM_NUMERIC_OCR_COMMAND=[]))
    monkeypatch.setattr(visual_ocr,'render_pages',lambda _:[visual_ocr.RenderedPage(['page1','tile1'],b''),visual_ocr.RenderedPage(['page2','tile2'],b'')])
    monkeypatch.setattr(visual_ocr,'vl_profile',lambda:'existing-profile')
    calls=[]
    class Fake:
        async def chat(self,messages,**kwargs):
            calls.append((messages,kwargs))
            return ChatResponse(content=f'页{len(calls)}')
    monkeypatch.setattr(visual_ocr,'LLMClient',Fake)
    assert asyncio.run(visual_ocr.read_visual_paper('test.pdf'))=='【原卷页：1】\n页2\n\n【原卷页：2】\n页4'
    assert calls[0][1]['profile']=='existing-profile'
    assert calls[0][0][1]['content'][1]['image_url']['detail']=='high'
    assert len(list(tmp_path.glob('exam-visual-*.md')))==1


def test_alphabet_local_failure_marks_the_matching_question(monkeypatch,tmp_path):
    from app.exam_pipeline import numeric_ocr, alphabet_ocr
    monkeypatch.setattr(visual_ocr,'settings',SimpleNamespace(VIDEO_VL_API_KEY='test',VIDEO_VL_BASE_URL='test',VIDEO_VL_MODEL_NAME='test',OCR_OUTPUT_DIR=str(tmp_path),EXAM_NUMERIC_OCR_COMMAND=['test']))
    monkeypatch.setattr(visual_ocr,'render_pages',lambda _:[visual_ocr.RenderedPage(['page'],b'png')])
    monkeypatch.setattr(visual_ocr,'vl_profile',lambda:'existing-profile')
    monkeypatch.setattr(numeric_ocr,'numeric_text',lambda *args:'')
    def unavailable(*args):
        raise OSError('本地引擎不可用')
    monkeypatch.setattr(alphabet_ocr,'alphabet_text',unavailable)
    class Fake:
        async def chat(self,*args,**kwargs):
            return ChatResponse(content='1.由8个字母a,b,c,d,e,f,g,h组成。\n2.求队列长度。')
    monkeypatch.setattr(visual_ocr,'LLMClient',Fake)
    text=asyncio.run(visual_ocr.read_visual_paper('test.pdf'))
    assert text.index('字母序列需原图核验') < text.index('2.求队列')


def test_missing_visual_config_is_explicit_failure(monkeypatch):
    monkeypatch.setattr(visual_ocr,'settings',SimpleNamespace(VIDEO_VL_API_KEY='',VIDEO_VL_BASE_URL='',VIDEO_VL_MODEL_NAME=''))
    with pytest.raises(ValueError,match='配置不完整'):
        asyncio.run(visual_ocr.read_visual_paper('test.pdf'))


def test_empty_page_is_not_reported_success(monkeypatch,tmp_path):
    monkeypatch.setattr(visual_ocr,'settings',SimpleNamespace(VIDEO_VL_API_KEY='test',VIDEO_VL_BASE_URL='test',VIDEO_VL_MODEL_NAME='test',OCR_OUTPUT_DIR=str(tmp_path)))
    monkeypatch.setattr(visual_ocr,'render_pages',lambda _:[visual_ocr.RenderedPage(['page1'],b'')])
    monkeypatch.setattr(visual_ocr,'vl_profile',lambda:'existing-profile')
    class Fake:
        async def chat(self,*args,**kwargs):
            return ChatResponse(content='')
    monkeypatch.setattr(visual_ocr,'LLMClient',Fake)
    with pytest.raises(ValueError,match='转录为空'):
        asyncio.run(visual_ocr.read_visual_paper('test.pdf'))


def test_outer_markdown_fence_removed_but_code_kept():
    text='```markdown\n一、填空题\n```c\nreturn 1;\n```\n```'
    assert visual_ocr.clean_page_markdown(text)=='一、填空题\n```c\nreturn 1;\n```'


def test_unsupported_image_not_treated_as_paper():
    with pytest.raises(ValueError):visual_ocr.validate_visual_response('当前图片显示为Unsupported Image，无法查看。')
    with pytest.raises(ValueError):visual_ocr.validate_visual_response('不支持图片，请输入文字。')


def test_unverified_graph_is_not_stored_as_factual_edges():
    text=visual_ocr.remove_unverified_graphs('4. 求遍历\n【图2：V7→V5，权9】')
    assert 'V7→V5' not in text and '需原图核验' in text
    assert 'V7→V5' not in visual_ocr.remove_unverified_graphs('图2（有向图）边：V7→V5，权9')


def test_formula_candidate_preserved_but_marked_for_source_review():
    text='二、填空题\n1、复杂度为$O(n^2\\log_2 n)$。\n2、栈采用____原则。'
    marked=visual_ocr.mark_formula_review(text)
    assert '$O(n^2\\log_2 n)$' in marked
    assert marked.count('公式需原图核验')==1
    from app.exam_pipeline.source_fidelity import source_blocks
    assert '公式需原图核验' in source_blocks(marked)[('二','1')]
    assert '公式需原图核验' not in source_blocks(marked)[('二','2')]
