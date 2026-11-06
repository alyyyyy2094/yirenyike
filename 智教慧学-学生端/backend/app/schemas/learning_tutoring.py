"""辅导请求与受限内容；身份、权限及调用次数由后端提供。"""
import re
from typing import Annotated, Literal
from pydantic import Field, field_validator, model_validator
from app.schemas.learning_run import RunBody, RunCommand


class RequestTutoring(RunCommand):
    request_kind: Literal['hint', 'explanation']
    student_question: Annotated[str, Field(min_length=1, max_length=1000)]
    knowledge_scope: Literal['current_material', 'related_sources'] = 'current_material'
    reply_to_id: Annotated[str, Field(min_length=1, max_length=64)] | None = None

    @field_validator('student_question')
    @classmethod
    def question(cls, value):
        if not value.strip():
            raise ValueError('请填写具体疑问')
        return value.strip()


class TutoringContent(RunBody):
    text: Annotated[str, Field(min_length=1, max_length=3000)]
    reference_answer_included: bool
    citation_resource_ids: list[str] = Field(max_length=3)
    supplementary_text: Annotated[str, Field(max_length=3000)] = ''
    supplementary_citation_ids: list[str] = Field(default_factory=list, max_length=3)


class TutoringValidationFailure(RunBody):
    stage: Literal['json', 'schema', 'selection', 'citations', 'permission', 'content', 'hint', 'supplementary']
    rule: Literal['invalid_json', 'invalid_schema', 'unknown_choice', 'invalid_citations', 'answer_upgrade',
                  'invalid_content', 'empty_text', 'answer_leak', 'invalid_supplementary', 'untrusted_link']
    fields: list[Literal['$', 'text', 'reference_answer_included', 'citation_resource_ids', 'supplementary_text',
                         'supplementary_citation_ids', 'choice_id', 'supplementary_choice_id']] = Field(max_length=8)
    response_chars: Annotated[int, Field(strict=True, ge=0, le=1_000_000)]
    response_sha256: Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]

    @model_validator(mode='after')
    def matching_rule(self):
        allowed = dict(json={'invalid_json'}, schema={'invalid_schema'}, selection={'unknown_choice'},
            citations={'invalid_citations'}, permission={'answer_upgrade'}, content={'invalid_content', 'empty_text'},
            hint={'answer_leak'}, supplementary={'invalid_supplementary', 'untrusted_link'})
        if self.rule not in allowed[self.stage] or len(set(self.fields)) != len(self.fields):
            raise ValueError('失败审计的阶段、规则或字段不一致')
        return self


def check_tutoring_text(text):
    """拒绝把选择回执冒充理解程度或本人思考过程。"""
    if re.search(r'(说明|表明|证明)你.{0,12}(掌握|理解|学会|抓住|懂得)|你(?:已经|已|现在)(?:掌握|理解|学会|懂得)|你(?:选|选择)\s*[A-Da-d].{0,10}(原因|理由)', text):
        raise ValueError('不能从选择结果推断本人理解或思考原因')
    if re.search(r'(?:完成|处理完)左子树.{0,16}左子树(?:尚)?未处理|(?:各次|所有|每次)回溯(?:返回)?(?:只|都|均)回到已访问', text):
        raise ValueError('回溯规则存在明确矛盾')
    if re.search(r'[左右]孩子\s*[A-Za-z0-9]+\s*(?:是|为)(?:一棵)?空子树', text):
        raise ValueError('实际孩子节点不能同时称为空子树')
    for sentence in re.split(r'[。！？\n]', text):
        if (re.search(r'链栈.{0,80}(?:不存在|没有|不会|永不).{0,8}(?:栈满|上溢|溢出)', sentence) and
            not re.search(r'(?:内存|存储空间)(?:足够|充足)|(?:仍|也)?可能.{0,18}(?:分配(?:节点)?失败|内存耗尽|入栈失败)', sentence)):
            raise ValueError('链栈容量结论须说明内存前提或节点分配失败的可能')
        if (re.search(r'出栈(?:次序|顺序).{0,12}进栈(?:次序|顺序).{0,8}(?:相反|逆序)', sentence) and
            not re.search(r'(?:全部|所有).{0,12}(?:入|进)栈.{0,12}(?:再|后).{0,8}出栈|(?:不能|不可|不应)(?:无条件|笼统)?(?:说|认为).{0,4}出栈', sentence)):
            raise ValueError('整体逆序结论须说明全部先入栈再出栈的前提')


def check_hint(text, options):
    """只拦截明显泄题；语义边界仍需真实输出抽检。"""
    compact = re.sub(r'\W+', '', text).lower()
    if len(text) > 350 or re.search(r'(?<![a-zA-Z])[A-D](?![a-zA-Z])|[甲乙丙丁]选项|正确答案|答案是|应选|选第', text,re.IGNORECASE):
        raise ValueError('提示不能给出选项或完整答案')
    if re.search(r'(?:[A-Za-z0-9]+\s*[,，、→\-]\s*){2,}[A-Za-z0-9]+', text):
        raise ValueError('提示不能输出完整操作或遍历序列')
    for option in options:
        answer_text = re.sub(r'^[A-Da-d][.、:：)）]\s*', '', option)
        candidate = re.sub(r'\W+', '', answer_text).lower()
        if len(candidate) >= 3 and candidate in compact:
            raise ValueError('提示不能复述候选答案')
