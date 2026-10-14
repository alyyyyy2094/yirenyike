"""独立数字OCR交叉核验：不根据知识点推断数字，不改浮点数或不完整列表。"""
import re
import subprocess

LOCAL_LIST=re.compile(r'^\s*(\d{1,3})[.、][.(\[{ ]*(\d+(?:[,，.]\d+){4,})[)\]}]',re.M)
MODEL_LIST=re.compile(r'[({\[]\s*(\d+(?:\s*[,，、]\s*\d+){4,})\s*[)}\]]')


def local_lists(text):
    found={}
    for m in LOCAL_LIST.finditer(text):
        found.setdefault(m.group(1),[]).append(tuple(re.findall(r'\d+',m.group(2))))
    return {key:values[0] for key,values in found.items() if len(values)==1}


def reconcile_lists(markdown,first,second):
    left,right=local_lists(first),local_lists(second)
    edits=[]
    candidates = list(MODEL_LIST.finditer(markdown))
    numbered = list(re.finditer(r'^\s*(\d{1,3})[、.．]', markdown, re.M))
    for m in candidates:
        headers=list(re.finditer(r'^\s*(\d{1,3})[、.．]',markdown[:m.start()],re.M))
        if not headers:continue
        number=headers[-1].group(1)
        # 同页同号、多序列或非整数序列语境无法唯一定位，禁止跨题借用读数。
        candidate_numbers = [next((header.group(1) for header in reversed(numbered)
                                   if header.start() < candidate.start()), None) for candidate in candidates]
        if candidate_numbers.count(number) != 1:
            continue
        end = next((header.start() for header in numbered if header.start() > m.start()), len(markdown))
        start = headers[-1].end()
        if sum(start <= candidate.start() < end for candidate in candidates) != 1:
            continue
        if not re.search(r'序列|关键字|节点|结点|数组|元素', markdown[start:m.start()]):
            continue
        source=left.get(number)
        observed=tuple(re.findall(r'\d+',m.group(1)))
        # 两种布局模式读数一致、完整整数列表、至少6项且只差一项才修订。
        if not source or source!=right.get(number) or len(source)!=len(observed) or len(source)<6:continue
        if sum(a!=b for a,b in zip(source,observed))!=1:continue
        edits.append((m.start(1),m.end(1),'，'.join(source)))
    for start,end,value in reversed(edits):markdown=markdown[:start]+value+markdown[end:]
    return markdown


def numeric_text(command,image,psm):
    result=subprocess.run([*command,'stdin','stdout','-l','eng','--psm',str(psm),'-c',
                           'tessedit_char_whitelist=0123456789,，.()[]{}'],
                          input=image,capture_output=True,timeout=60,check=True)
    return result.stdout.decode('utf-8')
