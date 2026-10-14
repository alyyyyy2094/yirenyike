"""试卷解析流水线：文档解析 → LLM 拆题 → 知识点挂接

文档解析复用 KGPipeline._parse_document（OCR 补丁、输出目录探测与建图路径
完全一致，PDF 走 OCR_BACKEND=pipeline 本地解析）；MD/TXT 直读。
产出 PaperParseResult（pending_confirm），落 PostgreSQL 由 backend 回写——
本流水线不写 AGE、不写 pgvector，试卷不建图。
"""
import logging
import os
import tempfile
from app.config import settings

from app.exam_pipeline.extractor import PaperExtractor
from app.exam_pipeline.linker import NodeLinker
from app.exam_pipeline.models import PaperParseResult

logger = logging.getLogger(__name__)

# 与试卷上传白名单对齐（backend exam_gateway）：文本类直读，PDF 走 OCR
_TEXT_SUFFIXES = ("md", "txt")


class ExamPipeline:
    def __init__(
        self,
        graph_name: str | None = None,
        extractor: PaperExtractor | None = None,
        linker: NodeLinker | None = None,
    ):
        self.graph_name = graph_name
        self.extractor = extractor or PaperExtractor()
        self.linker = linker or NodeLinker(graph_name=graph_name)
        # 借用 KG 流水线的文档解析路径（含 OCR Windows 中文路径补丁）
        self._doc_parser = None
        # 最近一次解析的试卷 markdown 全文（任务层取走存 Redis，供确认后切片进检索域）
        self.last_markdown = ""

    async def run_from_file(self, file_path: str) -> PaperParseResult:
        suffix = os.path.splitext(file_path)[1].lstrip(".").lower()
        logger.info(f"[Exam] Pipeline start: {file_path} (suffix={suffix})")
        try:
            if suffix in _TEXT_SUFFIXES:
                with open(file_path, "r", encoding="utf-8") as f:
                    md_text = f.read()
            elif suffix == "pdf":
                if settings.EXAM_VISUAL_OCR_ENABLED:
                    from app.exam_pipeline.visual_ocr import read_visual_paper
                    md_text = await read_visual_paper(file_path)
                    self.last_markdown = md_text
                    result = await self.run_from_markdown(md_text, preserve_parents=True)
                    for question in result.questions:
                        question.content += "\n\n【扫描原卷自动转录：数字、公式和图关系请对照原卷核验；转录不等于标准答案。】"
                    return result
                # 复用 KGPipeline._parse_document：OCR 服务调用、结果目录探测一致
                from app.kg_pipeline.pipeline import KGPipeline

                self._doc_parser = self._doc_parser or KGPipeline(graph_name=self.graph_name)
                with tempfile.TemporaryDirectory() as tmpdir:
                    md_text = await self._doc_parser._parse_document(file_path, tmpdir)
            else:
                return PaperParseResult(status="failed", error=f"不支持的试卷格式: .{suffix}")
        except Exception as e:
            logger.error(f"[Exam] Document parsing failed: {e}", exc_info=True)
            return PaperParseResult(status="failed", error=f"文档解析失败: {e}")

        self.last_markdown = md_text
        return await self.run_from_markdown(md_text)

    async def run_from_markdown(self, markdown_text: str, preserve_parents: bool = False) -> PaperParseResult:
        try:
            questions = await self.extractor.extract(markdown_text)
            if preserve_parents:
                from app.exam_pipeline.source_structure import assemble_source_questions
                questions = assemble_source_questions(markdown_text, questions)
        except Exception as e:
            logger.error(f"[Exam] Extraction failed: {e}", exc_info=True)
            return PaperParseResult(status="failed", error=f"拆题失败: {e}")

        linked = await self.linker.link(questions)
        return PaperParseResult(
            status="pending_confirm",
            questions=linked,
            question_count=len(linked),
        )
