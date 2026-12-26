"""事件追踪看板 - 生成自包含静态 HTML。零第三方依赖。"""
import datetime as dt
import html
import json
import re
from pathlib import Path

STATUS_META = {
    "todo": ("待办", "#9aa59a"),
    "doing": ("进行中", "#d6b25e"),
    "blocked": ("受阻", "#df7a67"),
    "done": ("已完成", "#8fb79a"),
    "cancelled": ("已取消", "#6f7b70"),
}

PRIORITY_META = {
    "P0": ("最高", "#ef4444"),
    "P1": ("高", "#f59e0b"),
    "P2": ("普通", "#6b7280"),
}
DEFAULT_PRIORITY = "P2"
PRIORITY_ORDER = ("P0", "P1", "P2")
PRIMARY_CATEGORIES = ("工作", "副业", "学习", "生活", "健康", "娱乐", "购物")
FALLBACK_CATEGORY = "其他"
CATEGORY_ORDER = PRIMARY_CATEGORIES + (FALLBACK_CATEGORY,)
CATEGORY_SET = set(CATEGORY_ORDER)


def _prio(e):
    """读取事件优先级；未标注或非法值一律按 P2 处理。"""
    v = str(e.get("priority") or "").strip().upper()
    return v if v in PRIORITY_META else DEFAULT_PRIORITY


def _category(e):
    """读取一级分类；缺省或非法值归入“其他”。"""
    v = str(e.get("category") or "").strip()
    return v if v in CATEGORY_SET else FALLBACK_CATEGORY


def _media_kind(x):
    """媒体事件按来源标签区分影视/动漫；影视优先。"""
    tags = set(x.get("tags", []))
    if "影视" in tags or "电影" in tags:
        return "影视"
    if "动漫" in tags:
        return "动漫"
    return "其他"


def _sport_summary(x):
    parts = []
    if x.get("sport_type"):
        parts.append(str(x["sport_type"]))
    if x.get("duration_min") is not None:
        parts.append("%d 分钟" % int(x["duration_min"]))
    if x.get("distance_km") is not None:
        parts.append("%g 公里" % float(x["distance_km"]))
    if x.get("intensity"):
        parts.append("强度 " + str(x["intensity"]))
    if x.get("calories") is not None:
        parts.append("%d 千卡" % int(x["calories"]))
    return " · ".join(parts)


def _year_of(e):
    try:
        return dt.date.fromisoformat(str(e.get("when") or "")).year
    except (ValueError, TypeError):
        return None


def _deadline_status(e, today):
    """返回 (urgency_rank, label, css_class)。rank 越小越紧急。"""
    dl = e.get("deadline", "")
    if e.get("status") == "cancelled":
        return 9, "已取消", "cancelled"
    if e.get("status") == "done":
        if not dl:
            return 9, "已完成", "done"
        try:
            deadline = dt.date.fromisoformat(dl)
        except (ValueError, TypeError):
            return 9, "已完成", "done"
        done_at = str(e.get("done_at") or "")
        try:
            done_day = dt.date.fromisoformat(done_at[:10])
        except (ValueError, TypeError):
            return 9, "已完成", "done"
        delta = (done_day - deadline).days
        if delta < 0:
            return 9, "提前 %d 天完成" % -delta, "done"
        if delta > 0:
            return 9, "逾期 %d 天完成" % delta, "done"
        return 9, "按时完成", "done"
    if not dl:
        return 4, "无截止", "none"
    try:
        d = dt.date.fromisoformat(dl)
    except (ValueError, TypeError):
        return 4, "日期异常", "none"
    delta = (d - today).days
    if delta < 0:
        return 0, "逾期 %d 天" % -delta, "overdue"
    if delta == 0:
        return 1, "今天截止", "today"
    if delta <= 3:
        return 2, "%d 天后截止" % delta, "soon"
    if delta <= 7:
        return 3, "%d 天后截止" % delta, "week"
    return 4, "%d 天后" % delta, "later"


def _esc(s):
    return html.escape(str(s or ""), quote=True)


def _fmt_pct(v):
    return "—" if v is None else "%.1f%%" % v


def _prepare(events, today):
    """统一整理事件条目：紧急度、优先级、排序。HTML 与 MD 共用。"""
    items = []
    for e in events:
        rank, dl_label, dl_class = _deadline_status(e, today)
        status = e.get("status", "todo")
        done = status == "done"
        cancelled = status == "cancelled"
        prio = _prio(e)
        items.append({
            "id": e.get("id", ""),
            "event": e.get("event", ""),
            "what": e.get("what", ""),
            "when": e.get("when", ""),
            "year": _year_of(e),
            "deadline": e.get("deadline", ""),
            "status": status,
            "progress": e.get("progress"),
            "next_action": e.get("next_action", ""),
            "blocker": e.get("blocker", ""),
            "waiting_on": e.get("waiting_on", ""),
            "outcome": e.get("outcome", ""),
            "sport_type": e.get("sport_type", ""),
            "duration_min": e.get("duration_min"),
            "distance_km": e.get("distance_km"),
            "intensity": e.get("intensity", ""),
            "calories": e.get("calories"),
            "priority": prio,
            "prio_label": PRIORITY_META[prio][0],
            "category": _category(e),
            "tags": e.get("tags", []),
            "note": e.get("note", ""),
            "dl_label": dl_label,
            "dl_class": dl_class,
            "_rank": 9 if (done or cancelled) else rank,
            "_done": done,
            "_cancelled": cancelled,
            "_closed": done or cancelled,
        })
    # 未完成：紧急度 → 截止日 → 优先级 → id；已完成/已取消：记于(when) 降序 → 优先级 → id
    open_items = [x for x in items if not x["_closed"]]
    closed_items = [x for x in items if x["_closed"]]
    open_items.sort(key=lambda x: (x["_rank"], x["deadline"] or "9999",
                                   x["priority"], x["id"] or x["event"]))
    closed_items.sort(key=lambda x: (x["priority"], x["id"] or x["event"]))
    closed_items.sort(key=lambda x: x["when"] or "", reverse=True)
    return open_items + closed_items


def _metrics(items):
    """重要级别完成度指标。延迟率 = 已逾期未完成 ÷ 未完成数；无未完成时为 None。"""
    total = len(items)
    done_n = sum(1 for x in items if x["_done"])
    cancelled_n = sum(1 for x in items if x["_cancelled"])
    pending = total - done_n - cancelled_n
    overdue = [x for x in items if not x["_closed"] and x["dl_class"] == "overdue"]
    p0_open = [x for x in items if x["priority"] == "P0" and not x["_closed"]]
    p0_overdue = [x for x in p0_open if x["dl_class"] == "overdue"]
    prio_total = {p: sum(1 for x in items if x["priority"] == p) for p in PRIORITY_ORDER}
    prio_open = {p: sum(1 for x in items if x["priority"] == p and not x["_closed"])
                 for p in PRIORITY_ORDER}
    completion = (100.0 * done_n / total) if total else 0.0
    delay = (100.0 * len(overdue) / pending) if pending else None
    return {
        "total": total,
        "done": done_n,
        "cancelled": cancelled_n,
        "pending": pending,
        "completion": completion,
        "overdue": len(overdue),
        "p0_total": prio_total["P0"],
        "p0_open": len(p0_open),
        "p0_overdue": len(p0_overdue),
        "delay": delay,
        "prio_total": prio_total,
        "prio_open": prio_open,
    }


def build_dashboard(events, today=None, year=None):
    """events: list[dict]; today: dt.date; year: 默认选中的年份。返回 HTML 字符串。"""
    today = today or dt.date.today()
    year = int(year or today.year)
    all_items = _prepare(events, today)
    items = [x for x in all_items if x["year"] == year]
    m = _metrics(items)

    # 始终展示全部一级分类；「其他」仅在旧数据实际使用后出现。
    all_categories = list(PRIMARY_CATEGORIES)
    if any(x["category"] == FALLBACK_CATEGORY for x in all_items):
        all_categories.append(FALLBACK_CATEGORY)
    years = sorted({x["year"] for x in all_items if x["year"]} | {year}, reverse=True)
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")

    # 重要级别完成度：8 个指标，其中与"未完成/逾期/优先级"相关的可点击筛选
    metric_defs = [
        ("总事件数", "%d" % m["total"], "total", "", "全部已记录事件"),
        ("已完成", "%d" % m["done"], "done", "done", "点击只看已完成"),
        ("未完成", "%d" % m["pending"], "pending", "pending", "点击只看未完成"),
        ("完成度", _fmt_pct(m["completion"]), "rate", "", "完成数 ÷ 总任务数"),
        ("逾期未完成", "%d" % m["overdue"], "overdue", "overdue", "点击只看逾期未完成"),
        ("P0 未完成", "%d" % m["p0_open"], "p0open", "p0open", "点击只看 P0 未完成"),
        ("P0 逾期未完成", "%d" % m["p0_overdue"], "p0overdue", "p0overdue",
         "点击只看逾期未完成的 P0"),
        ("延迟率", _fmt_pct(m["delay"]), "delay", "",
         "已逾期未完成 ÷ 未完成数"),
    ]
    parts = []
    for label, value, cls, grade, tip in metric_defs:
        inner = ('<div class="metric-num">%s</div><div class="metric-label">%s</div>'
                 % (_esc(value), _esc(label)))
        if grade:
            parts.append('<button class="metric m-%s clickable" data-metric="%s" data-grade="%s" type="button" title="%s">%s</button>'
                         % (cls, cls, grade, _esc(tip), inner))
        else:
            parts.append('<div class="metric m-%s" data-metric="%s" title="%s">%s</div>'
                         % (cls, cls, _esc(tip), inner))
    metric_html = '<div class="metrics">%s</div>' % "".join(parts)

    year_options = "".join(
        '<option value="%s"%s>%s 年</option>'
        % (_esc(str(y)), " selected" if y == year else "", _esc(str(y)))
        for y in years
    )
    category_filters = '<button class="filter category-filter active" data-category="" type="button">全部</button>' + "".join(
        '<button class="filter category-filter" data-category="%s" type="button">%s</button>' % (_esc(c), _esc(c))
        for c in all_categories
    )

    rows = []
    for x in all_items:
        st_label, st_color = STATUS_META.get(x["status"], (x["status"], "#6b7280"))
        tags_html = ('<div class="tags">%s</div>' % "".join(
            '<span class="tag">%s</span>' % _esc(t) for t in x["tags"]
        )) if x["tags"] else ""
        note_html = ""
        if x["note"]:
            note_text = x["note"]
            url_match = re.search(r"https?://\S+", note_text)
            if url_match:
                url = url_match.group(0)
                prefix = note_text[:url_match.start()].strip()
                prefix_html = (_esc(prefix) + " ") if prefix else ""
                note_html = ('<div class="note">%s<a class="note-link" href="%s" target="_blank" rel="noreferrer">查看链接</a></div>'
                             % (prefix_html, _esc(url)))
            else:
                note_html = ('<div class="note" title="%s">%s</div>'
                             % (_esc(note_text), _esc(note_text)))
        prio_html = ('<span class="prio prio-%s" title="优先级 %s %s">%s</span>'
                     % (x["priority"].lower(), x["priority"], _esc(x["prio_label"]),
                        _esc(x["priority"])))
        category_html = '<span class="category">%s</span>' % _esc(x["category"])
        search_text = " ".join([
            x["id"], x["event"], x["what"], x["note"], x["category"],
            x["next_action"], x["blocker"], x["waiting_on"], x["outcome"],
            " ".join(x["tags"]),
        ]).lower()
        has_url = bool(re.search(r"https?://\S+", x["note"])) if x["note"] else False
        long_detail = len(x["what"]) > 80 or (x["note"] and len(x["note"]) > 80 and not has_url)
        more_html = ('<button class="more-btn" type="button" aria-expanded="false">展开</button>'
                     if long_detail else "")
        lifecycle_parts = []
        if x["progress"] is not None:
            lifecycle_parts.append("进度 %d%%" % x["progress"])
        if x["next_action"]:
            lifecycle_parts.append("下一步 " + x["next_action"])
        if x["blocker"]:
            lifecycle_parts.append("卡点 " + x["blocker"])
        if x["waiting_on"]:
            lifecycle_parts.append("等待 " + x["waiting_on"])
        if x["outcome"]:
            lifecycle_parts.append("结果 " + x["outcome"])
        sport = _sport_summary(x)
        if sport:
            lifecycle_parts.append("运动 " + sport)
        lifecycle_html = ('<div class="lifecycle">%s</div>' % "".join(
            '<span>%s</span>' % _esc(p) for p in lifecycle_parts)) if lifecycle_parts else ""
        rows.append(
            '<div class="row %s %s" data-year="%s" data-status="%s" data-done="%s" data-cancelled="%s" data-dlclass="%s" data-prio="%s" data-category="%s" data-search="%s">'
            '<div class="row-main">'
            '<div class="row-title">%s <span class="event-name">%s</span> %s <span class="status" style="color:%s;border-color:%s">%s</span></div>'
            '<div class="row-what" title="%s">%s</div>'
            '%s%s%s%s'
            '</div>'
            '<div class="row-meta">'
            '<div class="deadline %s">%s</div>'
            '<div class="date-line">记于 %s</div>'
            '</div>'
            '</div>' % (
                "done" if x["_done"] else ("cancelled" if x["_cancelled"] else "open"),
                x["dl_class"],
                _esc(str(x["year"] or "")),
                _esc(x["status"]),
                "1" if x["_done"] else "0",
                "1" if x["_cancelled"] else "0",
                x["dl_class"],
                _esc(x["priority"]),
                _esc(x["category"]),
                _esc(search_text),
                prio_html, _esc(x["event"]), category_html, st_color, st_color, _esc(st_label),
                _esc(x["what"]), _esc(x["what"]),
                more_html, note_html, lifecycle_html, tags_html,
                x["dl_class"], _esc(x["dl_label"]),
                _esc(x["when"]),
            )
        )
    rows_html = "".join(rows) if rows else '<div class="empty">暂无事件记录。用 log 命令添加。</div>'

    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>事件追踪看板</title>
<style>
:root{color-scheme:dark;--bg:#101311;--surface:#171c18;--surface-2:#1e251f;--line:#2b342c;--line-strong:#3a463b;--text:#e8ede5;--muted:#9aa59a;--faint:#6f7b70;--accent:#b7d38b;--accent-strong:#d0e7a9;--warning:#d6b25e;--danger:#df7a67;--done:#8fb79a}
*{box-sizing:border-box;margin:0;padding:0}
html{background:var(--bg)}
body{background:var(--bg);color:var(--text);font-family:"Segoe UI","Microsoft YaHei","PingFang SC",sans-serif;font-size:14px;line-height:1.55;padding:32px}
.wrap{max-width:1120px;margin:0 auto}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
button,select,input{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.page-head{display:flex;flex-direction:column;gap:6px;padding-bottom:22px;border-bottom:1px solid var(--line);margin-bottom:24px}
.title-line{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
h1{font-size:26px;font-weight:600;letter-spacing:0;line-height:1.2}
.year-select{background:var(--surface);border:1px solid var(--line);border-radius:6px;color:var(--text);padding:4px 8px;font-size:14px;font-weight:400;cursor:pointer}
.year-select:hover{border-color:var(--line-strong)}
.board-link{font-size:13px;color:var(--accent);margin-left:4px;white-space:nowrap}
.sub{color:var(--muted);font-size:12px}
.section-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin:0 0 12px}
.section-title{font-size:13px;font-weight:600;color:var(--muted);letter-spacing:0}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line);border:1px solid var(--line);border-radius:8px;overflow:hidden;margin-bottom:28px}
.metric{background:var(--surface);border:0;border-radius:0;padding:14px 16px;text-align:left;min-height:82px;transition:background .15s ease}
.metric.clickable{cursor:pointer}
.metric.clickable:hover{background:var(--surface-2)}
.metric.clickable:active{transform:translateY(1px)}
.metric.active{background:var(--surface-2);box-shadow:inset 0 0 0 1px var(--accent)}
.metric-num{font-size:26px;font-weight:600;line-height:1.15;font-variant-numeric:tabular-nums}
.metric-label{font-size:12px;color:var(--muted);margin-top:4px}
.metric.m-done .metric-num{color:var(--done)}
.metric.m-pending .metric-num{color:var(--text)}
.metric.m-overdue .metric-num{color:var(--danger)}
.metric.m-p0open .metric-num{color:var(--warning)}
.metric.m-p0overdue .metric-num{color:var(--danger)}
.metric.m-rate .metric-num{color:var(--accent-strong)}
.metric.m-delay .metric-num{color:var(--muted)}
.events-head{align-items:center;margin-top:4px}
.events-title{font-size:18px;font-weight:600}
.filters{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.filter-label{font-size:12px;color:var(--faint)}
.segmented{display:flex;flex-wrap:wrap;gap:6px}
.filter{background:transparent;border:1px solid var(--line);border-radius:5px;color:var(--muted);padding:4px 10px;font-size:12px;cursor:pointer;transition:background .15s ease,border-color .15s ease,color .15s ease}
.filter:hover{background:var(--surface);border-color:var(--line-strong);color:var(--text)}
.filter:active{transform:translateY(1px)}
.filter.active{background:var(--accent);border-color:var(--accent);color:#1a2118;font-weight:600}
.search{background:var(--surface);border:1px solid var(--line);border-radius:6px;color:var(--text);padding:5px 10px;font-size:12px;min-width:180px}
.search::placeholder{color:var(--faint)}
.search:focus{border-color:var(--accent)}
.list{border-top:1px solid var(--line)}
.row{display:flex;justify-content:space-between;gap:20px;padding:16px 0;border-bottom:1px solid var(--line)}
.row-main{flex:1;min-width:0}
.row-title{display:flex;align-items:baseline;flex-wrap:wrap;gap:8px;font-size:15px;font-weight:600}
.event-name{overflow-wrap:anywhere}
.prio{font-size:10px;font-weight:700;border-radius:3px;padding:1px 5px;border:1px solid;vertical-align:1px}
.prio-p0{color:var(--danger);border-color:rgba(223,122,103,.45);background:rgba(223,122,103,.08)}
.prio-p1{color:var(--warning);border-color:rgba(214,178,94,.45);background:rgba(214,178,94,.08)}
.prio-p2{color:var(--faint);border-color:var(--line);background:transparent}
.category{font-size:11px;font-weight:400;border:1px solid var(--line);border-radius:3px;padding:1px 6px;color:var(--muted)}
.status{font-size:11px;font-weight:400;border:1px solid;border-radius:3px;padding:1px 6px}
.row-what{font-size:13px;color:var(--muted);margin-top:7px;overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.row.expanded .row-what{display:block;overflow:visible;-webkit-line-clamp:unset}
.more-btn{display:inline-block;margin-top:5px;background:none;border:0;padding:0;color:var(--accent);font-size:12px;cursor:pointer}
.more-btn:hover{text-decoration:underline}
.lifecycle{display:flex;flex-wrap:wrap;gap:6px 12px;margin-top:7px;font-size:12px;color:var(--muted)}
.lifecycle span{overflow-wrap:anywhere}
.tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.tag{font-size:10px;color:var(--muted);background:var(--surface);border:1px solid var(--line);border-radius:3px;padding:1px 6px}
.note{font-size:12px;color:var(--faint);margin-top:7px;padding-left:9px;border-left:2px solid var(--line);overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:1;overflow:hidden}
.row.expanded .note{display:block;overflow:visible;-webkit-line-clamp:unset}
.note-link{font-size:12px;color:var(--accent);margin-left:4px}
.row-meta{width:150px;flex-shrink:0;text-align:right}
.deadline{font-size:12px;font-weight:600}
.deadline.overdue{color:var(--danger)}
.deadline.today,.deadline.soon{color:var(--warning)}
.deadline.week{color:var(--accent)}
.deadline.later,.deadline.none{color:var(--faint);font-weight:400}
.deadline.done{color:var(--done)}
.deadline.cancelled{color:var(--faint);font-weight:400}
.row.cancelled .row-title{color:var(--faint)}
.date-line{font-size:11px;color:var(--faint);margin-top:4px}
.empty{text-align:center;color:var(--muted);padding:48px 0;border-bottom:1px solid var(--line)}
.legend{margin-top:18px;font-size:11px;color:var(--faint)}
@media(max-width:760px){
 body{padding:18px 16px 28px}
 .page-head{padding-bottom:18px;margin-bottom:20px}
 h1{font-size:22px}
 .metrics{grid-template-columns:repeat(2,1fr)}
 .section-head,.events-head{align-items:flex-start;flex-direction:column}
 .filters{width:100%%;align-items:flex-start}
 .search{min-width:0;width:100%%}
 .row{flex-direction:column;gap:10px;padding:15px 0}
 .row-meta{width:auto;text-align:left;display:flex;gap:10px;align-items:baseline}
 .date-line{margin-top:0}
}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important;scroll-behavior:auto!important}}
</style>
</head>
<body>
<div class="wrap">
<header class="page-head">
<div class="title-line">
<h1>事件追踪看板</h1>
<select id="year-select" class="year-select" aria-label="选择年份">%(year_options)s</select>
<a class="board-link" href="media.html">影视与动漫</a>
<a class="board-link" href="games.html">游戏</a>
</div>
<div class="sub">截至 %(generated)s · 未完成按紧急度，已完成按记于日期倒序</div>
</header>
<div class="section-head"><h2 class="section-title">概览</h2></div>
%(metrics)s
<section class="events">
<div class="section-head events-head">
<h2 class="events-title">事件</h2>
<div class="filters">
<span class="filter-label">分类</span>
<div class="segmented" role="group" aria-label="一级分类">%(category_filters)s</div>
<input class="search" id="search" type="search" placeholder="搜索标签或事件" aria-label="搜索标签或事件">
</div>
</div>
<div class="list" id="list">%(rows)s</div>
<div class="legend">红色为逾期 · 黄色为临期 · 长内容默认收起</div>
</section>
</div>
<script>
var activeYear='%(year)s';
var activeGrade='';
var activeCategory='';
var query='';
function matchGrade(row,key){
  if(!key)return true;
  var done=row.dataset.done==='1';
  var cancelled=row.dataset.cancelled==='1';
  var dl=row.dataset.dlclass;
  var p=row.dataset.prio;
  if(key==='done')return done;
  if(key==='pending')return !done&&!cancelled;
  if(key==='overdue')return !done&&!cancelled&&dl==='overdue';
  if(key==='p0open')return !done&&!cancelled&&p==='P0';
  if(key==='p0overdue')return !done&&!cancelled&&p==='P0'&&dl==='overdue';
  return true;
}
function apply(){
  document.querySelectorAll('.row').forEach(function(row){
    var okYear=row.dataset.year===activeYear;
    var okCategory=!activeCategory||row.dataset.category===activeCategory;
    var okSearch=!query||(row.dataset.search||'').indexOf(query)>=0;
    row.style.display=(okYear&&okCategory&&okSearch&&matchGrade(row,activeGrade))?'':'none';
  });
}
function updateMetrics(){
  var rows=[];
  document.querySelectorAll('.row').forEach(function(row){
    if(row.dataset.year===activeYear)rows.push(row);
  });
  var total=rows.length,done=0,pending=0,overdue=0,p0open=0,p0overdue=0;
  rows.forEach(function(row){
    if(row.dataset.done==='1'){done++;return;}
    if(row.dataset.cancelled==='1'){return;}
    pending++;
    var dl=row.dataset.dlclass;
    if(dl==='overdue')overdue++;
    if(row.dataset.prio==='P0'){p0open++;if(dl==='overdue')p0overdue++;}
  });
  function setMetric(key,val){var el=document.querySelector('[data-metric="'+key+'"] .metric-num');if(el)el.textContent=String(val);}
  setMetric('total',total);setMetric('done',done);setMetric('pending',pending);
  setMetric('rate',total?(done*100/total).toFixed(1)+'%%':'0.0%%');
  setMetric('overdue',overdue);setMetric('p0open',p0open);setMetric('p0overdue',p0overdue);
  setMetric('delay',pending?(overdue*100/pending).toFixed(1)+'%%':'—');
}
document.querySelectorAll('.metric.clickable').forEach(function(btn){
  btn.addEventListener('click',function(){
    activeGrade=(activeGrade===btn.dataset.grade)?'':btn.dataset.grade;
    document.querySelectorAll('.metric').forEach(function(b){b.classList.remove('active')});
    if(activeGrade)btn.classList.add('active');
    apply();
  });
});
document.getElementById('year-select').addEventListener('change',function(e){
  activeYear=e.target.value;
  updateMetrics();
  apply();
});
document.querySelectorAll('.category-filter').forEach(function(btn){
  btn.addEventListener('click',function(){
    activeCategory=(activeCategory===btn.dataset.category)?'':btn.dataset.category;
    document.querySelectorAll('.category-filter').forEach(function(b){b.classList.remove('active')});
    if(activeCategory)btn.classList.add('active');
    apply();
  });
});
document.getElementById('search').addEventListener('input',function(e){
  query=e.target.value.trim().toLowerCase();
  apply();
});
document.querySelectorAll('.more-btn').forEach(function(btn){
  btn.addEventListener('click',function(){
    var row=btn.closest('.row');
    var open=row.classList.toggle('expanded');
    btn.textContent=open?'收起':'展开';
    btn.setAttribute('aria-expanded',open?'true':'false');
  });
});
updateMetrics();
apply();
</script>
</body>
</html>
""" % {
        "year": year or today.year,
        "generated": _esc(generated),
        "metrics": metric_html,
        "year_options": year_options,
        "category_filters": category_filters,
        "rows": rows_html,
    }


def _md_cell(s):
    """转义 Markdown 表格单元格中的管道符与换行。"""
    return str(s or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def build_dashboard_md(events, today=None, year=None):
    """生成 Obsidian 原生可渲染的 Markdown 看板。统计与排序口径与 HTML 版一致。"""
    today = today or dt.date.today()
    items = _prepare(events, today)
    m = _metrics(items)

    pending = [x for x in items if not x["_closed"]]
    overdue = [x for x in pending if x["dl_class"] == "overdue"]
    due3 = [x for x in pending if x["dl_class"] in ("today", "soon")]
    done_items = [x for x in items if x["_done"]]
    cancelled_items = [x for x in items if x["_cancelled"]]
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")
    y = year or today.year

    urgency_icon = {
        "overdue": "🔴", "today": "🟠", "soon": "🟡",
        "week": "🔵", "later": "⚪", "none": "⚪",
    }

    def status_label(s):
        return STATUS_META.get(s, (s, ""))[0]

    def progress_text(x):
        return "—" if x["progress"] is None else "%d%%" % x["progress"]

    def detail_text(x):
        parts = [x["what"]]
        for label, key in (("下一步", "next_action"), ("卡点", "blocker"),
                           ("等待", "waiting_on"), ("结果", "outcome")):
            if x.get(key):
                parts.append("%s: %s" % (label, x[key]))
        sport = _sport_summary(x)
        if sport:
            parts.append("运动: " + sport)
        if x.get("note"):
            parts.append("备注: " + x["note"])
        return "；".join(p for p in parts if p)

    delay_fm = "null" if m["delay"] is None else ("%.1f" % m["delay"])
    lines = [
        "---",
        "type: event-dashboard",
        "year: %d" % y,
        'generated: "%s"' % generated,
        "total: %d" % m["total"],
        "pending: %d" % m["pending"],
        "overdue: %d" % len(overdue),
        "due_soon: %d" % len(due3),
        "done: %d" % m["done"],
        "cancelled: %d" % m["cancelled"],
        "completion_rate: %.1f" % m["completion"],
        "overdue_open: %d" % m["overdue"],
        "p0_total: %d" % m["p0_total"],
        "p0_open: %d" % m["p0_open"],
        "p0_overdue: %d" % m["p0_overdue"],
        "delay_rate: %s" % delay_fm,
        "---",
        "",
        "# 事件追踪看板 · %d 年" % y,
        "",
        "> [!info] 概览",
        "> 待办 **%d** · 🔴 逾期 **%d** · 🟡 3天内截止 **%d** · ✅ 已完成 **%d** · ⏹ 已取消 **%d**"
        % (m["pending"], len(overdue), len(due3), m["done"], m["cancelled"]),
        "> 截至 %s · 未完成按紧急度，已完成按记于日期倒序" % generated,
        "",
        "## 重要级别完成度",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        "| 总任务数 | %d |" % m["total"],
        "| 完成数 | %d |" % m["done"],
        "| 未完成数 | %d |" % m["pending"],
        "| 已取消 | %d |" % m["cancelled"],
        "| 完成度 | %s |" % _fmt_pct(m["completion"]),
        "| 已逾期未完成 | %d |" % m["overdue"],
        "| P0 未完成 | %d |" % m["p0_open"],
        "| P0 已逾期未完成 | %d |" % m["p0_overdue"],
        "| 延迟率 | %s |" % _fmt_pct(m["delay"]),
        "",
        "> 优先级分布：%s（未完成数见括号）" % " · ".join(
            "%s %d 条（%d）" % (p, m["prio_total"][p], m["prio_open"][p])
            for p in PRIORITY_ORDER),
        "",
        "## 待办（%d）" % len(pending),
        "",
    ]
    if pending:
        lines += [
            "| 紧急度 | 优先级 | 分类 | 事件 | 状态 | 进度 | 截止日 | 标签 | 记录日 | 说明 |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for x in pending:
            lines.append("| %s %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                urgency_icon.get(x["dl_class"], "⚪"), x["dl_label"],
                x["priority"], _md_cell(x["category"]), _md_cell(x["event"]),
                status_label(x["status"]), progress_text(x),
                _md_cell(x["deadline"] or "—"),
                _md_cell(", ".join(x["tags"]) or "—"),
                _md_cell(x["when"]), _md_cell(detail_text(x))))
    else:
        lines.append("_暂无待办事项。_")

    lines += ["", "## 已完成（%d）" % len(done_items), ""]
    if done_items:
        lines += [
            "| 优先级 | 分类 | 事件 | 进度 | 截止日 | 标签 | 记录日 | 说明 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for x in done_items:
            lines.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                x["priority"], _md_cell(x["category"]), _md_cell(x["event"]),
                progress_text(x),
                _md_cell(x["deadline"] or "—"),
                _md_cell(", ".join(x["tags"]) or "—"),
                _md_cell(x["when"]), _md_cell(detail_text(x))))
    else:
        lines.append("_暂无已完成事项。_")

    if cancelled_items:
        lines += ["", "## 已取消（%d）" % len(cancelled_items), ""]
        lines += [
            "| 优先级 | 分类 | 事件 | 进度 | 记录日 | 说明 |",
            "|---|---|---|---|---|---|",
        ]
        for x in cancelled_items:
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                x["priority"], _md_cell(x["category"]), _md_cell(x["event"]),
                progress_text(x), _md_cell(x["when"]), _md_cell(detail_text(x))))

    lines += [
        "",
        "---",
        "由 event-tracker 生成，数据源：`events.jsonl`。更新数据后重跑 `web` 命令刷新。",
        "",
    ]
    return "\n".join(lines)


MEDIA_CSS = """
:root{color-scheme:dark;--bg:#101311;--surface:#171c18;--surface-2:#1e251f;--line:#2b342c;--line-strong:#3a463b;--text:#e8ede5;--muted:#9aa59a;--faint:#6f7b70;--accent:#b7d38b;--accent-strong:#d0e7a9;--warning:#d6b25e;--danger:#df7a67;--done:#8fb79a}
*{box-sizing:border-box;margin:0;padding:0}
html{background:var(--bg)}
body{background:var(--bg);color:var(--text);font-family:"Segoe UI","Microsoft YaHei","PingFang SC",sans-serif;font-size:14px;line-height:1.55;padding:32px}
.wrap{max-width:1120px;margin:0 auto}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
button,select,input{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.page-head{display:flex;flex-direction:column;gap:6px;padding-bottom:22px;border-bottom:1px solid var(--line);margin-bottom:24px}
.title-line{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
h1{font-size:26px;font-weight:600;letter-spacing:0;line-height:1.2}
.year-select{background:var(--surface);border:1px solid var(--line);border-radius:6px;color:var(--text);padding:4px 8px;font-size:14px;font-weight:400;cursor:pointer}
.year-select:hover{border-color:var(--line-strong)}
.sub{color:var(--muted);font-size:12px}
.board-link{font-size:13px;color:var(--accent);margin-left:4px;white-space:nowrap}
.section-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin:0 0 12px}
.section-title{font-size:13px;font-weight:600;color:var(--muted);letter-spacing:0}
.events-title{font-size:18px;font-weight:600}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line);border:1px solid var(--line);border-radius:8px;overflow:hidden;margin-bottom:28px}
.metric{background:var(--surface);border:0;border-radius:0;padding:14px 16px;text-align:left;min-height:82px;transition:background .15s ease}
.metric.clickable{cursor:pointer}
.metric.clickable:hover{background:var(--surface-2)}
.metric.clickable:active{transform:translateY(1px)}
.metric.active{background:var(--surface-2);box-shadow:inset 0 0 0 1px var(--accent)}
.metric-num{font-size:26px;font-weight:600;line-height:1.15;font-variant-numeric:tabular-nums}
.metric-label{font-size:12px;color:var(--muted);margin-top:4px}
.metric.m-total .metric-num{color:var(--text)}
.metric.m-done .metric-num{color:var(--done)}
.metric.m-doing .metric-num{color:var(--warning)}
.metric.m-cancelled .metric-num{color:var(--faint)}
.filters{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:12px}
.filter-label{font-size:12px;color:var(--faint)}
.segmented{display:flex;flex-wrap:wrap;gap:6px}
.filter{background:transparent;border:1px solid var(--line);border-radius:5px;color:var(--muted);padding:4px 10px;font-size:12px;cursor:pointer;transition:background .15s ease,border-color .15s ease,color .15s ease}
.filter:hover{background:var(--surface);border-color:var(--line-strong);color:var(--text)}
.filter:active{transform:translateY(1px)}
.filter.active{background:var(--accent);border-color:var(--accent);color:#1a2118;font-weight:600}
.search{background:var(--surface);border:1px solid var(--line);border-radius:6px;color:var(--text);padding:5px 10px;font-size:12px;min-width:200px}
.search::placeholder{color:var(--faint)}
.search:focus{border-color:var(--accent)}
.media-section{margin-top:24px}
.media-section:first-of-type{margin-top:0}
.media-section .section-head{margin-bottom:8px}
.media-section .list{border-top:1px solid var(--line)}
.list{border-top:1px solid var(--line)}
.row{display:flex;justify-content:space-between;gap:20px;padding:16px 0;border-bottom:1px solid var(--line)}
.row-main{flex:1;min-width:0}
.row-title{display:flex;align-items:baseline;flex-wrap:wrap;gap:8px;font-size:15px;font-weight:600}
.event-name{overflow-wrap:anywhere}
.status{font-size:11px;font-weight:400;border:1px solid;border-radius:3px;padding:1px 6px}
.kind{font-size:11px;font-weight:400;border:1px solid var(--line);border-radius:3px;padding:1px 6px;color:var(--muted)}
.row-what{font-size:13px;color:var(--muted);margin-top:7px;overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
.row.expanded .row-what{display:block;overflow:visible;-webkit-line-clamp:unset}
.more-btn{display:inline-block;margin-top:5px;background:none;border:0;padding:0;color:var(--accent);font-size:12px;cursor:pointer}
.more-btn:hover{text-decoration:underline}
.tags{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.tag{font-size:10px;color:var(--muted);background:var(--surface);border:1px solid var(--line);border-radius:3px;padding:1px 6px}
.note{font-size:12px;color:var(--faint);margin-top:7px;padding-left:9px;border-left:2px solid var(--line);overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:1;overflow:hidden}
.row.expanded .note{display:block;overflow:visible;-webkit-line-clamp:unset}
.note-link{font-size:12px;color:var(--accent);margin-left:4px}
.row-meta{width:150px;flex-shrink:0;text-align:right}
.when{font-size:12px;font-weight:600;color:var(--text)}
.date-line{font-size:11px;color:var(--faint);margin-top:4px}
.empty{text-align:center;color:var(--muted);padding:48px 0;border-bottom:1px solid var(--line)}
.legend{margin-top:18px;font-size:11px;color:var(--faint)}
@media(max-width:760px){
 body{padding:18px 16px 28px}
 .page-head{padding-bottom:18px;margin-bottom:20px}
 h1{font-size:22px}
 .metrics{grid-template-columns:repeat(2,1fr)}
 .section-head{align-items:flex-start;flex-direction:column}
 .filters{width:100%;align-items:flex-start}
 .search{min-width:0;width:100%}
 .row{flex-direction:column;gap:10px;padding:15px 0}
 .row-meta{width:auto;text-align:left;display:flex;gap:10px;align-items:baseline}
 .date-line{margin-top:0}
}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important;scroll-behavior:auto!important}}
"""


def _media_counts(items):
    return {
        "total": len(items),
        "done": sum(1 for x in items if x["status"] == "done"),
        "doing": sum(1 for x in items if x["status"] == "doing"),
        "cancelled": sum(1 for x in items if x["status"] == "cancelled"),
    }


def _sort_media(items):
    ordered = sorted(items, key=lambda x: x["when"] or "", reverse=True)
    ordered.sort(key=lambda x: {"doing": 0, "done": 1, "cancelled": 2}.get(x["status"], 9))
    return ordered


def build_media_dashboard(events, today=None, year=None):
    today = today or dt.date.today()
    year = int(year or today.year)
    all_items = _sort_media([x for x in _prepare(events, today) if _media_kind(x) in ("影视", "动漫")])
    items = [x for x in all_items if x["year"] == year]
    m = _media_counts(items)
    years = sorted({x["year"] for x in all_items if x["year"]} | {year}, reverse=True)
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")

    year_options = "".join(
        '<option value="%s"%s>%s 年</option>'
        % (_esc(str(y)), " selected" if y == year else "", _esc(str(y)))
        for y in years
    )
    kind_filters = '<button class="filter kind-filter active" data-kind="" type="button">全部</button>' + "".join(
        '<button class="filter kind-filter" data-kind="%s" type="button">%s</button>' % (_esc(k), _esc(k))
        for k in ("影视", "动漫")
    )

    metric_defs = [
        ("总条目", m["total"], "total", "", "显示全部条目"),
        ("已看完", m["done"], "done", "done", "只看看完的"),
        ("正在看", m["doing"], "doing", "doing", "只看正在看的"),
        ("已放弃", m["cancelled"], "cancelled", "cancelled", "只看已放弃的"),
    ]
    parts = []
    for label, value, key, status_key, tip in metric_defs:
        active = " active" if status_key == "" else ""
        parts.append(
            '<button class="metric m-%s clickable%s" data-media-metric="%s" data-filter-status="%s" type="button" title="%s">'
            '<div class="metric-num">%d</div><div class="metric-label">%s</div></button>'
            % (key, active, key, status_key, _esc(tip), value, _esc(label))
        )
    metric_html = '<div class="metrics">%s</div>' % "".join(parts)

    def row_html(x):
        st_label, st_color = STATUS_META.get(x["status"], (x["status"], "#6b7280"))
        kind = _media_kind(x)
        outcome = x["outcome"] or ""
        outcome_html = ('<div class="row-what" title="%s">%s</div>'
                        % (_esc(outcome), _esc(outcome))) if outcome else ""
        more_html = ('<button class="more-btn" type="button" aria-expanded="false">展开</button>'
                     if len(outcome) > 80 else "")
        genre_tags = [t for t in x["tags"] if t not in ("Notion同步", "影视", "动漫", "电影")]
        tags_html = ('<div class="tags">%s</div>' % "".join(
            '<span class="tag">%s</span>' % _esc(t) for t in genre_tags
        )) if genre_tags else ""
        note_html = ""
        if x["note"]:
            note_text = x["note"]
            url_match = re.search(r"https?://\S+", note_text)
            if url_match:
                url = url_match.group(0)
                prefix = note_text[:url_match.start()].strip()
                prefix_html = (_esc(prefix) + " ") if prefix else ""
                note_html = ('<div class="note">%s<a class="note-link" href="%s" target="_blank" rel="noreferrer">查看链接</a></div>'
                             % (prefix_html, _esc(url)))
            else:
                note_html = ('<div class="note" title="%s">%s</div>' % (_esc(note_text), _esc(note_text)))
        search_text = " ".join([x["event"], outcome, " ".join(x["tags"]), kind, x["when"]]).lower()
        return (
            '<div class="row media-row" data-kind="%s" data-year="%s" data-status="%s" data-search="%s">'
            '<div class="row-main">'
            '<div class="row-title"><span class="status" style="color:%s;border-color:%s">%s</span> <span class="event-name">%s</span> <span class="kind">%s</span></div>'
            '%s%s%s%s'
            '</div>'
            '<div class="row-meta"><div class="when">%s</div><div class="date-line">观看日期</div></div>'
            '</div>'
        ) % (
            _esc(kind), _esc(str(x["year"] or "")), _esc(x["status"]), _esc(search_text),
            st_color, st_color, _esc(st_label), _esc(x["event"]), _esc(kind),
            outcome_html, more_html, note_html, tags_html, _esc(x["when"]),
        )

    sections = []
    for kind in ("影视", "动漫"):
        rows = "".join(row_html(x) for x in all_items if _media_kind(x) == kind)
        if not rows:
            rows = '<div class="empty">暂无条目。</div>'
        sections.append(
            '<section class="media-section" data-kind="%s">'
            '<div class="section-head"><h2 class="events-title">%s</h2></div>'
            '<div class="list">%s</div></section>' % (kind, kind, rows)
        )
    sections_html = "".join(sections)

    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>影视与动漫</title>
<style>%(css)s</style>
</head>
<body>
<div class="wrap">
<header class="page-head">
<div class="title-line">
<h1>影视与动漫</h1>
<select id="year-select" class="year-select" aria-label="选择年份">%(year_options)s</select>
<a class="board-link" href="dashboard.html">事件看板</a>
<a class="board-link" href="games.html">游戏</a>
</div>
<div class="sub">截至 %(generated)s · 影视与动漫独立板块</div>
</header>
<div class="section-head"><h2 class="section-title">概览</h2></div>
%(metrics)s
<div class="filters">
<span class="filter-label">类型</span>
<div class="segmented" role="group" aria-label="媒体类型">%(kind_filters)s</div>
<input class="search" id="search" type="search" placeholder="搜索片名、类型或后感" aria-label="搜索媒体">
</div>
%(sections)s
<div id="empty-media" class="empty" style="display:none">未找到符合条件的条目。</div>
<div class="legend">点击概览指标筛选状态 · 点击类型切换影视/动漫 · 长后感默认收起</div>
</div>
<script>
var activeYear='%(year)s';
var activeKind='';
var activeStatus='';
var query='';
function setMetric(key,val){var el=document.querySelector('[data-media-metric="'+key+'"] .metric-num');if(el)el.textContent=String(val);}
function updateMetrics(){
  var rows=[];
  document.querySelectorAll('.media-row').forEach(function(row){
    if(row.dataset.year===activeYear&&(!activeKind||row.dataset.kind===activeKind))rows.push(row);
  });
  var total=rows.length,done=0,doing=0,cancelled=0;
  rows.forEach(function(row){
    var s=row.dataset.status;
    if(s==='done')done++;else if(s==='doing')doing++;else if(s==='cancelled')cancelled++;
  });
  setMetric('total',total);setMetric('done',done);setMetric('doing',doing);setMetric('cancelled',cancelled);
}
function apply(){
  var visible=0;
  document.querySelectorAll('.media-section').forEach(function(section){
    var secVisible=0;
    section.querySelectorAll('.media-row').forEach(function(row){
      var okYear=row.dataset.year===activeYear;
      var okKind=!activeKind||row.dataset.kind===activeKind;
      var okStatus=!activeStatus||row.dataset.status===activeStatus;
      var okSearch=!query||(row.dataset.search||'').indexOf(query)>=0;
      var show=okYear&&okKind&&okStatus&&okSearch;
      row.style.display=show?'':'none';
      if(show)secVisible++;
    });
    section.style.display=(!activeKind||section.dataset.kind===activeKind)&&secVisible>0?'':'none';
    visible+=secVisible;
  });
  var empty=document.getElementById('empty-media');if(empty)empty.style.display=visible?'none':'block';
}
document.querySelectorAll('.kind-filter').forEach(function(btn){
  btn.addEventListener('click',function(){
    activeKind=btn.dataset.kind||'';
    document.querySelectorAll('.kind-filter').forEach(function(b){b.classList.remove('active')});
    if(activeKind)btn.classList.add('active');else document.querySelector('.kind-filter[data-kind=""]').classList.add('active');
    updateMetrics();apply();
  });
});
document.querySelectorAll('.metric.clickable').forEach(function(btn){
  btn.addEventListener('click',function(){
    var key=btn.dataset.filterStatus||'';
    activeStatus=(key==='')?'':((activeStatus===key)?'':key);
    document.querySelectorAll('.metric.clickable').forEach(function(b){b.classList.remove('active')});
    var target=document.querySelector('.metric[data-filter-status="'+activeStatus+'"]');
    if(target)target.classList.add('active');
    apply();
  });
});
document.getElementById('year-select').addEventListener('change',function(e){activeYear=e.target.value;updateMetrics();apply();});
document.getElementById('search').addEventListener('input',function(e){query=e.target.value.trim().toLowerCase();apply();});
document.querySelectorAll('.more-btn').forEach(function(btn){
  btn.addEventListener('click',function(){
    var row=btn.closest('.row');var open=row.classList.toggle('expanded');
    btn.textContent=open?'收起':'展开';btn.setAttribute('aria-expanded',open?'true':'false');
  });
});
updateMetrics();apply();
</script>
</body>
</html>
""" % {
        "css": MEDIA_CSS,
        "year": year,
        "year_options": year_options,
        "generated": _esc(generated),
        "metrics": metric_html,
        "kind_filters": kind_filters,
        "sections": sections_html,
    }


def build_media_dashboard_md(events, today=None, year=None):
    today = today or dt.date.today()
    year = int(year or today.year)
    all_items = _sort_media([x for x in _prepare(events, today) if _media_kind(x) in ("影视", "动漫")])
    items = [x for x in all_items if x["year"] == year]
    m = _media_counts(items)
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")

    def status_label(s):
        return STATUS_META.get(s, (s, ""))[0]

    def genre_text(x):
        tags = [t for t in x["tags"] if t not in ("Notion同步", "影视", "动漫", "电影")]
        return "、".join(tags) or "—"

    def link_text(x):
        match = re.search(r"https?://\S+", x["note"] or "")
        return "[查看链接](%s)" % match.group(0) if match else "—"

    lines = [
        "---",
        "type: media-dashboard",
        "year: %d" % year,
        'generated: "%s"' % generated,
        "total: %d" % m["total"],
        "done: %d" % m["done"],
        "doing: %d" % m["doing"],
        "cancelled: %d" % m["cancelled"],
        "---",
        "",
        "# 影视与动漫 · %d 年" % year,
        "",
        "> 总条目 **%d** · 已看完 **%d** · 正在看 **%d** · 已放弃 **%d**"
        % (m["total"], m["done"], m["doing"], m["cancelled"]),
        "> 截至 %s · 影视与动漫独立板块" % generated,
        "",
    ]
    for kind in ("影视", "动漫"):
        rows = [x for x in items if _media_kind(x) == kind]
        lines += ["## %s（%d）" % (kind, len(rows)), ""]
        if not rows:
            lines.append("_暂无条目。_")
            lines.append("")
            continue
        lines += [
            "| 状态 | 名称 | 日期 | 类型 | 后感 | 链接 |",
            "|---|---|---|---|---|---|",
        ]
        for x in rows:
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                status_label(x["status"]), _md_cell(x["event"]), _md_cell(x["when"]),
                _md_cell(genre_text(x)), _md_cell(x["outcome"] or "—"), link_text(x),
            ))
        lines.append("")
    lines += ["---", "由 event-tracker 生成，数据源：`events.jsonl`。", ""]
    return "\n".join(lines)


GAME_CSS = MEDIA_CSS.replace(
    "grid-template-columns:repeat(4,1fr);gap:1px;background:var(--line)",
    "grid-template-columns:repeat(5,1fr);gap:1px;background:var(--line)",
    1,
) + "\n.metric.m-todo .metric-num{color:var(--accent-strong)}\n"


def _sort_games(items):
    ordered = sorted(items, key=lambda x: x["when"] or "", reverse=True)
    ordered.sort(key=lambda x: {"doing": 0, "todo": 1, "done": 2, "cancelled": 3}.get(x["status"], 9))
    return ordered


def _game_counts(items):
    return {
        "total": len(items),
        "done": sum(1 for x in items if x["status"] == "done"),
        "doing": sum(1 for x in items if x["status"] == "doing"),
        "todo": sum(1 for x in items if x["status"] == "todo"),
        "cancelled": sum(1 for x in items if x["status"] == "cancelled"),
    }


def build_game_dashboard(events, today=None, year=None):
    today = today or dt.date.today()
    year = int(year or today.year)
    all_items = _sort_games([x for x in _prepare(events, today) if "游戏" in set(x["tags"])])
    items = [x for x in all_items if x["year"] == year]
    m = _game_counts(items)
    years = sorted({x["year"] for x in all_items if x["year"]} | {year}, reverse=True)
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")

    year_options = "".join(
        '<option value="%s"%s>%s 年</option>'
        % (_esc(str(y)), " selected" if y == year else "", _esc(str(y)))
        for y in years
    )
    metric_defs = [
        ("总条目", m["total"], "total", "", "显示全部条目"),
        ("已完成", m["done"], "done", "done", "只看已完成"),
        ("进行中", m["doing"], "doing", "doing", "只看进行中"),
        ("未开始", m["todo"], "todo", "todo", "只看未开始"),
        ("已放弃", m["cancelled"], "cancelled", "cancelled", "只看已放弃"),
    ]
    parts = []
    for label, value, key, status_key, tip in metric_defs:
        active = " active" if status_key == "" else ""
        parts.append(
            '<button class="metric m-%s clickable%s" data-game-metric="%s" data-filter-status="%s" type="button" title="%s">'
            '<div class="metric-num">%d</div><div class="metric-label">%s</div></button>'
            % (key, active, key, status_key, _esc(tip), value, _esc(label))
        )
    metric_html = '<div class="metrics">%s</div>' % "".join(parts)

    def row_html(x):
        st_label, st_color = STATUS_META.get(x["status"], (x["status"], "#6b7280"))
        desc = x["outcome"] or x["note"] or ""
        desc_html = ('<div class="row-what" title="%s">%s</div>'
                     % (_esc(desc), _esc(desc))) if desc else ""
        more_html = ('<button class="more-btn" type="button" aria-expanded="false">展开</button>'
                     if len(desc) > 80 else "")
        tags = [t for t in x["tags"] if t not in ("Notion导入", "游戏")]
        tags_html = ('<div class="tags">%s</div>' % "".join(
            '<span class="tag">%s</span>' % _esc(t) for t in tags
        )) if tags else ""
        search_text = " ".join([x["event"], desc, " ".join(x["tags"]), x["when"]]).lower()
        return (
            '<div class="row game-row" data-year="%s" data-status="%s" data-search="%s">'
            '<div class="row-main">'
            '<div class="row-title"><span class="status" style="color:%s;border-color:%s">%s</span> <span class="event-name">%s</span></div>'
            '%s%s%s'
            '</div>'
            '<div class="row-meta"><div class="when">%s</div><div class="date-line">记录日期</div></div>'
            '</div>'
        ) % (
            _esc(str(x["year"] or "")), _esc(x["status"]), _esc(search_text),
            st_color, st_color, _esc(st_label), _esc(x["event"]),
            desc_html, more_html, tags_html, _esc(x["when"]),
        )

    rows_html = "".join(row_html(x) for x in all_items)
    if not rows_html:
        rows_html = '<div class="empty">暂无游戏条目。</div>'

    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>游戏</title>
<style>%(css)s</style>
</head>
<body>
<div class="wrap">
<header class="page-head">
<div class="title-line">
<h1>游戏</h1>
<select id="year-select" class="year-select" aria-label="选择年份">%(year_options)s</select>
<a class="board-link" href="dashboard.html">事件看板</a>
<a class="board-link" href="media.html">影视与动漫</a>
</div>
<div class="sub">截至 %(generated)s · 游戏独立板块</div>
</header>
<div class="section-head"><h2 class="section-title">概览</h2></div>
%(metrics)s
<div class="filters">
<span class="filter-label">搜索</span>
<input class="search" id="search" type="search" placeholder="搜索游戏或备注" aria-label="搜索游戏">
</div>
<div class="list" id="game-list">%(rows)s</div>
<div id="empty-game" class="empty" style="display:none">未找到符合条件的游戏条目。</div>
<div class="legend">点击概览指标筛选状态 · 长内容默认收起</div>
</div>
<script>
var activeYear='%(year)s';
var activeStatus='';
var query='';
function setMetric(key,val){var el=document.querySelector('[data-game-metric="'+key+'"] .metric-num');if(el)el.textContent=String(val);}
function updateMetrics(){
  var rows=[];
  document.querySelectorAll('.game-row').forEach(function(row){if(row.dataset.year===activeYear)rows.push(row);});
  var total=rows.length,done=0,doing=0,todo=0,cancelled=0;
  rows.forEach(function(row){
    var s=row.dataset.status;
    if(s==='done')done++;else if(s==='doing')doing++;else if(s==='todo')todo++;else if(s==='cancelled')cancelled++;
  });
  setMetric('total',total);setMetric('done',done);setMetric('doing',doing);setMetric('todo',todo);setMetric('cancelled',cancelled);
}
function apply(){
  var visible=0;
  document.querySelectorAll('.game-row').forEach(function(row){
    var okYear=row.dataset.year===activeYear;
    var okStatus=!activeStatus||row.dataset.status===activeStatus;
    var okSearch=!query||(row.dataset.search||'').indexOf(query)>=0;
    var show=okYear&&okStatus&&okSearch;
    row.style.display=show?'':'none';
    if(show)visible++;
  });
  var empty=document.getElementById('empty-game');if(empty)empty.style.display=visible?'none':'block';
}
document.querySelectorAll('.metric.clickable').forEach(function(btn){
  btn.addEventListener('click',function(){
    var key=btn.dataset.filterStatus||'';
    activeStatus=(key==='')?'':((activeStatus===key)?'':key);
    document.querySelectorAll('.metric.clickable').forEach(function(b){b.classList.remove('active')});
    var target=document.querySelector('.metric[data-filter-status="'+activeStatus+'"]');
    if(target)target.classList.add('active');
    apply();
  });
});
document.getElementById('year-select').addEventListener('change',function(e){activeYear=e.target.value;updateMetrics();apply();});
document.getElementById('search').addEventListener('input',function(e){query=e.target.value.trim().toLowerCase();apply();});
document.querySelectorAll('.more-btn').forEach(function(btn){
  btn.addEventListener('click',function(){
    var row=btn.closest('.row');var open=row.classList.toggle('expanded');
    btn.textContent=open?'收起':'展开';btn.setAttribute('aria-expanded',open?'true':'false');
  });
});
updateMetrics();apply();
</script>
</body>
</html>
""" % {
        "css": GAME_CSS,
        "year": year,
        "year_options": year_options,
        "generated": _esc(generated),
        "metrics": metric_html,
        "rows": rows_html,
    }


def build_game_dashboard_md(events, today=None, year=None):
    today = today or dt.date.today()
    year = int(year or today.year)
    all_items = _sort_games([x for x in _prepare(events, today) if "游戏" in set(x["tags"])])
    items = [x for x in all_items if x["year"] == year]
    m = _game_counts(items)
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")

    def status_label(s):
        return STATUS_META.get(s, (s, ""))[0]

    def tags_text(x):
        tags = [t for t in x["tags"] if t not in ("Notion导入", "游戏")]
        return "、".join(tags) or "—"

    lines = [
        "---",
        "type: game-dashboard",
        "year: %d" % year,
        'generated: "%s"' % generated,
        "total: %d" % m["total"],
        "done: %d" % m["done"],
        "doing: %d" % m["doing"],
        "todo: %d" % m["todo"],
        "cancelled: %d" % m["cancelled"],
        "---",
        "",
        "# 游戏 · %d 年" % year,
        "",
        "> 总条目 **%d** · 已完成 **%d** · 进行中 **%d** · 未开始 **%d** · 已放弃 **%d**"
        % (m["total"], m["done"], m["doing"], m["todo"], m["cancelled"]),
        "> 截至 %s · 游戏独立板块" % generated,
        "",
        "## 游戏（%d）" % len(items),
        "",
    ]
    if items:
        lines += [
            "| 状态 | 名称 | 日期 | 标签 | 说明 |",
            "|---|---|---|---|---|",
        ]
        for x in items:
            lines.append("| %s | %s | %s | %s | %s |" % (
                status_label(x["status"]), _md_cell(x["event"]), _md_cell(x["when"]),
                _md_cell(tags_text(x)), _md_cell(x["outcome"] or x["note"] or x["what"] or "—"),
            ))
    else:
        lines.append("_暂无条目。_")
    lines += ["", "---", "由 event-tracker 生成，数据源：`events.jsonl`。", ""]
    return "\n".join(lines)
