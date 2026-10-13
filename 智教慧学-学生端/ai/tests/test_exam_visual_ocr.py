import asyncio
from types import SimpleNamespace
import pytest
from app.exam_pipeline import visual_ocr
from app.engines.llm.client import ChatResponse


def test_visual_pages_keep_order_and_use_existing_client(monkeypatch,tmp_path):
    monkeypatch.setattr(visual_ocr,'settings',SimpleNamespace(VIDEO_VL_API_KEY='test',VIDEO_VL_BASE_URL='test',VIDEO_VL_MODEL_NAME='test',OCR_OUTPUT_DIR=str(tmp_path)))
    monkeypatch.setattr(visual_ocr,'render_pages',lambda _:['page1','page2'])
    monkeypatch.setattr(visual_ocr,'vl_profile',lambda:'existing-profile')
    calls=[]
    class Fake:
        async def chat(self,messages,**kwargs):
            calls.append((messages,kwargs))
            return ChatResponse(content=f'页{len(calls)}')
    monkeypatch.setattr(visual_ocr,'LLMClient',Fake)
    assert asyncio.run(visual_ocr.read_visual_paper('test.pdf'))=='页1\n\n页2'
    assert calls[0][1]['profile']=='existing-profile'
    assert calls[0][0][1]['content'][1]['image_url']['detail']=='high'
    assert len(list(tmp_path.glob('exam-visual-*.md')))==1


def test_missing_visual_config_is_explicit_failure(monkeypatch):
    monkeypatch.setattr(visual_ocr,'settings',SimpleNamespace(VIDEO_VL_API_KEY='',VIDEO_VL_BASE_URL='',VIDEO_VL_MODEL_NAME=''))
    with pytest.raises(ValueError,match='配置不完整'):
        asyncio.run(visual_ocr.read_visual_paper('test.pdf'))


def test_empty_page_is_not_reported_success(monkeypatch,tmp_path):
    monkeypatch.setattr(visual_ocr,'settings',SimpleNamespace(VIDEO_VL_API_KEY='test',VIDEO_VL_BASE_URL='test',VIDEO_VL_MODEL_NAME='test',OCR_OUTPUT_DIR=str(tmp_path)))
    monkeypatch.setattr(visual_ocr,'render_pages',lambda _:['page1'])
    monkeypatch.setattr(visual_ocr,'vl_profile',lambda:'existing-profile')
    class Fake:
        async def chat(self,*args,**kwargs):
            return ChatResponse(content='')
    monkeypatch.setattr(visual_ocr,'LLMClient',Fake)
    with pytest.raises(ValueError,match='转录为空'):
        asyncio.run(visual_ocr.read_visual_paper('test.pdf'))
