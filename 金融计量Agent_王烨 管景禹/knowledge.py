# knowledge.py —— 知识库检索（零依赖版：纯 Python 关键词打分，开箱即用）
# 如需更精准，可换 sklearn TF-IDF；此版保证不需要额外安装包也能跑。
import os
import re

ROOT = os.path.dirname(os.path.abspath(__file__))
KD = os.path.join(ROOT, "knowledge")
_cache = None


STOP = set("的 了 和 是 在 有 与 及 也 都 就 而 或 一个 什么 怎么 如何 请问 帮我 用 对 把 被".split())


def _tokenize(text):
    """中文按 2-gram + 英文/数字按词切分，够用于小规模检索。"""
    text = text.lower()
    words = re.findall(r'[a-z0-9]+|[\u4e00-\u9fff]', text)
    grams = set()
    # 连续中文串做 2-gram
    for chunk in re.findall(r'[\u4e00-\u9fff]+', text):
        for i in range(len(chunk) - 1):
            g = chunk[i:i + 2]
            if g not in STOP:
                grams.add(g)
    grams.update(w for w in words if w not in STOP and len(w) > 1)
    return grams


def _build():
    global _cache
    docs = []  # (文件名, 段落)
    if os.path.isdir(KD):
        for fn in sorted(os.listdir(KD)):
            if fn.endswith(".md"):
                try:
                    text = open(os.path.join(KD, fn), encoding="utf-8").read()
                except Exception:
                    continue
                for seg in re.split(r'\n\s*\n', text):
                    seg = seg.strip()
                    if len(seg) > 15:
                        docs.append((fn, seg, _tokenize(seg)))
    _cache = docs


def search(query, topk=3):
    global _cache
    if _cache is None:
        _build()
    if not _cache:
        return "（知识库为空，请把训练材料 .md 放进 knowledge/ 目录）"
    q = _tokenize(query)
    scored = []
    for fn, seg, toks in _cache:
        if not toks:
            continue
        score = len(q & toks) / (len(toks) ** 0.5)  # 命中数 / 长度惩罚
        if score > 0:
            scored.append((score, fn, seg))
    scored.sort(reverse=True)
    hits = scored[:topk]
    if not hits:
        return "（知识库中未检索到相关内容）"
    return "\n\n".join(f"[{fn}]\n{seg}" for _, fn, seg in hits)
