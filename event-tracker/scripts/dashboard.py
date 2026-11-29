"""事件追踪看板 - 生成自包含静态 HTML。零第三方依赖。"""
import datetime as dt
import html
import json
from pathlib import Path

STATUS_META = {
    "todo": ("待办", "#6b7280"),
    "doing": ("进行中", "#2563eb"),
    "blocked": ("受阻", "#dc2626"),
    "done": ("已完成", "#059669"),
}

PRIORITY_META = {
    "P0": ("最高", "#ef4444"),
    "P1": ("高", "#f59e0b"),
    "P2": ("普通", "#6b7280"),
}
DEFAULT_PRIORITY = "P2"
PRIORITY_ORDER = ("P0", "P1", "P2")


def _prio(e):
    """读取事件优先级；未标注或非法值一律按 P2 处理。"""
    v = str(e.get("priority") or "").strip().upper()
    return v if v in PRIORITY_META else DEFAULT_PRIORITY


def _deadline_status(e, today):
    """返回 (urgency_rank, label, css_class)。rank 越小越紧急。"""
    dl = e.get("deadline", "")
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
        prio = _prio(e)
        items.append({
            "id": e.get("id", ""),
            "event": e.get("event", ""),
            "what": e.get("what", ""),
            "when": e.get("when", ""),
            "deadline": e.get("deadline", ""),
            "status": status,
            "priority": prio,
            "prio_label": PRIORITY_META[prio][0],
            "tags": e.get("tags", []),
            "note": e.get("note", ""),
            "dl_label": dl_label,
            "dl_class": dl_class,
            "_rank": 9 if done else rank,
            "_done": done,
        })
    # 未完成优先，其次按紧急度，再按截止日期
    items.sort(key=lambda x: (x["_done"], x["_rank"], x["deadline"] or "9999",
                              x["priority"], x["id"] or x["event"]))
    return items


def _metrics(items):
    """重要级别完成度指标。延迟率 = 已逾期未完成 ÷ 未完成数；无未完成时为 None。"""
    total = len(items)
    done_n = sum(1 for x in items if x["_done"])
    pending = total - done_n
    overdue = [x for x in items if not x["_done"] and x["dl_class"] == "overdue"]
    p0_open = [x for x in items if x["priority"] == "P0" and not x["_done"]]
    p0_overdue = [x for x in p0_open if x["dl_class"] == "overdue"]
    prio_total = {p: sum(1 for x in items if x["priority"] == p) for p in PRIORITY_ORDER}
    prio_open = {p: sum(1 for x in items if x["priority"] == p and not x["_done"])
                 for p in PRIORITY_ORDER}
    completion = (100.0 * done_n / total) if total else 0.0
    delay = (100.0 * len(overdue) / pending) if pending else None
    return {
        "total": total,
        "done": done_n,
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
    """events: list[dict]; today: dt.date; year: int 标注年份。返回 HTML 字符串。"""
    today = today or dt.date.today()
    items = _prepare(events, today)
    m = _metrics(items)

    pending = [x for x in items if not x["_done"]]
    overdue = [x for x in pending if x["dl_class"] == "overdue"]
    due3 = [x for x in pending if x["dl_class"] in ("today", "soon")]
    done_n = len(items) - len(pending)
    all_tags = sorted({t for x in items for t in x["tags"]})
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")

    # 重要级别完成度：8 个指标，其中与"未完成/逾期/优先级"相关的可点击筛选
    metric_defs = [
        ("总任务数", "%d" % m["total"], "total", "", "全部已记录任务"),
        ("完成数", "%d" % m["done"], "done", "done", "点击只看已完成"),
        ("未完成数", "%d" % m["pending"], "pending", "pending", "点击只看未完成"),
        ("完成度", _fmt_pct(m["completion"]), "rate", "", "完成数 ÷ 总任务数"),
        ("已逾期未完成", "%d" % m["overdue"], "overdue", "overdue", "点击只看逾期未完成"),
        ("P0 未完成", "%d" % m["p0_open"], "p0open", "p0open", "点击只看 P0 未完成"),
        ("P0 已逾期未完成", "%d" % m["p0_overdue"], "p0overdue", "p0overdue",
         "点击只看逾期未完成的 P0"),
        ("延迟率", _fmt_pct(m["delay"]), "delay", "",
         "已逾期未完成 ÷ 未完成数"),
    ]
    parts = []
    for label, value, cls, grade, tip in metric_defs:
        inner = ('<div class="metric-num">%s</div><div class="metric-label">%s</div>'
                 % (_esc(value), _esc(label)))
        if grade:
            parts.append('<button class="metric m-%s clickable" data-grade="%s" type="button" title="%s">%s</button>'
                         % (cls, grade, _esc(tip), inner))
        else:
            parts.append('<div class="metric m-%s" title="%s">%s</div>'
                         % (cls, _esc(tip), inner))
    metric_html = '<div class="metrics">%s</div>' % "".join(parts)

    cards = [
        ("待办", len(pending), "pending", "尚未完成"),
        ("逾期", len(overdue), "overdue", "已过截止日"),
        ("3天内截止", len(due3), "soon", "含今天"),
        ("已完成", done_n, "done", "累计"),
    ]
    card_html = "".join(
        '<button class="card %s" data-filter="%s" type="button">'
        '<div class="card-num">%d</div>'
        '<div class="card-label">%s</div><div class="card-sub">%s</div></button>'
        % (cls, cls, n, _esc(label), _esc(sub)) for label, n, cls, sub in cards
    )

    tag_filters = '<button class="filter active" data-tag="">全部</button>' + "".join(
        '<button class="filter" data-tag="%s">%s</button>' % (_esc(t), _esc(t))
        for t in all_tags
    )

    rows = []
    for x in items:
        st_label, st_color = STATUS_META.get(x["status"], (x["status"], "#6b7280"))
        tags_html = "".join(
            '<span class="tag">%s</span>' % _esc(t) for t in x["tags"]
        )
        note_html = ('<div class="note">%s</div>' % _esc(x["note"])) if x["note"] else ""
        prio_html = ('<span class="prio prio-%s" title="优先级 %s %s">%s</span>'
                     % (x["priority"].lower(), x["priority"], _esc(x["prio_label"]),
                        _esc(x["priority"])))
        rows.append(
            '<div class="row %s %s" data-status="%s" data-done="%s" data-dlclass="%s" data-prio="%s" data-tags="%s">'
            '<div class="row-main">'
            '<div class="row-title">%s %s <span class="status" style="color:%s;border-color:%s">%s</span></div>'
            '<div class="row-what">%s</div>'
            '</div>'
            '<div class="row-meta">'
            '<div class="deadline %s">%s</div>'
            '<div class="date-line">记于 %s</div>'
            '<div class="tags">%s</div>'
            '</div>%s'
            '</div>' % (
                "done" if x["_done"] else "open",
                x["dl_class"],
                _esc(x["status"]),
                "1" if x["_done"] else "0",
                x["dl_class"],
                _esc(x["priority"]),
                _esc(",".join(x["tags"])),
                prio_html, _esc(x["event"]), st_color, st_color, _esc(st_label),
                _esc(x["what"]),
                x["dl_class"], _esc(x["dl_label"]),
                _esc(x["when"]),
                tags_html,
                note_html,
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
:root{color-scheme:dark}
*{box-sizing:border-box;margin:0;padding:0}
body{background:#0f1115;color:#e5e7eb;font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;padding:32px;line-height:1.6}
.wrap{max-width:1080px;margin:0 auto}
h1{font-size:22px;font-weight:600;margin-bottom:4px}
.sub{color:#9ca3af;font-size:13px;margin-bottom:24px}
.sec-title{font-size:12px;color:#9ca3af;letter-spacing:.08em;margin:0 0 10px;text-transform:uppercase}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:26px}
.metric{background:#181b21;border:1px solid #2a2e37;border-radius:12px;padding:14px 16px;text-align:left;font-family:inherit;color:inherit}
.metric.clickable{cursor:pointer;transition:border-color .15s,background .15s}
.metric.clickable:hover{border-color:#4b5563;background:#1d212a}
.metric.active{border-color:#60a5fa;background:#1e293b;box-shadow:inset 0 0 0 1px #60a5fa}
.metric-num{font-size:24px;font-weight:600;line-height:1.2}
.metric-label{font-size:12px;color:#9ca3af;margin-top:4px}
.metric.m-done .metric-num{color:#34d399}
.metric.m-pending .metric-num{color:#60a5fa}
.metric.m-overdue .metric-num{color:#f87171}
.metric.m-p0open .metric-num{color:#fb923c}
.metric.m-p0overdue .metric-num{color:#ef4444}
.metric.m-rate .metric-num{color:#22d3ee}
.metric.m-delay .metric-num{color:#fca5a5}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:24px}
.card{background:#181b21;border:1px solid #2a2e37;border-radius:12px;padding:16px;text-align:left;cursor:pointer;font-family:inherit;transition:border-color .15s,background .15s}
.card:hover{border-color:#4b5563;background:#1d212a}
.card.active{border-color:#60a5fa;background:#1e293b;box-shadow:inset 0 0 0 1px #60a5fa}
.card-num{font-size:28px;font-weight:600;line-height:1.2}
.card-label{font-size:13px;color:#d1d5db;margin-top:4px}
.card-sub{font-size:11px;color:#6b7280;margin-top:2px}
.card.pending .card-num{color:#60a5fa}
.card.overdue .card-num{color:#f87171}
.card.soon .card-num{color:#fbbf24}
.card.done .card-num{color:#34d399}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}
.filter{background:#181b21;color:#9ca3af;border:1px solid #2a2e37;border-radius:20px;padding:5px 14px;font-size:12px;cursor:pointer}
.filter:hover{border-color:#4b5563;color:#e5e7eb}
.filter.active{background:#2563eb;color:#fff;border-color:#2563eb}
.list{display:flex;flex-direction:column;gap:10px}
.row{background:#181b21;border:1px solid #2a2e37;border-left:3px solid #3b82f6;border-radius:10px;padding:14px 16px;display:flex;gap:20px;justify-content:space-between}
.row.overdue{border-left-color:#ef4444}
.row.today{border-left-color:#f59e0b}
.row.soon{border-left-color:#fbbf24}
.row.done{opacity:.55;border-left-color:#10b981}
.row.none{border-left-color:#6b7280}
.row-main{flex:1;min-width:0}
.row-title{font-size:15px;font-weight:600;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.status{font-size:11px;font-weight:400;border:1px solid;border-radius:4px;padding:1px 7px}
.prio{font-size:10px;font-weight:600;border-radius:4px;padding:1px 6px;border:1px solid}
.prio-p0{color:#fca5a5;border-color:#7f1d1d;background:#3b1414}
.prio-p1{color:#fcd34d;border-color:#78350f;background:#3a2a10}
.prio-p2{color:#9ca3af;border-color:#374151;background:#22262e}
.row-what{font-size:13px;color:#9ca3af;margin-top:6px;word-break:break-word}
.row-meta{width:180px;text-align:right;flex-shrink:0}
.deadline{font-size:13px;font-weight:500}
.deadline.overdue{color:#f87171}
.deadline.today{color:#fbbf24}
.deadline.soon{color:#fbbf24}
.deadline.week{color:#93c5fd}
.deadline.later,.deadline.none{color:#6b7280}
.date-line{font-size:11px;color:#6b7280;margin-top:3px}
.tags{display:flex;gap:4px;justify-content:flex-end;flex-wrap:wrap;margin-top:6px}
.tag{font-size:10px;color:#9ca3af;background:#232730;border-radius:4px;padding:1px 6px}
.note{font-size:12px;color:#6b7280;margin-top:8px;border-top:1px dashed #2a2e37;padding-top:6px}
.empty{text-align:center;color:#6b7280;padding:48px 0;border:1px dashed #2a2e37;border-radius:10px}
.legend{margin-top:24px;font-size:11px;color:#6b7280;text-align:center}
@media(max-width:720px){.cards,.metrics{grid-template-columns:repeat(2,1fr)}.row{flex-direction:column;gap:8px}.row-meta{width:auto;text-align:left}.tags{justify-content:flex-start}}
</style>
</head>
<body>
<div class="wrap">
<h1>事件追踪看板 <span style="font-size:14px;color:#9ca3af;font-weight:400">%(year)d 年</span></h1>
<div class="sub">截至 %(generated)s · 未完成优先，按紧急度排序</div>
<div class="sec-title">重要级别完成度</div>
%(metrics)s
<div class="sec-title">任务列表</div>
<div class="cards">%(cards)s</div>
<div class="filters">%(tag_filters)s</div>
<div class="list" id="list">%(rows)s</div>
<div class="legend">点击指标卡或筛选卡片（可叠加，再点一次取消）· 红色=逾期 / 黄色=3天内 / 绿色=已完成 · 徽章 P0/P1/P2 = 重要级别</div>
</div>
<script>
var activeCard='';
var activeGrade='';
var activeTag='';
function matchCard(row,key){
  if(!key)return true;
  var done=row.dataset.done==='1';
  var dl=row.dataset.dlclass;
  if(key==='pending')return !done;
  if(key==='overdue')return !done&&dl==='overdue';
  if(key==='soon')return !done&&(dl==='today'||dl==='soon');
  if(key==='done')return done;
  return true;
}
function matchGrade(row,key){
  if(!key)return true;
  var done=row.dataset.done==='1';
  var dl=row.dataset.dlclass;
  var p=row.dataset.prio;
  if(key==='done')return done;
  if(key==='pending')return !done;
  if(key==='overdue')return !done&&dl==='overdue';
  if(key==='p0open')return !done&&p==='P0';
  if(key==='p0overdue')return !done&&p==='P0'&&dl==='overdue';
  return true;
}
function apply(){
  document.querySelectorAll('.row').forEach(function(row){
    var tags=row.dataset.tags.split(',');
    var okTag=!activeTag||tags.indexOf(activeTag)>=0;
    row.style.display=(okTag&&matchCard(row,activeCard)&&matchGrade(row,activeGrade))?'':'none';
  });
}
document.querySelectorAll('.card').forEach(function(btn){
  btn.addEventListener('click',function(){
    activeCard=(activeCard===btn.dataset.filter)?'':btn.dataset.filter;
    document.querySelectorAll('.card').forEach(function(b){b.classList.remove('active')});
    if(activeCard)btn.classList.add('active');
    apply();
  });
});
document.querySelectorAll('.metric.clickable').forEach(function(btn){
  btn.addEventListener('click',function(){
    activeGrade=(activeGrade===btn.dataset.grade)?'':btn.dataset.grade;
    document.querySelectorAll('.metric').forEach(function(b){b.classList.remove('active')});
    if(activeGrade)btn.classList.add('active');
    apply();
  });
});
document.querySelectorAll('.filter').forEach(function(btn){
  btn.addEventListener('click',function(){
    activeTag=(activeTag===btn.dataset.tag)?'':btn.dataset.tag;
    document.querySelectorAll('.filter').forEach(function(b){b.classList.remove('active')});
    if(activeTag)btn.classList.add('active');
    apply();
  });
});
</script>
</body>
</html>
""" % {
        "year": year or today.year,
        "generated": _esc(generated),
        "metrics": metric_html,
        "cards": card_html,
        "tag_filters": tag_filters,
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

    pending = [x for x in items if not x["_done"]]
    overdue = [x for x in pending if x["dl_class"] == "overdue"]
    due3 = [x for x in pending if x["dl_class"] in ("today", "soon")]
    done_items = [x for x in items if x["_done"]]
    generated = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %z")
    y = year or today.year

    urgency_icon = {
        "overdue": "🔴", "today": "🟠", "soon": "🟡",
        "week": "🔵", "later": "⚪", "none": "⚪",
    }

    def status_label(s):
        return STATUS_META.get(s, (s, ""))[0]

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
        "> 待办 **%d** · 🔴 逾期 **%d** · 🟡 3天内截止 **%d** · ✅ 已完成 **%d**"
        % (m["pending"], len(overdue), len(due3), m["done"]),
        "> 截至 %s · 未完成优先，按紧急度排序" % generated,
        "",
        "## 重要级别完成度",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        "| 总任务数 | %d |" % m["total"],
        "| 完成数 | %d |" % m["done"],
        "| 未完成数 | %d |" % m["pending"],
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
            "| 紧急度 | 优先级 | 事件 | 状态 | 截止日 | 标签 | 记录日 | 说明 |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for x in pending:
            lines.append("| %s %s | %s | %s | %s | %s | %s | %s | %s |" % (
                urgency_icon.get(x["dl_class"], "⚪"), x["dl_label"],
                x["priority"], _md_cell(x["event"]), status_label(x["status"]),
                _md_cell(x["deadline"] or "—"),
                _md_cell(", ".join(x["tags"]) or "—"),
                _md_cell(x["when"]), _md_cell(x["note"] or x["what"])))
    else:
        lines.append("_暂无待办事项。_")

    lines += ["", "## 已完成（%d）" % len(done_items), ""]
    if done_items:
        lines += [
            "| 优先级 | 事件 | 截止日 | 标签 | 记录日 | 说明 |",
            "|---|---|---|---|---|---|",
        ]
        for x in done_items:
            lines.append("| %s | %s | %s | %s | %s | %s |" % (
                x["priority"], _md_cell(x["event"]), _md_cell(x["deadline"] or "—"),
                _md_cell(", ".join(x["tags"]) or "—"),
                _md_cell(x["when"]), _md_cell(x["what"] or x["note"])))
    else:
        lines.append("_暂无已完成事项。_")

    lines += [
        "",
        "---",
        "由 event-tracker 生成，数据源：`events.jsonl`。更新数据后重跑 `web` 命令刷新。",
        "",
    ]
    return "\n".join(lines)
