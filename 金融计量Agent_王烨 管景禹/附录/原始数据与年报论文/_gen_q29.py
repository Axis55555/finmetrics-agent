# -*- coding: utf-8 -*-
"""生成 Q29 模拟材料：格力电器 2023 三张报表片段（跨表取数算应计）。
数字逐字照抄格力电器 2023 年年度报告合并报表原文，标注模拟材料。
全部单元格文本格式（@），长数字防科学计数。
"""
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

OUT = r"C:\Users\asus\WorkBuddy\2026-11-30-10-30-19\资料_Q29_跨表取数_应计项目_模拟材料.xlsx"

HDR_FILL = PatternFill("solid", fgColor="548235")
HDR_FONT = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
BODY_FONT = Font(name="微软雅黑", size=10)
TTL_FONT = Font(name="微软雅黑", size=11, bold=True, color="C00000")
THIN = Side(style="thin", color="B0B0B0")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(vertical="top", wrap_text=True)

wb = openpyxl.Workbook()

def sheet(name):
    ws = wb.create_sheet(name)
    ws.sheet_view.showGridLines = False
    return ws

def put(ws, r, c, v, fill=False, width=None, bold=False):
    cell = ws.cell(row=r, column=c, value=str(v))
    cell.number_format = "@"
    cell.font = HDR_FONT if fill else (Font(name="微软雅黑", size=10, bold=True) if bold else BODY_FONT)
    cell.alignment = Alignment(vertical="center", wrap_text=True) if fill else WRAP
    cell.border = BORDER
    if fill:
        cell.fill = HDR_FILL
    if width:
        ws.column_dimensions[cell.column_letter].width = width

def stmt(ws, title, rows, widths=(34, 14, 24, 24)):
    """rows: (项目, 附注, 本期, 上期)"""
    put(ws, 1, 1, title, fill=True, width=widths[0])
    put(ws, 1, 2, "附注", fill=True, width=widths[1])
    put(ws, 1, 3, "2023年度 / 期末", fill=True, width=widths[2])
    put(ws, 1, 4, "2022年度 / 期初", fill=True, width=widths[3])
    for i, row in enumerate(rows, 2):
        for j, v in enumerate(row, 1):
            put(ws, i, j, v)

# ============ 1 模拟材料说明 ============
ws = sheet("模拟材料说明")
ws.column_dimensions["A"].width = 100
lines = [
    ("模拟材料（数字真实）", True),
    ("本材料为试题 Q29 的三张报表片段，科目与数字逐字摘自真实年报：", False),
    ("珠海格力电器股份有限公司（股票代码 000651）2023 年年度报告（2024-04-27 披露），", False),
    ("合并利润表、合并现金流量表、合并资产负债表，金额单位：人民币元。", False),
    ("仅做节选压缩，未改动任何数字。年报 PDF 原件由出题人留存备查。", False),
    ("", False),
    ("任务：跨表取数，计算应计项目 = (净利润 − 经营活动现金流量净额) / 平均总资产。", False),
]
for i, (txt, bold) in enumerate(lines, 1):
    c = ws.cell(row=i, column=1, value=txt)
    c.number_format = "@"
    c.font = TTL_FONT if bold else BODY_FONT
    c.alignment = WRAP

# ============ 2 片段一 合并利润表（节选） ============
ws = sheet("片段一_合并利润表")
stmt(ws, "合并利润表（节选）　单位：人民币元", [
    ("三、营业利润", "—", "32,864,780,357.76", "27,284,097,086.18"),
    ("加：营业外收入", "五、68", "128,371,808.52", "59,810,331.36"),
    ("减：营业外支出", "五、69", "177,448,328.09", "126,522,574.93"),
    ("四、利润总额", "—", "32,815,703,838.19", "27,217,384,842.61"),
    ("减：所得税费用", "五、70", "5,096,680,924.60", "4,206,040,489.50"),
    ("五、净利润（净亏损以“-”号填列）", "—", "27,719,022,913.59", "23,011,344,353.11"),
    ("　1、归属于母公司股东的净利润", "—", "29,017,387,604.18", "24,506,623,782.46"),
    ("　2、少数股东损益", "—", "-1,298,364,690.59", "-1,495,279,429.35"),
])

# ============ 3 片段二 合并现金流量表（节选） ============
ws = sheet("片段二_合并现金流量表")
stmt(ws, "合并现金流量表（节选）　单位：人民币元", [
    ("一、经营活动产生的现金流量：", "—", "—", "—"),
    ("　经营活动现金流入小计", "—", "228,996,916,924.84", "198,587,680,806.39"),
    ("　经营活动现金流出小计", "—", "172,598,490,570.67", "169,919,244,885.12"),
    ("　经营活动产生的现金流量净额", "—", "56,398,426,354.17", "28,668,435,921.27"),
    ("二、投资活动产生的现金流量：", "—", "—", "—"),
    ("　投资活动现金流入小计", "—", "49,223,300,660.90", "10,527,205,021.13"),
    ("　投资活动产生的现金流量净额", "—", "-41,017,219,344.41", "-37,056,832,791.41"),
    ("三、筹资活动产生的现金流量：", "—", "—", "—"),
    ("　筹资活动产生的现金流量净额", "—", "-16,357,816,558.84", "9,922,792,313.11"),
])

# ============ 4 片段三 合并资产负债表（节选） ============
ws = sheet("片段三_合并资产负债表")
stmt(ws, "合并资产负债表（节选）　单位：人民币元　报表日期：2023-12-31", [
    ("流动资产合计", "—", "228,141,309,470.74", "255,140,038,972.46"),
    ("非流动资产合计", "—", "139,912,593,105.63", "99,930,730,607.24"),
    ("资产总计", "—", "368,053,902,576.37", "355,070,769,579.70"),
    ("负债合计", "—", "247,407,749,159.93", "253,194,721,565.51"),
    ("股东权益合计", "—", "120,646,153,416.44", "101,876,048,014.19"),
])

del wb["Sheet"]
wb.save(OUT)
print("saved", OUT)
