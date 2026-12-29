# evaluator.py —— 批量评测器（A 负责）
# 评测口径权威源：knowledge/数据字典.md 第 9 节（A/B 冻结 2026-12-08）。
# 冻结口径：核心数值相对误差 ≤1% 且方向一致；样本量/计数要求一致；
#   p 值只看 0.05/0.01 显著性方向；开放题按「方法/口径/结论/局限」要点给分；
#   部分正确 0.5；方法对但口径不同且已声明、可复核，给部分分不判错。
# 评分三档：全对 1.0 / 部分对 0.5 / 全错 0.0。逐题可用 type/tolerance/points 覆盖。
import csv
import json
import os
import re
import time

import agent as agent_mod

ROOT = os.path.dirname(os.path.abspath(__file__))
QPATH = os.path.join(ROOT, "data", "questions.json")
RPATH = os.path.join(ROOT, "reports", "accuracy.csv")

# ===== 评测口径（对齐数据字典第 9 节，逐题可覆盖）=====
EVAL_SPEC = {
    "rel_tol": 0.01,      # 核心数值相对误差 ≤1%
    "partial": 0.5,       # 部分正确固定给 0.5
    "strict_pass": 1.0,   # 得分达到 1.0 才记「完全正确」
    "sleep": 0.3,         # 每题间隔（秒）——工程参数，规避智谱限速，非口径
}


def _nums(s):
    """抽取数字（含负号、小数、科学计数法）。"""
    return [float(x) for x in re.findall(r'-?\d+\.?\d*(?:[eE][+-]?\d+)?', str(s))]


def _close(a, b, spec):
    """核心数值命中：相对误差 ≤1% 且方向一致（同号）。
    a=Agent 回答里的数，b=标准答案里的数。b≈0 时用绝对兜底防除零
    （数值稳定性，不是口径放宽）。"""
    same_sign = (a >= 0) == (b >= 0)
    if abs(b) < 1e-9:
        within = abs(a - b) <= 1e-6
    else:
        within = abs(a - b) / abs(b) <= spec["rel_tol"]
    return within and same_sign


def grade_numeric(reply, answer, spec):
    """数值题三档：全命中 1.0 / 部分命中 0.5 / 全不中 0.0。
    贪心匹配，容忍回答里数字顺序不同。"""
    got, exp = _nums(reply), _nums(answer)
    if not exp:
        return 0.0
    used, hit = set(), 0
    for e in exp:
        for i, g in enumerate(got):
            if i in used:
                continue
            if _close(g, e, spec):
                hit += 1
                used.add(i)
                break
    if hit == len(exp):
        return 1.0
    if hit > 0:
        return spec["partial"]
    return 0.0


def _grams(s):
    """中文/英文字符 2-gram，用于无要点标注时的开放题覆盖度。"""
    s = re.sub(r'[^\u4e00-\u9fa5a-z0-9]', '', str(s).lower())
    return set(s[i:i + 2] for i in range(len(s) - 1))


def grade_open(reply, answer, spec, points=None):
    """开放题三档：要点全中 1.0 / 部分中 0.5 / 全不中 0.0。
    - 有 points（[[别名1,别名2], ...]）：每个要点组命中任一关键词即算该要点对；
      建议按「方法 / 口径 / 结论 / 局限」四组标注；只要命中任一要点即给部分分，
      落实「方法对但口径不同且已声明可复核，给部分分不判错」。
    - 无 points：回退到标准答案 2-gram 覆盖度，按比例落到三档。
    """
    if points:
        hit = sum(1 for grp in points if any(str(k) in str(reply) for k in grp))
        if hit == len(points):
            return 1.0
        return spec["partial"] if hit > 0 else 0.0
    ag, rg = _grams(answer), _grams(reply)
    if not ag:
        return 0.0
    cov = len(ag & rg) / len(ag)
    if cov >= 0.8:
        return 1.0
    return spec["partial"] if cov >= 0.3 else 0.0


def guess_type(answer):
    """未标 type 时自动判断：数字字符占比高→数值题，否则开放题。"""
    nums = _nums(answer)
    digits = "".join(re.findall(r'\d+\.?\d*', str(answer)))
    if nums and len(digits) / max(1, len(str(answer))) > 0.15:
        return "numeric"
    return "open"


def grade_one(reply, q, spec):
    """统一评分入口。返回 (score 0~1, type)。"""
    qtype = q.get("type") or guess_type(q["answer"])
    sp = dict(spec)
    if isinstance(q.get("tolerance"), dict):
        sp.update(q["tolerance"])
    if qtype == "numeric":
        return grade_numeric(reply, q["answer"], sp), qtype
    return grade_open(reply, q["answer"], sp, q.get("points")), qtype


def load_questions():
    if not os.path.exists(QPATH):
        raise FileNotFoundError(f"未找到题库：{QPATH}。请把题库存成 data/questions.json")
    return json.load(open(QPATH, encoding="utf-8"))


def evaluate(cfg, limit=None, verbose=True):
    qs = load_questions()
    if limit:
        qs = qs[:limit]
    spec = dict(EVAL_SPEC)
    rows, total = [], 0.0
    strict = 0
    for q in qs:
        # 关键：只给题干，绝不把答案告诉 Agent
        res = agent_mod.agent(q["question"], cfg, mode="answer")
        score, qtype = grade_one(res["reply"], q, spec)
        total += score
        passed = score >= spec["strict_pass"]
        strict += int(passed)
        rows.append([q.get("id", ""), qtype, q["question"][:50], q["answer"],
                     res["reply"][:200].replace("\n", " "), round(score, 3),
                     "√" if passed else "✗", res["trace_id"]])
        if verbose:
            print(f"[{rows[-1][0]}] {qtype} {score:.2f} {'√' if passed else '✗'}  {rows[-1][2][:30]}")
        time.sleep(spec["sleep"])

    os.makedirs(os.path.dirname(RPATH), exist_ok=True)
    with open(RPATH, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["题号", "题型", "题干", "标准答案", "Agent回答(截断)", "得分", "完全正确", "trace_id"])
        w.writerows(rows)

    n = len(qs)
    rate = total / n if n else 0            # 平均得分率（三档计入）
    strict_rate = strict / n if n else 0    # 满分率（得分达到 1.0 才算完全正确）
    if verbose:
        print(f"\n平均得分率：{rate:.1%}   满分率：{strict_rate:.1%}   "
              f"({strict}/{n})   报告：{RPATH}")
    return {"correct": strict, "total": n, "rate": rate,
            "avg_score": rate, "strict_rate": strict_rate,
            "report": RPATH}


if __name__ == "__main__":
    # 无 API 的口径自测：直接验证三档评分 + 方向一致
    demo = [
        ("数值全对", "均值300.00 中位数300.00 标准差81.65", "均值 300.00，中位数 300.00，标准差 81.65", None),
        ("数值部分对", "均值300.00 中位数999 标准差81.65", "均值 300.00，中位数 300.00，标准差 81.65", None),
        ("数值方向错", "系数为 -0.35", "系数为 0.35", None),
        ("开放要点全中", "应选DID，前提是平行趋势假设", "经典 DID（双重差分），核心前提是平行趋势假设",
         [["DID", "双重差分"], ["平行趋势"]]),
        ("开放要点半中", "应选DID", "经典 DID（双重差分），核心前提是平行趋势假设",
         [["DID", "双重差分"], ["平行趋势"]]),
    ]
    for name, reply, answer, points in demo:
        q = {"answer": answer}
        if points:
            q["type"], q["points"] = "open", points
        score, typ = grade_one(reply, q, EVAL_SPEC)
        print(f"[{name}] type={typ} score={score:.2f}")
