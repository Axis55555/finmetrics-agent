# textclean.py —— 把回答里的 LaTeX / Markdown 标记清洗成「人能直接读」的普通文本
#
# 为什么需要它：
#   想把 \frac{a}{b} 排成漂亮的分式，必须让浏览器额外加载数学渲染库（KaTeX）。
#   但演示环境里这个库经常加载不到（离线、缓存、旧页面、端口被旧进程占），
#   一旦没加载，用户看到的就是 \frac \sigma 这种代码原文 —— 比不渲染更糟。
#
# 本模块在【服务器返回答案之前】就把公式翻译成普通字符：
#   \frac{A}{B}  ->  (A)/(B)        \sqrt{x}  ->  √(x)
#   \sigma -> σ   \sum -> Σ   \bar{x} -> x̄     \times -> ×
#   \( \) \[ \] $$ $  ->  去掉       ### / **  ->  去掉
# 于是不管浏览器是新版还是缓存旧版、有没有网、库加没加载，
# 看到的都是同一份干净文字。不依赖任何前端资源。
#
# 开关：AGENT_MATH=plain（默认，清洗）/ raw（保留原文，给前端 KaTeX 渲染）

import re

# 希腊字母与运算符
SYM = {
    "sigma": "σ", "Sigma": "Σ", "sum": "Σ", "prod": "Π",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ",
    "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π",
    "rho": "ρ", "epsilon": "ε", "varepsilon": "ε",
    "phi": "φ", "omega": "ω", "tau": "τ", "chi": "χ",
    "infty": "∞", "partial": "∂", "nabla": "∇",
    "times": "×", "cdot": "·", "div": "÷", "pm": "±", "mp": "∓",
    "approx": "≈", "neq": "≠", "leq": "≤", "geq": "≥",
    "equiv": "≡", "sim": "∼", "propto": "∝", "in": "∈",
    "notin": "∉", "subset": "⊂", "cup": "∪", "cap": "∩",
    "degree": "°", "ldots": "…", "dots": "…", "cdots": "⋯",
    "rightarrow": "→", "leftarrow": "←", "Rightarrow": "⇒",
    "to": "→", "land": "∧", "lor": "∨", "neg": "¬",
    "left": "", "right": "", "big": "", "Big": "",
    "quad": " ", "qquad": "  ", ",": " ", ";": " ", "!": "",
}

SUP = {"0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
       "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
       "n": "ⁿ", "i": "ⁱ", "+": "⁺", "-": "⁻"}


def _sup(m):
    return SUP.get(m.group(1), "^" + m.group(1))


def clean(text):
    t = str(text or "")

    # 1) 去掉常见「只起包裹作用」的命令，保留内容
    for _ in range(6):
        new = re.sub(
            r"\\(?:text|mathrm|mathbf|mathit|mathsf|mathtt|operatorname|"
            r"mathbb|mathcal|boldsymbol|overline|underline|boxed|emph)\{([^{}]*)\}",
            r"\1", t)
        if new == t:
            break
        t = new

    # 2) \sqrt{...} -> √(...)   （由内向外反复）
    for _ in range(6):
        new = re.sub(r"\\sqrt\{([^{}]*)\}", lambda m: "√(" + m.group(1) + ")", t)
        if new == t:
            break
        t = new

    # 3) \bar{x} / \hat{x} / \vec{x} -> 组合字符
    t = re.sub(r"\\(?:bar|overline)\{([^{}]*)\}", lambda m: m.group(1) + "\u0304", t)
    t = re.sub(r"\\hat\{([^{}]*)\}", lambda m: m.group(1) + "\u0302", t)
    t = re.sub(r"\\vec\{([^{}]*)\}", lambda m: m.group(1) + "\u20d7", t)

    # 4) \frac{A}{B} -> (A)/(B)  （由内向外逐层消解，支持嵌套）
    #    循环内顺便去掉上下标的花括号，否则 \frac{\sum_{i=1}^{n}...}{n-1}
    #    分子会带花括号而匹配不到，最终分子分母粘成一团。
    for _ in range(12):
        new = re.sub(r"_\{([^{}]*)\}", lambda m: "_" + m.group(1), t)
        new = re.sub(r"\^\{([^{}]*)\}", lambda m: "^(" + m.group(1) + ")", new)
        new = re.sub(r"\\sqrt\{([^{}]*)\}", lambda m: "√(" + m.group(1) + ")", new)
        new = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}",
                     lambda m: "(" + m.group(1) + ")/(" + m.group(2) + ")", new)
        if new == t:
            break
        t = new

    # 5) 转义字符
    for a, b in ((r"\%", "%"), (r"\_", "_"), (r"\&", "&"),
                 (r"\$", "$"), (r"\{", "{"), (r"\}", "}"),
                 (r"\\,", " "), (r"\\", "\n")):
        t = t.replace(a, b)

    # 6) 希腊字母 / 运算符 / 其余 LaTeX 命令
    def _cmd(m):
        name = m.group(1)
        return SYM.get(name, "")

    t = re.sub(r"\\([A-Za-z]+)", _cmd, t)

    # 7) 上标：^2 -> ² ；^{...} -> ^(...)   （下标保留 _x 形式，统一好读）
    t = re.sub(r"\^\{(\+?-?\w+)\}", lambda m: "^(" + m.group(1) + ")", t)
    t = re.sub(r"\^([0-9ni+\-])", _sup, t)
    t = re.sub(r"_\{([^{}]*)\}", lambda m: "_" + m.group(1), t)

    # 8) 去掉数学定界符
    for a in (r"\[", r"\]", r"\(", r"\)", "$$", "$"):
        t = t.replace(a, "")

    # 9) Markdown 标记（清洗后是纯文本，标题/粗体只留文字）
    t = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", t)
    t = t.replace("**", "").replace("__", "")
    t = re.sub(r"(?m)^\s{0,3}(?:---+|\*\*\*+|\* \* \*)\s*$", "", t)
    t = re.sub(r"(?m)^\s*\*\s+", "- ", t)

    # 10) 残留花括号、多余空白
    t = t.replace("{", "").replace("}", "")
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()
