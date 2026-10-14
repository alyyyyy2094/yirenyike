"""试卷原页转录：复用现有VL profile和LLM客户端，不推断或作答。"""
import asyncio
import base64
import io
import uuid
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.config import settings
from app.engines.llm.client import LLMClient
from app.video_pipeline.note_generator import vl_profile

INSTRUCTION = """逐字转录试卷页面为Markdown，不解题、不修正原题、不补猜数字。
保留中文大题标题（例如一、单项选择题）、每道题的原题号、所有选项及分值。
数字、字母、代码、指数、下标必须按图像抄录，不用上下题数字代替本题数字。
表格完整转为Markdown表格，邻接矩阵逐行完整转为LaTeX或表格。
图无法在文本中展示时，逐条列出图中的顶点、边、方向和权值，置于对应题干，
例如【图1：无向边A-B、A-C...】；看不清的部分写【待核对】，禁止推断不存在的边。
共同题干和小问全部保留，不拆题。忽略装订栏、页码等非试题文字。仅输出转录文本。"""

REVIEW = """依据原页与放大分区逐项复核转录草稿，输出完整修订后的页面Markdown。
逐个核对数字序列，尤其相邻题的输入序列不能互相复制；代码、指数和下标按笔画辨认。
图的每条有向边必须沿线找到箭头尖，分别记录起点、终点和线上权值；只记录实际连线，
不以几何接近推断连接，不把边反向。无法确定的数字或边写【待核对】，不要猜补。
不得解题或根据常识修正原试卷。保留大题与题号。不要用最外层代码围栏包装页面，
只在原卷代码/矩阵需要时使用成对的代码围栏。只输出完整页面转录。"""


def clean_page_markdown(text: str) -> str:
    """只剥页面最外层markdown围栏，保留内部代码块。"""
    lines=text.strip().splitlines()
    if len(lines)>1 and lines[0].strip().lower() in ('```markdown','```md') and lines[-1].strip()=='```':
        return '\n'.join(lines[1:-1]).strip()
    return text.strip()


def validate_visual_response(text: str):
    if re.search(r'Unsupported Image|不支持.{0,8}(?:图像|图片)|无法(?:查看|读取|识别).{0,8}(?:图|图片)|不能(?:查看|读取).{0,8}图片',text,re.I):
        raise ValueError('当前视觉模型未读取到原图，不能生成有效试卷转录')


def remove_unverified_graphs(markdown: str) -> str:
    """模型读边存在实测错误：不将未核准的图关系写成原卷事实。"""
    text=re.sub(r'【(图\s*\d+)\s*[：:][^】]*】',r'【\1：需原图核验，请查看原卷；自动图关系未确认】',markdown)
    return re.sub(r'^(图\s*\d+)[^\n]*(?:边|顶点|权|节点|连线)[^\n]*$',
                  r'【\1：需原图核验，请查看原卷；自动图关系未确认】',text,flags=re.M)


def mark_formula_review(markdown: str) -> str:
    """扫描公式尚未可靠核准：保留转录候选和原页，逐题明牌而不猜指数/底数。"""
    parts = re.split(r'(^\s*\d{1,3}[、.．]\s*(?!\d))', markdown, flags=re.M)
    for index in range(2, len(parts), 2):
        if re.search(r'\$|\\(?:log|frac|sum|sqrt)|[\^⁰¹²³⁴⁵⁶⁷⁸⁹₀-₉]|\blog\b', parts[index]):
            parts[index] = '【公式需原图核验：指数、下标和对数底数未经确认】\n' + parts[index]
    return ''.join(parts)


@dataclass
class RenderedPage:
    pictures: list[str]
    numeric_png: bytes
    native_text: str = ''


def render_pages(path: str) -> list[RenderedPage]:
    import pypdfium2 as pdfium
    pages=[]
    with pdfium.PdfDocument(path) as doc:
        if len(doc)>20:
            raise ValueError("视觉试卷解析最多20页，请拆分上传")
        for page in doc:
            numeric_bitmap=page.render(scale=1.5)
            try:
                numeric_buf=io.BytesIO()
                numeric_bitmap.to_pil().save(numeric_buf,format='PNG')
                numeric_png=numeric_buf.getvalue()
            finally:
                numeric_bitmap.close()
            bitmap=page.render(scale=2)
            try:
                image=bitmap.to_pil()
                width,height=image.size
                # 全页给上下文，重叠分区保留细小数字和箭头；不二值化或改写像素内容。
                views=[image.copy()]+[image.crop((0,int(height*start),width,int(height*min(1,start+.42))))
                                             for start in (0,.29,.58)]
                encoded=[]
                for view in views:
                    view.thumbnail((2200,3000))
                    buf=io.BytesIO(); view.convert('RGB').save(buf,format='JPEG',quality=95)
                    encoded.append(base64.b64encode(buf.getvalue()).decode('ascii'))
                    view.close()
                textpage = page.get_textpage()
                try:
                    native_text = textpage.get_text_range()
                finally:
                    textpage.close()
                pages.append(RenderedPage(encoded,numeric_png,native_text))
            finally:
                bitmap.close(); page.close()
    return pages


async def read_visual_paper(path: str) -> str:
    if not all((settings.VIDEO_VL_API_KEY,settings.VIDEO_VL_BASE_URL,settings.VIDEO_VL_MODEL_NAME)):
        raise ValueError("视觉试卷解析已启用但现有视觉模型配置不完整")
    pages=await asyncio.to_thread(render_pages,path)
    llm=LLMClient()
    texts=[]
    for index,page in enumerate(pages,1):
        images=page.pictures
        pictures=[{'type':'image_url','image_url':{'url':'data:image/jpeg;base64,'+image,'detail':'high'}}
                  for image in images]
        response=await llm.chat([
            {'role':'system','content':INSTRUCTION},
            {'role':'user','content':[{'type':'text','text':f'转录第{index}页，共{len(pages)}页。图片依次为全页、上部、中部、下部重叠分区，只转录一次。'},*pictures]}],
            profile=vl_profile(),temperature=0)
        if not response.content or not response.content.strip():
            raise ValueError(f"第{index}页视觉转录为空，请核对后重试")
        validate_visual_response(response.content)
        draft=clean_page_markdown(response.content)
        review=await llm.chat([
            {'role':'system','content':REVIEW},
            {'role':'user','content':[{'type':'text','text':'需要按原图复核的草稿：\n'+draft},*pictures]}],
            profile=vl_profile(),temperature=0)
        if not review.content or not review.content.strip():
            raise ValueError(f"第{index}页视觉核验为空，请重试")
        validate_visual_response(review.content)
        page_text=clean_page_markdown(review.content)
        from app.exam_pipeline.native_evidence import reconcile_code, reconcile_split_word, read_split_continuation
        page_text = reconcile_code(page_text, page.native_text)
        next_native = pages[index].native_text if index < len(pages) else ''
        if index < len(pages) and not next_native.strip() and '下【待核对】' in page_text and settings.EXAM_NUMERIC_OCR_COMMAND:
            next_native = await asyncio.to_thread(read_split_continuation, settings.EXAM_NUMERIC_OCR_COMMAND, pages[index].numeric_png)
        page_text = reconcile_split_word(page_text, page.native_text, next_native)
        if settings.EXAM_NUMERIC_OCR_COMMAND:
            from app.exam_pipeline.numeric_ocr import numeric_text,reconcile_lists
            image_bytes=page.numeric_png
            first=await asyncio.to_thread(numeric_text,settings.EXAM_NUMERIC_OCR_COMMAND,image_bytes,6)
            second=await asyncio.to_thread(numeric_text,settings.EXAM_NUMERIC_OCR_COMMAND,image_bytes,3)
            page_text=reconcile_lists(page_text,first,second)
            if re.search(r'字母\s*[A-Za-z][A-Za-z\s,，、]+组成', page_text):
                from app.exam_pipeline.alphabet_ocr import alphabet_text,mark_alphabet_disagreement
                try:
                    letters_first=await asyncio.to_thread(alphabet_text,settings.EXAM_NUMERIC_OCR_COMMAND,image_bytes,6)
                    letters_second=await asyncio.to_thread(alphabet_text,settings.EXAM_NUMERIC_OCR_COMMAND,image_bytes,3)
                    page_text=mark_alphabet_disagreement(page_text,letters_first,letters_second)
                except (OSError,TimeoutError,subprocess.SubprocessError):
                    page_text=re.sub(r'(字母\s*[A-Za-z][A-Za-z\s,，、]+组成)',
                                     r'\1【字母序列需原图核验：本地独立核对不可用，不据视觉转录自动解题】',page_text)
        texts.append(f'【原卷页：{index}】\n' + mark_formula_review(remove_unverified_graphs(page_text)))
    markdown='\n\n'.join(texts)
    output=Path(settings.OCR_OUTPUT_DIR)
    output.mkdir(parents=True,exist_ok=True)
    (output/('exam-visual-'+uuid.uuid4().hex+'.md')).write_text(markdown,encoding='utf-8')
    return markdown
