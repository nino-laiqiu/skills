---
name: bookkeeping
description: 把口述的消费记录成本地 JSON 流水，并回答消费类统计与增长分析问题。触发词：记账、记一笔、我花了、消费、花了多少钱、支出、账单、某个星期/月消费最多、什么分类花得最多、消费增长分析、环比。用户说任何跟『花了多少钱、记一笔账、消费统计、消费分析』相关的话时都要用本技能，即便没有明说『记账』。
description_zh: AI 记账：口述消费 → 本地流水，消费统计与增长分析
description_en: AI Bookkeeping: spoken expenses to local ledger, stats & growth analysis
version: 0.4.0
metadata:
  clawdbot:
    emoji: 💰
display_name: AI 记账
display_name_en: AI Bookkeeping
icon: icon.svg
visibility: public
---

# AI 记账（bookkeeping）

把用户口述的消费（时间、事件、分类、金额）录成**本地 JSON 流水**，并回答消费统计与增长分析问题。命令行实现：`scripts/bookkeeping.py`，零第三方依赖（Python 3 标准库）。

## 工作流

### 1. 记一笔（add）
用户口述消费时，解析四要素后写入流水：

```bash
python scripts/bookkeeping.py add --date 2026-11-03 --event "打车" --category "交通" --amount 35.5 --note "到机场"
```

- `--date` 支持 `YYYY-MM-DD` 或相对词：今天/昨天/前天/大前天/上周三/周X。
- 分类从**固定分类类型表**中选取（`categories` 命令查看，共 49 类，按频次排序：一日三餐、咖啡、打的、零食、肯德基&麦当劳&汉堡、旅游、水果、奶茶、地铁、会员充值、话费、食材、生活护理、电费、礼物、手游、手办、房贷、京东、快递费、漫展、ps5、烧烤、红包、steam、家居设备、穿着、学习、燃气费、装修、赌球、水费、理发、酒和茶叶、房租、药物、约会、ai付费、电子产品、vpn、电影、电瓶车充电、团购、聚餐、书、电瓶车、物业费、损耗品、switch）。
- 四要素（date/event/category/amount）**缺一就要先向用户反问补齐，不要猜**；缺失分类时可从类型表里给建议（高频优先）。
- 记录成功后回显 ID（如 `已记录 B20261103-001 | ...`），向用户确认。

### 1b. 批量导入历史流水（import）
用户给出一批历史消费数据（如 Notion 导出的 CSV）时使用，解析后按行写入账本：

```bash
python scripts/bookkeeping.py import --file path/to/export.csv        # 导入
python scripts/bookkeeping.py import --file export.csv --dry-run      # 只解析不写入
python scripts/bookkeeping.py import --file export.csv --json
```

- 兼容 Notion 导出 CSV 列名：日期 `date`/`日期`、事件 `Name`/`事件`、分类 `tags`/`Tags`/`分类`（自动剥离 `tags` 列里的链接后缀）、金额 `金额`/`amount`、备注 `详细说明`。
- 空行、无日期、无金额的行自动跳过；分类留空回退为「未分类」。
- 重复检测：(日期, 事件, 分类, 金额) 与账本已有记录完全相同的行默认跳过（`--force` 强制写入）。
- 支持全量重导识别增量：用户把包含历史的完整 CSV 再导一份时，已存在的行走去重、只有新消费被写入；导入后明确提示「新增的消费从 <最早新日期> 开始（共 N 条）」。

### 2. 查明细（list）
```bash
python scripts/bookkeeping.py list                      # 全部
python scripts/bookkeeping.py list --date 2026-11-03    # 单日
python scripts/bookkeeping.py list --week 2026-W45      # 单周（ISO 周，周一起始）
python scripts/bookkeeping.py list --month 2026-11      # 单月
python scripts/bookkeeping.py list --category 一日三餐  # 单分类
python scripts/bookkeeping.py list --from 2026-11-01 --to 2026-11-30
python scripts/bookkeeping.py list --limit 5 --json     # 限制条数 / JSON 输出
```

### 3. 统计（stats / top）
```bash
python scripts/bookkeeping.py stats --month 2026-11 --by day      # 按日汇总
python scripts/bookkeeping.py stats --month 2026-11 --by category # 按分类汇总
python scripts/bookkeeping.py stats --month 2026-11 --by week     # 按周汇总
python scripts/bookkeeping.py stats --month 2026-11 --top 5       # 只看前 N
python scripts/bookkeeping.py top --unit day   --month 2026-11    # 消费最多日
python scripts/bookkeeping.py top --unit week  --month 2026-11    # 消费最多周
python scripts/bookkeeping.py top --unit month                   # 消费最多月
python scripts/bookkeeping.py top --unit category --month 2026-11 # 消费最多分类
```
- `--by` 缺省为 `day`；`--month` 给定时按自然月过滤。
- 回答「某个星期消费最多 / 什么分类花得最多 / 某月花多少」就用这两个命令。

### 4. 增长分析（growth）
```bash
python scripts/bookkeeping.py growth --month 2026-11               # 本月 vs 上月环比 + 分类环比 + 近8周走势
python scripts/bookkeeping.py growth --month 2026-11 --weeks 12    # 自定义周数
python scripts/bookkeeping.py growth --month 2026-11 --json
```
- 输出：月度总额对比与环比百分比（上月无记录时标注）、每个分类的增减与百分比（新增分类单独标注）、近 N 周消费走势与周均（仅非零周）。

### 5. 修正（update / delete）
```bash
python scripts/bookkeeping.py update B20261103-001 --amount 30 --note "含饮料"
python scripts/bookkeeping.py update B20261103-001 --category 通讯
python scripts/bookkeeping.py delete B20261103-001
```
用户发现记错了时使用；update 只改给出的字段并加 `updated_at`，delete 整条删除。

### 6. 配置与分类表（config / categories）
```bash
python scripts/bookkeeping.py config
python scripts/bookkeeping.py categories         # 查看固定分类类型表（51 类）
python scripts/bookkeeping.py categories --json
```
`config` 显示当前数据文件路径（优先 `--data` 参数 > 环境变量 `BOOKKEEPING_DATA` > 默认路径）、是否已存在、记录数、版本。
`categories` 输出沉淀好的固定分类类型表，add 时缺分类就用它给用户建议。

## 交互约定
- 缺字段先提问补齐，再落库；不臆测分类/金额/日期。
- **分类从固定分类类型表（categories）中选取**，不要自创；用户说的分类不在表内时，先问是否作为新分类加入（会追加到类型表），不要静默吞掉。
- 金额按人民币元（`块`/`元`/`¥` 等价；`35块5` → `35.5`）。
- 落库后回显 ID 确认；用户修正时走 update/delete。

## 数据存储
- 默认数据文件：`E:/ai/消费分析/data/bookkeeping.json`（FILO 流水，`{"version":1,"records":[...]}`）。
- 覆盖顺序：`--data` 参数 > 环境变量 `BOOKKEEPING_DATA` > 默认路径。推理时用一个独立数据文件，绝不动默认账本。
- 数据写入为原子操作（临时文件 + replace），不会写坏。

## 已知限制
- 时间粒度到天（没有时分秒）；周按 ISO 周（周一起始，写法 `2026-W45`）。
- 只记支出，不记收入。
- 流水文件损坏/不存在时按空账本处理（不报错）。