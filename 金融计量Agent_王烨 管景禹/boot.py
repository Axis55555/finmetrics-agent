# boot.py — one-click launcher (all logic here, keep run.bat pure ASCII)
# Reason: cmd.exe mis-parses UTF-8 .bat files containing Chinese text,
#         so run.bat must be ASCII-only and delegate everything to Python.
import os
import subprocess
import sys
import threading
import time
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)

print("=" * 52)
print(" Finecon Agent v2 - starting")
print("=" * 52)

# ---- 1) kill stale app.py processes that hold port 8765 ----
print("[1/3] Cleaning stale app.py processes...")
try:
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
         "Where-Object { $_.CommandLine -like '*app.py*' } | "
         "Select-Object -ExpandProperty ProcessId"],
        capture_output=True, text=True)
    pids = [x.strip() for x in ps.stdout.splitlines() if x.strip().isdigit()]
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/PID", pid], capture_output=True)
        print("   killed pid " + pid)
    if not pids:
        print("   none")
except Exception as e:
    print("   skip: " + str(e))
time.sleep(1.5)

# ---- 2) environment ----
# 密钥只从 .env 或系统环境变量读取（config.load_config 负责加载 .env）。
# 源码里不写明文密钥：交付前把 .env 或本行环境变量填好即可。
# >>> 在这里填你的密钥（或改用同目录 .env），交付前把这一行清空 <<<
os.environ.setdefault("AGENT_API_KEY", "")

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
          "ALL_PROXY", "all_proxy"):
    os.environ.pop(k, None)
# Chat logging is OFF by default (test phase). Set AGENT_SAVE_CHAT=1 to enable.

# 启动自检：没有密钥时明确提示，避免启动后每个请求只返回 401 无从排查。
sys.path.insert(0, HERE)
from config import load_config  # noqa: E402

_cfg = load_config()
if not _cfg["api_key"]:
    print("[warn] AGENT_API_KEY is empty.")
    print("       put your key in .env (copy .env.example) or in boot.py, then restart.")
print("       model = %s" % _cfg["model"])

# ---- 3) open browser after a short delay ----
def _open_browser():
    time.sleep(3)
    try:
        webbrowser.open("http://localhost:8765")
    except Exception:
        pass

threading.Thread(target=_open_browser, daemon=True).start()
print("[2/3] Server starting, browser opens in 3s")

# ---- 4) run app.py as a child (inherits env + same interpreter) ----
print("[3/3] URL: http://localhost:8765")
print("      DO NOT close this window.")
print("=" * 52)
sys.stdout.flush()

sys.exit(subprocess.call([sys.executable, "app.py"], cwd=HERE))
