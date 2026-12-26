#!/usr/bin/env python3
"""Event Tracker (事件追踪) - 事件日记 CLI。零第三方依赖，标准库实现。"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

STATUS_SET = {"todo", "doing", "done", "blocked", "cancelled"}
CLOSED_STATUSES = {"done", "cancelled"}
PRIORITY_SET = {"P0", "P1", "P2"}
DEFAULT_PRIORITY = "P2"
INTENSITY_SET = {"低", "中", "高"}
PRIMARY_CATEGORIES = ("工作", "副业", "学习", "生活", "健康", "娱乐", "购物")
FALLBACK_CATEGORY = "其他"
CATEGORY_ORDER = PRIMARY_CATEGORIES + (FALLBACK_CATEGORY,)
CATEGORY_SET = set(CATEGORY_ORDER)
SUMMARY_MARK = "<!-- EVENT_TRACKER_SUMMARY -->"


def eprint(msg):
    print(msg, file=sys.stderr)


def fail(msg, code=2):
    eprint("错误: " + msg)
    raise SystemExit(code)


def resolve_vault(explicit=None):
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_dir():
            fail("--vault 指向的目录不存在: " + str(p))
        return p
    candidates = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "obsidian" / "obsidian.json")
    candidates.append(Path.home() / "Library/Application Support/obsidian/obsidian.json")
    for cfg in candidates:
        if not cfg.is_file():
            continue
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            vaults = data.get("vaults", {})
            opened = [v for v in vaults.values() if v.get("open")]
            if opened:
                p = Path(opened[0]["path"])
                if p.is_dir():
                    return p
        except (ValueError, OSError, KeyError, TypeError):
            continue
    fail("未能自动探测 Obsidian vault；请用 --vault 指定路径")


def data_dir(vault):
    return Path(vault) / "日记" / "DSH"


def events_path(vault):
    return data_dir(vault) / "events.jsonl"


def reviews_dir(vault):
    return data_dir(vault) / "reviews"


def diary_dir(vault):
    return data_dir(vault) / "diary"


def diary_path(vault, day):
    return diary_dir(vault) / (day.isoformat() + ".md")


def load_events(vault):
    p = events_path(vault)
    if not p.is_file():
        return []
    rows = []
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            eprint("警告: 跳过损坏行 %s:%d" % (p, n))
    return rows


def latest_events(rows):
    """按 id 折叠为最新版本，保持首次出现顺序；无 id 行原样保留。"""
    order = []
    by_id = {}
    others = []
    for e in rows:
        eid = e.get("id")
        if not eid:
            others.append(e)
            continue
        if eid not in by_id:
            order.append(eid)
        by_id[eid] = e  # 同一 id 后出现的覆盖先出现的
    return [by_id[i] for i in order] + others


def next_event_id(events, day_str):
    prefix = "E" + day_str.replace("-", "") + "-"
    mx = 0
    for e in events:
        eid = str(e.get("id", ""))
        if eid.startswith(prefix):
            try:
                mx = max(mx, int(eid[len(prefix):]))
            except ValueError:
                pass
    return prefix + "%03d" % (mx + 1)


def parse_day(value, label):
    try:
        return dt.date.fromisoformat(value)
    except (ValueError, TypeError):
        fail("%s 需为 YYYY-MM-DD，收到: %r" % (label, value))


def parse_done_at(value):
    """接受 YYYY-MM-DD 或 ISO8601 时间戳，返回带时区的 ISO 字符串。"""
    if not value:
        return None
    tz = dt.datetime.now().astimezone().tzinfo
    try:
        day = dt.date.fromisoformat(value)
        return dt.datetime.combine(day, dt.time.min, tzinfo=tz).isoformat(timespec="seconds")
    except ValueError:
        pass
    try:
        stamp = dt.datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=tz)
        return stamp.isoformat(timespec="seconds")
    except ValueError:
        fail("--done-at 需为 YYYY-MM-DD 或 ISO8601 时间戳，收到: %r" % value)


def norm_priority(value):
    """统一优先级写法；缺省或非法值一律按默认 P2（未标注即 P2）处理。"""
    v = str(value or "").strip().upper()
    return v if v in PRIORITY_SET else DEFAULT_PRIORITY


def norm_category(value):
    """读取旧数据时归类；缺省或非法值归入“其他”。"""
    v = str(value or "").strip()
    return v if v in CATEGORY_SET else FALLBACK_CATEGORY


def parse_category(value, label="--category"):
    v = str(value or "").strip()
    if not v:
        return FALLBACK_CATEGORY
    if v not in CATEGORY_SET:
        fail("%s 必须是 %s 之一（留空归入其他）" % (label, "/".join(CATEGORY_ORDER)))
    return v


def parse_progress(value, label="--progress"):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if s.endswith("%"):
        s = s[:-1].strip()
    try:
        n = int(s)
    except ValueError:
        fail("%s 需为 0-100 的整数，收到: %r" % (label, value))
    if n < 0 or n > 100:
        fail("%s 需为 0-100 的整数，收到: %r" % (label, value))
    return n


def parse_minutes(value, label="--duration"):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        n = int(s)
    except ValueError:
        fail("%s 需为正整数分钟，收到: %r" % (label, value))
    if n <= 0:
        fail("%s 需为正整数分钟，收到: %r" % (label, value))
    return n


def parse_distance(value, label="--distance"):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        v = float(s)
    except ValueError:
        fail("%s 需为非负数字，收到: %r" % (label, value))
    if v < 0:
        fail("%s 需为非负数字，收到: %r" % (label, value))
    return v


def parse_calories(value, label="--calories"):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        n = int(s)
    except ValueError:
        fail("%s 需为非负整数，收到: %r" % (label, value))
    if n < 0:
        fail("%s 需为非负整数，收到: %r" % (label, value))
    return n


def parse_intensity(value, label="--intensity"):
    v = str(value or "").strip()
    if not v:
        return ""
    if v not in INTENSITY_SET:
        fail("%s 必须是 低/中/高 之一，收到: %r" % (label, value))
    return v


def sport_summary(e):
    parts = []
    if e.get("sport_type"):
        parts.append(str(e["sport_type"]))
    if e.get("duration_min") is not None:
        parts.append("%d 分钟" % int(e["duration_min"]))
    if e.get("distance_km") is not None:
        parts.append("%g 公里" % float(e["distance_km"]))
    if e.get("intensity"):
        parts.append("强度 " + str(e["intensity"]))
    if e.get("calories") is not None:
        parts.append("%d 千卡" % int(e["calories"]))
    return " · ".join(parts)


def iso_week_label(day):
    year, week, _ = day.isocalendar()
    return "%d-W%02d" % (year, week)


def week_range(day):
    monday = day - dt.timedelta(days=day.weekday())
    return monday, monday + dt.timedelta(days=6)


def month_label(day):
    return day.strftime("%Y-%m")


def event_day(e):
    try:
        return dt.date.fromisoformat(e["when"])
    except (ValueError, TypeError, KeyError):
        return None


def is_media_event(e):
    tags = set(e.get("tags", []))
    return bool(tags & {"影视", "动漫", "电影"})


def is_game_event(e):
    return "游戏" in set(e.get("tags", []))


def cmd_config_check(args):
    vault = resolve_vault(args.vault)
    print("vault:    " + str(vault))
    print("data dir: " + str(data_dir(vault)))
    print("events:   %d 条" % len(load_events(vault)))
    print("reviews:  " + str(reviews_dir(vault)))


def cmd_log(args):
    vault = resolve_vault(args.vault)
    day = parse_day(args.when, "--when") if args.when else dt.date.today()
    if args.deadline:
        parse_day(args.deadline, "--deadline")
    if args.status not in STATUS_SET:
        fail("--status 必须是 %s 之一" % ", ".join(sorted(STATUS_SET)))
    prio = norm_priority(args.priority)
    if args.priority and prio != str(args.priority).strip().upper():
        fail("--priority 必须是 P0/P1/P2 之一")
    category = parse_category(args.category, "--category")
    progress = parse_progress(args.progress, "--progress")
    if args.status == "done" and progress is None:
        progress = 100
    sport_type = (args.sport_type or "").strip()
    duration_min = parse_minutes(args.duration, "--duration")
    distance_km = parse_distance(args.distance, "--distance")
    intensity = parse_intensity(args.intensity, "--intensity")
    calories = parse_calories(args.calories, "--calories")
    d = data_dir(vault)
    d.mkdir(parents=True, exist_ok=True)
    events = latest_events(load_events(vault))
    now = dt.datetime.now().astimezone()
    tags = [t.strip() for t in args.tag.split(",") if t.strip()] if args.tag else []
    rec = {
        "id": next_event_id(events, day.isoformat()),
        "ts": now.isoformat(timespec="seconds"),
        "event": args.event.strip(),
        "what": args.what.strip(),
        "when": day.isoformat(),
        "deadline": args.deadline or "",
        "status": args.status,
        "priority": prio,
        "category": category,
        "progress": progress,
        "next_action": (args.next_action or "").strip(),
        "blocker": (args.blocker or "").strip(),
        "waiting_on": (args.waiting_on or "").strip(),
        "outcome": (args.outcome or "").strip(),
        "sport_type": sport_type,
        "duration_min": duration_min,
        "distance_km": distance_km,
        "intensity": intensity,
        "calories": calories,
        "tags": tags,
        "note": args.note or "",
        "done_at": (parse_done_at(args.done_at) or now.isoformat(timespec="seconds"))
                   if args.status == "done" else "",
    }
    with events_path(vault).open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("已记录 %s [%s] %s" % (rec["id"], rec["when"], rec["event"]))
    print("  what:     " + rec["what"])
    if rec["deadline"]:
        print("  deadline: " + rec["deadline"])
    print("  status:   " + rec["status"])
    print("  priority: " + rec["priority"])
    print("  category: " + rec["category"])
    if rec["progress"] is not None:
        print("  progress: %d%%" % rec["progress"])
    for label, key in (("next", "next_action"), ("blocker", "blocker"),
                       ("waiting_on", "waiting_on"), ("outcome", "outcome")):
        if rec[key]:
            print("  %s: %s" % (label, rec[key]))
    summary = sport_summary(rec)
    if summary:
        print("  运动: " + summary)


def cmd_update(args):
    vault = resolve_vault(args.vault)
    rows = load_events(vault)
    current = {e.get("id"): e for e in rows if e.get("id")}
    if args.id not in current:
        fail("未找到事件 id: %s" % args.id)
    base = current[args.id]
    updated = dict(base)  # 复制最新版本全部字段

    if args.status:
        if args.status not in STATUS_SET:
            fail("--status 必须是 %s 之一" % ", ".join(sorted(STATUS_SET)))
        updated["status"] = args.status
    if args.what:
        updated["what"] = args.what.strip()
    if args.when:
        updated["when"] = parse_day(args.when, "--when").isoformat()
    if args.deadline is not None:
        if args.deadline:
            parse_day(args.deadline, "--deadline")
        updated["deadline"] = args.deadline
    if args.tag is not None:
        updated["tags"] = [t.strip() for t in args.tag.split(",") if t.strip()] if args.tag else []
    if args.note is not None:
        updated["note"] = args.note
    if args.priority is not None:
        new_prio = norm_priority(args.priority)
        if args.priority and new_prio != str(args.priority).strip().upper():
            fail("--priority 必须是 P0/P1/P2 之一")
        updated["priority"] = new_prio
    if args.category is not None:
        updated["category"] = parse_category(args.category, "--category")
    else:
        updated["category"] = norm_category(updated.get("category"))
    old_status = base.get("status")
    if args.progress is not None:
        updated["progress"] = parse_progress(args.progress, "--progress")
    elif updated.get("status") == "done" and old_status != "done":
        updated["progress"] = 100
    for key, value in (("next_action", args.next_action), ("blocker", args.blocker),
                       ("waiting_on", args.waiting_on), ("outcome", args.outcome)):
        if value is not None:
            updated[key] = value.strip() if value else ""
    if args.sport_type is not None:
        updated["sport_type"] = args.sport_type.strip()
    for key, value, parser, label in (
        ("duration_min", args.duration, parse_minutes, "--duration"),
        ("distance_km", args.distance, parse_distance, "--distance"),
        ("intensity", args.intensity, parse_intensity, "--intensity"),
        ("calories", args.calories, parse_calories, "--calories"),
    ):
        if value is not None:
            updated[key] = parser(value, label)

    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    updated["ts"] = now
    if args.done_at:
        updated["done_at"] = parse_done_at(args.done_at)
    elif updated["status"] == "done" and not updated.get("done_at"):
        updated["done_at"] = now
    elif updated["status"] != "done":
        updated["done_at"] = ""

    with events_path(vault).open("a", encoding="utf-8") as f:
        f.write(json.dumps(updated, ensure_ascii=False) + "\n")
    print("已更新 %s → [%s] %s" % (args.id, updated["status"], updated["event"]))
    for k in ("what", "deadline", "category", "tags", "note", "priority",
              "progress", "next_action", "blocker", "waiting_on", "outcome",
              "sport_type", "duration_min", "distance_km", "intensity", "calories"):
        if updated.get(k) != base.get(k):
            print("  %s: %s → %s" % (k, base.get(k, ""), updated.get(k, "")))
    if updated.get("done_at") and not base.get("done_at"):
        print("  完成时间: " + updated["done_at"])


def cmd_sport(args):
    vault = resolve_vault(args.vault)
    day = parse_day(args.date, "--date") if args.date else dt.date.today()
    sport_type = (args.type or "").strip()
    if not sport_type:
        fail("--type 不能为空")
    duration = parse_minutes(args.duration, "--duration")
    if duration is None:
        fail("--duration 不能为空")
    distance = parse_distance(args.distance, "--distance")
    intensity = parse_intensity(args.intensity, "--intensity")
    calories = parse_calories(args.calories, "--calories")
    events = latest_events(load_events(vault))
    now = dt.datetime.now().astimezone()
    detail = ["%s %d 分钟" % (sport_type, duration)]
    if distance is not None:
        detail.append("%g 公里" % distance)
    if intensity:
        detail.append("强度 " + intensity)
    if calories is not None:
        detail.append("%d 千卡" % calories)
    tags = ["运动"]
    if sport_type not in tags:
        tags.append(sport_type)
    rec = {
        "id": next_event_id(events, day.isoformat()),
        "ts": now.isoformat(timespec="seconds"),
        "event": sport_type,
        "what": "，".join(detail),
        "when": day.isoformat(),
        "deadline": "",
        "status": "done",
        "priority": "P2",
        "category": "健康",
        "progress": 100,
        "next_action": "",
        "blocker": "",
        "waiting_on": "",
        "outcome": "",
        "sport_type": sport_type,
        "duration_min": duration,
        "distance_km": distance,
        "intensity": intensity,
        "calories": calories,
        "tags": tags,
        "note": (args.note or "").strip(),
        "done_at": parse_done_at(day.isoformat()),
    }
    with events_path(vault).open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("已记录运动 %s [%s] %s" % (rec["id"], rec["when"], rec["event"]))
    print("  what:     " + rec["what"])
    print("  category: " + rec["category"])
    print("  tags:     " + ", ".join(rec["tags"]))


def parse_score(value, label="--mood"):
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        n = int(s)
    except ValueError:
        fail("%s 需为 1-10 的整数，收到: %r" % (label, value))
    if n < 1 or n > 10:
        fail("%s 需为 1-10 的整数，收到: %r" % (label, value))
    return n


def _split_frontmatter(text):
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return lines[1:i], "\n".join(lines[i + 1:]).lstrip("\n")
    return [], text


def _fm_get(lines, key):
    for line in lines:
        if ":" in line:
            k, v = line.split(":", 1)
            if k.strip() == key:
                return v.strip()
    return ""


def _fm_array(value):
    s = str(value or "").strip()
    if s.startswith("[") and s.endswith("]"):
        s = s[1:-1]
    return [x.strip().strip("\"'") for x in s.split(",") if x.strip()]


def _fm_value(value):
    if isinstance(value, list):
        return "[" + ", ".join(str(x) for x in value) + "]"
    return str(value)


def _set_frontmatter(text, updates):
    fm, body = _split_frontmatter(text)
    for key, value in updates.items():
        if value is None:
            continue
        line = "%s: %s" % (key, _fm_value(value))
        found = False
        for i, existing in enumerate(fm):
            if ":" in existing and existing.split(":", 1)[0].strip() == key:
                fm[i] = line
                found = True
                break
        if not found:
            fm.append(line)
    return "---\n" + "\n".join(fm) + "\n---\n\n" + body.lstrip("\n")


def _append_diary_section(text, content):
    heading = "## 今日记录"
    lines = text.splitlines()
    idx = None
    for i, line in enumerate(lines):
        if line.strip() == heading:
            idx = i
            break
    content = content.strip()
    if idx is None:
        if not text.endswith("\n"):
            text += "\n"
        return text + "\n" + heading + "\n\n" + content + "\n"
    end = len(lines)
    for j in range(idx + 1, len(lines)):
        if lines[j].startswith("## "):
            end = j
            break
    insert = []
    if end > 0 and lines[end - 1].strip():
        insert.append("")
    insert.extend(content.splitlines())
    insert.append("")
    new_lines = lines[:end] + insert + lines[end:]
    return "\n".join(new_lines).rstrip("\n") + "\n"


def _diary_date_from_path(path):
    try:
        return dt.date.fromisoformat(path.stem)
    except ValueError:
        return None


def cmd_diary_add(args):
    vault = resolve_vault(args.vault)
    day = parse_day(args.date, "--date") if args.date else dt.date.today()
    content = (args.content or "").strip("\n")
    if not content.strip():
        fail("--content 不能为空")
    d = diary_dir(vault)
    d.mkdir(parents=True, exist_ok=True)
    path = diary_path(vault, day)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    updates = {"type": "diary", "date": day.isoformat()}
    mood = parse_score(args.mood, "--mood") if args.mood is not None else None
    energy = parse_score(args.energy, "--energy") if args.energy is not None else None
    if mood is not None:
        updates["mood"] = mood
    if energy is not None:
        updates["energy"] = energy
    mood_emoji = (getattr(args, "mood_emoji", None) or "").strip()
    if mood_emoji:
        updates["mood_emoji"] = mood_emoji
    fm, _ = _split_frontmatter(existing)
    if args.tag:
        tags = _fm_array(_fm_get(fm, "tags"))
        for t in args.tag.split(","):
            t = t.strip()
            if t and t not in tags:
                tags.append(t)
        updates["tags"] = tags
    if args.event_id:
        event_ids = _fm_array(_fm_get(fm, "event_ids"))
        for eid in args.event_id.split(","):
            eid = eid.strip()
            if eid and eid not in event_ids:
                event_ids.append(eid)
        updates["event_ids"] = event_ids
    if existing:
        text = _set_frontmatter(existing, updates)
    else:
        text = "---\ntype: diary\ndate: %s\n---\n\n# %s\n" % (day.isoformat(), day.isoformat())
        text = _set_frontmatter(text, updates)
    text = _append_diary_section(text, content)
    path.write_text(text, encoding="utf-8")
    print("已写入日记: %s" % path)
    print("  date: %s" % day.isoformat())
    if mood is not None:
        print("  mood: %s" % mood)
    if energy is not None:
        print("  energy: %s" % energy)
    if mood_emoji:
        print("  mood_emoji: %s" % mood_emoji)


def cmd_diary_show(args):
    vault = resolve_vault(args.vault)
    day = parse_day(args.date, "--date") if args.date else dt.date.today()
    path = diary_path(vault, day)
    if not path.exists():
        print("该日期还没有日记: %s" % path)
        return
    print("日记: %s" % path)
    print("")
    print(path.read_text(encoding="utf-8"))


def cmd_diary_list(args):
    vault = resolve_vault(args.vault)
    d = diary_dir(vault)
    if not d.is_dir():
        print("暂无日记")
        return
    lo = parse_day(args.from_date, "--from") if args.from_date else None
    hi = parse_day(args.to_date, "--to") if args.to_date else None
    rows = []
    for p in d.glob("*.md"):
        day = _diary_date_from_path(p)
        if not day:
            continue
        if lo and day < lo:
            continue
        if hi and day > hi:
            continue
        rows.append((day, p))
    rows.sort()
    if not rows:
        print("无匹配日记")
        return
    for day, p in rows:
        text = p.read_text(encoding="utf-8")
        fm, body = _split_frontmatter(text)
        tags = _fm_array(_fm_get(fm, "tags"))
        mood_emoji = _fm_get(fm, "mood_emoji")
        emoji_text = (" | " + mood_emoji) if mood_emoji else ""
        tag_text = (" | #" + " #".join(tags)) if tags else ""
        print("%s | %d 字%s%s" % (day.isoformat(), len(body.strip()), emoji_text, tag_text))


def cmd_diary_search(args):
    vault = resolve_vault(args.vault)
    d = diary_dir(vault)
    if not d.is_dir():
        print("暂无日记")
        return
    query = (args.query or "").strip()
    if not query:
        fail("搜索词不能为空")
    matches = []
    for p in sorted(d.glob("*.md")):
        day = _diary_date_from_path(p)
        if not day:
            continue
        text = p.read_text(encoding="utf-8")
        for n, line in enumerate(text.splitlines(), 1):
            if query.lower() in line.lower():
                matches.append((day, n, line.strip()))
    if not matches:
        print("无匹配日记")
        return
    for day, n, line in matches:
        print("%s:%d  %s" % (day.isoformat(), n, line))


def cmd_day(args):
    vault = resolve_vault(args.vault)
    day = parse_day(args.date, "--date") if args.date else dt.date.today()
    print("# %s" % day.isoformat())
    path = diary_path(vault, day)
    if path.exists():
        print("日记: %s" % path)
        print("")
        print(path.read_text(encoding="utf-8"))
    else:
        print("日记: 未记录")
    rows = [e for e in latest_events(load_events(vault)) if event_day(e) == day]
    main = [e for e in rows if not is_media_event(e) and not is_game_event(e)]
    media = [e for e in rows if is_media_event(e)]
    game = [e for e in rows if is_game_event(e)]
    print("")
    if main:
        print("主事件（%d）:" % len(main))
        for e in main:
            print("- %s [%s] %s — %s" % (
                e.get("id", ""), e.get("status", "?"), e.get("event", ""), e.get("what", "")))
    else:
        print("主事件: 无")
    if media:
        print("媒体事件: %d 条（见 media.html）" % len(media))
    if game:
        print("游戏事件: %d 条（见 games.html）" % len(game))


def cmd_list(args):
    vault = resolve_vault(args.vault)
    rows = latest_events(load_events(vault))
    if args.date:
        target = parse_day(args.date, "--date")
        rows = [e for e in rows if event_day(e) == target]
    if args.from_date:
        lo = parse_day(args.from_date, "--from")
        rows = [e for e in rows if event_day(e) and event_day(e) >= lo]
    if args.to_date:
        hi = parse_day(args.to_date, "--to")
        rows = [e for e in rows if event_day(e) and event_day(e) <= hi]
    if args.status:
        rows = [e for e in rows if e.get("status") == args.status]
    if args.category:
        wanted_category = parse_category(args.category, "--category")
        rows = [e for e in rows if norm_category(e.get("category")) == wanted_category]
    if args.tag:
        wanted = {t.strip() for t in args.tag.split(",") if t.strip()}
        rows = [e for e in rows if wanted & set(e.get("tags", []))]
    if args.priority:
        wanted = {p.strip().upper() for p in args.priority.split(",") if p.strip()}
        bad = wanted - PRIORITY_SET
        if bad:
            fail("--priority 只接受 P0/P1/P2，收到: " + ", ".join(sorted(bad)))
        rows = [e for e in rows if norm_priority(e.get("priority")) in wanted]
    if args.due is not None:
        today = dt.date.today()
        kept = []
        for e in rows:
            if e.get("status") in CLOSED_STATUSES or not e.get("deadline"):
                continue
            try:
                delta = (dt.date.fromisoformat(e["deadline"]) - today).days
            except (ValueError, TypeError):
                continue
            if delta <= args.due:  # 负数=已逾期，含在结果中
                kept.append(e)
        rows = kept
    rows.sort(key=lambda e: (e.get("deadline", "9999") or "9999", e.get("when", "")))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    if not rows:
        print("无匹配事件")
        return
    for e in rows:
        dl = (" | 截止 " + e["deadline"]) if e.get("deadline") else ""
        tags = (" | #" + " #".join(e.get("tags", []))) if e.get("tags") else ""
        prog = (" | 进度 " + format_progress(e.get("progress"))) if e.get("progress") is not None else ""
        print("%s [%s] %s %s %s — %s ( %s )%s%s%s" % (
            e["id"], e.get("when", "?"), norm_category(e.get("category")),
            norm_priority(e.get("priority")),
            e.get("event", ""), e.get("what", ""), e.get("status", "?"), dl, prog, tags))


def format_progress(value):
    return "" if value is None or value == "" else "%d%%" % int(value)


def open_sort_key(e):
    dl = e.get("deadline") or "9999"
    pr = norm_priority(e.get("priority"))
    return (dl, {"P0": 0, "P1": 1, "P2": 2}.get(pr, 9), e.get("when", ""), e.get("id", ""))


def print_open_line(e):
    extra = []
    progress = format_progress(e.get("progress"))
    if progress:
        extra.append("进度 " + progress)
    if e.get("next_action"):
        extra.append("下一步 " + e["next_action"])
    if e.get("blocker"):
        extra.append("卡点 " + e["blocker"])
    if e.get("waiting_on"):
        extra.append("等待 " + e["waiting_on"])
    dl = (" | 截止 " + e["deadline"]) if e.get("deadline") else ""
    tail = (" | " + " | ".join(extra)) if extra else ""
    print("%s [%s] %s %s %s — %s ( %s )%s%s" % (
        e["id"], e.get("when", "?"), norm_category(e.get("category")),
        norm_priority(e.get("priority")), e.get("event", ""), e.get("what", ""),
        e.get("status", "?"), dl, tail))


def cmd_show(args):
    vault = resolve_vault(args.vault)
    versions = [e for e in load_events(vault) if e.get("id") == args.id]
    if not versions:
        fail("未找到事件 id: %s" % args.id)
    current = versions[-1]
    if args.json:
        print(json.dumps(versions, ensure_ascii=False, indent=2))
        return
    print("事件: %s" % current.get("event", ""))
    fields = (
        ("id", "id"), ("when", "when"), ("deadline", "deadline"),
        ("status", "status"), ("progress", "progress"), ("priority", "priority"),
        ("category", "category"), ("next_action", "next_action"),
        ("blocker", "blocker"), ("waiting_on", "waiting_on"),
        ("outcome", "outcome"), ("what", "what"), ("tags", "tags"),
        ("sport_type", "sport_type"), ("duration_min", "duration_min"),
        ("distance_km", "distance_km"), ("intensity", "intensity"),
        ("calories", "calories"), ("note", "note"), ("done_at", "done_at"),
    )
    for label, key in fields:
        value = current.get(key)
        if key == "progress" and value is not None:
            value = "%d%%" % value
        if key == "tags" and value:
            value = ", ".join(value)
        if value not in (None, ""):
            print("  %s: %s" % (label, value))
    print("")
    print("时间线:")
    for i, e in enumerate(versions, 1):
        print("  %d. [%s] %s %s" % (i, e.get("ts", "?"), e.get("status", "?"),
                                   e.get("what", "")))
        details = []
        progress = format_progress(e.get("progress"))
        if progress:
            details.append("progress=" + progress)
        for label, key in (("next", "next_action"), ("blocker", "blocker"),
                           ("waiting_on", "waiting_on"), ("outcome", "outcome")):
            if e.get(key):
                details.append("%s=%s" % (label, e[key]))
        if details:
            print("     " + " | ".join(details))


def cmd_open(args):
    vault = resolve_vault(args.vault)
    rows = [e for e in latest_events(load_events(vault))
            if e.get("status") not in CLOSED_STATUSES]
    rows.sort(key=open_sort_key)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    if not rows:
        print("没有未完成事项")
        return
    for e in rows:
        print_open_line(e)


def cmd_stale(args):
    vault = resolve_vault(args.vault)
    days = args.days if args.days is not None else 7
    if days < 0:
        fail("stale 天数不能为负数")
    now = dt.datetime.now().astimezone()
    rows = []
    for e in latest_events(load_events(vault)):
        if e.get("status") in CLOSED_STATUSES:
            continue
        try:
            last = dt.datetime.fromisoformat(e.get("ts", ""))
            if last.tzinfo is None:
                last = last.replace(tzinfo=now.tzinfo)
        except (ValueError, TypeError):
            continue
        age = (now - last).total_seconds() / 86400.0
        if age >= days:
            rows.append((e, age))
    rows.sort(key=lambda item: item[1], reverse=True)
    if args.json:
        print(json.dumps([e for e, _ in rows], ensure_ascii=False, indent=2))
        return
    if not rows:
        print("没有超过 %d 天未更新的未完成事项" % days)
        return
    for e, age in rows:
        print("%s 已 %d 天未更新 | %s" % (e.get("id", "?"), int(age), e.get("event", "")))


def write_review(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        bak = path.with_suffix(path.suffix + ".bak")
        bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(str(tmp), str(path))
    return path


def stat_lines(rows, today=None):
    today = today or dt.date.today()
    by_status = {}
    by_category = {}
    by_tag = {}
    done_with_dl = 0   # 有截止日的已完成任务
    on_time = 0        # 其中按时完成
    durations = []     # 完成耗时（天）
    overdue_open = 0   # 未完成且已逾期
    soon_open = 0      # 未完成且 7 天内到期
    prio_total = {p: 0 for p in ("P0", "P1", "P2")}
    prio_open = {p: 0 for p in ("P0", "P1", "P2")}
    prio_overdue = {p: 0 for p in ("P0", "P1", "P2")}
    for e in rows:
        st = e.get("status", "?")
        pr = norm_priority(e.get("priority"))
        prio_total[pr] += 1
        if st not in CLOSED_STATUSES:
            prio_open[pr] += 1
        by_status[st] = by_status.get(st, 0) + 1
        category = norm_category(e.get("category"))
        by_category[category] = by_category.get(category, 0) + 1
        for t in e.get("tags", []):
            by_tag[t] = by_tag.get(t, 0) + 1

        dl = e.get("deadline", "")
        if st == "done":
            done_at = e.get("done_at", "")
            if done_at:
                try:
                    dd = dt.date.fromisoformat(done_at[:10])
                    when = event_day(e)
                    if when:
                        durations.append((dd - when).days)
                except (ValueError, TypeError):
                    pass
            if dl and done_at:
                done_with_dl += 1
                try:
                    if dt.date.fromisoformat(done_at[:10]) <= dt.date.fromisoformat(dl):
                        on_time += 1
                except (ValueError, TypeError):
                    pass
        elif st not in CLOSED_STATUSES and dl:
            try:
                delta = (dt.date.fromisoformat(dl) - today).days
                if delta < 0:
                    overdue_open += 1
                    prio_overdue[pr] += 1
                elif delta <= 7:
                    soon_open += 1
            except (ValueError, TypeError):
                pass

    out = ["## 统计", ""]
    out.append("- 事件总数: %d" % len(rows))
    out.append("- 状态分布: " + ("、".join("%s %d" % (k, v) for k, v in sorted(by_status.items())) or "无"))
    out.append("- 一级分类: " + ("、".join(
        "%s %d" % (c, by_category[c]) for c in CATEGORY_ORDER if c in by_category) or "无"))
    out.append("- 标签分类: " + ("、".join("%s %d" % (k, v) for k, v in sorted(by_tag.items())) or "无"))
    if done_with_dl:
        out.append("- 按时完成率: %d/%d（%.0f%%）" % (on_time, done_with_dl, 100.0 * on_time / done_with_dl))
    else:
        out.append("- 按时完成率: 无数据（已完成任务需带截止日与完成时间）")
    if durations:
        out.append("- 平均完成耗时: %.1f 天（样本 %d）" % (sum(durations) / len(durations), len(durations)))
    out.append("- 未完成逾期: %d 项 | 7 天内到期: %d 项" % (overdue_open, soon_open))
    out.append("- 优先级分布: " + "、".join(
        "%s %d 条（未完成 %d）" % (p, prio_total[p], prio_open[p])
        for p in ("P0", "P1", "P2")))
    out.append("- P0 未完成逾期: %d 项" % prio_overdue["P0"])
    return "\n".join(out)


def detail_lines(rows):
    out = ["## 事件明细", ""]
    if not rows:
        out.append("本期无事件记录。")
        return "\n".join(out)
    for e in rows:
        dl = ("；截止 " + e["deadline"]) if e.get("deadline") else ""
        tags = ("；#" + " #".join(e.get("tags", []))) if e.get("tags") else ""
        out.append("- [%s][%s] %s [%s] **%s**：%s%s%s" % (
            e.get("when", "?"), e.get("status", "?"), norm_priority(e.get("priority")),
            norm_category(e.get("category")),
            e.get("event", ""), e.get("what", ""), dl, tags))
        progress = format_progress(e.get("progress"))
        if progress:
            out.append("  - 进度: " + progress)
        for label, key in (("下一步", "next_action"), ("卡点", "blocker"),
                           ("等待", "waiting_on"), ("结果", "outcome")):
            if e.get(key):
                out.append("  - %s: %s" % (label, e[key]))
        sport = sport_summary(e)
        if sport:
            out.append("  - 运动: " + sport)
        if e.get("note"):
            out.append("  - 备注: " + e["note"])
    return "\n".join(out)


def due_lines(rows, today=None):
    """逾期与临期事项明细，供我归纳时直接引用，不再肉眼扫描。"""
    today = today or dt.date.today()
    out = ["## 逾期与临期", ""]
    overdue, soon = [], []
    for e in rows:
        if e.get("status") in CLOSED_STATUSES:
            continue
        dl = e.get("deadline", "")
        if not dl:
            continue
        try:
            delta = (dt.date.fromisoformat(dl) - today).days
        except (ValueError, TypeError):
            continue
        if delta < 0:
            overdue.append((e, -delta))
        elif delta <= 7:
            soon.append((e, delta))
    if not overdue and not soon:
        out.append("本期无逾期或 7 天内到期事项。")
        return "\n".join(out)
    if overdue:
        out.append("### 已逾期")
        for e, days in sorted(overdue, key=lambda x: -x[1]):
            out.append("- 逾期 %d 天 · [%s] %s **%s**（截止 %s）" % (
                days, e.get("status", "?"), norm_priority(e.get("priority")),
                e.get("event", ""), e["deadline"]))
        out.append("")
    if soon:
        out.append("### 7 天内到期")
        for e, days in sorted(soon, key=lambda x: x[1]):
            label = "今天截止" if days == 0 else "%d 天后" % days
            out.append("- %s · [%s] %s **%s**（截止 %s）" % (
                label, e.get("status", "?"), norm_priority(e.get("priority")),
                e.get("event", ""), e["deadline"]))
    return "\n".join(out)


def build_review(title, basis_line, rows, today=None):
    today = today or dt.date.today()
    return "\n".join([
        "# " + title, "",
        "> " + basis_line,
        "> 生成时间: " + dt.datetime.now().astimezone().isoformat(timespec="seconds"), "",
        stat_lines(rows, today), "",
        due_lines(rows, today), "",
        detail_lines(rows), "",
        "## 归纳", "",
        SUMMARY_MARK,
        "（由助手依据上方事件明细填写：按主题聚合进展、参考逾期与临期区块、给出下一步建议；不得虚构未记录的事实）",
    ]) + "\n"


def cmd_weekly(args):
    vault = resolve_vault(args.vault)
    basis = parse_day(args.date, "--date") if args.date else dt.date.today()
    lo, hi = week_range(basis)
    label = iso_week_label(basis)
    rows = [e for e in latest_events(load_events(vault))
            if event_day(e) and lo <= event_day(e) <= hi]
    rows.sort(key=lambda e: (e.get("when", ""), e.get("ts", "")))
    basis_line = "覆盖区间: %s ~ %s" % (lo.isoformat(), hi.isoformat())
    path = write_review(reviews_dir(vault) / (label + ".md"),
                        build_review("周梳理 " + label, basis_line, rows))
    print("已生成周梳理骨架: %s（%d 条事件）" % (path, len(rows)))
    print("下一步: 助手读取该文件，用归纳内容替换 %s" % SUMMARY_MARK)


def cmd_monthly(args):
    vault = resolve_vault(args.vault)
    if args.month:
        try:
            basis = dt.date.fromisoformat(args.month + "-01")
        except ValueError:
            fail("--month 需为 YYYY-MM，收到: %r" % args.month)
    else:
        basis = dt.date.today().replace(day=1)
    label = month_label(basis)
    rows = [e for e in latest_events(load_events(vault))
            if event_day(e) and event_day(e).strftime("%Y-%m") == label]
    rows.sort(key=lambda e: (e.get("when", ""), e.get("ts", "")))
    path = write_review(reviews_dir(vault) / (label + ".md"),
                        build_review("月梳理 " + label, "覆盖区间: " + label, rows))
    print("已生成月梳理骨架: %s（%d 条事件）" % (path, len(rows)))
    print("下一步: 助手读取该文件，用归纳内容替换 %s" % SUMMARY_MARK)


def cmd_web(args):
    vault = resolve_vault(args.vault)
    all_rows = latest_events(load_events(vault))
    media_rows = [e for e in all_rows if is_media_event(e)]
    game_rows = [e for e in all_rows if is_game_event(e)]
    main_rows = [e for e in all_rows if not is_media_event(e) and not is_game_event(e)]
    year = args.year if args.year else dt.date.today().year
    main_current = [e for e in main_rows if event_day(e) and event_day(e).year == year]
    media_current = [e for e in media_rows if event_day(e) and event_day(e).year == year]
    game_current = [e for e in game_rows if event_day(e) and event_day(e).year == year]
    from dashboard import (build_dashboard, build_dashboard_md,
                           build_media_dashboard, build_media_dashboard_md,
                           build_game_dashboard, build_game_dashboard_md)
    out = Path(args.out).expanduser() if args.out else (data_dir(vault) / "dashboard.html")
    if out.suffix.lower() != ".html":
        out = out.with_suffix(".html")
    md_out = out.with_suffix(".md")
    media_out = out.parent / "media.html"
    media_md_out = out.parent / "media.md"
    game_out = out.parent / "games.html"
    game_md_out = out.parent / "games.md"

    for target, content in ((out, build_dashboard(main_rows, year=year)),
                            (md_out, build_dashboard_md(main_current, year=year)),
                            (media_out, build_media_dashboard(media_rows, year=year)),
                            (media_md_out, build_media_dashboard_md(media_current, year=year)),
                            (game_out, build_game_dashboard(game_rows, year=year)),
                            (game_md_out, build_game_dashboard_md(game_current, year=year))):
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(content, encoding="utf-8")
        os.replace(str(tmp), str(target))

    print("已生成 HTML 看板: %s（默认 %d 年，当前 %d 条，共 %d 条可切换）" % (
        out, year, len(main_current), len(main_rows)))
    print("已生成 MD 看板:   %s（%d 年，%d 条）" % (md_out, year, len(main_current)))
    print("已生成媒体 HTML:  %s（%d 年，当前 %d 条，共 %d 条）" % (
        media_out, year, len(media_current), len(media_rows)))
    print("已生成媒体 MD:    %s（%d 年，%d 条）" % (media_md_out, year, len(media_current)))
    print("已生成游戏 HTML:  %s（%d 年，当前 %d 条，共 %d 条）" % (
        game_out, year, len(game_current), len(game_rows)))
    print("已生成游戏 MD:    %s（%d 年，%d 条）" % (game_md_out, year, len(game_current)))
    print("更新数据后重跑本命令刷新六份看板。")


def cmd_backup(args):
    import zipfile
    vault = resolve_vault(args.vault)
    skill_dir = Path(__file__).resolve().parent.parent
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    default_out = Path.home() / ("event-tracker-backup-%s.zip" % stamp)
    out = Path(args.out).expanduser() if args.out else default_out
    out.parent.mkdir(parents=True, exist_ok=True)

    restore_note = (
        "事件追踪 (Event Tracker) 备份包\n"
        "生成时间: %s\n"
        "vault 路径: %s\n\n"
        "恢复步骤:\n"
        "1. 将 skill/ 整个文件夹复制到新电脑的 ~/.dsh/skills/event-tracker/\n"
        "2. 将 data/ 内的全部内容复制到 Obsidian vault 的 日记/DSH/ 目录\n"
        "3. 在 Obsidian 中打开该 vault（技能会自动探测，无需改配置）\n"
        "4. 新电脑需 Python 3.8+，运行 python scripts/event_tracker.py config-check 验证\n\n"
        "注: events.jsonl 为事件流水；reviews/ 为周月报告；dashboard.html 与 dashboard.md 为看板（均可重新生成）。\n"
        % (dt.datetime.now().astimezone().isoformat(timespec="seconds"), vault)
    )

    skill_files = sorted(p for p in skill_dir.rglob("*")
                         if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
    data_root = data_dir(vault)
    data_files = sorted(p for p in data_root.rglob("*") if p.is_file()) if data_root.is_dir() else []

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("RESTORE.txt", restore_note)
        for p in skill_files:
            z.write(p, "skill/" + str(p.relative_to(skill_dir)).replace("\\", "/"))
        for p in data_files:
            z.write(p, "data/" + str(p.relative_to(data_root)).replace("\\", "/"))

    print("已生成备份: %s" % out)
    print("  技能文件: %d 个 | 数据文件: %d 个" % (len(skill_files), len(data_files)))
    print("  包大小: %d bytes" % out.stat().st_size)


def build_parser():
    p = argparse.ArgumentParser(prog="event-tracker", description="事件追踪：记录、查询、周/月梳理")
    p.add_argument("--vault", help="显式指定 vault 路径（默认自动探测）")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("config-check", help="检查 vault 与数据配置").set_defaults(fn=cmd_config_check)

    log = sub.add_parser("log", help="记录一条事件")
    log.add_argument("--event", required=True, help="事件名")
    log.add_argument("--what", required=True, help="做了什么/进展")
    log.add_argument("--when", help="发生日 YYYY-MM-DD，默认今天")
    log.add_argument("--deadline", help="截止日 YYYY-MM-DD")
    log.add_argument("--status", default="doing", help="todo/doing/done/blocked/cancelled")
    log.add_argument("--tag", help="逗号分隔标签")
    log.add_argument("--category", default=FALLBACK_CATEGORY,
                     help="一级分类：工作/副业/学习/生活/健康/娱乐/购物（默认其他）")
    log.add_argument("--priority", default=DEFAULT_PRIORITY,
                     help="重要级别 P0/P1/P2（默认 P2）")
    log.add_argument("--progress", help="进度 0-100；done 未提供时默认 100")
    log.add_argument("--next", "--next-action", dest="next_action", help="下一步动作")
    log.add_argument("--blocker", help="当前卡点")
    log.add_argument("--waiting-on", help="等待对象")
    log.add_argument("--outcome", help="结果/复盘")
    log.add_argument("--sport-type", dest="sport_type", help="运动类型，如 跑步/骑行/游泳/力量训练")
    log.add_argument("--duration", help="运动时长（分钟）")
    log.add_argument("--distance", help="运动距离（公里）")
    log.add_argument("--intensity", help="运动强度 低/中/高")
    log.add_argument("--calories", help="运动消耗（千卡）")
    log.add_argument("--note", default="", help="补充说明")
    log.add_argument("--done-at", help="完成时间 YYYY-MM-DD，默认done时为当前时刻")
    log.set_defaults(fn=cmd_log)

    upd = sub.add_parser("update", help="更新事件进展（追加新版本，保留历史）")
    upd.add_argument("id", help="事件 id，如 E20261123-001")
    upd.add_argument("--status", help="新状态 todo/doing/done/blocked/cancelled")
    upd.add_argument("--what", help="新进展描述")
    upd.add_argument("--when", help="新发生日 YYYY-MM-DD")
    upd.add_argument("--deadline", help="新截止日 YYYY-MM-DD；传空字符串清空")
    upd.add_argument("--tag", help="新标签（逗号分隔）；传空字符串清空")
    upd.add_argument("--category", help="一级分类：工作/副业/学习/生活/健康/娱乐/购物；传空字符串归入其他")
    upd.add_argument("--note", help="新备注；传空字符串清空")
    upd.add_argument("--priority", help="重要级别 P0/P1/P2；传空字符串恢复默认 P2")
    upd.add_argument("--progress", help="进度 0-100；传空字符串清空")
    upd.add_argument("--next", "--next-action", dest="next_action", help="下一步动作；传空字符串清空")
    upd.add_argument("--blocker", help="当前卡点；传空字符串清空")
    upd.add_argument("--waiting-on", help="等待对象；传空字符串清空")
    upd.add_argument("--outcome", help="结果/复盘；传空字符串清空")
    upd.add_argument("--sport-type", dest="sport_type", help="运动类型；传空字符串清空")
    upd.add_argument("--duration", help="运动时长（分钟）；传空字符串清空")
    upd.add_argument("--distance", help="运动距离（公里）；传空字符串清空")
    upd.add_argument("--intensity", help="运动强度 低/中/高；传空字符串清空")
    upd.add_argument("--calories", help="运动消耗（千卡）；传空字符串清空")
    upd.add_argument("--done-at", help="完成时间 YYYY-MM-DD，可修正补记任务的真实完成日")
    upd.set_defaults(fn=cmd_update)

    sp = sub.add_parser("sport", help="记录一次运动")
    sp.add_argument("--type", required=True, help="运动类型，如 跑步/骑行/游泳/力量训练")
    sp.add_argument("--duration", required=True, help="时长（分钟）")
    sp.add_argument("--distance", help="距离（公里，可选）")
    sp.add_argument("--intensity", help="强度 低/中/高（可选）")
    sp.add_argument("--calories", help="消耗热量（千卡，可选）")
    sp.add_argument("--date", help="日期 YYYY-MM-DD，默认今天")
    sp.add_argument("--note", default="", help="备注")
    sp.set_defaults(fn=cmd_sport)

    diary = sub.add_parser("diary", help="写日记（独立 Markdown 文件，不写入 events.jsonl）")
    diary_sub = diary.add_subparsers(dest="diary_cmd", required=True)

    dadd = diary_sub.add_parser("add", help="追加日记")
    dadd.add_argument("--date", help="日期 YYYY-MM-DD，默认今天")
    dadd.add_argument("--content", required=True, help="日记正文")
    dadd.add_argument("--mood", help="心情 1-10")
    dadd.add_argument("--energy", help="精力 1-10")
    dadd.add_argument("--mood-emoji", dest="mood_emoji", help="心情 emoji，原样写入 frontmatter 的 mood_emoji")
    dadd.add_argument("--tag", help="逗号分隔标签")
    dadd.add_argument("--event-id", dest="event_id", help="逗号分隔关联事件 ID")
    dadd.set_defaults(fn=cmd_diary_add)

    dshow = diary_sub.add_parser("show", help="查看某天日记")
    dshow.add_argument("--date", help="日期 YYYY-MM-DD，默认今天")
    dshow.set_defaults(fn=cmd_diary_show)

    dlist = diary_sub.add_parser("list", help="列出日记")
    dlist.add_argument("--from", dest="from_date", help="起始日期 YYYY-MM-DD")
    dlist.add_argument("--to", dest="to_date", help="结束日期 YYYY-MM-DD")
    dlist.set_defaults(fn=cmd_diary_list)

    dsearch = diary_sub.add_parser("search", help="搜索日记正文")
    dsearch.add_argument("query", help="搜索词")
    dsearch.set_defaults(fn=cmd_diary_search)

    day = sub.add_parser("day", help="查看某天日记和事件汇总")
    day.add_argument("--date", help="日期 YYYY-MM-DD，默认今天")
    day.set_defaults(fn=cmd_day)

    lst = sub.add_parser("list", help="查询事件")
    lst.add_argument("--date", help="精确日期")
    lst.add_argument("--from", dest="from_date", help="起始日期")
    lst.add_argument("--to", dest="to_date", help="结束日期")
    lst.add_argument("--status", help="按状态筛选")
    lst.add_argument("--category", help="按一级分类筛选")
    lst.add_argument("--tag", help="按标签筛选（逗号分隔）")
    lst.add_argument("--priority", help="按重要级别筛选（逗号分隔 P0/P1/P2）")
    lst.add_argument("--due", type=int, metavar="N", help="N 天内到期或已逾期的未完成任务")
    lst.add_argument("--json", action="store_true", help="JSON 输出")
    lst.set_defaults(fn=cmd_list)

    show = sub.add_parser("show", help="查看单个事件的当前状态和完整时间线")
    show.add_argument("id", help="事件 id")
    show.add_argument("--json", action="store_true", help="JSON 输出全部版本")
    show.set_defaults(fn=cmd_show)

    op = sub.add_parser("open", help="列出全部未完成事项")
    op.add_argument("--json", action="store_true", help="JSON 输出")
    op.set_defaults(fn=cmd_open)

    st = sub.add_parser("stale", help="列出长期未更新的未完成事项")
    st.add_argument("days", nargs="?", type=int, default=7, help="超过多少天未更新，默认 7")
    st.add_argument("--json", action="store_true", help="JSON 输出")
    st.set_defaults(fn=cmd_stale)

    wk = sub.add_parser("weekly", help="生成周梳理骨架")
    wk.add_argument("--date", help="基准日期，默认今天")
    wk.set_defaults(fn=cmd_weekly)

    mo = sub.add_parser("monthly", help="生成月梳理骨架")
    mo.add_argument("--month", help="YYYY-MM，默认当月")
    mo.set_defaults(fn=cmd_monthly)

    web = sub.add_parser("web", help="生成静态 HTML 看板")
    web.add_argument("--out", help="输出路径，默认 <vault>/日记/DSH/dashboard.html")
    web.add_argument("--year", type=int, help="默认选中的年份（默认当年）")
    web.set_defaults(fn=cmd_web)

    bk = sub.add_parser("backup", help="打包技能与数据为 zip 备份")
    bk.add_argument("--out", help="输出 zip 路径，默认 ~/event-tracker-backup-<时间戳>.zip")
    bk.set_defaults(fn=cmd_backup)

    return p


def main():
    args = build_parser().parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
