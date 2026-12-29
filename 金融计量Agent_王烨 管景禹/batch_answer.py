# -*- coding: utf-8 -*-
"""
批量答题（答题模式，不用 /api/eval；答案交外部 AI 判分）。

用法（先双击 run.bat 启动服务，黑窗口别关）：
    python.exe batch_answer.py                    # 跑全部 100 题（自动新建独立结果目录）
    python.exe batch_answer.py --start 1 --end 10 # 只跑 Q01-Q10
    python.exe batch_answer.py --only Q01,Q02     # 指定题号
    python.exe batch_answer.py --retry            # 强制重跑（新目录本来就全跑，保留兼容）
    python.exe batch_answer.py --resume 答题结果_20261213_180000  # 续跑某个已完成目录

每次运行都会新建一个带时间戳的独立结果目录（outputs/答题结果_YYYYMMDD_HHMMSS/），
历史结果永不覆盖；同时在 outputs/_最新结果.txt 记下本次目录名。
流程：读题库（优先数据内嵌版）→ 取每题 prompt → 逐题 POST /api/chat
      → 每题存 Qxx.md + _汇总.jsonl；失败的题重试 3 次，仍失败记入 _失败.jsonl。
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
# 优先读「数据内嵌版」题库：小表数据已贴进题干、大表给真实路径，agent 不必去找数据。
# 逐级回退：内嵌版 -> 改写版 -> 原始题目库。
BANK_CANDIDATES = [
    HERE / "data" / "题库_数据内嵌版.json",
    HERE / "data" / "题库_改写版.json",
    HERE / "data" / "题库100题_题目.json",
    HERE / "题库100题_题目.json",
]
API = "http://127.0.0.1:8765/api/chat"
OUTDIR = HERE / "outputs" / "答题结果"   # 默认值，main() 会重设为本次独立目录
TIMEOUT = 600       # 单题最长等待秒数（放宽，避免大表题偶发超时）
RETRY = 3           # 单题失败重试次数
RETRY_SLEEP = 3     # 重试间隔秒数


def load_bank():
    for p in BANK_CANDIDATES:
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8-sig"))
            return d["questions"], p
    raise FileNotFoundError(
        "找不到题库文件；请把题库放到桌面交付包或项目 data 目录。")


def _latest_answer(qid):
    d = HERE / "outputs" / "按题号" / qid
    if not d.exists():
        return None
    fs = sorted(d.glob(f"{qid}_*.md"), key=lambda p: p.stat().st_mtime)
    return fs[-1] if fs else None


def _conclusion(md_path, limit=700):
    t = md_path.read_text(encoding="utf-8", errors="ignore")
    i = t.find("## Agent 回答")
    if i > 0:
        t = t[i + 12:]
    j = t.find("一、结论")
    if j > 0:
        t = t[j:]
    return t.strip()[:limit]


def _inject_upstream(prompt, qid):
    """题干引用别的题号时，把那道题已产出的结论摘一段贴进来。
    解题模型本身无跨题记忆（每题独立会话），这里补上"上游结果可读"的能力。"""
    refs = [r for r in re.findall(r"Q\d{2,3}", prompt) if r != qid]
    if not refs:
        return prompt
    ref = refs[0]
    f = _latest_answer(ref)
    if not f:
        return prompt
    return (prompt + f"\n\n【上游题 {ref} 已产出的结论（供口径复用；与本题题干冲突时以本题为准）】\n"
            f"{_conclusion(f)}\n")


def build_question(q):
    """优先直接用内嵌版现成的 prompt（题号+题干+任务+数据已拼好）。
    没有 prompt 时回退：question + tasks + data_location 现拼。"""
    prompt = q.get("prompt")
    if prompt and str(prompt).strip():
        return _inject_upstream(str(prompt), str(q.get("id", "")))
    qid = q["id"]
    parts = [f"【{qid}】" + str(q.get("question", "")).strip()]
    tasks = q.get("tasks") or []
    if tasks:
        parts.append("请完成以下任务：")
        for i, t in enumerate(tasks, 1):
            parts.append(f"{i}. {str(t).strip()}")
    dl = q.get("data_location")
    if dl and str(dl).strip():
        parts.append(str(dl).strip())
    return "\n".join(parts)


def ask(full_q):
    body = json.dumps({"question": full_q, "mode": "answer"}).encode("utf-8")
    req = urllib.request.Request(API, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def save_one(q, full_q, res, idx_path):
    qid = q["id"]
    reply = res.get("reply", "")
    steps = res.get("steps", [])
    tools_used = " → ".join(s.get("tool", "?") for s in steps) or "（无工具调用）"
    md = (f"# {qid} · Agent 答题结果\n\n"
          f"## 题目\n\n{full_q}\n\n"
          f"## Agent 回答\n\n{reply}\n\n"
          f"---\n\n工具调用（{len(steps)} 步）：{tools_used}\n\n"
          f"trace_id：{res.get('trace_id','')}\n")
    (OUTDIR / f"{qid}.md").write_text(md, encoding="utf-8")
    rec = {"id": qid, "question": full_q, "reply": reply,
           "steps": len(steps), "tools": [s.get("tool") for s in steps],
           "trace_id": res.get("trace_id", "")}
    with idx_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return len(steps)


def archive_results(outdir):
    """本轮跑完再留档两份：按日期归档 + 按题号归集（原结果目录保持不动）。
    同时重建 outputs/答题记录索引.csv，任何一轮都能按题号/批次检索到。"""
    try:
        stamp = outdir.name.replace("答题结果_", "")
        day = stamp.split("_")[0]
        md_files = sorted(outdir.glob("Q*.md"))
        if not md_files:
            return
        dst1 = HERE / "outputs" / f"归档_{day}" / f"批次_{stamp}"
        dst1.mkdir(parents=True, exist_ok=True)
        for f in md_files:
            shutil.copy2(f, dst1 / f.name)
            dst2 = HERE / "outputs" / "按题号" / f.stem
            dst2.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst2 / f"{f.stem}_{stamp}.md")
        base = HERE / "outputs" / "按题号"
        lines = ["题号,批次,字节数,文件路径"]
        for qdir in sorted(base.glob("Q*")):
            for f in sorted(qdir.glob("*.md"), key=lambda p: p.stat().st_mtime):
                lines.append(f"{qdir.name},{f.stem.split('_', 1)[-1]},{f.stat().st_size},"
                             f"{f.relative_to(HERE).as_posix()}")
        (HERE / "outputs" / "答题记录索引.csv").write_text("\n".join(lines) + "\n",
                                                       encoding="utf-8-sig")
        print(f"已留档：{dst1}")
        print(f"按题号归集：outputs\\按题号\\  索引：outputs\\答题记录索引.csv")
    except Exception as e:
        print(f"（自动留档失败，不影响本次结果：{e}）")


def main():
    global OUTDIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=100)
    ap.add_argument("--only", default="", help="逗号分隔题号，如 Q01,Q02")
    ap.add_argument("--retry", action="store_true", help="强制重跑（新目录默认全跑，保留兼容）")
    ap.add_argument("--outdir", default="", help="指定结果目录名（默认自动按时间戳新建）")
    ap.add_argument("--resume", default="", help="续跑已有结果目录（目录名）")
    args = ap.parse_args()

    # 决定本次独立结果目录：每次新建时间戳目录，历史永不覆盖
    if args.resume:
        OUTDIR = HERE / "outputs" / args.resume
        if not OUTDIR.exists():
            print("!! 续跑目录不存在：%s" % OUTDIR)
            sys.exit(1)
    elif args.outdir:
        OUTDIR = HERE / "outputs" / args.outdir
    else:
        base = "答题结果_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        OUTDIR = HERE / "outputs" / base
        # 防冲突：同一秒重复启动也绝不覆盖历史，追加 _2/_3...
        seq = 2
        while OUTDIR.exists():
            OUTDIR = HERE / "outputs" / (f"{base}_{seq}")
            seq += 1
    OUTDIR.mkdir(parents=True, exist_ok=True)
    (HERE / "outputs").mkdir(parents=True, exist_ok=True)
    (HERE / "outputs" / "_最新结果.txt").write_text(OUTDIR.name, encoding="utf-8")

    questions, bank_path = load_bank()
    idx_path = OUTDIR / "_汇总.jsonl"
    fail_path = OUTDIR / "_失败.jsonl"

    by_id = {q["id"]: q for q in questions}
    if args.only:
        ids = [x.strip().upper() for x in args.only.split(",") if x.strip()]
    else:
        ids = [f"Q{i:02d}" for i in range(args.start, args.end + 1)]

    # 已完成题号（断点续跑）
    done = set()
    if idx_path.exists():
        for line in idx_path.read_text(encoding="utf-8").splitlines():
            try:
                done.add(json.loads(line)["id"])
            except Exception:
                pass

    # 先探测服务
    try:
        urllib.request.urlopen(API.replace("/api/chat", "/api/config"), timeout=5).read()
    except Exception:
        print("!! 连不上服务。请先双击 run.bat 启动（黑窗口别关），确认浏览器能打开 localhost:8765")
        # 探测失败就别留下空的结果目录，免得误以为"跑了但没结果"
        try:
            if OUTDIR.exists() and not any(OUTDIR.iterdir()):
                OUTDIR.rmdir()
        except Exception:
            pass
        sys.exit(1)

    print(f"题库：{bank_path}")
    print(f"本次 {len(ids)} 题，已完成跳过 {len(done)} 题")
    print(f"本次结果目录：{OUTDIR}  （历史结果不会被覆盖）\n")
    ok = fail = skip = 0
    for n, qid in enumerate(ids, 1):
        q = by_id.get(qid)
        if not q:
            print(f"[{n}/{len(ids)}] {qid} 题库无此题，跳过"); skip += 1; continue
        if qid in done:
            print(f"[{n}/{len(ids)}] {qid} 已完成，跳过"); skip += 1; continue
        full_q = build_question(q)
        t0 = time.time()
        res, last_err = None, None
        for attempt in range(1, RETRY + 1):
            try:
                res = ask(full_q)
                break
            except Exception as e:
                last_err = e
                if attempt < RETRY:
                    time.sleep(RETRY_SLEEP)
        if res is None:
            fail += 1
            print(f"[{n}/{len(ids)}] {qid} 失败（重试{RETRY}次）: {str(last_err)[:70]}")
            with fail_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"id": qid, "error": str(last_err),
                                    "attempts": RETRY}, ensure_ascii=False) + "\n")
            continue
        try:
            steps = save_one(q, full_q, res, idx_path)
            ok += 1
            print(f"[{n}/{len(ids)}] {qid} OK  工具{steps}步  {time.time()-t0:.1f}s  "
                  f"| {res.get('reply','')[:40].replace(chr(10),' ')}")
        except Exception as e:
            fail += 1
            print(f"[{n}/{len(ids)}] {qid} 保存失败: {str(e)[:70]}")

    print(f"\n完成：成功 {ok}，失败 {fail}，跳过 {skip}。")
    print(f"本次答案目录：{OUTDIR}")
    if fail_path.exists():
        print(f"失败题清单：{fail_path}")
    archive_results(OUTDIR)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n!! 已中断。已完成的单题答案均已逐题写入结果目录（Qxx.md），不会丢失；")
        print("   续跑：python batch_answer.py --resume <结果目录名>（已完成题自动跳过）")
        sys.exit(130)
