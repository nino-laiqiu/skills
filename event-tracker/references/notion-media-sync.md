# Notion 影视、动漫与游戏同步约定

用于把 Notion 中的 2026 电影/剧集、动漫和游戏同步到 Event Tracker。后续拉取必须按归一化标题匹配已有事件，更新状态而不是重复新增。

## 数据源

| 来源 | Notion 页面 | Data Source |
| --- | --- | --- |
| Movie&TV List | `ec7a0c74-2118-407d-acb8-7bcc6f77f365` | `collection://e18e9422-fb0b-4f60-a090-fe5c47bb27b8` |
| Animation | `22e1b738-a970-489a-8610-46c8c7533a18` | `collection://201ae5e6-199e-4372-ae82-3a032e69788d` |
| Game Time | `47ab5e70-8a04-4f4d-8848-905a0d124661` | `collection://f708992a-f55c-4aba-9689-372da7be63be` |

2026 查询口径：

- Movie&TV List：`date:观影日期:start LIKE '2026%'`
- Animation：`年份 = '2026'`
- Game Time：`date:游戏开始时间:start LIKE '2026%'`

## 字段映射

Movie&TV List：

- `剧名称` → `event`
- `状态`：`Done` → `done`，`Doing` → `doing`
- `类型` → `tags`，并追加 `Notion同步`、`影视`
- `链接` → 合并到 `note`
- `后感` → `outcome`
- `观影日期` → `when`；完成时同时写入 `done_at`
- `category` → `娱乐`，`priority` → `P2`

Animation：

- `动漫` → `event`
- `状态`：`Done` → `done`，`Doing` → `doing`，`Fail` → `cancelled`
- `类型` → `tags`，并追加 `Notion同步`、`动漫`
- `链接` → 合并到 `note`
- `看番日期` → `when`；完成时同时写入 `done_at`
- `category` → `娱乐`，`priority` → `P2`

Game Time：

- `游戏名称` → `event`
- `状态`：`Done` → `done`，`Doing` → `doing`，`Fail` → `cancelled`
- `类型` → `tags`，并追加 `Notion同步`、`游戏`
- `游戏时长` → `note`（如 `游戏时长: 34H`）
- `链接` → 合并到 `note`
- `游戏开始时间` → `when`
- `category` → `娱乐`，`priority` → `P2`
- 新游戏完成时不要虚构完成时间；保留已有事件的 `done_at`，缺失时留空

## 去重与状态识别

标题归一化后再匹配：去掉 `看电影`、`看电视剧`、`看剧`、`追剧`、`看动漫`、`看番` 和一些标点空格。例如：

- `看电影《三大队》` 与 `三大队` 是同一事件
- `看电视剧昭阳公主` 与 `昭阳公主` 是同一事件
- `逐玉看剧` 与 `逐玉` 是同一事件
- `ps5版本-影之刃零` 与 `游戏影之刃零` 是同一事件
- `空之轨迹2nd` 与 `空之轨迹2` 是同一事件

匹配到已有事件时：

- 保留原 `id`，追加新版本，不新建重复事件
- 更新 `status`、`category`、`when`、`done_at`、`outcome`、`tags`、`note`
- 保留原 `deadline`、`priority`、`what` 等历史信息
- 如果 Notion 状态变成 `Done`，进度写 `100`；变成 `Fail` 写 `cancelled`，不计入未完成和逾期

同一个来源内重复标题时，按 `done > doing > cancelled` 合并，并采用最新日期和可用链接。例如 Animation 中同一作品同时有 `Doing` 和 `Done` 时只保留一条最终事件。

## 后续同步流程

1. 用 Notion MCP 查询上述三个 data source，筛选目标年份数据。
2. 读取当前 `events.jsonl` 最新事件，按归一化标题建立索引。
3. 匹配已有事件则追加更新版本，未匹配则新增事件。
4. 重新运行 `event_tracker.py web` 刷新看板。

看板输出：`web` 会生成主事件看板 `dashboard.html`/`dashboard.md`、独立媒体看板 `media.html`/`media.md` 和独立游戏看板 `games.html`/`games.md`。带 `影视`/`动漫`/`电影` 标签的事件进入 `media.*`，带 `游戏` 标签的事件进入 `games.*`，都不进入主事件看板。
