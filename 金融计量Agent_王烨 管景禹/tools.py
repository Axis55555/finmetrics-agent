# tools.py —— 工具注册表 + 分发器（结构化工具调用，替代老师的正则抓代码）
import json
import os

import executor
import knowledge
import memory

ROOT = os.path.dirname(os.path.abspath(__file__))


def _extract_json_objects(text):
    """扫描文本，提取所有顶层平衡的 {...} 片段。
    用花括号计数而非正则，才能处理 args 这种嵌套对象，且能跳过字符串里的花括号。"""
    out, depth, start, in_str, esc = [], 0, -1, False, False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == '\\':
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == '{':
            if depth == 0:
                start = i
            depth += 1
        elif ch == '}':
            depth = max(0, depth - 1)
            if depth == 0 and start >= 0:
                out.append(text[start:i + 1])
                start = -1
    return out


def recover_named_tool(text):
    """容错：模型常把工具调用写成文字里内嵌的 `read_file {"path": ...}`
    —— tool 名在 JSON 外面，JSON 里只有 args。这里把它恢复成合法调用。
    也兼容 tool 名后跟中文冒号、代码块包裹等情况。返回 dict 或 None。"""
    import re
    s = text or ""
    names = "|".join(re.escape(n) for n in HANDLERS)
    # 形如：read_file {"path": "..."}  /  `run_code` {"code": "..."}  /  read_file：{...}
    for m in re.finditer(r"(`?" + names + r"`?)\s*[:：]?\s*(\{.*?\})", s, re.S):
        name = m.group(1).strip("` ")
        frag = m.group(2)
        try:
            args = json.loads(frag)
        except Exception:
            continue
        if isinstance(args, dict) and name in HANDLERS:
            return {"tool": name, "args": args, "_recovered": True}
    return None


def parse_tool(text):
    """解析工具调用；返回 dict 表示要调工具，返回 None 表示这是最终回答。"""
    for frag in _extract_json_objects(text or ""):
        try:
            obj = json.loads(frag)
        except Exception:
            continue  # 这段不是合法 JSON，继续看下一段
        if isinstance(obj, dict) and obj.get("tool") in HANDLERS:
            return obj
    # 兜底：tool 名写在 JSON 外面的变形输出
    return recover_named_tool(text)


# ---- 容错层：识别“没按 JSON 输出、但明显想跑代码”的变形输出 ----------------
# glm-4-flash 等模型常输出“中文说明 + run_code + 裸代码”，解析不出 JSON。
# 下面两个函数把这种输出兜底成一次真实的 run_code 调用，避免工具被当成答案。
_CODE_SIGNALS = (
    "import pandas", "import numpy", "import statsmodels", "from statsmodels",
    "pd.read_csv", "pd.DataFrame", "pd.Series", "read_csv(",
    "print(", ".describe(", ".mean()", "df =", "df=",
)


def looks_like_code(text):
    """文本里是否出现明显的 Python 代码信号。"""
    if not text:
        return False
    low = text.lower()
    return any(sig.lower() in low for sig in _CODE_SIGNALS)


def extract_code(text):
    """从“先说话 + run_code + 裸代码”的输出里提取可执行的 Python 代码。
    优先取 ```python 代码块；否则从第一行代码开始截到结尾；并尽量保证有 print 输出。
    """
    import re
    s = text or ""
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", s, re.S)
    if m:
        code = m.group(1).strip()
    else:
        lines = s.splitlines()
        start = None
        for i, ln in enumerate(lines):
            st = ln.strip()
            if (st.startswith("import ") or st.startswith("from ")
                    or re.match(r"^[A-Za-z_]\w*\s*=", st)
                    or st.startswith("print(")):
                start = i
                break
        if start is None:
            return None
        code = "\n".join(lines[start:]).strip()
    if not code:
        return None
    # 若整段代码没有任何 print，尝试把末尾的纯表达式包成 print，保证有结果回传
    if "print(" not in code:
        cl = code.splitlines()
        for j in range(len(cl) - 1, -1, -1):
            st = cl[j].strip()
            if not st or st.startswith("#"):
                continue
            if (st.startswith(("import ", "from ", "def ", "class ", "for ",
                               "if ", "while ", "return ", "else:", "elif "))
                    or "=" in st or st.endswith(":")):
                break
            cl[j] = "print(" + st + ")"
            code = "\n".join(cl)
            break
    return code


HANDLERS = {}


def register(name):
    def deco(fn):
        HANDLERS[name] = fn
        return fn
    return deco


@register("run_code")
def _run_code(cfg, code=""):
    return executor.run_python(code, cfg["cwd"])


@register("read_file")
def _read_file(cfg, path=""):
    # 注意：cfg["cwd"] 可能是正斜杠（C:/...），而 normpath 返回反斜杠（C:\...），
    # 直接字符串 startswith 比较会永远失败，导致所有读取被误判为"越界"。
    # 统一用 realpath + normcase 归一化后再比较（Windows 下大小写也不敏感）。
    root = os.path.normcase(os.path.realpath(cfg["cwd"]))
    p = os.path.normcase(os.path.realpath(os.path.join(cfg["cwd"], path)))
    if not (p == root or p.startswith(root + os.sep)):
        return {"ok": False, "output": "安全拦截：禁止读取工作目录外的文件"}
    try:
        return {"ok": True, "output": open(p, encoding="utf-8", errors="replace").read()[:12000]}
    except Exception as e:
        return {"ok": False, "output": f"读取失败: {e}"}


@register("list_files")
def _list_files(cfg, dir="."):
    # 与 read_file 一致：归一化后再比前缀，防止 dir=".." 列出工作目录外的东西
    root = os.path.realpath(cfg["cwd"])
    base = os.path.realpath(os.path.join(cfg["cwd"], dir))
    if not (os.path.normcase(base) == os.path.normcase(root) or
            os.path.normcase(base).startswith(os.path.normcase(root) + os.sep)):
        return {"ok": False, "output": "安全拦截：禁止列出工作目录外的目录"}
    out = []
    for root_dir, _, files in os.walk(base):
        for f in files:
            out.append(os.path.relpath(os.path.join(root_dir, f), root))
    return {"ok": True, "output": "\n".join(out)[:8000] or "(空目录)"}


@register("rag_search")
def _rag(cfg, query=""):
    return {"ok": True, "output": knowledge.search(query)}


@register("memory_get")
def _mget(cfg, key=""):
    return {"ok": True, "output": memory.get(key)}


@register("memory_set")
def _mset(cfg, key="", value=""):
    memory.set(key, value)
    return {"ok": True, "output": "已记住"}


@register("save_artifact")
def _save(cfg, name="result.txt", content=""):
    # 兑现 tool_spec 承诺：name 可带子目录，如 tables/reg_baseline.md
    base = os.path.join(cfg["cwd"], "outputs")
    p = os.path.normpath(os.path.join(base, name))
    # 安全线：规范化后必须仍在 outputs/ 内，防止 ../ 越界
    # 同样要归一化后再比较（正/反斜杠差异会让 startswith 误判）
    rb = os.path.normcase(os.path.realpath(base))
    rp = os.path.normcase(os.path.realpath(p))
    if not (rp == rb or rp.startswith(rb + os.sep)):
        return {"ok": False, "output": "安全拦截：禁止写到 outputs/ 目录外"}
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(str(content))
    return {"ok": True, "output": f"已保存 outputs/{name}"}


def dispatch(cfg, call):
    """执行工具调用，永不向主循环抛异常。"""
    try:
        return HANDLERS[call["tool"]](cfg, **call.get("args", {}))
    except Exception as e:
        return {"ok": False, "output": f"工具执行出错: {e}"}
