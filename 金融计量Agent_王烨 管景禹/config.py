# config.py —— 配置与密钥加载（密钥不硬编码在源码里）
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
_ENV_PATH = os.path.join(ROOT, ".env")
_env_loaded = False


def _load_env_file():
    """读取项目根目录 .env（KEY=VALUE，# 开头为注释）；已有的环境变量优先，不覆盖。
    零依赖实现，避免为一个变量引入 python-dotenv。"""
    try:
        with open(_ENV_PATH, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k and not (os.environ.get(k) or "").strip():
                    # 空值也当作"没设置"：boot.py 里 setdefault("AGENT_API_KEY","")
                    # 会先塞一个空串进环境，旧逻辑因此永远读不到 .env 里的密钥。
                    os.environ[k] = v
    except FileNotFoundError:
        pass


def load_config():
    global _env_loaded
    if not _env_loaded:
        _load_env_file()
        _env_loaded = True
    return {
        "provider": os.getenv("AGENT_PROVIDER", "online"),   # ollama | online
        "model":    os.getenv("AGENT_MODEL", "glm-4-flash"),
        "api_base": os.getenv("AGENT_API_BASE", "https://open.bigmodel.cn/api/paas/v4"),
        "api_key":  os.getenv("AGENT_API_KEY", ""),           # 只从 .env / 环境变量读
        # 8 步装不下"读卡→读表→清洗→回归→检验→稳健"，默认提到 12
        "max_steps": int(os.getenv("AGENT_MAX_STEPS", "12")),
        "cwd":      ROOT,
    }
