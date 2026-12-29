# llm.py —— LLM 适配器：一个接口接所有模型（标准库 urllib，零 SDK 依赖）
import json
import time
import urllib.request
import urllib.error

# 显式绕过系统/环境代理：部分机器设了 HTTP_PROXY，会把 API 请求劫持成 401/502
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def chat(messages, cfg):
    if cfg["provider"] == "ollama":
        url = cfg["api_base"].rstrip("/") + "/api/chat"
        payload = {"model": cfg["model"], "messages": messages, "stream": False}
        headers = {}
    else:  # online: OpenAI 兼容格式
        url = cfg["api_base"].rstrip("/") + "/chat/completions"
        payload = {"model": cfg["model"], "messages": messages, "temperature": 0.2}
        headers = {"Authorization": "Bearer " + cfg["api_key"]}
    headers["Content-Type"] = "application/json"

    # 智谱等免费档常限速（429）；指数退避重试，保证批量评测不被打挂
    max_retries = int(cfg.get("max_retries", 5))
    for attempt in range(max_retries):
        req = urllib.request.Request(url, json.dumps(payload).encode("utf-8"), headers)
        try:
            with _OPENER.open(req, timeout=600) as resp:
                data = json.load(resp)
            return (data["message"]["content"] if cfg["provider"] == "ollama"
                    else data["choices"][0]["message"]["content"])
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < max_retries - 1:
                wait = min(2 ** attempt, 30)  # 1,2,4,8...封顶30秒
                time.sleep(wait)
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < max_retries - 1:
                time.sleep(min(2 ** attempt, 30))
                continue
            raise
