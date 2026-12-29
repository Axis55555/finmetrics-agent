# executor.py —— 代码执行沙箱（继承老师，加固安全）
import os
import re
import subprocess
import sys
import tempfile
import textwrap

# 教学级安全拦截：禁止删库、起子进程、联网等危险调用（别上公网）
DANGEROUS = re.compile(
    r'\b(os\.system|subprocess|shutil\.rmtree|rm\s+-rf|socket|requests\.get|urllib\.request)\b'
)


def _ensure_last_expr_prints(code):
    """末行若是裸表达式（不会产生 stdout），自动包成 print，保证结果回传。"""
    lines = code.split("\n")
    idx = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip()), None)
    if idx is None:
        return code
    last = lines[idx].strip()
    skip = ("#", "print(", "return", "import ", "from ", "def ", "class ", "if ",
            "for ", "while ", "with ", "try", "except", "finally", "elif", "else:",
            "break", "continue", "pass")
    if (last.startswith(skip) or ";" in last or last.endswith(":")
            or re.match(r"^[A-Za-z_][\w\.\[\]'\"]*\s*=[^=]", last)):
        return code
    indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
    lines[idx] = f"{indent}print({last})"
    return "\n".join(lines)


def run_python(code, cwd, timeout=120):
    # 兼容模型把代码整体双重转义：整段里一个真实换行都没有、却含字面 \n 时，
    # 还原成真实换行/制表符，避免写入 .py 后变成一行触发 SyntaxError。
    # 正常多行代码（含真实换行）不受影响。
    if "\n" not in code and "\\n" in code:
        code = code.replace("\\n", "\n").replace("\\t", "\t").replace("\\r", "\r")
    # 模型常把卡片里的代码整段带缩进抄下来（首行顶格、其余缩进），直接执行必报
    # IndentationError。先去公共缩进；再兜底：若首行有缩进差异，按"语句块"重排。
    code = textwrap.dedent(code)
    if code and code.split("\n")[0][:1] in (" ", "\t"):
        code = "\n".join(l.lstrip() if l[:1] in (" ", "\t") and i == 0 else l
                         for i, l in enumerate(code.split("\n")))
    code = _ensure_last_expr_prints(code)
    if DANGEROUS.search(code):
        return {"ok": False, "output": "安全拦截：代码含危险调用（os.system/subprocess/rm-rf/联网），禁止执行"}
    fd, path = tempfile.mkstemp(suffix=".py", text=True)
    os.close(fd)
    with open(path, "w", encoding="utf-8") as f:
        f.write(code)
    # MPLBACKEND=Agg：无界面后端，避免画图题弹窗阻塞到 120 秒超时
    env = dict(os.environ, PYTHONIOENCODING="utf-8", MPLBACKEND="Agg")
    try:
        p = subprocess.run(
            [sys.executable, path], cwd=cwd, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
        )
        out, ok = (p.stdout + p.stderr).strip(), p.returncode == 0
    except subprocess.TimeoutExpired:
        out, ok = f"执行超时（>{timeout}秒）", False
    finally:
        os.remove(path)
    # 只留头尾：中间过程不占历史 token（省 API 费用），报错信息通常在末尾
    if len(out) > 1600:
        out = out[:800] + "\n…（中间省略，只保留首尾各 800 字符）…\n" + out[-800:]
    return {"ok": ok, "output": out or "(无输出)"}
