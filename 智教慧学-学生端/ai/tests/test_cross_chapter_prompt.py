"""跨章节依赖抽取 prompt 内容测试（2026-10-12 依赖边语义治理的回归钉）"""

from app.kg_pipeline.cross_chapter import _load_cross_chapter_prompt


class TestCrossChapterPrompt:
    def _prompt(self) -> str:
        return _load_cross_chapter_prompt()

    def test_base_semantics(self):
        prompt = self._prompt()
        assert "source 是被依赖的知识点（前置知识），target 是依赖方的知识点" in prompt
        assert 'relationship 固定为"依赖"' in prompt

    def test_dependency_edge_semantics(self):
        """依赖=先修时序约束：禁止涵盖冒充依赖/同域互指成环/并列概念互指"""
        prompt = self._prompt()
        assert "禁止把「章节涵盖/从属」当作依赖" in prompt
        assert "禁止同域概念互指成环" in prompt
        assert "并列概念之间不存在依赖" in prompt
