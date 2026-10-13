"""试卷原页转录：复用现有VL profile和LLM客户端，不推断或作答。"""
import asyncio
import base64
import io
import uuid
from pathlib import Path

from app.config import settings
from app.engines.llm.client import LLMClient
from app.video_pipeline.note_generator import vl_profile

INSTRUCTION = """逐字转录试卷页面为Markdown，不解题、不修正原题、不补猜数字。
保留中文大题标题（例如一、单项选择题）、每道题的原题号、所有选项及分值。
数字、字母、代码、指数、下标必须按图像抄录，14不能改为4，∞不能改为0。
表格完整转为Markdown表格，邻接矩阵逐行完整转为LaTeX或表格。
图无法在文本中展示时，逐条列出图中的顶点、边、方向和权值，置于对应题干，
例如【图1：无向边A-B、A-C...】；看不清的部分写【待核对】，禁止推断不存在的边。
共同题干和小问全部保留，不拆题。忽略装订栏、页码等非试题文字。仅输出转录文本。"""


def render_pages(path: str) -> list[str]:
    import pypdfium2 as pdfium
    pages=[]
    with pdfium.PdfDocument(path) as doc:
        if len(doc)>20:
            raise ValueError("视觉试卷解析最多20页，请拆分上传")
        for page in doc:
            bitmap=page.render(scale=2)
            try:
                image=bitmap.to_pil()
                image.thumbnail((2200,3000))
                buf=io.BytesIO(); image.convert('RGB').save(buf,format='JPEG',quality=95)
                pages.append(base64.b64encode(buf.getvalue()).decode('ascii'))
            finally:
                bitmap.close(); page.close()
    return pages


async def read_visual_paper(path: str) -> str:
    if not all((settings.VIDEO_VL_API_KEY,settings.VIDEO_VL_BASE_URL,settings.VIDEO_VL_MODEL_NAME)):
        raise ValueError("视觉试卷解析已启用但现有视觉模型配置不完整")
    pages=await asyncio.to_thread(render_pages,path)
    llm=LLMClient()
    texts=[]
    for index,image in enumerate(pages,1):
        response=await llm.chat([
            {'role':'system','content':INSTRUCTION},
            {'role':'user','content':[{'type':'text','text':f'转录第{index}页，共{len(pages)}页。'},
                                    {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+image,'detail':'high'}}]}],
            profile=vl_profile(),temperature=0)
        if not response.content or not response.content.strip():
            raise ValueError(f"第{index}页视觉转录为空，请核对后重试")
        texts.append(response.content.strip())
    markdown='\n\n'.join(texts)
    output=Path(settings.OCR_OUTPUT_DIR)
    output.mkdir(parents=True,exist_ok=True)
    (output/('exam-visual-'+uuid.uuid4().hex+'.md')).write_text(markdown,encoding='utf-8')
    return markdown
