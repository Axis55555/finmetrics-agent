# -*- coding: utf-8 -*-
"""Q25 两表清洗 + 脏代码版 + 匹配率诊断。
财务表：筛 12-31 + 合并报表A + 2019-2023。
分析师表：按 Fenddt 预测年度筛 2019-2023，保留 Rptdt/Fenddt 双日期、多条不聚合。
脏代码版：在清洗后基础上把 0 开头代码吃掉前导零（模拟 Excel）。
"""
import zipfile, io, openpyxl, os
from openpyxl.styles import Font, Alignment
from collections import defaultdict

BASE = r"C:\Users\asus\Desktop"
OUT  = r"C:\Users\asus\WorkBuddy\2026-11-30-10-30-19"
FIN = BASE + r"\资产负债表232221182(仅供中南财经政法大学使用).zip"
ANA = BASE + r"\分析师预测指标文件232414240(仅供中南财经政法大学使用).zip"

def load(zip_path, fname):
    z = zipfile.ZipFile(zip_path)
    wb = openpyxl.load_workbook(io.BytesIO(z.read(fname)), data_only=True)
    ws = wb.active
    return list(ws.iter_rows(min_row=4, values_only=True))

def save(headers, rows, path, code_cols=(0,), title="sheet1"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    ws.append(headers)
    for r in rows:
        ws.append(list(r))
    for c in ws[1]:
        c.font = Font(bold=True)
    for ci in code_cols:
        for row in ws.iter_rows(min_row=2, min_col=ci+1, max_col=ci+1):
            for c in row:
                c.number_format = "@"
                c.alignment = Alignment(horizontal="left")
    ws.freeze_panes = "A2"
    wb.save(path)
    print("saved:", os.path.basename(path), "rows:", len(rows))

# ---------- 财务表清洗 ----------
fin_raw = load(FIN, "FS_Combas.xlsx")   # Stkcd,ShortName,Accper,Typrep,A001000000
fin_clean = []
for r in fin_raw:
    code = str(r[0]).zfill(6)
    accper = str(r[2])
    typrep = str(r[3]).strip()
    if not accper.endswith("12-31"):
        continue
    if typrep != "A":
        continue
    year = int(accper[:4])
    if year < 2019 or year > 2023:
        continue
    ta = r[4]
    fin_clean.append((code, r[1], accper, year, ta))

# 检查(代码,年)唯一性
fin_pair = defaultdict(int)
for c, nm, ap, y, ta in fin_clean:
    fin_pair[(c, y)] += 1
dup = {k: v for k, v in fin_pair.items() if v > 1}
print("财务表清洗后行数:", len(fin_clean), "唯一(代码,年):", len(set(fin_pair)), "重复:", dup)

save(["证券代码", "证券简称", "统计截止日期", "年度", "资产总计(元)"],
     fin_clean, os.path.join(OUT, "Q25_财务表_清洗后.xlsx"), code_cols=(0,), title="财务表")

# ---------- 分析师表清洗 ----------
ana_raw = load(ANA, "AF_Forecast.xlsx")  # Stkcd,Rptdt,Fenddt,ReportID,Ananm,Feps
ana_clean = []
for r in ana_raw:
    code = str(r[0]).zfill(6)
    rptdt = str(r[1])
    fenddt = str(r[2])
    fy = int(fenddt[:4])
    if fy < 2019 or fy > 2023:      # 年度口径：用预测终止日的目标年度
        continue
    ana_clean.append((code, rptdt, fenddt, str(r[3]), str(r[4]), r[5]))

print("分析师表清洗后行数:", len(ana_clean),
      "覆盖代码:", len(set(r[0] for r in ana_clean)))
save(["证券代码", "报告日期", "预测终止日", "研究报告ID", "分析师姓名", "每股收益(元)"],
     ana_clean, os.path.join(OUT, "Q25_分析师表_清洗后.xlsx"), code_cols=(0,), title="分析师表")

# ---------- 脏代码版（模拟 Excel 吃掉前导零）----------
ana_dirty = []
for row in ana_clean:
    code = row[0]
    dirty = str(int(code)) if code.startswith("0") else code  # 000333->333, 002594->2594
    ana_dirty.append((dirty,) + row[1:])
print("脏代码版示例:", [(r[0]) for r in ana_dirty if r[0].startswith("0")][:6] or
      "无0开头(检查)", "被改代码数:", sum(1 for a, b in zip(ana_clean, ana_dirty) if a[0] != b[0]))
save(["证券代码", "报告日期", "预测终止日", "研究报告ID", "分析师姓名", "每股收益(元)"],
     ana_dirty, os.path.join(OUT, "Q25_分析师表_脏代码版.xlsx"), code_cols=(0,), title="分析师表_脏代码")

# ---------- 匹配率诊断 ----------
fin_keys = set((c, y) for c, nm, ap, y, ta in fin_clean)

def agg_mean(rows, year_idx, feps_idx, zfill=False):
    d = defaultdict(list)
    for r in rows:
        c = str(r[0]).zfill(6) if zfill else str(r[0])
        feps = r[feps_idx]
        if feps is None:
            continue
        d[(c, int(str(r[year_idx])[:4]))].append(float(feps))
    return {k: sum(v) / len(v) for k, v in d.items()}

# 情形A：干净分析师表，按 Fenddt 目标年聚合（正确口径）
kA = set(agg_mean(ana_clean, 2, 5))
# 情形B：脏代码版，直接合并（不补零）
kB = set(agg_mean(ana_dirty, 2, 5))
# 情形B2：脏代码版，zfill(6) 后合并
kB2 = set(agg_mean(ana_dirty, 2, 5, zfill=True))
# 情形C：干净分析师表，误用 Rptdt 报告年聚合
kC = set(agg_mean(ana_clean, 1, 5))

print("\n=== 匹配率诊断（财务表基准 %d 个代码-年度键）===" % len(fin_keys))
for tag, k in [("A 干净表/Fenddt年/正确", kA), ("B 脏代码表/直接合并", kB),
               ("B2 脏代码表/zfill后", kB2), ("C 干净表/误用Rptdt年", kC)]:
    m = fin_keys & k
    print("  %-24s 匹配 %3d/%d = %.1f%%  未匹配 %d" %
          (tag, len(m), len(fin_keys), 100 * len(m) / len(fin_keys), len(fin_keys) - len(m)))

# 未匹配样本（B 情形代码格式类、C 情形年度口径类）
print("\nB(脏代码直连)未匹配中，0开头被吃零的代码:",
      sorted(set(c for c, y in (fin_keys - kB) if c.startswith("0"))))
print("C(误用Rptdt年)未匹配数:", len(fin_keys - kC),
      " B组(301)未匹配:", sorted(set(c for c, y in (fin_keys - kA) if c.startswith("301"))))
