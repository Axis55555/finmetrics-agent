# tracer.py —— 全链路日志（调试的命根子：每步落 jsonl）
import json
import os
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(ROOT, "traces")
os.makedirs(D, exist_ok=True)


def log(trace_id, event, payload):
    rec = {"ts": time.time(), "trace_id": trace_id, "event": event, "payload": payload}
    with open(os.path.join(D, f"{trace_id}.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
