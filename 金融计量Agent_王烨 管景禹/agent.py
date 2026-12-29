# agent.py —— Agent 主循环 + Reflection（系统心脏）
# 相比老师例子：结构化工具调用 / 自检回环 / Trace / 双模式提示词
import os
import re
import json
import time
import uuid

import llm
import tools
import tracer

ROOT = os.path.dirname(os.path.abspath(__file__))
_sys_cache = {}
_qid_index = None  # 题号反查索引，惰性加载
_qtables = None    # 表→文件路径，惰性加载


def _load_qdata_index():
    """加载 data/qdata/索引.json（questions + tables），只加载一次。"""
    global _qid_index, _qtables
    if _qid_index is None:
        try:
            with open(os.path.join(ROOT, "data", "qdata", "索引.json"),
                      encoding="utf-8") as f:
                raw = json.load(f)
            _qid_index = raw.get("questions", {})
            _qtables = raw.get("tables", {})
        except Exception:
            _qid_index, _qtables = {}, {}
    return _qid_index


def _load_qid_index():
    return _load_qdata_index()


def _norm_q(text):
    """题干归一化：去空白/标点，取前 N 字做匹配键。"""
    return re.sub(r"[\s，,。.、；;：:（）()【】\[\]\"'\-—－]+", "", str(text or ""))


def detect_qid(text):
    """从输入里识别题号，返回 'Q01' 形式或 None。
    1) 显式题号：Q01 / q1 / 第1题 / 【Q07】 / 第 07 题
    2) 题干反查：用归一化前缀匹配 data/qdata/索引.json 里的 question
    """
    s = str(text or "")
    # 显式题号（避免匹配到年份 2023 之类，要求 Q 后 1-3 位或"第N题"）
    m = re.search(r"【?\bQ(\d{1,3})\b】?", s, re.I)
    if not m:
        m = re.search(r"第\s*(\d{1,3})\s*题", s)
    if m:
        n = int(m.group(1))
        if 1 <= n <= 100:
            return f"Q{n:02d}"
    # 题干反查
    key = _norm_q(s)
    if len(key) < 8:
        return None
    best, best_len = None, 0
    for qid, info in _load_qid_index().items():
        qkey = _norm_q(info.get("question", ""))
        if len(qkey) < 8:
            continue
        # 互相前缀匹配（用户可能发 question 或 question+tasks）
        if (key.startswith(qkey) or qkey.startswith(key)) and len(qkey) > best_len:
            best, best_len = qid, len(qkey)
    return best


def _card_snippets(qid, limit=1800):
    """把卡片里的第一段读取代码抽出来，直接塞进提示。
    实测：模型经常一次 read_file 卡片都不做，自己瞎写读法（Q18 连错 10 次、Q01 连报
    IndentationError 12 次）。直接把能跑的代码给它，比再三叮嘱"先读卡片"有效。"""
    p = os.path.join(ROOT, "data", "qdata", "cards", f"{qid}.md")
    try:
        t = open(p, encoding="utf-8").read()
    except OSError:
        return ""
    blocks = re.findall(r"```python\n(.*?)```", t, re.S)
    if not blocks:
        return ""
    code = blocks[0].strip()
    if len(code) > limit:
        code = code[:limit] + "\n# ……（已截断，完整代码见卡片）"
    return ("【卡片里的读取代码（直接照抄执行，不要自创读法）】\n"
            "```python\n" + code + "\n```\n")


def _files_of(qid):
    """返回该题在 qdata 索引里登记的数据文件路径。"""
    info = _load_qid_index().get(qid, {})
    out = []
    for tid in info.get("table_ids", []):
        for fo in (_qtables or {}).get(tid, {}).get("files", []):
            out.append(fo["path"])
    return out


def _data_entry_hint(qid, text=""):
    """识别到题号后，前置给模型的取数引导（只在未显式给路径时）。
    关键：直接给出该题的确切文件路径，防止模型自己瞎猜文件名（实测会猜 data/qdata/Q01/中国电信.csv）。"""
    files = _files_of(qid)
    raw = str(text or "")

    # ① 沿用题：题干写"沿用 Q08"时，数据在上题的表里，本题号下没有文件
    if not files:
        m = re.search(r"沿用\s*\**\s*(Q\d{2,3})", raw)
        if m:
            files = _files_of(m.group(1))
            if files:
                qsrc = m.group(1)
                flist = "\n".join(f"   - {p}" for p in files)
                return (
                    f"【系统提示】本题是 {qid}，数据沿用 {qsrc}，本题号下没有独立数据文件。"
                    f"必须读下面的文件实算（不要找 {qid}_b1.csv）：\n{flist}\n"
                    f"硬性要求：① 直接 pd.read_csv(path, encoding='utf-8-sig')，不要 skiprows；"
                    f"② 先 print(df.shape, len(df))，样本量以 len(df) 为准（题面「N 行」含表头）；"
                    f"③ 所有数字必须来自 run_code 输出。\n\n"
                    + _card_snippets(qsrc)
                )

    # ② 真正的知识题：没有数据、也没有沿用
    if not files:
        n_digits = len(re.findall(r"\d+\.\d+", raw))
        # 题干自带表格（材料题）：数据就在题面，别再说"没有数据"
        if "【题干内嵌表格】" in raw or n_digits >= 4:
            return (
                f"【系统提示】本题是题库第 {qid} 题，**数据以题干中的表格给出**（不另有数据文件）。\n"
                f"禁止 read_file 翻目录、禁止 list_files 扫盘、禁止用 run_code 读任何文件；"
                f"但**允许 run_code 做纯计算**（把题干数字写进代码，如用 scipy 算 p 值、算比率），"
                f"算完把中间结果 print 出来再引用。\n"
                f"硬性要求：① 结论里的每个数字都必须能在题干表格中找到，或由表格数字四则运算得出；"
                f"② 报 p 值必须真算，不许写\"p=0.05\"；"
                f"③ 不许因为\"没有数据文件\"而拒答——题干已经给了数据；"
                f"④ 表格没覆盖的引申问题（方法判断、口径理由）照常按知识作答。\n\n"
            )
        return (
            f"【系统提示】本题是题库第 {qid} 题，属纯概念/口径题，题干没有给任何数值。\n"
            f"禁止 run_code 找文件、禁止 read_file 翻目录、禁止 list_files 扫盘；"
            f"直接从题干与知识库作答；结论里不许出现具体数值，写清公式与口径即可。\n"
            f"题干里的每一个提问（含\"为什么/如何理解\"）都必须回答，不许因为缺数据整题作废。\n\n"
        )

    flist = "\n".join(f"   - {p}" for p in files)
    return (
        f"【系统提示】本题是题库第 {qid} 题。配套数据已按题号切好，本题的确切数据文件是：\n"
        f"{flist}\n"
        f"硬性要求：① 只能用上面这些路径，**禁止自己拼路径或猜文件名**（如 data/qdata/Q01/中国电信.csv 是错的）；"
        f"② 先用 read_file 读 data/qdata/cards/{qid}.md 拿到读取代码，再 run_code 执行；"
        f"③ 若卡片里 CSV 首行已是列名，直接 pd.read_csv(path, encoding='utf-8-sig')，不要 skiprows；"
        f"④ 禁止凭记忆给数字，所有数字必须来自 run_code 输出；"
        f"⑤ 题面写的「数据已内嵌」可能只是节选（出现省略号即为节选），节选算不出完整结果时必须读上面文件；"
        f"⑥ 题面「（N 行）」包含表头，观测数用 len(df) 核对。\n\n"
        + _card_snippets(qid)
    )


def build_system(mode, cfg):
    """按模式读取系统提示词并注入工具清单（带缓存，读一次即可）。"""
    if mode not in _sys_cache:
        fn = "system_answer.md" if mode == "answer" else "system_paper.md"
        with open(os.path.join(ROOT, "prompts", fn), encoding="utf-8") as f:
            tpl = f.read()
        with open(os.path.join(ROOT, "prompts", "tool_spec.md"), encoding="utf-8") as f:
            spec = f.read()
        _sys_cache[mode] = tpl.replace("{cwd}", cfg["cwd"]) + "\n\n# 可用工具\n" + spec
    return _sys_cache[mode]


# 工具名清单：识别“想调工具却没按 JSON 输出”的跑偏输出
_TOOL_NAMES = ("run_code", "read_file", "list_files", "rag_search",
               "memory_get", "memory_set", "save_artifact")

_JSON_FORMAT_HINT = (
    "你上一步想调用工具，但没有按 JSON 协议输出，程序无法执行。"
    "请只输出一个 JSON 对象，形如：\n"
    "{\"tool\": \"工具名\", \"args\": {\"参数名\": \"参数值\"}}\n"
    "硬性要求：单行、前后不加任何文字、不要用代码块包裹。"
    "需要计算就直接给 run_code 的 JSON，不要先把代码写成文字。"
)


def classify(reply):
    """把模型输出分为三类，返回 (kind, payload)：
    - tool  : payload 是可执行的工具调用 dict（含裸代码兜底恢复）
    - retry : payload 是纠偏指令，让模型重出 JSON
    - final : payload 为 None，真正的最终回答
    """
    call = tools.parse_tool(reply)
    if call is not None:
        return "tool", call

    # 兜底一：出现明显代码信号 → 直接把裸代码包装成 run_code 执行
    if tools.looks_like_code(reply):
        code = tools.extract_code(reply)
        if code:
            return "tool", {"tool": "run_code", "args": {"code": code},
                            "_recovered": True}

    # 已按三段式完整作答 → 视为最终回答，不再判格式跑偏
    # （否则"计算过程"里写一句"用 run_code 读取数据"就会被打回，白烧 2 次重试）
    if _has_three_parts(reply):
        return "final", None

    # 兜底二：确实"像在调工具"但 JSON 不合法 → 判为格式跑偏，回灌纠偏
    low = (reply or "").lower()
    looks_like_call = ('"tool"' in low or "'tool'" in low or
                       re.search(r"(%s)\s*[:：]?\s*\{" % "|".join(_TOOL_NAMES), low))
    if any(n in low for n in _TOOL_NAMES) and looks_like_call:
        return "retry", _JSON_FORMAT_HINT

    return "final", None


# ---- 强制取数守卫 ----------------------------------------------------------
# 问题：glm-4-flash 这类模型"自认为会算"，看到题直接凭记忆/心算给数字，
#       一步工具都不调（steps=0）。实测 Q01 真值均值 -0.0024，模型报 +0.0016，
#       连正负号都反了 —— 评测出来的正确率会是假的。
# 对策：题干里出现数字任务（有数据文件/要算统计量）时，若模型一次工具都没调
#       就直接给最终答案，把答案打回，强制它先 run_code 真算。最多拦 2 次，
#       防止模型死活不调导致死循环。
_NEED_CALC_HINTS = (
    "计算", "收益", "均值", "平均值", "中位数", "标准差", "方差", "相关系数",
    "回归", "系数", "p值", "p 值", "检验", "统计量", "样本", "描述性", "极大",
    "极小", "最大", "最小", "年化", "波动", "夏普", "累计", "协方差", "t值",
    "t 值", "F值", "R方", "R²", "CAR", "AR", "DA", "ROA", "ROE", "胜率",
)
# 明显是纯概念题（不需要取数）的信号，命中则不拦
_CONCEPT_ONLY = (
    "为什么", "简述", "说明其区别", "有什么区别", "定义是什么", "名词解释",
    "原理", "试述", "论述", "谈谈理解",
)

_FORCE_CALC_HINT = (
    "【强制要求】这道题要求数值结果，但你没有调用任何工具就直接给出了数字。"
    "数字必须由 run_code 真实计算得出，禁止心算或凭记忆作答。"
    "请立刻按下面步骤执行：\n"
    "1) 先用 read_file 读 data/qdata/cards/Qxx.md（xx=题号）拿到确切文件路径与读取代码；"
    "严禁自行猜测 data/exam_data/ 下的文件名，那些文件不存在；\n"
    "2) 再用 run_code 按卡片里的代码读取真实数据，先 print(df.shape, list(df.columns), df.head(3)) "
    "核对列名，再计算所需统计量，print 出关键结果；\n"
    "3) 拿到真实数字后，再用中文三段式给出结论。\n"
    "只输出一个工具调用的 JSON，不要直接给最终答案。"
)

_FORCE_CALC_HINT_TABLE = (
    "【强制要求】这道题的数据已经以表格形式写在题干里，但你没有做任何计算就直接给出了数字。"
    "凭心算或改写尾数得出的比率一律算错。请立刻执行：\n"
    "1) 用 run_code 把题干表格中的原值直接写进代码（不要读文件，也不要找文件）；\n"
    "2) print 出每个中间量（分子、分母、比率），例如 "
    "`print('资产负债率', 负债合计/资产总计)`、`print('有息负债', 短期借款+一年内到期的非流动负债+长期借款+应付债券)`；\n"
    "3) 报 p 值时用 scipy（如 `chi2.sf(H, df)`）；\n"
    "4) 拿到 run_code 的真实输出后再写中文三段式结论，数字与输出逐位一致。\n"
    "只输出一个工具调用的 JSON，不要直接给最终答案。"
)


def _force_calc_hint(qid, raw):
    """表格题给专门的打回提示：读卡片/找文件对它毫无意义，只会继续空转。"""
    text = str(raw or "")
    if qid and not _files_of(qid) and (
            "【题干内嵌表格】" in text or len(re.findall(r"\d+\.\d+", text)) >= 4):
        return _FORCE_CALC_HINT_TABLE
    return _FORCE_CALC_HINT

# ---- 三段式格式守卫 ----------------------------------------------------------
# 问题：部分题目最终回答只有一段结论，缺"二、计算过程""三、数据出处"。
# 对策：final 时检查三段标题是否齐全，缺则打回补齐一次（只拦 1 次，避免过多 API 调用）。
_THREE_PARTS = ("一、结论", "二、计算过程", "三、数据出处")
_FORMAT_HINT = (
    "【格式强制要求】你的回答缺少三段式结构。最终答案必须严格包含这三段，一段都不能少：\n"
    "一、结论\n二、计算过程\n三、数据出处\n"
    "即使概念题也要写全：二、计算过程写推理/公式/口径依据，三、数据出处写“题干数据/知识库”。"
    "请按三段式重新组织后输出，不要遗漏任何一段。"
)


def _has_three_parts(reply):
    """最终回答是否含三段标题（兼容中英文标点与“结论：”之类的变体）。"""
    s = str(reply or "")
    def has(*words):
        return any(w in s for w in words)
    return (has("一、结论", "一、 结论", "一.结论", "一、结论：", "结论：", "一、结论:") and
            has("二、计算过程", "二、 计算过程", "二.计算过程", "计算过程：") and
            has("三、数据出处", "三、 数据出处", "三.数据出处", "数据出处："))


def _needs_calc(user_input):
    """题干是否是数值计算题（需要真算）。"""
    q = str(user_input or "")
    if any(k in q for k in _CONCEPT_ONLY) and not any(
            k in q for k in ("计算", "均值", "标准差", "回归", "系数")):
        return False
    return any(k in q for k in _NEED_CALC_HINTS)


# ---- 参考结果剔除 ----------------------------------------------------------
# 问题：Q32 题干写了"（参考结果：两窗评估段 CAR 分别约 +8% 与 −19%）"，
#       模型零工具调用直接抄这两个数当自己的结果，评测会虚高。
# 对策：送进模型前把标注为"参考结果"的括号段整段删掉；原题库文件不动。
_REF_HINT_RE = re.compile(r"[（(]\s*参考结果[^）)]*[）)]")


def _strip_ref_hints(text):
    return _REF_HINT_RE.sub("", str(text or ""))


# ---- 数字溯源闸门 ----------------------------------------------------------
# 问题：Q11 工具已返回 分众传媒 19.3534 / 五粮液 19.8152 / 贵州茅台 29.4163，
#       模型仍写"五粮液 29.4163、宁德时代 7.0951"，z 值法一个没算就报"2 家"。
# 对策：final 时把回答里带小数点的数值与工具输出比对（允许四舍五入与 ×100/÷100
#       的百分数换算），对不上的就打回一次，要求真算或删掉。只查两位以上小数，
#       避免年份、序号、样本量这类小整数误伤。
_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_TRACE_HINT = (
    "【数字溯源未通过】你的回答里有数值在工具输出中找不到：%s。\n"
    "规则：回答里的每个数值都必须在 run_code 输出原文里出现（可四舍五入，百分数可 ×100/÷100 换算）。\n"
    "请先用 run_code 把这些量真正算出来并 print，再引用——**不许为了通过检查把数字删光**；"
    "数值题的结论必须给出具体数字（统计量、系数、p 值、样本量）。\n"
    "只有该量在数据里根本不存在时，才允许省略，并在「三、数据出处」说明缺什么。"
)

_EMPTY_NUM_HINT = (
    "【缺少数值结果】这是数值题，但你的结论里没有任何具体数字。\n"
    "请用 run_code 把题目要求的量算出来并 print（至少包含：统计量/系数、p 值、样本量 N），"
    "再按三段式重写答案。只讲方法不给数 = 未作答。"
)


def _untraced_numbers(reply, steps):
    """返回回答里对不上工具输出的数值列表（最多 6 个）。"""
    ev = "\n".join(str(s.get("result", {}).get("output", ""))
                   for s in steps if s.get("result"))
    if not ev.strip():
        return []
    pool = []
    for t in _NUM_RE.findall(ev):
        try:
            pool.append(float(t))
        except ValueError:
            pass
    bad = []
    for t in _NUM_RE.findall(str(reply or "")):
        if "." not in t:
            continue
        d = len(t.split(".")[1])
        if d < 2:
            continue
        try:
            v = float(t)
        except ValueError:
            continue
        if any(round(x * k, d) == round(v, d) for x in pool for k in (1, 100, 0.01)):
            continue
        bad.append(t)
    return sorted(set(bad))[:6]


# ---- 失败诊断守卫 / 放弃拦截 ------------------------------------------------
# 问题：Q18 连续 10 次报同一个 ParserError 后直接"读取失败"收尾；Q32 连报 9 次
#       TypeError 后放弃。铁律 11 要求重试，但模型只会原地改代码，不会换诊断方式。
# 对策：① 同一工具连续失败 3 次 → 注入一次"先诊断再改码"的指令；
#       ② 最终答案里出现"无法计算/读取失败"这类放弃结论 → 打回一次，要求降级作答。
_FAIL_STREAK_HINT = (
    "【停止盲试】同一个工具已连续失败 3 次。不要再改一行代码重试，先做诊断：\n"
    "1) 用 read_file 直接读该文件的头 30 行；\n"
    "2) 用 run_code 打印 repr(open(path, encoding='utf-8').read()[:800])，看清真实分隔符与结构；\n"
    "3) 打印真实列名：list(df.columns)，与卡片给的列名逐项对照；\n"
    "4) 再换一种读法（非规整表按行 split、sep=None+engine='python'、编码试 utf-8-sig/gbk）。\n"
    "诊断清楚后再写一次代码，不要继续盲改。"
)
_GIVEUP_MARKS = ("无法计算", "读取失败", "无法提供", "无法完成", "数据格式不符", "无法正确读取",
                 "缺失", "缺该", "缺少该", "不含", "未提供", "无法构造", "无法获取", "不可得",
                 "无法估计", "没有该字段", "未做回归", "未执行回归", "无法进行回归", "整题放弃")
_GIVEUP_HINT = (
    "【不许直接放弃】你的回答出现了「无法计算/读取失败」这类结论，但工具还有可行的下一步：\n"
    "1) 先用 read_file 或 run_code 把原始文件的前 30 行/前 800 字符打印出来，看清真实结构；\n"
    "2) 换读法（逐行 split、sep=None、不同编码、pd.read_table、open().read() 后手工解析）；\n"
    "3) 若确实缺数据，就用已有信息给出可计算的部分（题干数值/描述统计表），并写清缺什么、补到后怎么算。\n"
    "只有 1、2 都做完仍失败，才允许保留放弃结论，并附具体报错原文与已尝试方案。\n"
    "特别注意：写「缺××名单/缺××字段/数据中不含××」之前，必须逐条回答——\n"
    "a) 这个量能不能用现有原始科目自己算出来（如总资产、净利润→ROA）？\n"
    "b) 上游题（如 Q76/Q92/Q93）已经算出的中间结果能不能直接复用？\n"
    "c) 题干是否授权了替代口径（如无成分股名单→用市值前 300 近似；无工资→用成本增速）？\n"
    "a/b/c 任一成立就不许放弃。"
)

# 第二次拦截：更硬，直接点名"必须给数"
_GIVEUP_HINT2 = (
    "【第二次拦截：本题你仍然在写“缺数据/无法计算”】工具还有预算，必须继续算。\n"
    "现在按顺序执行，每做完一步把输出贴出来：\n"
    "1) run_code 打印候选文件的实际列名：pd.read_csv(path, nrows=0).columns.tolist()；\n"
    "2) 确认所需字段在哪张表（财务报表原始科目 d03/d04/d05，或指标表 d06a—d06e）；\n"
    "3) 字段不在本表就去别的表取，字段名不同就按中文名找近似列；\n"
    "4) 仍然缺，就用题干授权的替代口径或上游题产物，算出核心统计量并标注口径偏离。\n"
    "禁止再输出「无法计算」「缺××」作为结论；至少给出一个实算数字（样本量/系数/统计量/覆盖率）。"
)

def _is_giveup(reply, steps):
    """判断这条回复是不是"以缺数据为由放弃"。
    要求：出现放弃类措辞，且成功执行过的 run_code 少于 4 次（真试够了就不再打回，
    避免把"确实做不到"的题反复空转烧钱）。"""
    txt = str(reply or "")
    if not any(m in txt for m in _GIVEUP_MARKS):
        return False
    ok_runs = sum(1 for s in steps if s.get("result", {}).get("ok"))
    return ok_runs < 4



# ---- 收尾装配 ----------------------------------------------------------------
# 问题：步数用尽 / 防空转触发 break 后会走"强制收尾"，但收尾只调一次模型就返回，
#       且上下文最后一句是"如需继续请调用工具"，与收尾指令打架。实测 10 题（Q66/Q69/
#       Q76/Q78/Q82/Q83/Q85/Q93/Q94/Q96）收尾时又回了 run_code 的 JSON，程序照单全收，
#       再经 textclean 清洗就成了 "tool": "run_code", "args": "code": ... 的碎片，判 0 分。
# 对策：① 收尾前把模型最后一条回复补进 assistant，清掉残留语境；
#       ② 收尾最多试 3 次，每次校验"是不是答案"，不是就重来；
#       ③ 三次都不行，用最后一次成功的工具输出兜底，至少交得出部分结果与局限。
_WRAPUP_HINT = (
    "不要调用工具、不要输出代码。立刻按三段式给出最终答案，并且：\n"
    "① 只写题目要的结论、计算过程、数据出处；严禁写「我正在尝试…」「由于读取失败…」"
    "「将重新编写代码」这类过程叙述（那会被判为未作答）；\n"
    "② 只要工具已经返回过任何数据，就用它算出能算的部分，把数字写进结论；\n"
    "③ 一个数都没算出来的，也必须基于题干给出的数据给出量化估算并标明假设，"
    "不许只交一段「无法完成」的说明。"
)
_WRAPUP_HINT_AGAIN = (
    "刚才那条回复不是答案，是工具调用的碎片。现在工具已经全部禁用。"
    "只能输出中文三段式：一、结论 / 二、计算过程 / 三、数据出处。"
    "数字只能引用上文工具输出里已经出现过的，算不出的就写「未完成，缺 XX」，"
    "不许再出现 tool、args、code、import 这类字样。"
)
_WRAPUP_HINT_HARD = (
    "最后一次机会。禁止任何 JSON、禁止任何代码、禁止任何英文函数名。"
    "直接写三段中文，每段至少两行。哪怕只算出一个数，也要把它写成结论。"
)


def _looks_like_answer(text):
    """收尾回复是否真是一份答案（而不是又一段工具调用 JSON / 代码碎片）。"""
    t = str(text or "").strip()
    if len(t) < 200:
        return False
    if tools.parse_tool(t) is not None:
        return False
    if '"tool"' in t[:300].lower():
        return False
    if t.lstrip().startswith("```") and "run_code" in t[:300]:
        return False
    return _has_three_parts(t) or t.count("\n") >= 4


def _fallback_answer(steps):
    """三次收尾都失败时的兜底：把最后一次成功的工具输出原样交出，标清局限。"""
    ok = [s for s in steps if s["result"].get("ok") and s["result"].get("output")]
    body = ok[-1]["result"]["output"][-1500:] if ok else "（本条无成功工具输出）"
    return ("一、结论\n\n本题在步数预算内未完成完整计算，以下仅就已执行成功的部分说明，"
            "未完成的检验明确标注为「未完成」，不作结论。\n\n"
            "二、计算过程\n\n最后一次成功执行的输出：\n\n```\n" + body + "\n```\n\n"
            "三、数据出处\n\n数据取自题干指定路径；上述输出为 run_code 原始返回，未经改写。")


def agent(user_input, cfg, mode="answer", history=None, trace_id=None):
    trace_id = trace_id or uuid.uuid4().hex[:8]
    history = history or []
    # 题号感知：没显式给数据路径时，自动识别题号并前置取数引导
    effective_input = user_input
    if mode == "answer":
        _clean = _strip_ref_hints(user_input)
        if _clean != user_input:
            tracer.log(trace_id, "ref_hint_stripped", {"removed": len(user_input) - len(_clean)})
            effective_input = _clean
    qid = detect_qid(effective_input) if mode == "answer" else None
    if qid:
        # 以前这里是 "data/qdata" not in input 才注入，导致题库原文（自带路径）几乎全部跳过注入，
        # 卡片代码等于白写。现在无条件注入：提示只是附加说明，不会和题干冲突。
        effective_input = _data_entry_hint(qid, effective_input) + str(effective_input)
        tracer.log(trace_id, "qid_detected", {"qid": qid})
    messages = [
        {"role": "system", "content": build_system(mode, cfg)},
    ] + history[-12:] + [{"role": "user", "content": effective_input}]
    steps = []
    last_reply = ""      # 模型最近一条回复（收尾时要回灌，清掉"请继续调用工具"的语境）
    format_retries = 0
    max_retries = 2
    calc_nudges = 0
    format_nudges = 0    # 三段式格式打回次数（最多 1 次）
    num_nudges = 0       # 数字溯源打回次数（最多 1 次）
    fail_streak = 0      # 同一工具连续失败次数
    fail_hint_sent = False
    giveup_nudges = 0    # 放弃拦截次数（最多 1 次）
    empty_num_nudges = 0 # 数值题却零数值的打回次数（最多 1 次）
    last_bad = None      # 上一次"数字溯源不过"的集合，用于识别改不动的死循环
    last_sig = None      # 上一次工具调用签名（防空转）
    repeat_hits = 0
    need_calc = mode == "answer" and _needs_calc(user_input)

    for i in range(cfg["max_steps"]):
        t0 = time.time()
        reply = llm.chat(_slim(messages), cfg)
        last_reply = reply
        tracer.log(trace_id, "llm_reply", {"step": i, "reply": reply[:600], "sec": round(time.time() - t0, 2)})

        kind, payload = classify(reply)

        # 格式跑偏：给纠偏机会，不把这段输出当答案
        if kind == "retry":
            if format_retries < max_retries:
                format_retries += 1
                tracer.log(trace_id, "format_retry", {"step": i, "retry": format_retries})
                messages.append({"role": "assistant", "content": reply})
                messages.append({"role": "user", "content": payload})
                continue
            # 重试耗尽：停止纠偏，交给下方强制收尾，避免死循环
            tracer.log(trace_id, "format_retry_exhausted", {"step": i})
            break

        if kind == "tool":
            call = payload
            recovered = call.pop("_recovered", False)
            # 防空转：连续两次完全相同的调用 → 不再重复执行，直接逼它收尾
            # （失败的重试也算：Q01/Q17 都出现过同一段错代码连发 10 次以上）
            sig = json.dumps({"t": call.get("tool"), "a": call.get("args")},
                             ensure_ascii=False, sort_keys=True)
            if steps and sig == last_sig:
                repeat_hits += 1
                tracer.log(trace_id, "repeat_call", {"step": i, "n": repeat_hits,
                                                     "prev_ok": steps[-1]["result"].get("ok")})
                if repeat_hits >= 2:
                    break  # 反复空转，直接进入强制收尾
                messages.append({"role": "assistant", "content": reply})
                messages.append({"role": "user", "content":
                                 ("这段代码刚刚已经执行失败过，原样重发结果不会变。"
                                  "先按报错清单诊断（打印真实列名/文件前 30 行），换一种写法。"
                                  if not steps[-1]["result"].get("ok") else
                                  "这个工具调用与上一步完全相同、结果也已拿到，无需重复。"
                                  "请立即用中文三段式（结论/计算过程/数据出处）给出最终结论，不要再调用工具。")})
                continue
            last_sig = sig
            t1 = time.time()
            result = tools.dispatch(cfg, call)
            steps.append({"tool": call["tool"], "args": call.get("args"),
                          "result": result, "sec": round(time.time() - t1, 2),
                          "recovered": recovered})
            tracer.log(trace_id, "tool_call", {"call": call, "result": result,
                                               "recovered": recovered,
                                               "sec": round(time.time() - t1, 2)})
            # Reflection：把执行结果（尤其错误）回灌，让模型自我修正
            feedback = ("工具执行结果：\n" + result["output"] + "\n" +
                        ("执行失败，请检查代码/参数后重试，或换一种方法。"
                         if not result["ok"] else
                         "如需继续请调用工具；若已完成请用中文给出最终结论（勿再调工具、勿输出代码文字）。"))
            if not result["ok"]:
                fail_streak += 1
                if fail_streak >= 3 and not fail_hint_sent:
                    fail_hint_sent = True
                    tracer.log(trace_id, "fail_streak_hint", {"step": i, "n": fail_streak})
                    feedback += "\n\n" + _FAIL_STREAK_HINT
            else:
                fail_streak = 0
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user", "content": feedback})
            continue

        # kind == "final"：真正的最终回答
        # 强制取数守卫：数值题但一步工具都没调 → 打回，要求先真算
        if need_calc and not steps and calc_nudges < 2:
            calc_nudges += 1
            tracer.log(trace_id, "force_calc", {"step": i, "nudge": calc_nudges})
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user",
                             "content": _force_calc_hint(qid, effective_input)})
            continue

        # 放弃拦截：答案里出现"无法计算/缺××"且成功跑过的代码太少 → 最多打回两次
        if (mode == "answer" and giveup_nudges < 2
                and _is_giveup(reply, steps)):
            giveup_nudges += 1
            tracer.log(trace_id, "force_no_giveup",
                       {"step": i, "nudge": giveup_nudges, "reply": reply[:150]})
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user",
                             "content": _GIVEUP_HINT if giveup_nudges == 1 else _GIVEUP_HINT2})
            continue

        # 数值题却一个数都没有 → 打回一次（治"只讲方法不给数"）
        if (mode == "answer" and need_calc and steps and empty_num_nudges < 1
                and not re.search(r"\d+\.\d+", str(reply))):
            empty_num_nudges += 1
            tracer.log(trace_id, "force_numbers", {"step": i, "reply": reply[:150]})
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user", "content": _EMPTY_NUM_HINT})
            continue

        # 三段式格式守卫：缺段 → 打回补齐一次
        if mode == "answer" and not _has_three_parts(reply) and format_nudges < 1:
            format_nudges += 1
            tracer.log(trace_id, "force_format", {"step": i, "reply": reply[:200]})
            messages.append({"role": "assistant", "content": reply})
            messages.append({"role": "user", "content": _FORMAT_HINT})
            continue

        # 数字溯源闸门：回答里的数值必须能在工具输出里找到，对不上就打回一次
        if mode == "answer" and steps and num_nudges < 1:
            bad = _untraced_numbers(reply, steps)
            # 同一个"对不上"的集合第二次出现 → 说明它改不动了，再打回只会空转（Q10 曾转 15 分钟）
            if bad and bad != last_bad:
                last_bad = bad
                num_nudges += 1
                tracer.log(trace_id, "force_trace", {"step": i, "bad": bad})
                messages.append({"role": "assistant", "content": reply})
                messages.append({"role": "user", "content": _TRACE_HINT % "、".join(bad)})
                continue
            if bad:
                tracer.log(trace_id, "force_trace_giveup", {"step": i, "bad": bad})

        tracer.log(trace_id, "final", {"reply": reply[:600]})
        return {"reply": reply, "steps": steps, "trace_id": trace_id}

    # 超过最大步数 / 重试耗尽，强制收尾
    # 先把模型最后一条回复补进 assistant：否则上下文停在"如需继续请调用工具"，
    # 与"不要调用工具"的收尾指令互相矛盾，模型会继续回工具 JSON（Q66 实测）。
    if last_reply:
        messages.append({"role": "assistant", "content": last_reply})
    messages.append({"role": "user", "content": _WRAPUP_HINT})
    final = ""
    for k in range(3):
        cand = llm.chat(messages, cfg)
        tracer.log(trace_id, "wrapup_try", {"n": k + 1, "reply": cand[:400]})
        if _looks_like_answer(cand):
            final = cand
            break
        messages.append({"role": "assistant", "content": cand})
        messages.append({"role": "user",
                         "content": _WRAPUP_HINT_AGAIN if k == 0 else _WRAPUP_HINT_HARD})
    used_fallback = False
    if not final:
        used_fallback = True
        final = _fallback_answer(steps)
    tracer.log(trace_id, "final_forced", {"reply": final[:600],
                                          "fallback": used_fallback})
    return {"reply": final, "steps": steps, "trace_id": trace_id}


# ---------------- 省 token：压缩历史里较早的工具输出 ----------------
_TOOL_PREFIX = "工具执行结果："


def _slim(messages, keep_recent=2, head=260):
    """把较早的"工具执行结果"消息压成摘要，只保留最近 keep_recent 条完整。
    为什么安全：数字溯源校验 _untraced_numbers 用的是 steps（原始结果），不看 messages。"""
    idx = [i for i, m in enumerate(messages)
           if m.get("role") == "user" and str(m.get("content", "")).startswith(_TOOL_PREFIX)]
    cut = idx[:-keep_recent] if keep_recent else idx
    out = None
    for i in cut:
        c = str(messages[i].get("content", ""))
        if "…（早期输出已压缩" in c:
            continue
        if out is None:
            out = list(messages)
        out[i] = {"role": "user",
                  "content": c[:head] + "\n…（早期输出已压缩；需要其中数字请重跑一次代码）"}
    return out or messages
