# 事件追踪 (Event Tracker) 数据约定与字段抽取规则

## events.jsonl 记录结构

一行一个 JSON 对象，UTF-8，字段固定如下：

```json
{
  "id": "E20261123-001",
  "ts": "2026-11-23T22:40:00+08:00",
  "event": "更换主板",
  "what": "B560M 已装机，待验证内存通道",
  "when": "2026-11-23",
  "deadline": "2026-11-26",
  "status": "doing",
  "priority": "P1",
  "category": "生活",
  "progress": 60,
  "next_action": "验证内存通道",
  "blocker": "等待配件",
  "waiting_on": "供应商",
  "outcome": "",
  "tags": ["硬件", "电竞房"],
  "note": "",
  "done_at": ""
}
```

**版本机制**：`update <id>` 不改写原行，而是追加一条同 `id`、新 `ts` 的记录。读取层 `latest_events()` 按 `id` 折叠、取最后版本，保持首次出现顺序。因此历史版本始终保留在 JSONL 中，可追溯。`next_event_id` 也基于折叠视图计算，避免历史版本干扰序号。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | str | 是 | `E` + 记录日期 + `-` + 当日三位序号 |
| ts | str | 是 | 记录写入时刻，ISO8601 带时区 |
| event | str | 是 | 事件名（"什么事件"） |
| what | str | 是 | 做了什么 / 进展（"我做什么"） |
| when | str | 是 | 事件发生日 `YYYY-MM-DD`（"什么时候"） |
| deadline | str | 否 | 必须完成日 `YYYY-MM-DD`（"什么时候必须完成"） |
| status | str | 是 | `todo` / `doing` / `done` / `blocked` / `cancelled` |
| priority | str | 否 | 重要级别 `P0` / `P1` / `P2`；缺省或非法值一律按 `P2`（默认档）处理 |
| category | str | 否 | 一级分类：`工作` / `副业` / `学习` / `生活` / `健康` / `娱乐` / `购物`；缺省或非法值归入 `其他` |
| progress | int/null | 否 | 进度 `0-100`；`status=done` 且未显式提供时默认 `100` |
| next_action | str | 否 | 下一步具体动作 |
| blocker | str | 否 | 当前卡点 |
| waiting_on | str | 否 | 正在等待的人或事项 |
| outcome | str | 否 | 完成/取消后的结果或复盘 |
| sport_type | str | 否 | 运动类型，如 跑步/骑行/游泳/力量训练 |
| duration_min | int/null | 否 | 运动时长（分钟） |
| distance_km | number/null | 否 | 运动距离（公里） |
| intensity | str | 否 | 运动强度 `低` / `中` / `高` |
| calories | int/null | 否 | 运动消耗（千卡） |
| tags | array | 否 | 标签数组 |
| note | str | 否 | 补充说明 |
| done_at | str | 否 | 完成时间 ISO8601；`status=done` 时写入，可由 `--done-at` 指定真实完成日 |

## 口述 → 字段抽取

从用户自然语言中定位四类信息：

1. **事件名**：名词性主体，如"主板更换""公务员报名"。无明确事件名时，用动作概括（"处理电费"）。
2. **做了什么**：动词短语 + 结果状态。若用户只说计划未说进展，`what` 填计划内容，`status=todo`。
3. **什么时候**：优先取显式日期（"今天""11月23日""下周三"）；无则默认今天。相对日期按当前日期换算。
4. **什么时候必须完成**：含"截止""最迟""之前要""deadline"等信号词时提取；无则留空。

### 录入前确认（缺就追问）

口述不按模板来是常态，缺项要问，不能替用户猜，更不能静默用默认值补齐：

| 项目 | 口述里缺失时 | 例外 |
| --- | --- | --- |
| 一级分类 | 问："这条归到哪一类？工作 / 副业 / 学习 / 生活 / 健康 / 娱乐 / 购物" | 无，不许默认落「其他」 |
| 截止日 | 问："有截止日吗？没有就说没有" | 用户明确说没有，才留空 |
| 优先级 | 问："P0 / P1 / P2？" | 无，不许默认 P2 |

- 追问**一轮问完**：把缺的分类、截止日、优先级一次性列出来让用户回，不要一项一项来回确认
- 状态按语义判断（见下表），有歧义时问一次，例如「把稿子发出去了」是 `done` 还是等回复
- `next_action` / `blocker` / `waiting_on` 缺失不追问，回显时标一行 `缺：下一步` 即可
- `when` 缺省按今天、`progress` 在 `done` 时默认 100，这两项不用问
- 脚本侧 `--category` 默认「其他」、`--priority` 默认 P2 仅用于旧数据与外部导入兜底，不能当作跳过确认的理由

### 状态判定

| 语义 | status |
| --- | --- |
| 已完成 / 搞定了 / 结束了 | `done` |
| 正在进行 / 做到一半 / 待验证 | `doing` |
| 计划 / 打算 / 准备做 | `todo` |
| 卡住了 / 受阻 / 等别人 | `blocked` |
| 不做了 / 取消 / 放弃 | `cancelled` |

### 优先级判定（P0 / P1 / P2）

| 语义 | priority |
| --- | --- |
| 不做会出事、卡住别人、今天/本周必须交付 | `P0` |
| 重要但不紧急、有明确截止日的推进项 | `P1` |
| 日常琐事、可延后、没特别说明轻重 | `P2` |

口述中出现「最急」「必须优先」「卡着别人」→ P0；「尽快」「这周要」「重要」→ P1；**没提轻重就追问一句 P0/P1/P2**，不要默认 P2。只有旧数据、外部导入或用户明确说「随便/都行」时，才按 P2 处理。

### 一级分类判定（固定 7 类 + 其他）

一级分类是看板主筛选，固定为：`工作` / `副业` / `学习` / `生活` / `健康` / `娱乐` / `购物`。购物用于服饰、日用品、网购等消费类事项。
新录入时无法判断分类就**追问用户**，不要静默归入 `其他`；只有旧数据缺失或历史非法值才归入 `其他`。`AI`、`notion`、`codex`、`电影` 这类具体词继续放在 `tags`。

### 抽取示例

> "昨天把水冷换了，但螺丝拧不上，这周之内必须搞定"

```json
{"event":"更换水冷","what":"水冷已换，散热器螺丝拧不上受阻","when":"<昨天日期>","deadline":"<本周日日期>","status":"blocked","category":"生活","tags":["硬件"]}
```

### 运动模型

用户说"跑步 5 公里 30 分钟""骑车 20 公里"时，可用 `sport` 快捷命令：

```bash
python scripts/event_tracker.py sport --type 跑步 --duration 30 --distance 5 --intensity 中 --calories 320
```

- 默认 `event=sport_type`、`category=健康`、`status=done`、`progress=100`、`priority=P2`
- 默认 `tags=["运动", sport_type]`
- `what` 自动生成，例如 `跑步 30 分钟，5 公里，强度 中`
- `duration_min` 为必填正整数；`distance_km`、`intensity`、`calories` 可选
- 也可以在 `log` / `update` 中使用 `--sport-type --duration --distance --intensity --calories`

## 日记文件（diary/YYYY-MM-DD.md）

日记是**独立的 Markdown 文件**，路径为 `<vault>/日记/DSH/diary/YYYY-MM-DD.md`，不进 `events.jsonl`，也不参与事件统计。Obsidian 直接可读，frontmatter 可被 Dataview 查询：

```markdown
---
type: diary
date: 2026-12-20
mood: 7
energy: 6
tags: [工作, 开发]
event_ids: [E20261220-001]
---

# 2026-12-20

## 今日记录

今天把日记能力补上了，心情不错
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| type | str | 固定 `diary`，便于 Dataview / 搜索区分 |
| date | str | 与文件名一致的 `YYYY-MM-DD` |
| mood | int | 心情 1-10，可选，未提供时不写该字段 |
| energy | int | 精力 1-10，可选，未提供时不写该字段 |
| mood_emoji | str | 心情 emoji（如 😭），可选，与 `mood` 数字并存；Notion 导入的往期日记只有 emoji 没有分数，多篇同日时可能是列表 |
| tags | array | 日记标签，与事件 `tags` 相互独立，多次写入合并去重 |
| event_ids | array | 关联的事件 ID（如 `E20261220-001`），多次写入合并去重 |

约定：

- **触发条件**：用户话语里出现「日记」二字才写入 `diary`；没有「日记」字样的说法（如"记一下今天"）按事件处理，归属不清时先问用户
- 一天一个文件；`diary add` 多次写同一天时**追加**到 `## 今日记录` 小节末尾，不覆盖已有正文
- frontmatter 由脚本维护（`type` / `date` / `mood` / `energy` / `tags` / `event_ids`），其余字段原样保留
- `mood` / `energy` 只接受 1-10 的整数，越界或非数字直接报错
- 只改写 `diary/` 目录下的当天文件，不触碰用户既有的其他日记 `.md`
- `day --date` 是「当天视图」：日记原文 + 当天主事件（不含媒体/游戏）+ 媒体与游戏条数

## update 命令约定

`update <id> [--status] [--what] [--when] [--deadline] [--tag] [--category] [--progress] [--next] [--blocker] [--waiting-on] [--outcome] [--sport-type] [--duration] [--distance] [--intensity] [--calories] [--note] [--priority] [--done-at]`

- 仅更新指定字段，其余继承最新版本；未提供的字段保持不变
- `--deadline` / `--tag` / `--note` 传空字符串表示清空；`--priority` 传空字符串恢复默认 P2；`--category` 传空字符串归入 `其他`
- `--progress` 接受 `0-100`，传空字符串清空；`--next` / `--blocker` / `--waiting-on` / `--outcome` 传空字符串清空
- `--sport-type` / `--duration` / `--distance` / `--intensity` / `--calories` 传空字符串清空
- `status=done` 且未显式传 `--progress` 时自动写入 `100`；`status=cancelled` 与 `done` 同属关闭状态，不计入未完成或逾期
- `status` 转为 `done` 且无 `done_at` 时自动写入当前时刻；补记历史完成事项用 `--done-at YYYY-MM-DD` 指定真实完成日，避免按时完成率失真
- `status` 从 `done` 转回其他状态时清空 `done_at`

## 归纳报告结构

周/月报告骨架包含：本期范围、事件总数、状态分布、标签分类、按时完成率、平均完成耗时、未完成逾期与临期计数、**逾期与临期明细区块**、事件明细、归纳占位标记 `<!-- EVENT_TRACKER_SUMMARY -->`、生成时间。

统计口径：
- 按时完成率 = 有截止日且有 `done_at` 的已完成任务中，`done_at` 日期 ≤ `deadline` 的比例；无样本时标注「无数据」
- 平均完成耗时 = `done_at` 日期 − `when` 日期的均值（天）
- 逾期/临期判定基于报告生成日，仅统计 `status != done` 且带截止日的事件
- 一级分类分布 = 按固定分类统计；旧事件缺失或非法值归入 `其他`
- 优先级分布 = 各档位（P0/P1/P2）总条数与其中未完成条数；未标注按 P2 计；另单列「P0 未完成逾期」项数
- 事件明细与「逾期与临期」条目逐条标注优先级（如 `[2026-11-28][doing] P2 **事件名**`）；事件明细同步展示进度、下一步、卡点、等待对象和结果

归纳正文由助手填写并替换占位标记，要求：按主题聚合进展、直接引用「逾期与临期」区块、给出下一步建议，不虚构事件明细之外的事实。

## 看板（dashboard.html / dashboard.md + media.html / media.md + games.html / games.md）

`web` 命令基于 `events.jsonl` 同时生成主事件看板、独立媒体看板和独立游戏看板，输出到 `日记/DSH/`（可用 `--out` 覆盖基准路径，`.md` / `media.*` / `games.*` 自动生成在同目录）：
- `dashboard.html` / `dashboard.md` — 主事件看板，只展示非媒体、非游戏事件；带 `影视`/`动漫`/`电影` 或 `游戏` 标签的事件会被移出
- `media.html` / `media.md` — 独立影视与动漫看板，按「影视」「动漫」两个区块展示，可按年份、类型、状态和搜索筛选
- `games.html` / `games.md` — 独立游戏看板，只展示带 `游戏` 标签的事件，可按年份、状态和搜索筛选

媒体/游戏识别口径：事件 `tags` 含 `影视` 或 `电影` 归入影视，含 `动漫` 归入动漫，同时含 `影视` 和 `动漫` 时按影视归属；含 `游戏` 标签的事件归入游戏看板。

数据与渲染逻辑分离：`scripts/dashboard.py` 提供 `build_dashboard` / `build_dashboard_md`（主看板）、`build_media_dashboard` / `build_media_dashboard_md`（媒体看板）与 `build_game_dashboard` / `build_game_dashboard_md`（游戏看板），`event_tracker.py` 负责命令调度。主看板复用 `_deadline_status` 判定与排序口径。

紧急度判定（未完成事项以生成当天为基准，按 `deadline` 计算）：逾期（<0 天）> 今天截止 > 3 天内 > 7 天内 > 无截止；已完成项固定排末尾，其截止标签按 `done_at` 显示为「提前 N 天完成 / 按时完成 / 逾期 N 天完成」，不会按当前日期显示为逾期。排序：未完成项按 紧急度 → 截止日 → 优先级（P0 在前）→ id；已完成 / 已取消项按「记于」(`when`) 日期降序（新的在前）→ 优先级 → id。看板仅作展示，不回写事件数据。

重要级别完成度（HTML 随所选年份动态更新；MD 固定统计默认年份，口径一致）：
- 总任务数 / 完成数 / 未完成数（`status != done`，含 todo、doing、blocked）
- 完成度 = 完成数 ÷ 总任务数（百分比，保留 1 位小数）
- 已逾期未完成数、P0 未完成数、P0 已逾期未完成数
- 延迟率 = 已逾期未完成数 ÷ 未完成数；未完成数为 0 时输出「—」（YAML 写 `delay_rate: null`）
- 优先级缺省或非法值按 P2 统计，故 P0+P1+P2 条数之和恒等于总任务数

HTML 版：默认选中当年，标题里的年份下拉框可切换数据中存在的其他年份（不提供「全部」），概览指标随年份重新计算；概览统计条为单层布局，可点击筛选项与一级分类、搜索叠加；分类区只显示一级分类按钮，不把标签全量展开为筛选按钮；每条事件下方显示小标签，搜索框可搜索标签或事件内容；长描述默认两行并支持展开，备注里的 URL 显示为「查看链接」；任务行带 `P0`/`P1`/`P2` 徽章（红/橙/灰）。

生命周期视图：事件行展示 `progress`、`next_action`、`blocker`、`waiting_on`、`outcome`；`cancelled` 事件显示「已取消」，仍保留在数据中但不计入未完成、逾期和完成率分母之外的活跃任务。`show <id>` 查看完整版本时间线，`open` 查看全部未完成事项，`stale N` 查看超过 N 天未更新的未完成事项。

Markdown 版约定：
- YAML frontmatter 字段：`type: event-dashboard`、`year`、`generated`、`total`、`pending`、`overdue`、`due_soon`、`done`、`completion_rate`、`overdue_open`、`p0_total`、`p0_open`、`p0_overdue`、`delay_rate`（供 Dataview 查询，满足 `total = pending + done`）
- 正文含「重要级别完成度」指标表、优先级分布一行、`[!info]` 概览 callout、待办表（紧急度/优先级/分类/事件/状态/截止日/标签/记录日/说明）、已完成表（优先级/分类/事件/截止日/标签/记录日/说明）
- 表格单元格中的 `|` 转义为 `\|`，换行压平为空格；无数据时输出占位提示而非空表
- 紧急度图标：🔴逾期 / 🟠今天 / 🟡3天内 / 🔵7天内 / ⚪无截止或更远
