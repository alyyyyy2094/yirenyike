"""学习资源选项归一化：题库可能存字典或列表，模型契约只收字符串列表。"""


def normalize_options(value) -> list[str]:
    if isinstance(value, dict):
        return [f"{key}. {item}" for key, item in value.items()]
    if isinstance(value, list):
        return [str(item) for item in value]
    return []
