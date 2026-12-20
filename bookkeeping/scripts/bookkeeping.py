#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bookkeeping.py — AI 记账技能的命令行实现(零第三方依赖)。

口述消费(时间/事件/分类/金额) → 本地 JSON 流水;提供明细、统计、top、
增长分析、修正等子命令。数据文件由 --data 参数 > BOOKKEEPING_DATA 环境变量
> 默认路径 三级解析。
"""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys

VERSION = "0.4.2"

# 默认账本随技能包走:skills/bookkeeping/scripts/../data/bookkeeping.json
# 优先级:--data 参数 > BOOKKEEPING_DATA 环境变量 > 技能包内 data/bookkeeping.json
_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATA_PATH = os.path.join(_SKILL_DIR, "data", "bookkeeping.json")
DATA_PATH = os.environ.get("BOOKKEEPING_DATA", DEFAULT_DATA_PATH)

PAYLOAD_VERSION = 1

# 分类类型表:从 2024-2026 实际消费数据沉淀的固定分类(按笔数降序)。
# 加新分类时把首个候选加到最近一次 add 交互,并在此表追加。
CATEGORIES = [
    "一日三餐", "咖啡", "打的", "零食", "肯德基&麦当劳&汉堡", "旅游", "水果",
    "奶茶", "地铁", "会员充值", "话费", "食材", "生活护理", "电费", "礼物",
    "手游", "手办", "房贷", "京东", "快递费", "漫展", "ps5", "烧烤", "红包",
    "steam", "家居设备", "穿着", "学习", "燃气费", "装修", "赌球",
    "水费", "理发", "酒和茶叶", "房租", "药物", "约会", "ai付费", "电子产品",
    "vpn", "电影", "电瓶车充电", "团购", "聚餐", "书", "电瓶车", "物业费",
    "损耗品", "switch",
]
# 合并归类别名:导入/记录时把旧分类名规一到当前分类表(2026-12 用户确认合并)。
CATEGORY_ALIASES = {
    "药品": "药物",
    "家用设备": "家居设备",
}
CATEGORY_HINTS = CATEGORIES[:10]

# ---------------------------------------------------------------------------
# 存取与工具函数
# ---------------------------------------------------------------------------


def load_records(path):
    """读流水文件;不存在或损坏时返回空列表。"""
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            payload = json.load(f)
        records = payload.get("records", []) if isinstance(payload, dict) else []
        return records if isinstance(records, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_records(path, records):
    """原子写流水文件(临时文件 + os.replace),保证不写坏。"""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": PAYLOAD_VERSION, "records": records}, f,
                  ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def next_id(records, date):
    """生成 B<YYYYMMDD>-<3位序号> 形式的记录 id。"""
    date_tag = date.replace("-", "")
    seq = 1
    for r in records:
        if r.get("id", "").startswith("B" + date_tag + "-"):
            try:
                n = int(r["id"].rsplit("-", 1)[1])
                seq = max(seq, n + 1)
            except (ValueError, IndexError):
                pass
    return "B{}-{:03d}".format(date_tag, seq)


def parse_date(text, today=None):
    """把用户口述日期归一为 YYYY-MM-DD;支持绝对日期与相对日期。"""
    if today is None:
        today = dt.date.today()
    text = (text or "").strip()
    if not text:
        return None
    # 绝对日期: YYYY-MM-DD / YYYY/MM/DD / YYYY年M月D日
    m = re.search(r"(\d{4})[年/\-.](\d{1,2})[月/\-.](\d{1,2})日?", text)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None

    def shift(n):
        return (today + dt.timedelta(days=n)).isoformat()

    if text in ("今天", "今日"):
        return shift(0)
    if text in ("昨天", "昨日"):
        return shift(-1)
    if text in ("前天", "前日"):
        return shift(-2)
    if text == "大前天":
        return shift(-3)
    # 上周X / 本周X / 周X / 星期X
    wd_map = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6,
              "1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 6}
    m = re.search(r"(上|本|这)?(周|星期)([一二三四五六日天1-7])", text)
    if m:
        offset = -7 if m.group(1) == "上" else 0
        wd = wd_map.get(m.group(3))
        if wd is not None:
            delta = (wd - today.weekday()) % 7
            return (today + dt.timedelta(days=offset + delta)).isoformat()
    return None


def iso_week(d):
    """返回 ISO 周字符串,如 2026-W45。"""
    return "{:04d}-W{:02d}".format(d.isocalendar()[0], d.isocalendar()[1])


def week_start(week_str):
    """把 2026-W45 解析为周一日期;支持'本周'/'上周'。"""
    if week_str in ("本周", "这周"):
        return dt.date.today() - dt.timedelta(days=dt.date.today().weekday())
    if week_str == "上周":
        w = week_start("本周")
        return w - dt.timedelta(days=7)
    m = re.match(r"(\d{4})-W(\d{1,2})", week_str.strip())
    if not m:
        return None
    year, wk = int(m.group(1)), int(m.group(2))
    jan4 = dt.date(year, 1, 4)
    start = jan4 - dt.timedelta(days=jan4.isocalendar()[2] - 1)
    return start + dt.timedelta(weeks=wk - 1)


def month_range(year, month):
    """返回 (该月第一天, 该月最后一天)。"""
    first = dt.date(year, month, 1)
    nxt = dt.date(year + 1, 1, 1) if month == 12 else dt.date(year, month + 1, 1)
    return first, nxt - dt.timedelta(days=1)


def month_str(d):
    """YYYY-MM 形式。"""
    return "{:04d}-{:02d}".format(d.year, d.month)


def rmb(x):
    """金额显示:去尾零、最多两位小数。"""
    s = "{:.2f}".format(round(float(x), 2))
    s = s.rstrip("0").rstrip(".")
    return s if s else "0"


def record_line(r):
    """单条记录的展示行。"""
    note = " | " + r["note"] if r.get("note") else ""
    return "{} | {} | {} | {} 元 | {}{}".format(
        r["id"], r["date"], r.get("category", "未分类"), rmb(r["amount"]), r["event"], note)


def filter_records(records, date=None, month=None, week=None, category=None,
                   from_date=None, to_date=None):
    out = []
    for r in records:
        d = r.get("date", "")
        if date and d != date:
            continue
        if month and not d.startswith(month):
            continue
        if week:
            monday = week_start(week)
            if not monday:
                continue
            sunday = monday + dt.timedelta(days=6)
            if not (monday.isoformat() <= d <= sunday.isoformat()):
                continue
        if category and r.get("category") != category:
            continue
        if from_date and d < from_date:
            continue
        if to_date and d > to_date:
            continue
        out.append(r)
    return out


# ---------------------------------------------------------------------------
# 子命令
# ---------------------------------------------------------------------------


def cmd_add(args, path):
    records = load_records(path)
    date = parse_date(args.date or "今天")
    if not date:
        print("无法识别日期: " + str(args.date))
        return 1
    if args.amount is None or args.amount < 0:
        print("金额必须是非负数数字。")
        return 1
    if not (args.event or "").strip():
        print("缺少事件描述(--event)。")
        return 1
    rid = next_id(records, date)
    now = dt.datetime.now().astimezone().replace(microsecond=0).isoformat()
    rec = {
        "id": rid,
        "ts": now,
        "date": date,
        "event": args.event.strip(),
        "category": CATEGORY_ALIASES.get(args.category.strip(), args.category.strip()) if args.category else "未分类",
        "amount": round(float(args.amount), 2),
    }
    if args.note:
        rec["note"] = args.note.strip()
    records.append(rec)
    save_records(path, records)
    if args.json:
        print(json.dumps({"ok": True, "id": rid, "record": rec}, ensure_ascii=False))
    else:
        print("已记录 " + record_line(rec))
    return 0


def _parse_notion_amount(s):
    """解析金额:去掉 ¥/逗号/空白,返回 float;失败返回 None。"""
    if s is None:
        return None
    s = re.sub(r"[¥￥,\s]", "", str(s)).strip()
    if not s or s in ("-", "--"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _clean_tag(tag):
    """分类列可能形如 '话费 (https://app.notion.com/p/...)' → 去掉链接后缀。"""
    if tag is None:
        return ""
    s = tag.strip()
    s = re.sub(r"\s*\(https?://[^)]*\)\s*$", "", s).strip()
    s = s.rstrip("|").strip() if s else s
    return s


def _notion_date(s):
    """Notion 中文日期 '2026年1月31日' → '2026-01-31'。"""
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", s or "")
    if not m:
        return None
    try:
        return "{:04d}-{:02d}-{:02d}".format(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def cmd_import(args, path):
    """批量导入 Notion 导出的流水 CSV(或简易 CSV)。

    列名兼容: date/date; 事件 Name/事件; 分类 tags(含 URL 后缀,自动剥离)或分类;
    金额 金额/amount; 备注 详细说明/note。
    空分类回退到 '未分类';空事件用金额兜底。
    """
    if not args.file:
        print("缺少 --file。")
        return 1
    if not os.path.exists(args.file):
        print("文件不存在: " + args.file)
        return 1

    try:
        with open(args.file, "r", encoding="utf-8-sig", newline="") as f:
            dialect = csv.Sniffer().sniff(f.read(4096), delimiters=",")
            f.seek(0)
            rows = list(csv.DictReader(f, dialect=dialect))
    except (csv.Error, OSError) as e:
        print("CSV 解析失败: " + str(e))
        return 1

    records = load_records(path)
    existing = {(r.get("date"), r.get("event"), r.get("category"), r.get("amount"))
                for r in records}
    now = dt.datetime.now().astimezone().replace(microsecond=0).isoformat()

    def col(row, *names):
        for n in names:
            if n in row and (row[n] or "").strip():
                return row[n]
        return ""

    added, skipped, dupes = [], 0, 0
    for row in rows:
        if not any((v or "").strip() for v in row.values()):
            skipped += 1
            continue
        raw_date = col(row, "日期", "date")
        date = _notion_date(raw_date) or (raw_date or "").strip()
        if not re.match(r"\d{4}-\d{2}-\d{2}$", date or ""):
            skipped += 1
            continue
        amount = _parse_notion_amount(col(row, "金额", "amount"))
        if amount is None:
            skipped += 1
            continue
        event = col(row, "事件", "事件描述", "Name")
        category = CATEGORY_ALIASES.get(
            _clean_tag(col(row, "分类", "tags", "Tags", "tags 1", "二级Tags")), 
            _clean_tag(col(row, "分类", "tags", "Tags", "tags 1", "二级Tags"))
        )
        note = col(row, "备注", "详细说明", "note")
        key = (date, event, category, amount)
        if not args.force and key in existing:
            dupes += 1
            continue
        rid = next_id(records, date)
        rec = {
            "id": rid,
            "ts": now,
            "date": date,
            "event": event or "消费",
            "category": category or "未分类",
            "amount": round(amount, 2),
        }
        if note:
            rec["note"] = note
        records.append(rec)
        added.append(rec)

    if not args.dry_run:
        save_records(path, records)
    total = round(sum(r["amount"] for r in records), 2)
    new_from = min((r["date"] for r in added), default=None)
    if args.json:
        print(json.dumps({
            "imported": len(added), "skipped": skipped, "dupes": dupes,
            "new_from": new_from, "dry_run": bool(args.dry_run),
            "total_records": len(records), "total_amount": total,
        }, ensure_ascii=False))
    else:
        label = "dry-run 解析出" if args.dry_run else "已导入"
        print("{} {} 条,跳过 {} 行,去重 {} 条,账本现有 {} 条,合计 {} 元".format(
            label, len(added), skipped, dupes, len(records), rmb(total)))
        if added:
            print("  新增的消费从 {} 开始(共 {} 条)".format(new_from, len(added)))
    return 0


def cmd_list(args, path):
    records = load_records(path)
    out = filter_records(records, date=args.date, month=args.month, week=args.week,
                         category=args.category, from_date=args.from_date,
                         to_date=args.to_date)
    out = sorted(out, key=lambda r: (r["date"], r["id"]))
    if args.json:
        print(json.dumps({"total": len(out), "sum": round(sum(r["amount"] for r in out), 2),
                          "records": out}, ensure_ascii=False))
        return 0
    total = round(sum(r["amount"] for r in out), 2)
    shown = out[:args.limit] if args.limit else out
    print("共 {} 条记录,合计 {} 元:".format(len(out), rmb(total)))
    for r in shown:
        print("  " + record_line(r))
    if args.limit and len(out) > args.limit:
        print("  ... 仅显示前 {} 条(共 {} 条)".format(args.limit, len(out)))
    return 0


def _aggr(records, keyfn, month=None):
    """按 keyfn 聚合金额与笔数。"""
    from collections import OrderedDict
    agg = OrderedDict()
    cnt = OrderedDict()
    for r in records:
        if month and not r.get("date", "").startswith(month):
            continue
        k = keyfn(r)
        agg[k] = round(agg.get(k, 0.0) + r["amount"], 2)
        cnt[k] = cnt.get(k, 0) + 1
    return agg, cnt


def _print_pairs(by, cnt, title="", top=None):
    items = sorted(by.items(), key=lambda kv: (-kv[1], str(kv[0])))
    if top:
        items = items[:top]
    if title:
        print(title)
    for k, total in items:
        print("  {}: {} 元 ×{}".format(k, rmb(total), cnt.get(k, 0)))


def cmd_stats(args, path):
    records = load_records(path)
    by = args.by or "day"
    agg, cnt = {}, {}
    if by == "category":
        agg, cnt = _aggr(records, lambda r: r.get("category", "未分类"), month=args.month)
    elif by == "week":
        agg, cnt = _aggr(records, lambda r: iso_week(dt.date.fromisoformat(r["date"])), month=args.month)
    else:  # day
        agg, cnt = _aggr(records, lambda r: r["date"], month=args.month)
    total = round(sum(agg.values()), 2)
    n_records = sum(cnt.values())
    if args.json:
        top_k, top_v, top_c = (None, None, None)
        if agg:
            top_k = max(agg, key=lambda k: (agg[k], k))
            top_v, top_c = agg[top_k], cnt[top_k]
        print(json.dumps({
            "month": args.month, "total": total, "count": n_records,
            "by": agg, "counts": cnt,
            "top": {"key": top_k, "amount": top_v, "count": top_c} if top_k else None,
        }, ensure_ascii=False))
        return 0
    if args.month and by in ("day", "category", "week"):
        print("== {} 汇总: 合计 {} 元, 共 {} 笔 ==".format(args.month, rmb(total), n_records))
    _print_pairs(agg, cnt, top=args.top)
    return 0


def cmd_top(args, path):
    records = load_records(path)
    unit = args.unit or "day"
    if unit == "category":
        agg, cnt = _aggr(records, lambda r: r.get("category", "未分类"), month=args.month)
        label = "分类"
    elif unit == "week":
        agg, cnt = _aggr(records, lambda r: iso_week(dt.date.fromisoformat(r["date"])), month=args.month)
        label = "周"
    elif unit == "month":
        agg, cnt = _aggr(records, lambda r: month_str(dt.date.fromisoformat(r["date"])))
        label = "月"
    else:
        agg, cnt = _aggr(records, lambda r: r["date"], month=args.month)
        label = "日"
    if not agg:
        print("暂无消费记录。")
        return 0
    k = max(agg, key=lambda kk: (agg[kk], str(kk)))
    v, c = agg[k], cnt[k]
    if args.json:
        print(json.dumps({"unit": unit, "top": {"key": k, "amount": v, "count": c},
                          "by": agg, "counts": cnt}, ensure_ascii=False))
    else:
        print("消费最多{}: {},共 {} 元".format(label, k, rmb(v)))
    return 0


def _pct(delta, base):
    if base == 0:
        return None
    return round(delta / base * 100, 1)


def cmd_growth(args, path):
    records = load_records(path)
    if args.json:
        return _growth_json(records, args)
    # 月度环比
    y, m = (dt.date.today().year, dt.date.today().month)
    if args.month:
        mm = re.match(r"(\d{4})-(\d{1,2})", args.month)
        if mm:
            y, m = int(mm.group(1)), int(mm.group(2))
    first, last = month_range(y, m)
    prev_first, prev_last = month_range(y - 1, 12) if m == 1 else month_range(y, m - 1)
    this = [r for r in records if first.isoformat() <= r["date"] <= last.isoformat()]
    prev = [r for r in records if prev_first.isoformat() <= r["date"] <= prev_last.isoformat()]
    this_total = round(sum(r["amount"] for r in this), 2)
    prev_total = round(sum(r["amount"] for r in prev), 2)
    delta = round(this_total - prev_total, 2)
    p = _pct(delta, prev_total)
    if p is None:
        print("月度对比: {} vs {}: {} 元 vs {} 元（上月无记录）".format(
            month_str(first), month_str(prev_first), rmb(this_total), rmb(prev_total)))
    else:
        print("月度对比: {} vs {}: {} 元 vs {} 元,环比 {:+.1f}%".format(
            month_str(first), month_str(prev_first), rmb(this_total), rmb(prev_total), p))
    # 分类环比
    cat = {}
    for r in this:
        c = r.get("category", "未分类")
        cat[c] = round(cat.get(c, 0.0) + r["amount"], 2)
    prev_cat = {}
    for r in prev:
        c = r.get("category", "未分类")
        prev_cat[c] = round(prev_cat.get(c, 0.0) + r["amount"], 2)
    print("分类环比:")
    for c in sorted(set(list(cat) + list(prev_cat)), key=lambda x: -cat.get(x, 0)):
        now_v = cat.get(c, 0.0)
        prev_v = prev_cat.get(c, 0.0)
        d = round(now_v - prev_v, 2)
        if prev_v == 0:
            if now_v > 0:
                print("  {} {} 元（增 {} 元，新增分类）".format(c, rmb(now_v), rmb(now_v)))
            else:
                print("  {} 无记录".format(c))
        elif now_v == 0:
            print("  {} 0 元（减 {} 元，-100.0%）".format(c, rmb(prev_v)))
        else:
            pp = _pct(d, prev_v)
            print("  {}: {} 元 → {} 元（{:+.1f}%）".format(c, rmb(prev_v), rmb(now_v), pp))
    # 近 N 周走势(不含本周)
    n_weeks = args.weeks or 8
    weeks = []
    today_w = dt.date.today()
    cur_start = today_w - dt.timedelta(days=today_w.weekday())
    for i in range(n_weeks):
        start = cur_start - dt.timedelta(weeks=n_weeks - i)
        end = start + dt.timedelta(days=6)
        wk = iso_week(start)
        vals = [r["amount"] for r in records if start.isoformat() <= r["date"] <= end.isoformat()]
        weeks.append((wk, round(sum(vals), 2)))
    nonzero = [v for _, v in weeks if v > 0]
    avg = round(sum(nonzero) / len(nonzero), 2) if nonzero else 0.0
    print("近{}周走势:".format(n_weeks))
    for wk, v in weeks:
        if v > 0:
            print("  {}: {} 元".format(wk, rmb(v)))
    print("周均(仅非零周): {}".format(rmb(avg)))
    return 0


def _growth_json(records, args):
    y, m = (dt.date.today().year, dt.date.today().month)
    if args.month:
        mm = re.match(r"(\d{4})-(\d{1,2})", args.month)
        if mm:
            y, m = int(mm.group(1)), int(mm.group(2))
    first, last = month_range(y, m)
    prev_first, prev_last = month_range(y - 1, 12) if m == 1 else month_range(y, m - 1)
    this = [r for r in records if first.isoformat() <= r["date"] <= last.isoformat()]
    prev = [r for r in records if prev_first.isoformat() <= r["date"] <= prev_last.isoformat()]
    this_total = round(sum(r["amount"] for r in this), 2)
    prev_total = round(sum(r["amount"] for r in prev), 2)
    cat_now, cat_prev = {}, {}
    for r in this:
        c = r.get("category", "未分类")
        cat_now[c] = round(cat_now.get(c, 0.0) + r["amount"], 2)
    for r in prev:
        c = r.get("category", "未分类")
        cat_prev[c] = round(cat_prev.get(c, 0.0) + r["amount"], 2)
    cats = {}
    for c in set(list(cat_now) + list(cat_prev)):
        n, pv = cat_now.get(c, 0.0), cat_prev.get(c, 0.0)
        d = round(n - pv, 2)
        ppt = _pct(d, pv)
        cats[c] = {"now": n, "prev": pv, "delta": d,
                   "pct": ppt if ppt is not None else ("new" if pv == 0 and n > 0 else None),
                   "is_new": pv == 0 and n > 0}
    # 近 N 周走势(不含本周)
    n_weeks = args.weeks or 8
    weeks = {}
    today = dt.date.today()
    cur_start = today - dt.timedelta(days=today.weekday())
    for i in range(n_weeks):
        start = cur_start - dt.timedelta(weeks=i + 1)
        end = start + dt.timedelta(days=6)
        wk = iso_week(start)
        vals = [r["amount"] for r in records if start.isoformat() <= r["date"] <= end.isoformat()]
        weeks[wk] = round(sum(vals), 2)
    weeks = dict(reversed(list(weeks.items())))
    nonzero = [v for v in weeks.values() if v > 0]
    avg = round(sum(nonzero) / len(nonzero), 2) if nonzero else 0.0
    print(json.dumps({
        "month": month_str(first), "prev_month": month_str(prev_first),
        "total": this_total, "prev_total": prev_total, "delta": round(this_total - prev_total, 2),
        "pct": _pct(round(this_total - prev_total, 2), prev_total),
        "categories": cats, "weeks": weeks, "week_average": avg,
    }, ensure_ascii=False))
    return 0


def cmd_update(args, path):
    records = load_records(path)
    rec = next((r for r in records if r["id"] == args.id), None)
    if not rec:
        print("未找到记录: " + args.id)
        return 1
    if args.date:
        d = parse_date(args.date)
        if not d:
            print("无法识别日期: " + args.date)
            return 1
        rec["date"] = d
    if args.event:
        rec["event"] = args.event.strip()
    if args.category:
        rec["category"] = CATEGORY_ALIASES.get(args.category.strip(), args.category.strip())
    if args.amount is not None:
        rec["amount"] = round(float(args.amount), 2)
    if args.note is not None:
        if args.note == "":
            rec.pop("note", None)
        else:
            rec["note"] = args.note.strip()
    rec["updated_at"] = dt.datetime.now().astimezone().replace(microsecond=0).isoformat()
    save_records(path, records)
    if args.json:
        print(json.dumps({"ok": True, "id": args.id, "record": rec}, ensure_ascii=False))
    else:
        print("已更新 " + record_line(rec))
    return 0


def cmd_delete(args, path):
    records = load_records(path)
    before = len(records)
    records = [r for r in records if r["id"] != args.id]
    if len(records) == before:
        print("未找到记录: " + args.id)
        return 1
    save_records(path, records)
    if args.json:
        print(json.dumps({"ok": True, "id": args.id, "deleted": True}, ensure_ascii=False))
    else:
        print("已删除 " + args.id)
    return 0


def cmd_categories(args, path):
    """列出分类类型表。"""
    if args.json:
        print(json.dumps({"categories": CATEGORIES}, ensure_ascii=False))
    else:
        print("分类类型表({} 类):".format(len(CATEGORIES)))
        for i in range(0, len(CATEGORIES), 5):
            print("  " + "  ".join("{}. {}".format(j, c) for j, c in enumerate(CATEGORIES[i:i + 5], start=i + 1)))
    return 0


def cmd_config(args, path):
    resolved = os.environ.get("BOOKKEEPING_DATA") or DEFAULT_DATA_PATH
    exists = os.path.exists(resolved)
    n = len(load_records(resolved))
    print("数据文件: " + resolved)
    print("存在: {}".format("是" if exists else "否"))
    print("记录数: {}".format(n))
    print("版本: v{}".format(VERSION))
    return 0


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
    parser = argparse.ArgumentParser(prog="bookkeeping", description="AI 记账 CLI")
    parser.add_argument("--data", default=None, help="数据文件路径(默认按环境变量/内置默认)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="记一笔")
    p_add.add_argument("--date", default=None, help="日期(YYYY-MM-DD 或 今天/昨天等)")
    p_add.add_argument("--event", required=True, help="事件描述")
    p_add.add_argument("--category", default=None, help="分类")
    p_add.add_argument("--amount", type=float, required=True, help="金额(元)")
    p_add.add_argument("--note", default=None, help="备注")
    p_add.add_argument("--json", action="store_true")
    p_add.set_defaults(func=cmd_add)

    p_imp = sub.add_parser("import", help="批量导入 Notion 导出 CSV")
    p_imp.add_argument("--file", required=True, help="CSV 文件路径")
    p_imp.add_argument("--dry-run", action="store_true", help="只解析不写入")
    p_imp.add_argument("--force", action="store_true", help="不按 (日期,事件,分类,金额) 去重")
    p_imp.add_argument("--json", action="store_true")
    p_imp.set_defaults(func=cmd_import)

    p_list = sub.add_parser("list", help="查明细")
    p_list.add_argument("--date", default=None)
    p_list.add_argument("--month", default=None, help="YYYY-MM")
    p_list.add_argument("--week", default=None, help="2026-W45 或 本周/上周")
    p_list.add_argument("--category", default=None)
    p_list.add_argument("--from", dest="from_date", default=None)
    p_list.add_argument("--to", dest="to_date", default=None)
    p_list.add_argument("--limit", type=int, default=None)
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_stats = sub.add_parser("stats", help="统计")
    p_stats.add_argument("--month", default=None, help="YYYY-MM")
    p_stats.add_argument("--by", choices=["day", "category", "week"], default="day")
    p_stats.add_argument("--top", type=int, default=None)
    p_stats.add_argument("--json", action="store_true")
    p_stats.set_defaults(func=cmd_stats)

    p_top = sub.add_parser("top", help="最多")
    p_top.add_argument("--unit", choices=["day", "week", "month", "category"], default="day")
    p_top.add_argument("--month", default=None)
    p_top.add_argument("--json", action="store_true")
    p_top.set_defaults(func=cmd_top)

    p_growth = sub.add_parser("growth", help="增长分析")
    p_growth.add_argument("--month", default=None, help="YYYY-MM")
    p_growth.add_argument("--weeks", type=int, default=None)
    p_growth.add_argument("--json", action="store_true")
    p_growth.set_defaults(func=cmd_growth)

    p_upd = sub.add_parser("update", help="修改记录")
    p_upd.add_argument("id")
    p_upd.add_argument("--date", default=None)
    p_upd.add_argument("--event", default=None)
    p_upd.add_argument("--category", default=None)
    p_upd.add_argument("--amount", type=float, default=None)
    p_upd.add_argument("--note", default=None)
    p_upd.add_argument("--json", action="store_true")
    p_upd.set_defaults(func=cmd_update)

    p_del = sub.add_parser("delete", help="删除记录")
    p_del.add_argument("id")
    p_del.add_argument("--json", action="store_true")
    p_del.set_defaults(func=cmd_delete)

    p_cfg = sub.add_parser("config", help="查看配置")
    p_cfg.set_defaults(func=cmd_config)

    p_cats = sub.add_parser("categories", help="列出分类类型表")
    p_cats.add_argument("--json", action="store_true")
    p_cats.set_defaults(func=cmd_categories)

    args = parser.parse_args(argv)
    path = args.data or os.environ.get("BOOKKEEPING_DATA") or DEFAULT_DATA_PATH
    return args.func(args, path)


if __name__ == "__main__":
    sys.exit(main())