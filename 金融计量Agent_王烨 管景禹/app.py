# app.py —— Web 服务入口：三模式路由（答题 / 论文 / 评测）
import datetime
import json
import os
import traceback
import urllib.parse
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import agent
import evaluator
import planner
import textclean
from config import load_config

ROOT = os.path.dirname(os.path.abspath(__file__))
CHAT_LOG = os.path.join(ROOT, "reports", "chat_log.jsonl")

# 对话落盘开关：设 AGENT_SAVE_CHAT=1 才写文件。
# 默认关闭，调试阶段不产生日志；正式演示/答辩前在 run.bat 里打开即可。
SAVE_CHAT = os.getenv("AGENT_SAVE_CHAT", "0") == "1"

# 回答显示模式：plain=默认，把 LaTeX/Markdown 清洗成可读纯文本（不依赖任何前端库）；
#                raw = 保留原文，交给前端 KaTeX 渲染精美公式（需页面成功加载 lib/）。
# 清洗在服务端完成，所以即使浏览器是缓存旧页面 / 离线 / 库没加载，也不会出现 \frac 之类原文。
MATH_MODE = os.getenv("AGENT_MATH", "plain")


def display_reply(reply):
    """按 MATH_MODE 处理模型回答。plain 模式额外把原始回复放进 reply_raw 备查。"""
    if MATH_MODE == "raw":
        return reply
    return textclean.clean(reply)


def save_chat(question, reply, mode="answer", steps=None, trace_id=None):
    """把每轮问答追加写入 reports/chat_log.jsonl，作为演示与答辩的对话证据。

    仅在 AGENT_SAVE_CHAT=1 时生效（默认关闭）。
    """
    if not SAVE_CHAT:
        return
    try:
        os.makedirs(os.path.dirname(CHAT_LOG), exist_ok=True)
        rec = {
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "mode": mode,
            "question": question,
            "reply": reply,
            "trace_id": trace_id,
            "n_steps": len(steps or []),
            "steps": steps or [],
        }
        with open(CHAT_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        traceback.print_exc()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, *a):
        pass

    def end_headers(self):
        # 禁用缓存：改完前端刷新即生效，避免浏览器一直用旧 HTML/JS
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def send_json(self, obj, status=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        p = urllib.parse.urlparse(self.path).path
        if p == "/":
            self.send_response(302)
            self.send_header("Location", "/web/index.html")
            self.end_headers()
            return
        if p.startswith("/web/") or p.startswith("/outputs/"):
            return super().do_GET()
        if p == "/api/config":
            cfg = load_config()
            return self.send_json({k: cfg[k] for k in ("provider", "model", "api_base", "max_steps")})
        return self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            cfg = load_config()
            p = urllib.parse.urlparse(self.path).path
            if p == "/api/chat":
                q = body.get("question", "")
                m = body.get("mode", "answer")
                res = agent.agent(q, cfg, mode=m, history=body.get("history"))
                raw = res.get("reply", "")
                save_chat(q, raw, m, res.get("steps"), res.get("trace_id"))  # 落盘存原始
                res["reply"] = display_reply(raw)                             # 显示用清洗版
                if MATH_MODE != "raw":
                    res["reply_raw"] = raw
                return self.send_json(res)
            if p == "/api/plan":
                q = body.get("question", "")
                txt = planner.make_task(q)
                save_chat(q, txt, "paper")
                res = {"reply": display_reply(txt)}
                if MATH_MODE != "raw":
                    res["reply_raw"] = txt
                return self.send_json(res)
            if p == "/api/eval":
                res = evaluator.evaluate(cfg, body.get("limit"))
                save_chat("（评测）", json.dumps(res, ensure_ascii=False)[:2000], "eval")
                return self.send_json(res)
        except Exception as e:
            traceback.print_exc()
            return self.send_json({"error": str(e)}, 500)
        self.send_json({"error": "not found"}, 404)


if __name__ == "__main__":
    port = 8765
    print(f"Finecon Agent 已启动： http://localhost:{port}  (Ctrl+C 停止)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
