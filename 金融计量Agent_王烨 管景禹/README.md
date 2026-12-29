# 金融计量 Agent v2

工具型智能体：模型只决定"调用哪个工具"，数字由本地 Python 真算。
本版是在 `金融计量Agent_交付包` 基础上整理出的交付版：修了致命问题、清了历史产物、保留全部答题记录与原包。

## 启动

1. 装依赖（一次性，用你机器上任意一个 Python 3.10+）：

   ```
   python -m pip install -r requirements.txt
   ```

2. 填密钥（二选一）：
   - 把 `.env.example` 复制成 `.env`，填 `AGENT_API_KEY=你的key`；
   - 或直接设系统环境变量 `AGENT_API_KEY`。

3. 双击 `run.bat`，浏览器自动打开 http://localhost:8765

> 服务只监听 `127.0.0.1`，**请勿上公网或暴露到局域网**：它会在本机执行模型生成的 Python 代码。

## 三种模式

| 模式 | 用法 |
|---|---|
| 答题 | 输入金融计量问题，Agent 检索方法 → 本地算 → 三段式作答 |
| 论文 | 输入研究问题，生成七阶段任务（`outputs/task.md`），逐阶段执行 |
| 评测 | 输入数字（如 5）= 只测前 5 题；留空 = 测全部，出 `reports/accuracy.csv` |

## 批量答题

先 `run.bat` 起服务（窗口别关），再：

```
python batch_answer.py                    # 全部 100 题，自动新建时间戳目录
python batch_answer.py --start 1 --end 10
python batch_answer.py --only Q01,Q02
python batch_answer.py --resume 答题结果_20261213_182431
```

结果写入 `outputs/答题结果_YYYYMMDD_HHMMSS/`，历史目录永不覆盖；`outputs/_最新结果.txt` 记录最近一次目录名。

## 本版相对原包的改动

| # | 改动 | 原因 |
|---|---|---|
| 1 | 密钥改为 `.env` / 环境变量读取，`config.py` 增加零依赖 `.env` 解析 | 原来 `.env.example` 是死文件，照做也不生效 |
| 2 | 去掉 `run.bat`、批量脚本、`batch_answer.py` 里的硬编码绝对路径，统一用 `python` / `sys.executable` | 换机器必挂 |
| 3 | `agent.py` 第一个 `_FORMAT_HINT` 改名 `_JSON_FORMAT_HINT` | 同名被覆盖，JSON 纠偏指令一直没生效 |
| 4 | `classify()` 先放行已含三段式的回答，再判"疑似工具调用" | 答案里写一句"用 run_code 读取数据"会被误判跑偏，白烧 2 次重试 |
| 5 | `tools.list_files` 加 realpath 前缀校验 | `dir=".."` 能列出工作目录外的文件 |
| 6 | `executor.py` 加 `MPLBACKEND=Agg` | 画图题会弹窗阻塞到 120 秒超时 |
| 7 | `max_steps` 默认 8 → 12 | 8 步装不下"读卡→读表→清洗→回归→检验→稳健" |
| 8 | `requirements.txt` 补 `linearmodels`/`scipy`/`openpyxl` | 面板/IV/xlsx 题缺库，模型报错后直接放弃 |
| 9 | 未随包复制 `data/raw`（4.6 GB）与 `traces/`、`__pycache__` | 取数表已在 `data/qdata`，`data/raw` 见该目录 README |

## 已知限制（答辩口径请照此说）

- **评测器不是正确率裁判**：`data/questions.json` 只有 3 道示例题，且数值判分只比对"数字是否出现"，实测把均值/标准差互换仍判满分。`accuracy.csv` 只作格式与流程体检；真实正确率请用 `batch_answer.py` 产出后交外部判分。
- **数字可信度依赖执行率**：原包最新一轮 100 题中约 33% 一次工具都没调，这些题的数字不可信。本版改了 `max_steps` 与两处守卫，但没换模型；建议换成 `deepseek-chat` / `qwen-plus` 后重跑。
- 无鉴权、无沙箱隔离，仅限本机单人使用。

## 模块

- `config.py` 配置与密钥（`.env` / 环境变量）
- `llm.py` LLM 适配器（Ollama + OpenAI 兼容接口）
- `tools.py` / `executor.py` 结构化工具调用 + 安全拦截
- `agent.py` 主循环 + Reflection 自检回环
- `memory.py` / `knowledge.py` 记忆 + 知识库检索
- `planner.py` 论文七阶段；`tracer.py` 全链路日志
- `evaluator.py` 批量评测（口径见上文"已知限制"）

## 交付前检查

- [ ] `.env` 不在交付包里，`boot.py` 里没有明文密钥
- [ ] 依赖清单能一次装通
- [ ] 跑一次 5 题评测，确认服务正常
- [ ] 如需要原始大表，再把 `data/raw` 复制进来
