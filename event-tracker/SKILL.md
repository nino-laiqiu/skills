---
name: event-tracker
description: "记录事件进展、写日记、周月归纳、生成看板。触发词：事件追踪、Event Tracker、日记、写日记、记录事件、周梳理、看板、生成看板。"
description_zh: "事件追踪：事件日记、周月归纳与看板"
description_en: "Event Tracker: event journaling, reviews and dashboard"
version: 0.8.7
metadata: {"clawdbot": {"emoji": "📋"}}
display_name: "事件追踪"
display_name_en: "Event Tracker"
icon: "icon.svg"
visibility: "public"
---

# 事件追踪 (Event Tracker) — 事件日记、周/月归纳与看板

把口述的事件进展变成可检索的结构化流水，把每天的感受写成 Obsidian 可直接阅读的 Markdown 日记，按周/月归纳成报告，并生成一眼看清待办与截止日的可视化看板。数据落在 Obsidian vault 的 `日记/DSH/`；`diary` 只写独立的 `diary/YYYY-MM-DD.md`，**不写入 `events.jsonl`，也不改动用户已有的其他日记文件**。归纳由助手在对话中直接完成，不需要任何外部 API、密钥或第三方依赖。

五项能力互为补充：`log` 沉淀数据，`diary` 沉淀当天的心情与感受，`list` 精确检索，`weekly`/`monthly` 做周期性回顾，`web` 提供日常快速总览。

## 何时使用

- **记录**：用户描述一件正在推进的事（如"今天把主板换了，下周三前要装好系统"），含事件名、做了什么、时间、截止时间四要素
- **记录运动**：用户描述"今天跑步 5 公里 30 分钟"时，用 `sport` 命令或 `log` 的运动字段记录
- **更新**：用户说"那件事做完了""截止日改到下周""被卡住了"——用 `update` 追加新版本，不覆盖历史
- **查询**：用户问"之前那件事什么时候截止""某天记了什么""哪些快到期了"（`list --due 7`）
- **写日记**：用户话语里出现「日记」二字（如"写日记：……""补 12-18 的日记""今天的日记"）——用 `diary add` 追加到当天 Markdown 日记。**没出现「日记」二字一律不走 diary**："记一下今天""今天心情不错"这类说法按事件处理，归属不清时先问用户。用户问"这天都发生了什么"用 `day --date` 把日记与当天事件一起看
- **周/月梳理**：用户说"这周梳理一下""周总结""这个月做了什么"——生成报告骨架并由助手回填归纳
- **看板**：用户说"生成看板""看看还有什么没做"——产出 HTML 与 Markdown 双份看板
- **媒体与游戏同步**：用户说"同步 Movie&TV List / Animation / Game Time""拉取 2026 电影/动漫/游戏"——通过 Notion MCP 拉取并按标题匹配更新事件，规则见 `references/notion-media-sync.md`
- **个人模式提醒**：记录新事件、更新进展、处理反复延期/重启或讨论长期计划时，读取 `references/personal-patterns.md`；命中相似模式才给简短提醒。

## 环境前提

- Python 3.8+（本机实测 3.13.7）
- 零第三方依赖、零密钥、零网络调用

## 数据位置（自动探测，禁止硬编码）

```bash
python scripts/event_tracker.py config-check        # 查看实际 vault 路径、事件数
```

vault 来源优先级：`--vault` 参数 > `%APPDATA%/obsidian/obsidian.json` 中 `open:true` 的条目。

数据目录固定为 vault 下的 `日记/DSH/`（目录名沿用历史值 `DSH`，与技能标识解耦，改名不迁移既有数据）：
- `events.jsonl` — 事件流水（append-only，一行一事件）
- `diary/YYYY-MM-DD.md` — 日记（Markdown + YAML frontmatter，Obsidian 直接可读；**不进入 `events.jsonl`**）
- `reviews/YYYY-Www.md` — 周梳理
- `reviews/YYYY-MM.md` — 月梳理

## 工作流

### 1. 记录事件

用户口述后，抽取字段并调用：

```bash
python scripts/event_tracker.py log \
  --event "更换主板" \
  --what "B560M 已装机，待验证内存通道" \
  --when "2026-11-23" \
  --deadline "2026-11-26" \
  --status doing \
  --priority P1 \
  --category 生活 \
  --progress 60 \
  --next "验证内存通道" \
  --blocker "等待配件" \
  --waiting-on "供应商" \
  --tag "硬件,电竞房"
```

字段抽取规则见 `references/conventions.md`。必填：`--event`、`--what`。**分类、截止日、优先级三项口述里没提到就必须追问**，不许静默用默认值补齐（详见下面「录入前确认」）。`--when` 默认今天，`--progress` 在 `done` 时默认 100，其余可省略。记录后回显 ID 与关键字段供用户确认。

#### 录入前确认（缺就追问）

用户口述事件很少正好按模板来，缺项要问，不能替他猜：

- **一级分类**：工作 / 副业 / 学习 / 生活 / 健康 / 娱乐 / 购物，必须是用户认可的选择，不许默认落「其他」
- **截止日**：有就记日期；确实没有也要用户明说「没有截止日」才留空
- **优先级**：P0 / P1 / P2，三选一
- **状态**：`todo` / `doing` / `done` / `blocked` / `cancelled` 按语义判断，有歧义才问一次（如「把稿子发出去了」是 done 还是等回复）
- **下一步**：`doing` 但没有 `next_action` 时不必追问，回显时标一行 `缺：下一步` 即可

追问尽量**一轮问完**（把缺的分类、截止日、优先级一次列出来问），不要一项一项来回确认。脚本的 `--category` 默认「其他」、`--priority` 默认 P2 只是旧数据和外部导入的兜底，不能用来跳过确认。

### 1c. 记录运动

用户说"今天跑步 5 公里 30 分钟""骑车 20 公里"这类内容时，用 `sport` 快捷命令：

```bash
python scripts/event_tracker.py sport \
  --type 跑步 --duration 30 --distance 5 --intensity 中 --calories 320 \
  --date 2026-12-20 --note "夜跑"
```

- 自动生成 `category=健康`、`tags=["运动", "跑步"]`、`status=done`、`progress=100` 的事件。
- 写入 `sport_type`、`duration_min`、`distance_km`、`intensity`、`calories` 字段。
- 也可在 `log` / `update` 中使用 `--sport-type --duration --distance --intensity --calories`。

### 2. 更新进展

事情状态会变化（doing→done、截止日调整、受阻解除）。用 `update` 追加新版本，**不改写历史**：

```bash
python scripts/event_tracker.py update E20261123-001 --status done --what "装好了，双通道已验证"
python scripts/event_tracker.py update E20261123-001 --deadline 2026-11-30 --category 生活 --tag "硬件,电竞房"
python scripts/event_tracker.py update E20261123-001 --progress 80 --next "验证稳定性" --blocker "" --outcome "已完成装机"
python scripts/event_tracker.py update E20261123-001 --status done --done-at 2026-11-25  # 补记真实完成日
```

- `--deadline` / `--tag` / `--note` 传空字符串表示清空；未提供的字段保持不变
- `--category` 必须是 工作 / 副业 / 学习 / 生活 / 健康 / 娱乐 / 购物 之一，传空字符串归入「其他」
- `--priority P0|P1|P2` 调整重要级别，传空字符串恢复默认 P2
- `--progress 0-100` 设置进度，传空字符串清空；`--next` / `--blocker` / `--waiting-on` / `--outcome` 设置下一步、卡点、等待对象和结果，传空字符串清空
- `--sport-type` / `--duration` / `--distance` / `--intensity` / `--calories` 更新运动字段，传空字符串清空
- `--status cancelled` 表示取消，取消和完成都不再计入未完成或逾期
- `status` 转 `done` 时自动写完成时间；**补记过去完成的事项必须带 `--done-at`**，否则按时完成率会被低估
- 读取时按 `id` 折叠取最新版本，历史版本始终留在 JSONL 中可追溯

### 3. 查询

```bash
python scripts/event_tracker.py list --date 2026-11-23        # 某天
python scripts/event_tracker.py list --from 2026-11-01 --to 2026-11-30
python scripts/event_tracker.py list --category 生活 --status doing
python scripts/event_tracker.py list --tag 硬件
python scripts/event_tracker.py list --priority P0               # 只看 P0
python scripts/event_tracker.py list --due 7                  # 逾期 + 未来7天内到期
python scripts/event_tracker.py list --json                   # 结构化输出，便于二次处理
python scripts/event_tracker.py show E20261123-001            # 单事件当前状态 + 完整时间线
python scripts/event_tracker.py open                          # 全部未完成事项
python scripts/event_tracker.py stale 7                       # 超过 7 天未更新的未完成事项
```

查询结果按截止日升序（无截止排末尾），便于先看最紧急的。

### 4. 写日记（diary）

日记是独立的 Markdown 文件，落在 vault 的 `日记/DSH/diary/YYYY-MM-DD.md`，**不写入 `events.jsonl`**，在 Obsidian 里直接可读（YAML frontmatter + 正文）。

```bash
python scripts/event_tracker.py diary add --content "今天把日记能力补上了，心情不错" --mood 7 --energy 6 --mood-emoji 😊 --tag "工作,开发" --event-id E20261220-001
python scripts/event_tracker.py diary add --date 2026-12-20 --content "晚上又想到一个点子"   # 同一天再写一段，追加不覆盖
python scripts/event_tracker.py diary show --date 2026-12-20     # 看当天日记原文
python scripts/event_tracker.py diary list --from 2026-12-01 --to 2026-12-31
python scripts/event_tracker.py diary search 跑步
python scripts/event_tracker.py day --date 2026-12-20            # 当天日记 + 主事件 + 媒体/游戏条数
```

- 一天一个文件；同一天多次 `diary add` 都追加到 `## 今日记录` 小节末尾，不覆盖已有正文
- 触发判定：话语里出现「日记」二字才写日记；「记一下今天」这类不带「日记」的说法默认走事件录入，真伪不明时先问用户要写日记还是记事件
- `--mood` / `--energy` 为 1-10 整数；`--mood-emoji` 原样写 emoji，存 frontmatter 的 `mood_emoji`（与 `mood` 并存，Notion 导入的旧日记就是 emoji 形式）；`--tag`、`--event-id` 与已有值合并去重
- `--date` 省略时默认今天，也可用来补写过去的日记
- 只写 `diary/` 下的文件，不碰用户已有的其他日记 `.md`

### 5. 周/月梳理（两步）

**第一步 — 生成骨架**（脚本只做筛选与统计，不生成归纳）：

```bash
python scripts/event_tracker.py weekly --date 2026-11-23      # 该日期所在 ISO 周
python scripts/event_tracker.py monthly --month 2026-11
```

**第二步 — 填写归纳**（必须由助手完成，不可留给占位符）：

1. 读取上一步输出的报告文件（路径在命令回显中）
2. 依据「统计」「逾期与临期」「事件明细」撰写归纳正文，要求：
   - 按主题聚合进展，不逐条罗列
   - 直接引用报告中的「逾期与临期」区块，点名具体事项与逾期天数
   - 参考按时完成率、平均耗时与优先级分布评估执行效率，点名未完成的 P0 事项
   - 给出下一步建议
   - 严禁虚构事件明细之外的事实
3. 用归纳正文替换文件中的 `<!-- EVENT_TRACKER_SUMMARY -->` 标记行
4. 向用户回显报告路径与 2-3 条要点

覆盖已有报告前脚本自动写 `.bak`；无事件时生成占位报告而非报错。

### 6. 看板（web）

一次生成主事件看板、影视/动漫看板和游戏看板共六份文件：
- `dashboard.html` / `dashboard.md` — 主事件看板，只展示非媒体事件
- `media.html` / `media.md` — 独立影视与动漫看板，按影视/动漫分区
- `games.html` / `games.md` — 独立游戏看板，只展示带 `游戏` 标签的事件

```bash
python scripts/event_tracker.py web                          # 默认输出到 <vault>/日记/DSH/dashboard.*
python scripts/event_tracker.py web --out "E:/path/看板.html"  # 自定义路径（.md 自动生成在同目录）
python scripts/event_tracker.py web --year 2025               # 查看指定年份（默认当年）
```

看板特性：
- HTML 默认显示当年事件，标题里的年份是可切换下拉框（只列出数据中存在的年份，不含「全部」）；切换年份后指标卡与统计卡动态更新；`--year` 可指定默认选中的年份
- Markdown 按默认年份生成
- 未完成优先，按紧急度排序：逾期 → 今天截止 → 3天内 → 7天内 → 无截止；已完成 / 已取消排在后面，按「记于」(`when`) 日期降序（新的在前），同一天再按优先级、id
- **重要级别完成度**：总任务数、完成数、未完成数、完成度（完成数÷总数）、已逾期未完成数、P0 未完成数、P0 已逾期未完成数、延迟率（已逾期未完成÷未完成数；无未完成时显示「—」）
- HTML 版：概览指标合并为单层统计条并可点击筛选；顶部只按一级分类筛选；每条事件下方显示小标签；搜索框可搜索标签或事件内容；长描述默认两行并支持展开，备注里的 URL 显示为「查看链接」
- 事件行会展示 `progress`、`next_action`、`blocker`、`waiting_on`、`outcome`；`cancelled` 显示为已取消，不计入未完成和逾期
- 媒体看板：带 `影视`/`动漫`/`电影` 标签的事件从主看板移出，进入 `media.html`；可按年份、影视/动漫类型、状态和搜索筛选，并按影视/动漫两个区块展示
- 游戏看板：带 `游戏` 标签的事件从主看板移出，进入 `games.html`；可按年份、状态和搜索筛选
- Markdown 版：YAML frontmatter 含统计字段（可被 Dataview 查询），含「重要级别完成度」表格、概览 callout、待办表与已完成表（均带优先级与一级分类列），逾期 🔴 / 临期 🟠🟡
- `priority` 缺省或非法值一律按 **P2** 统计（不设「未定级」桶，P0+P1+P2 数之和恒等于总数）
- `category` 固定为 工作 / 副业 / 学习 / 生活 / 健康 / 娱乐 / 购物 七个一级分类；旧事件缺失或非法值时默认归入「其他」
- 两份看板统计口径与排序完全一致；零依赖、纯静态，数据更新后重跑命令刷新

### 7. 备份（backup）

打包技能文件与事件数据，用于换电脑迁移：

```bash
python scripts/event_tracker.py backup                       # 默认输出到 ~/event-tracker-backup-<时间戳>.zip
python scripts/event_tracker.py backup --out "E:/backup.zip"  # 自定义路径
```

zip 内分 `skill/`（技能全部文件）与 `data/`（事件流水、报告、看板）两区，附 `RESTORE.txt` 恢复说明。换电脑时解压后按说明放回对应位置即可。

### 8. Notion 媒体同步

电影、动漫和游戏以 Notion 为源，不重复手工记事件。拉取 `Movie&TV List`、`Animation` 和 `Game Time` 的 2026 数据后，按 `references/notion-media-sync.md` 的字段映射和标题归一化规则同步：匹配已有事件则追加更新版本，未匹配才新增；状态更新以 Notion 为准（Done → done、Doing → doing、Fail → cancelled）。

### 9. 个人模式提醒

在记录新事件、更新进展、处理反复延期/重启或讨论长期计划时，先读取 `references/personal-patterns.md`。仅当新事件命中其中的触发模式时，在完成主要回答后用一行简短“提醒：……”指出；普通查询、无匹配或用户要求不要提醒时不主动提。提醒不诊断、不贴标签、不复述隐私细节，同一模式无新事实不重复。

## 交互约定

- 记录后回显事件 ID 与关键字段，让用户确认
- 录入时分类 / 截止日 / 优先级缺失必须追问，不得悄悄用默认值补齐；用户明确说「没有截止日」才留空
- 梳理后回显报告路径与事件数，并摘要要点
- 归纳必须回填到报告文件，不得只口头输出
- 不主动修改用户现有日记 `.md` 文件；`diary add` 只追加 `diary/` 下当天文件，不覆盖原有正文

## 已知限制

- 归纳质量取决于事件明细的完整度；记录时字段越具体，梳理价值越高
- 报告骨架由脚本生成，归纳部分需助手在对话中完成
- 一级分类固定为 7 类加「其他」，不支持用户自定义一级分类；主题关键词继续放在 `tags`
- 无 `amount` / `duration` 字段：买东西、看书、看电视等场景只能用 `tags` + `note` 记录，无法统计金额、页数或时长
- 优先级只有 P0/P1/P2 三档，没有「不适用/未定级」这一档；旧数据或外部导入未标注时按 P2 计（正常录入前会先问到）
- 延迟率只看「当前仍未完成且已逾期」的任务，不含历史上晚交付的已完成任务（那部分由按时完成率反映）
- 按时完成率依赖 `done_at`；补记的历史完成事项若未指定 `--done-at`，会被视为当日完成
- 日记不接入 HTML 看板，按需求保持 Markdown 原文直接在 Obsidian 里读；`mood` / `energy` 只接受 1-10 整数
