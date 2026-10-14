"""字母列表的独立数量核对：不拿不完整的本地读数覆盖原题。"""
import re
import subprocess

_LETTERS = re.compile(r'字母\s*([A-Za-z0-9\s,，、]+)组成')


def alphabet_text(command, image, psm):
    result = subprocess.run([*command, 'stdin', 'stdout', '-l', 'chi_sim+eng', '--psm', str(psm)],
                            input=image, capture_output=True, timeout=60, check=True)
    return result.stdout.decode('utf-8')


def mark_alphabet_disagreement(markdown, first, second):
    model = list(_LETTERS.finditer(markdown))
    left, right = list(_LETTERS.finditer(first)), list(_LETTERS.finditer(second))
    # 仅唯一列表能定位；本地也会将a读成8/3，不能据此替换任何字母。
    if len(model) != 1 or len(left) != 1 or len(right) != 1:
        return markdown
    count = lambda match: len(re.findall(r'[A-Za-z0-9]', match.group(1)))
    observed, a, b = count(model[0]), count(left[0]), count(right[0])
    if a == b and a >= 6 and observed != a:
        note = f'【字母序列需原图核验：本地两模式均读到{a}项，与视觉转录{observed}项不同；不自动补删字母】'
        end = model[0].end()
        return markdown[:end] + note + markdown[end:]
    return markdown
