# 金融计量解题 Agent · 提交版说明

> 本目录是从工作目录 `金融计量Agent_v2` 复制生成的**干净提交版**，原目录与原始交付包均未改动。
> 已剔除多轮调试产生的中间文件、历史批次与备份，只保留可运行代码、题库数据、最终答卷与报告。

## 一、目录结构

```
金融计量Agent_提交版\
├─ 答卷\
│   ├─ 100题答案汇总_终版V3.md       ← 最终答卷（100 题，外部评分 93.92）
│   └─ 逐题\Q01.md … Q100.md         ← 逐题单文件，便于抽查
├─ 报告\
│   ├─ 金融计量Agent_项目总结报告.md  ← 项目总结（含失分客观归因、PPT 大纲）
│   └─ 论文选题方案_基于100题题库.md  ← 论文能力证明：8 个选题 + 旗舰选题完整设计
├─ data\
│   ├─ qdata\tables\                 ← 全 A 股数据表（d01p/d03/d04/d05/d06a-e/d07/d09/d10a-b/d11/d12/D02a）
│   ├─ qdata\cards\                  ← 每题取数卡片
│   ├─ qdata\索引.json               ← 题目 ↔ 数据表映射
│   └─ 题库_数据内嵌版.json            ← 100 题题干（含数据位置段）
├─ prompts\system_answer.md          ← 系统提示词（19 节硬规则）
├─ knowledge\  web\                  ← 知识库与前端页面
├─ agent.py  batch_answer.py  llm.py  tools.py  executor.py  tracer.py  config.py …
├─ 一键批量答题.bat                    ← 双击即可跑全量（自动起服务、自动留档）
├─ .env.example                      ← 环境变量模板（密钥需自行填写）
└─ requirements.txt
```

## 二、如何运行

1. 安装依赖：`pip install -r requirements.txt`
2. 复制 `.env.example` 为 `.env`，填入 DeepSeek API Key（`DEEPSEEK_API_KEY=sk-...`）
3. 双击 `一键批量答题.bat`，或在命令行运行 `python batch_answer.py`
4. 跑完的答卷自动写入 `outputs\答题结果_时间戳\`，并按题号归集到 `outputs\按题号\`

## 三、成绩与口径

| 项目 | 数值 |
|---|---|
| 最终成绩（外部 AI 对照题库评分） | **93.92 / 100** |
| 各版本演进 | 旧模型 30.50 → 83.13 → 90.46 → 92.99 → **93.92** |
| 数据口径 | CSMAR 全 A 股，2019–2023 年报三表（各约 2.4 万行）、月行情 26.7 万行、2023 日行情 127.9 万行 |
| 单题成本 | 0.09–0.49 元；100 题约 19–25 元 |

## 四、已剔除的内容（相对工作目录）

- `outputs\` 全部历史批次与中间产物（约 859 MB）
- `traces\` 运行轨迹（约 14 MB）
- 所有 `.bak / .slimbak / .fs11bak / .省token前` 等版本备份
- `data\_backup_before_fullpanel\`（旧 11 家公司数据备份）
- `.env`（含真实密钥，未复制；仅保留 `.env.example`）
- 中间题库 `题库_改写版.json`、`qdata\题库数据全集_Q01-Q100.json`

## 五、说明

1. 答卷为**单次修订口径**（V3），不是多轮最优拼装；拼装版经验证分数更低（93.39），已被舍弃。
2. 剩余失分的客观原因（数据缺失、口径约定、采样方差）详见 `报告\金融计量Agent_项目总结报告.md` 第九节。
3. 数据表可直接用 `pandas.read_csv(..., encoding='utf-8-sig')` 读取；大表（d01p）建议按 `usecols` 取列。
