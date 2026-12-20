---
name: bookkeeping
description: AI 记账。把口述的消费（时间/事件/分类/金额）录成本地 JSON 流水，并回答消费统计与增长分析：某个星期/某个月花最多、哪个分类花最多、某月总额、环比增长、逐年对比。触发词：记账、记一笔、我花了、消费、支出、账单、这个月花了多少、哪天花最多、分类消费、消费增长分析、环比、逐年对比。
description_zh: AI 记账：口述消费 → 本地流水，消费统计与增长分析
description_en: AI Bookkeeping: spoken expenses to local ledger, stats & growth analysis
version: 0.4.2
metadata:
  clawdbot:
    emoji: 💰
display_name: AI 记账
display_name_en: AI Bookkeeping
icon: icon.svg
visibility: public
---

# AI 记账（bookkeeping）

把用户口述的消费录成**本地 JSON 流水**，并回答消费统计与增长分析。命令行实现：`scripts/bookkeeping.py`，零第三方依赖（Python 3 标准库即可）。

**默认账本**：本技能目录下的 `data/bookkeeping.json`（`{"version":1,"records":[...]}`），随技能包一起迁移。
覆盖顺序：`--data` 参数 > 环境变量 `BOOKKEEPING_DATA` > 技能包内 `data/bookkeeping.json`。

## 工作流

### 1. 记一笔（add）

用户口述消费时，先解析四要素（日期 / 事件 / 分类 / 金额），再落库：

```bash
python scripts/bookkeeping.py add --date 2026-12-19 --event "咖啡" --category "咖啡" --amount 11
```

- `--date` 支持 `YYYY-MM-DD`，也支持相对词：今天 / 昨天 / 前天 / 大前天 / 上周三 / 周三。
- 四要素缺一就先反问补齐，**不要猜**。
- 分类必须从固定分类表里选（`categories` 子命令可查，共 49 类，按笔数降序）。
- 成功会回显 ID（如 `B20261219-001`），向用户复述确认。

### 1b. 批量导入（import）

用户给一批历史流水（如 Notion 导出的 CSV）时：

```bash
python scripts/bookkeeping.py import --file export.csv --dry-run --json   # 先看会写多少
python scripts/bookkeeping.py import --file export.csv                    # 正式写
```

- 兼容 Notion 导出列名：日期 `date`/`日期`、事件 `Name`/`事件`、分类 `tags`/`Tags`/`分类`（自动剥离 `tags` 列里的链接后缀）、金额 `金额`/`amount`、备注 `详细说明`。
- 空行、无日期、无金额的行自动跳过；分类留空回退为「未分类」。
- 去重键 = `(日期, 事件, 分类, 金额)`。全量重导时老记录走去重，只有新消费写入。
- 导入后按用户口径回报：**「新增的消费从 <最早新日期> 开始（共 N 条）」**，不用列全部明细。

### 2. 查明细（list）

```bash
python scripts/bookkeeping.py list                       # 全部
python scripts/bookkeeping.py list --date 2026-12-19     # 单日
python scripts/bookkeeping.py list --week 2026-W51       # 单周（ISO 周，周一起始）
python scripts/bookkeeping.py list --month 2026-12       # 单月
python scripts/bookkeeping.py list --category 咖啡       # 单分类
python scripts/bookkeeping.py list --from 2026-12-14 --to 2026-12-20
python scripts/bookkeeping.py list --limit 5 --json
```

### 3. 统计（stats / top）

```bash
python scripts/bookkeeping.py stats --month 2026-12 --by day
python scripts/bookkeeping.py stats --month 2026-12 --by category
python scripts/bookkeeping.py stats --month 2026-12 --by week
python scripts/bookkeeping.py stats --month 2026-12 --top 5
python scripts/bookkeeping.py top --unit week --month 2026-12
python scripts/bookkeeping.py top --unit category --month 2026-12
python scripts/bookkeeping.py top --unit month
```

「某个星期消费最多 / 什么分类花得最多 / 某月花多少」就用这两个命令，不要自己写脚本重算。

### 4. 增长分析（growth）

```bash
python scripts/bookkeeping.py growth --month 2026-12
python scripts/bookkeeping.py growth --month 2026-12 --weeks 12 --json
```

输出：本月 vs 上月环比、每个分类增减、近 N 周走势与周均。

### 5. 修正（update / delete）

```bash
python scripts/bookkeeping.py update B20261219-001 --amount 30 --note "含饮料"
python scripts/bookkeeping.py update B20261219-001 --category 会员充值
python scripts/bookkeeping.py delete B20261219-001
```

### 6. 配置（config / categories）

```bash
python scripts/bookkeeping.py config
python scripts/bookkeeping.py categories
```

`config` 显示当前数据文件路径、是否存在、记录数、版本。

### 7. 生成报告（HTML + Markdown）

```bash
python scripts/make_report.py            # 全量消费分析报告（含三年对比、大额单笔、分类构成）
python scripts/make_report_nohouse.py    # 非住房消费分析（剔除房贷+房租，看日常消费与结余空间）
```

- 输出到**当前工作目录**：`消费分析报告.html/.md`、`非住房消费分析.html/.md`。
- 想换输出目录：设环境变量 `BOOKKEEPING_OUT=<目录>`。
- 两个报表脚本按 2024–2026 口径写成（含 2026 月均按 11 个月折算），换年份口径前要先改脚本。

## 从 Notion 增量同步

平台已配好 Notion MCP 时，用户说「拉一下最新数据」就：

1. 用 MCP 工具查明细数据源的记录（按 `date` 倒序取最近一批）。
2. 把 `date` / `Name` / `金额` / 分类（来自 `tags` 关联表）整理成 CSV，列名用 `date,事件,分类,金额`，写到临时文件。
3. `import --dry-run` 确认条数与去重数，再正式 `import`。
4. 回报「新增 N 条，从哪天开始」，并重跑 `make_report.py` / `make_report_nohouse.py`。

**分类映射**：Notion 明细表里 `Tags`（多选）是空的，真实分类在 `tags`（关联→分类库）里。关联值在 API 里是页面 URL，要先用分类库里 `名称` 字段建映射，再落 CSV。2026 分类库的常用 id→名称可从当前 Notion 数据源读取。

## 交互约定

- 缺字段先提问补齐再落库；不臆测分类 / 金额 / 日期。
- 分类从固定分类表选，不要自创；用户说了表外分类，先问是否作为新分类加入。
- 金额单位人民币元（`块`/`元`/`¥` 等价；`35块5` → `35.5`）。
- 落库后回显 ID；用户说记错了就走 update/delete。
- 汇报消费结论时给数字和口径，不要截图。

## 数据存储

- 默认 `data/bookkeeping.json`（本技能目录内），FILO 流水，原子写（临时文件 + `os.replace`）。
- 动账本前先备份：`copy data/bookkeeping.json data/bookkeeping.backup-<日期>.json`。
- 实际账本数据不提交到技能仓库；安装后由本地账本提供，或用 `--data` / `BOOKKEEPING_DATA` 指向外部账本。

## 已知限制

- 时间粒度到天（无时分秒）；周按 ISO 周（周一起始，写作 `2026-W51`）。
- 只记支出，不记收入。
- 流水文件不存在或损坏时按空账本处理（不报错），所以**首次使用前确认 data/bookkeeping.json 在位**。
