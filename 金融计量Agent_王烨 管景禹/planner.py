# planner.py —— 论文七阶段规划器（完成"完整论文场景"：拆任务 + 检查点）
import os

ROOT = os.path.dirname(os.path.abspath(__file__))

STAGES = [
    ("1_研究设计", "明确研究问题、识别策略、预期符号，写清为什么用这个方法"),
    ("2_数据准备", "取数、清洗、变量定义、处理缺失与重复键，写数据字典"),
    ("3_描述统计", "均值/标准差/相关矩阵/可视化，表格存 outputs/"),
    ("4_识别检验", "按方法做平行趋势/相关性/外生性/安慰剂检验，存检验结果"),
    ("5_基准回归", "主回归、固定效应、控制变量，回归表存 outputs/"),
    ("6_稳健扩展", "替换变量/子样本/异质性/机制检验，逐一存表"),
    ("7_结果成稿", "按学术格式写结论，引用前面存的表图，说明局限"),
]


def make_task(question, save=True):
    lines = ["# 论文任务分解", "", f"> 研究问题：{question}", "",
             "规则：**上一段的检查点通过，才允许进入下一段。**", ""]
    for name, desc in STAGES:
        lines += [
            f"## [ ] {name}",
            f"- 目标：{desc}",
            "- 产出：见 outputs/ 对应文件",
            "- 验收：数据可复现、表格落盘、结论有出处",
            "",
        ]
    text = "\n".join(lines)
    if save:
        p = os.path.join(ROOT, "outputs", "task.md")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
    return text
