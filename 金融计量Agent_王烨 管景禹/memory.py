# memory.py —— 长期记忆（跨会话记住口径、用户偏好）
import json
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
P = os.path.join(ROOT, "state", "memory.json")


def _load():
    os.makedirs(os.path.dirname(P), exist_ok=True)
    if os.path.exists(P):
        try:
            return json.load(open(P, encoding="utf-8"))
        except Exception:
            return {}
    return {}


def get(key):
    return _load().get(key, "（暂无相关记忆）")


def set(key, value):
    d = _load()
    d[key] = value
    with open(P, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


def all_memories():
    return _load()
