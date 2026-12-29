# 题库配套数据目录（agent 读这里）

本目录由桌面文件 `配套数据_Q01-Q50.json` 与 `csmar_index.json` 自动生成，供答题时读取。

## 怎么找数据（重要）

1. **先 read_file 读 `data/exam_data/README.md` 或 `CSMAR_索引.md`** 找到题号对应的文件。
2. **Q01–Q50 的配套数据表**：文件名为 `Qxx.csv`（单表）或 `Qxx_b1.csv`/`Qxx_b2.csv`（多表题）。
   - CSV 前几行是表头：第 1 行常是表标题，第 2 行英文字段名，第 3 行中文名，第 4 行单位；`n_header_rows` 因题而异（1–4 行）。
   - 用 `read_file` 看前 10 行确认表头行数，再用 `run_code` 里 `pd.read_csv(path, skiprows=表头行数, encoding='utf-8-sig')` 读数据。
   - **多表题按共同键列（交易日期/证券代码）关联，切勿按行号对齐**（Q04 左右表起始日期错位一天）。
   - 已做数据修正：Q25 证券代码前导零补齐至 6 位；Q06 上下堆叠表已拆为两个 block。
3. **Q51–Q100 及需用原始 CSMAR 库的题**：见 `CSMAR_索引.md`，先查表文件名与字段，再到 `data/raw/csmar_data/` 用 usecols 读 CSV。
4. **无配套数据表的题**（概念/方法/口径题）：直接按题干与知识库作答，不用读数据。

## 文件清单

- `README.md`：本导航。
- `CSMAR_索引.md`：23 张 CSMAR 表的字段索引 + 50 题配套数据表清单。
- `Qxx.csv` / `Qxx_bN.csv`：各题配套数据表（共 35 个文件）。
