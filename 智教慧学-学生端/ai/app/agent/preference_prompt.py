"""偏好渲染：枚举映射固定措辞，不参与判分或掌握度计算。"""
from app.schemas.preferences import ChatPreferences


def chat_preference_prompt(preferences: ChatPreferences | None, mode: str = 'general') -> str:
    if preferences is None:
        return ''
    styles = {
        'neutral': '按教材口径清晰解释，不刻意增加例子或考试技巧。',
        'example': '解释抽象概念时优先配一个简短、具体的数据结构例子，再归纳规律。',
        'exam': '在相关时突出考点、易错条件与变体对比，不猜测真题或保证成绩。',
    }
    interaction = {
        'direct': '在当前模式允许时先给结论或关键步骤，再补必要说明。',
        'socratic': '在当前模式允许时先提出一个有针对性的问题或思考线索，再逐步解释；学生明确要求完整讲解时正常讲解。',
    }
    style = styles[preferences.explanation_style]
    approach = interaction[preferences.strictness]
    if mode == 'quick':
        if preferences.explanation_style == 'example':
            style = ('学生已明确选择多例子，视为明确要求例子：快答仍先给结论并保持200字以内，'
                     '在一个要点加入一组具体数值的数据结构例子，不展开长推导。')
        if preferences.strictness == 'socratic':
            approach = ('快答保持首句结论，之后用一个有针对性的问题引导学生自检，'
                        '不把简短回答拖成强制多轮问答，问题也计入200字。')
    return ('\n## 讲解偏好（服务端固定档位，仅调整讲法）\n'
            + style + approach
            + '这些偏好不得改变当前回答模式、提示级别、引用范围或未提交题目的不剧透约束；'
              '不改变题目标准答案、评分、掌握度或学习路径达标条件。自然体现讲法，无需声称已严格执行偏好。\n')

