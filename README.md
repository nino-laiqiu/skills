# skills

个人 Codex 技能集合。

## 技能列表

| 技能 | 说明 |
| --- | --- |
| `event-tracker` | 事件追踪：事件流水、生命周期、运动记录、Markdown 日记（Obsidian 可读）、周/月归纳、HTML/Markdown 看板、Notion 媒体与游戏同步。触发词：事件追踪、Event Tracker、记录事件、写日记、周梳理、看板、影视动漫游戏同步。 |
| `bookkeeping` | AI 记账与消费分析：口述记账、批量导入、消费统计、增长分析、HTML/Markdown 报告。触发词：记账、记一笔、消费、支出、消费统计分析。 |

## 安装

Codex 技能目录：

- 用户级：`~/.codex/skills/`（Windows 默认 `C:\Users\<用户名>\.codex\skills`）
- 项目级：`<项目根>/.agents/skills/` 或 `<项目根>/.codex/skills/`

将需要的技能目录复制到对应目录，新建会话即可使用。具体用法见各技能的 `SKILL.md`。

## 目录约定

- 每个技能一个顶级目录，入口为 `SKILL.md`
- 技能运行数据保存在本地，不纳入本仓库：`event-tracker` 的 `events.jsonl`、`diary/`、看板，`bookkeeping` 的 `data/bookkeeping.json` 等
- `event-tracker` 的日记是独立的 Markdown 文件（`<vault>/日记/DSH/diary/YYYY-MM-DD.md`），不写入 `events.jsonl`
- `scripts/` 使用 Python 3 标准库，无第三方依赖；建议 Python 3.8+（本机使用 3.13）
- `event-tracker` 生成 `dashboard.*`、`media.*`、`games.*` 三套看板
- `bookkeeping` 包含 `make_report.py` / `make_report_nohouse.py` 消费分析报告脚本

## 许可

个人技能集合，欢迎参考使用；转载或复用请注明出处。
