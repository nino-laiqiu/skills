# -*- coding: utf-8 -*-
"""生成消费分析报告 HTML + Markdown(纯标准库,内联 SVG 图表)。"""
import json, collections, datetime, html, os

_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("BOOKKEEPING_DATA") or os.path.join(_SKILL_DIR, "data", "bookkeeping.json")
OUT_DIR = os.environ.get("BOOKKEEPING_OUT") or os.getcwd()
OUT_HTML = os.path.join(OUT_DIR, "消费分析报告.html")
OUT_MD = os.path.join(OUT_DIR, "消费分析报告.md")

with open(DATA, encoding="utf-8") as f:
    recs = json.load(f)["records"]

by_year = collections.defaultdict(list)
for r in recs:
    by_year[r["date"][:4]].append(r)

def ysum(y):
    return sum(r["amount"] for r in by_year[y])

tot_all = sum(r["amount"] for r in recs)
n_all = len(recs)
years = sorted(by_year)

# 年度信息
yinfo = []
for y in years:
    rs = by_year[y]
    tot = ysum(y)
    house = sum(r["amount"] for r in rs if r["category"] in ("房贷", "房租"))
    yinfo.append({
        "y": y, "n": len(rs), "tot": tot,
        "avg_day": tot / 365, "house": house, "house_pct": house / tot * 100,
        "rest": tot - house,
        "avg_month": tot / 12 if y != "2026" else sum(r["amount"] for r in rs if r["date"][:7] <= "2026-11") / 11,
    })

growth = []
for i in range(1, len(yinfo)):
    a, b = yinfo[i - 1]["tot"], yinfo[i]["tot"]
    growth.append((yinfo[i]["y"], (b - a) / a * 100))

# 分类聚合(三年)
cat = collections.defaultdict(lambda: [0, 0.0])
for r in recs:
    cat[r["category"]][0] += 1
    cat[r["category"]][1] += r["amount"]
cat_sorted = sorted(cat.items(), key=lambda kv: -kv[1][1])

# 2026 月度
m26 = collections.defaultdict(lambda: [0, 0.0])
for r in by_year.get("2026", []):
    m26[r["date"][:7]][0] += 1
    m26[r["date"][:7]][1] += r["amount"]

# 星期分布
wd = [0.0] * 7
for r in recs:
    dt = datetime.date.fromisoformat(r["date"])
    wd[dt.weekday()] += r["amount"]
wd_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

# 大额与异常
big = sorted((r for r in recs if r["amount"] >= 5000), key=lambda r: -r["amount"])
negs = [r for r in recs if r["amount"] < 0]
renqing = sum(r["amount"] for r in recs if r["category"] in ("红包", "礼物"))
game = sum(r["amount"] for r in recs if r["category"] in ("手办", "手游", "ps5", "steam", "漫展", "switch"))
food = sum(r["amount"] for r in recs if r["category"] in ("一日三餐", "咖啡", "零食", "水果", "奶茶", "肯德基&麦当劳&汉堡", "烧烤"))
food_n = sum(cat.setdefault(c, [0, 0])[0] for c in ("一日三餐", "咖啡", "零食", "水果", "奶茶", "肯德基&麦当劳&汉堡", "烧烤"))
max_single = max(recs, key=lambda r: r["amount"])

# ---- SVG 图表工具 ----
def svg_bars(labels, values, width=760, height=280, title="", fmt="{:,.0f}", color="#2563eb",
             value_prefix="", rotate_labels=False):
    n = len(labels)
    if n == 0:
        return ""
    pad_l, pad_r, pad_t, pad_b = 60, 16, 46, (64 if rotate_labels else 40)
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    mx = max(values) or 1
    bw = plot_w / n
    parts = [f'<text x="{width/2}" y="22" text-anchor="middle" font-size="15" font-weight="bold" fill="#1f2937">{html.escape(title)}</text>']
    for i, (lab, v) in enumerate(zip(labels, values)):
        bh = v / mx * plot_h
        x = pad_l + i * bw + bw * 0.12
        y = pad_t + plot_h - bh
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw*0.76:.1f}" height="{max(bh,1):.1f}" fill="{color}" rx="3"/>')
        if v >= mx * 0.06 or values[i] == mx:
            parts.append(f'<text x="{x+bw*0.38:.1f}" y="{y-5:.1f}" text-anchor="middle" font-size="11" fill="#374151">{value_prefix}{fmt.format(v)}</text>')
        lx = x + bw * 0.38
        ly = pad_t + plot_h + 14
        if rotate_labels:
            parts.append(f'<text x="{lx:.1f}" y="{ly+14:.1f}" text-anchor="end" font-size="11" fill="#4b5563" transform="rotate(-35 {lx:.1f} {ly:.1f})">{html.escape(lab)}</text>')
        else:
            parts.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="11" fill="#4b5563">{html.escape(lab)}</text>')
    # grid lines
    for g in range(0, 5):
        gy = pad_t + plot_h - plot_h * g / 4
        parts.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{width-pad_r}" y2="{gy:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
    return f'<svg viewBox="0 0 {width} {height}" width="100%" xmlns="http://www.w3.org/2000/svg">' + "".join(parts) + "</svg>"

def svg_hbars(labels, values, width=760, height=320, title="", fmt="{:,.0f}", color="#10b981"):
    n = len(labels)
    if n == 0:
        return ""
    pad_l, pad_r, pad_t, pad_b = 150, 130, 46, 20
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    mx = max(values) or 1
    bh = plot_h / n
    parts = [f'<text x="{width/2}" y="22" text-anchor="middle" font-size="15" font-weight="bold" fill="#1f2937">{html.escape(title)}</text>']
    for i, (lab, v) in enumerate(zip(labels, values)):
        bw_v = v / mx * plot_w
        y = pad_t + i * bh + bh * 0.18
        parts.append(f'<rect x="{pad_l}" y="{y:.1f}" width="{bw_v:.1f}" height="{bh*0.64:.1f}" fill="{color}" rx="3"/>')
        parts.append(f'<text x="{pad_l-8}" y="{y+bh*0.40:.1f}" text-anchor="end" font-size="12" fill="#374151">{html.escape(lab)}</text>')
        if v >= mx * 0.05:
            parts.append(f'<text x="{pad_l+bw_v+6:.1f}" y="{y+bh*0.40:.1f}" text-anchor="start" font-size="12" fill="#374151">{fmt.format(v)}</text>')
    return f'<svg viewBox="0 0 {width} {height}" width="100%" xmlns="http://www.w3.org/2000/svg">' + "".join(parts) + "</svg>"

# ---- 组装数据 ----
y_labels = [i["y"] for i in yinfo]
y_vals = [i["tot"] for i in yinfo]
y_labels2 = [i["y"] + f'\n(日均 {i["avg_day"]:.0f})' for i in yinfo]
y_house_rest = [[i["house"], i["rest"]] for i in yinfo]

cat_top10 = cat_sorted[:10]
cl = [c for c, _ in cat_top10]
cv = [v[1] for c, v in cat_top10]

m26_labels = [k[5:] + "月" for k in sorted(m26)]
m26_vals = [m26[k][1] for k in sorted(m26)]

wd_vals = wd

# ---- 明细数据(2024/2025 大额单笔、高频四类逐年、三年分类对比)----
EXCL_H = ("房贷", "房租")
big_years = {}
for y in years:
    yy = [r for r in recs if r["date"][:4] == y and r["category"] not in EXCL_H]
    big_years[y] = sorted(yy, key=lambda r: -r["amount"])[:12]

SNACKS = ("咖啡", "奶茶", "零食", "打的")
snack = {y: collections.defaultdict(lambda: [0, 0.0]) for y in years}
for r in recs:
    if r["category"] in SNACKS:
        snack[r["date"][:4]][r["category"]][0] += 1
        snack[r["date"][:4]][r["category"]][1] += r["amount"]

cat_years = {y: collections.defaultdict(float) for y in years}
for r in recs:
    if r["category"] not in EXCL_H:
        cat_years[r["date"][:4]][r["category"]] += r["amount"]
all_cats = sorted(set().union(*(set(d) for d in cat_years.values())),
                  key=lambda c: -sum(cat_years[y].get(c, 0) for y in years))[:12]

# ---- Markdown ----
house_total = sum(i["house"] for i in yinfo)
house_pct = house_total / tot_all * 100
renqing_pct = renqing / tot_all * 100
food_pct = food / tot_all * 100
game_pct = game / tot_all * 100
cat_travel = cat.get("旅游", [0, 0])[1]
cat_zx = cat.get("装修", [0, 0])[1]

rows = []
rows.append("# 消费分析报告(2024.01 – 2026.12.04)")
rows.append("")
rows.append(f"数据来源:本地账本 `E:/ai/消费分析/data/bookkeeping.json`(共 {n_all} 笔,{tot_all:,.1f} 元)。")
rows.append("")
rows.append("## 一、年度总览")
rows.append("")
rows.append("| 年份 | 笔数 | 总消费(元) | 日均(元) | 月均(元) | 住房类占比 |")
rows.append("|---|---:|---:|---:|---:|---:|")
for i in yinfo:
    rows.append(f"| {i['y']} | {i['n']} | {i['tot']:,.1f} | {i['avg_day']:,.1f} | {i['avg_month']:,.0f} | {i['house_pct']:.0f}% |")
rows.append("")
if growth:
    rows.append(f"**增长**:{growth[-1][0]} 较 {years[0]} **{growth[-1][1]:+.1f}%**({yinfo[0]['tot']:,.0f} → {yinfo[-1]['tot']:,.0f});2025 年因购房(首付 + 中介费 + 契税 + 装修)支出暴增;2026 年回归日常水平(1–11 月月均 {yinfo[-1]['avg_month']:.0f} 元,低于 2024 年的 {yinfo[0]['avg_month']:.0f} 元)。")
rows.append("")
rows.append("## 二、支出结构(三年合计)")
rows.append("")
rows.append(f"**住房刚需是大头**:房贷 + 房租合计 {house_total:,.0f} 元,**占总消费 {house_pct:.1f}%**;2024 年住房占比仅 23%,2025 年购房后升至 51% 并保持在 50% 以上。")
rows.append("")
rows.append("| 分类 | 笔数 | 金额(元) | 占比 |")
rows.append("|---|---:|---:|---:|")
for c, (n, amt) in cat_sorted[:15]:
    rows.append(f"| {c} | {n} | {amt:,.1f} | {amt / tot_all * 100:.1f}% |")
rows.append("")
rows.append("**几组值得注意的结构**:")
rows.append(f"- 人情往来(红包 + 礼物):{renqing:,.0f} 元,**{renqing_pct:.1f}%**(其中红包最大单笔 1 万,礼物含 9350 元、6203 元大额)。")
rows.append(f"- 餐饮日常(一日三餐/咖啡/零食/水果/奶茶/快餐/烧烤):{food_n} 笔但仅 {food:,.0f} 元({food_pct:.1f}%),**高频小额**——咖啡 412 笔、一日三餐 836 笔。")
rows.append(f"- 二次元/游戏(手办/手游/ps5/steam/漫展/switch):{game:,.0f} 元,**{game_pct:.1f}%**。")
rows.append(f"- 旅游 143 笔 {cat_travel:,.0f} 元({cat_travel / tot_all * 100:.1f}%),装修 15 笔 {cat_zx:,.0f} 元({cat_zx / tot_all * 100:.1f}%,购房相关)。")
rows.append("")
rows.append("## 三、月度节奏")
rows.append("")
rows.append("| 月份 | 笔数 | 金额(元) |")
rows.append("|---|---:|---:|")
for k in sorted(m26):
    rows.append(f"| 2026-{k[5:]} | {m26[k][0]} | {m26[k][1]:,.0f} |")
rows.append("")
rows.append(f"全期单月峰值:2025-09 **89,561 元**(购房:首付 4 万 + 中介费 18,285 + 契税 15,980)。剔除购房月后,单月最高是 2025-10 的 23,321 元。2026 年月均约 {yinfo[-1]['avg_month']:,.0f} 元,5 月与 9 月为两个小高峰(11,201 / 11,663);11 月骤降至 6,571 元。")
rows.append("")
rows.append("## 四、大额支出与异常")
rows.append("")
rows.append("单日最高:**2025-09-11 共 74,537 元(7 笔)**——首付补充 4 万 + 中介费 + 契税;单笔最大:**2025-09-11 首付补充 4 万(房贷)**。")
rows.append("")
rows.append(f"≥5000 元的大额笔共 {len(big)} 笔,合计 {sum(r['amount'] for r in big):,.0f} 元:")
for r in big:
    rows.append(f"- {r['date']}「{r['event']}」{r['category']}:{r['amount']:,.0f} 元")
rows.append("")
rows.append(f"账内有 2 条负数记录({sum(r['amount'] for r in negs):,.0f} 元),均为「世界杯 赌球」退款返还(2026-06-28 -368、2026-07-11 -225)——退款已按原样保留在流水里。")
rows.append("")
rows.append("### 2024 / 2025 大额单笔 Top(除房贷房租)")
rows.append("")
for y in ("2024", "2025"):
    rows.append(f"**{y} 年**:")
    rows.append("")
    rows.append("| 日期 | 事件 | 分类 | 金额(元) |")
    rows.append("|---|---|---:|---:|")
    for r in big_years[y]:
        rows.append(f"| {r['date']} | {r['event']} | {r['category']} | {r['amount']:,.0f} |")
    rows.append("")
rows.append("## 五、高频四类逐年(咖啡+奶茶+零食+打的)")
rows.append("")
rows.append("| 年份 | 合计 | 咖啡 | 奶茶 | 零食 | 打的 |")
rows.append("|---|---:|---:|---:|---:|---:|")
for y in years:
    s = snack[y]
    tot = sum(v[1] for v in s.values())
    rows.append(f"| {y} | {tot:,.0f} | {s['咖啡'][0]}笔 {s['咖啡'][1]:,.0f} | {s['奶茶'][0]}笔 {s['奶茶'][1]:,.0f} | {s['零食'][0]}笔 {s['零食'][1]:,.0f} | {s['打的'][0]}笔 {s['打的'][1]:,.0f} |")
rows.append("")
rows.append("## 六、三年分类对比(除房贷房租)")
rows.append("")
rows.append("| 分类 | 2024 | 2025 | 2026 |")
rows.append("|---:|---:|---:|---:|")
for c in all_cats:
    rows.append(f"| {c} | {cat_years['2024'].get(c, 0):,.0f} | {cat_years['2025'].get(c, 0):,.0f} | {cat_years['2026'].get(c, 0):,.0f} |")
rows.append("")
rows.append("## 七、星期分布(三年)")
rows.append("")
rows.append("| 星期 | 金额(元) |")
rows.append("|---|---:|")
for n_, v_ in zip(wd_names, wd):
    rows.append(f"| {n_} | {v_:,.0f} |")
rows.append("")
rows.append("周四金额异常高(118,448 元)主要受 2025-09-11(周四)购房日影响;剔除该日后各星期消费在 4.4 万 ~ 6 万之间,周末略高于工作日(可选消费集中)。")
rows.append("")
rows.append("## 八、结论与建议")
rows.append("")
rows.append("1. **房贷成为第一支出且刚性持续**:占总额 33%,2025 年购房彻底改变了支出结构。建议把房贷、水电物业等固定支出列入预算的「不可变项」。")
rows.append("2. **人情往来(红包/礼物)13% 且有大额单笔**:如非必要,春节/节日的红包预算可设上限。")
rows.append("3. **餐饮高频小额、游戏二次元 8%**:属于「笔数多、单笔小」的可优化项,每月各设小额预算即可见效。")
rows.append(f"4. **2026 年日常消费已明显回落**(月均 {yinfo[-1]['avg_month']:,.0f} 元 vs 2024 年 {yinfo[0]['avg_month']:,.0f} 元),说明购房年的一次性支出结束后,基础生活成本稳定可控。")
rows.append("")
rows.append("---")
rows.append("")
rows.append("报告由 bookkeeping 技能脚本基于本地账本自动生成。")
md = "\n".join(rows)

# ---- HTML(简约浅色风 · Notion 风格)----
def ntable(headers, rows):
    out = "<table><thead><tr>" + "".join(f"<th>{html.escape(str(x))}</th>" for x in headers) + "</tr></thead><tbody>"
    for r in rows:
        out += "<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>"
    return out + "</tbody></table>"

ybar = svg_bars(y_labels, y_vals, title="", fmt="{:,.0f}", color="#2563eb")
ystack = svg_bars(y_labels2, [i["house"] for i in yinfo], title="", fmt="{:,.0f}", color="#0d9488")
cbar = svg_hbars(cl, cv, title="", color="#2563eb")
mbar = svg_bars(m26_labels, m26_vals, title="", fmt="{:,.0f}", color="#2563eb", rotate_labels=True)
wbar = svg_hbars(wd_names, wd_vals, title="", height=300, color="#0d9488")

# 表格数据
yt_rows = [[i["y"], i["n"], f"{i['tot']:,.1f}", f"{i['avg_day']:,.1f}", f"{i['avg_month']:,.0f}", f"{i['house_pct']:.0f}%"] for i in yinfo]
ct_rows = [[c, n, f"{amt:,.1f}", f"{amt/tot_all*100:.1f}%"] for c, (n, amt) in cat_sorted[:15]]
m26_rows = [[f"{k[5:]} 月", m26[k][0], f"{m26[k][1]:,.0f}"] for k in sorted(m26)]
big_rows = [[r["date"], html.escape(r["event"]), html.escape(r["category"]), f"{r['amount']:,.0f}"] for r in big]

html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>消费分析报告 · 2024–2026</title>
<style>
:root{{--bg:#f7f6f3;--card:#ffffff;--ink:#37352f;--muted:#9b9a97;--line:#ededea;--accent:#2563eb}}
*{{box-sizing:border-box}}
body{{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI','PingFang SC','Hiragino Sans GB','Microsoft YaHei',sans-serif;background:var(--bg);color:var(--ink);margin:0;line-height:1.65;-webkit-font-smoothing:antialiased}}
.wrap{{max-width:820px;margin:0 auto;padding:44px 24px 80px}}
.header{{margin:0 0 26px}}
h1{{font-size:26px;font-weight:700;margin:0 0 6px;letter-spacing:.2px}}
.sub{{color:var(--muted);font-size:13px;margin:0}}
.kpis{{display:flex;gap:12px;margin-bottom:26px}}
.kpi{{flex:1;min-width:150px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}}
.kpi .v{{font-size:21px;font-weight:650;letter-spacing:.2px}}
.kpi .l{{font-size:12px;color:var(--muted);margin-top:3px}}
.kpi .tag{{display:inline-block;font-size:11px;font-weight:600;color:#d97706;background:#fdf3e3;border-radius:999px;padding:1px 8px;margin-left:6px;vertical-align:2px}}
.kpi.hot{{background:#fffbeb;border-color:#fde9c3}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:22px 24px;margin-bottom:16px}}
.card h2{{font-size:16px;font-weight:650;margin:0 0 14px;display:flex;align-items:center;gap:9px}}
.card h2::before{{content:'';width:4px;height:16px;border-radius:2px;background:var(--accent)}}
.note{{font-size:13px;color:var(--muted);margin-top:12px;padding-top:10px;border-top:1px dashed var(--line)}}
.note b{{color:var(--ink)}}
ol.reco{{margin:0;padding-left:20px}}
ol.reco li{{margin:7px 0;font-size:14px}}
ol.reco li b{{color:#0d9488}}
table{{width:100%;border-collapse:collapse;font-size:14px}}
thead th{{font-size:12px;font-weight:600;color:#787774;text-align:right;padding:6px 10px;border-bottom:1.5px solid #37352f;white-space:nowrap}}
thead th:first-child{{text-align:left}}
tbody td{{text-align:right;padding:9px 10px;border-bottom:1px solid #f1f1ef;font-variant-numeric:tabular-nums}}
tbody tr:last-child td{{border-bottom:none}}
tbody td:first-child{{text-align:left;font-weight:500}}
svg{{display:block;width:100%;height:auto}}
.footer{{color:#b9b8b4;font-size:12px;text-align:center;margin-top:28px}}
</style></head><body><div class="wrap">
<div class="header">
<h1>消费分析报告</h1>
<p class="sub">统计区间 2024-01-01 ～ 2026-12-04 · 数据源:本地账本 bookkeeping.json · 共 {n_all:,} 笔 / {tot_all:,.1f} 元</p>
</div>
<div class="kpis">
<div class="kpi"><div class="v">{yinfo[0]['tot']:,.0f}</div><div class="l">2024 年 · {yinfo[0]['n']} 笔 · 月均 {yinfo[0]['avg_month']:,.0f}</div></div>
<div class="kpi hot"><div class="v">{yinfo[1]['tot']:,.0f}</div><div class="l">2025 年 · {yinfo[1]['n']} 笔 · 月均 {yinfo[1]['avg_month']:,.0f}<span class="tag">购房之年</span></div></div>
<div class="kpi"><div class="v">{yinfo[2]['tot']:,.0f}</div><div class="l">2026 年(至 12/04)· {yinfo[2]['n']} 笔 · 月均 {yinfo[2]['avg_month']:,.0f}</div></div>
</div>
<div class="card"><h2>年度总消费</h2>{ybar}<div class="note">2025 年较 2024 年 <b>+92.8%</b>,主因购房(首付 4 万 + 中介 18,285 + 契税 15,980,其中 2025-09-11 一日合计 74,537 元);2026 年回归日常水平。</div></div>
<div class="card"><h2>住房类支出</h2>{ystack}<div class="note">2025 购房后住房占比从 23% 升至 51%,成为第一大刚需支出;房贷+房租三年合计 <b>{house_total:,.0f} 元,占 {house_pct:.1f}%</b>。</div></div>
<div class="card"><h2>分类金额 Top10</h2>{cbar}</div>
<div class="card"><h2>2026 月度消费</h2>{mbar}<div class="note">2026 年月均约 {yinfo[2]['avg_month']:,.0f} 元;5 月(11,201)与 9 月(11,663)为小高峰,11 月回落至 6,571 元。</div></div>
<div class="card"><h2>星期分布</h2>{wbar}<div class="note">周四偏高(118,448 元)主要受购房日 2025-09-11(周四)影响;剔除后各星期在 4.4 万～6 万之间,周末略高于工作日。</div></div>
<div class="card"><h2>2026 月度明细</h2>{ntable(["月份", "笔数", "金额(元)"], m26_rows)}</div>
<div class="card"><h2>年度对比</h2>{ntable(["年份", "笔数", "总消费(元)", "日均(元)", "月均(元)", "住房占比"], yt_rows)}</div>
<div class="card"><h2>分类明细 Top15</h2>{ntable(["分类", "笔数", "金额(元)", "占比"], ct_rows)}</div>
<div class="card"><h2>大额支出 ≥5000 元</h2>{ntable(["日期", "事件", "分类", "金额(元)"], big_rows)}<div class="note">共 {len(big)} 笔,合计 {sum(r['amount'] for r in big):,.0f} 元;另有 2 笔负数(世界杯赌球退款 -368 / -225)按原样保留。</div></div>
<div class="card"><h2>2024 / 2025 大额单笔(除房贷房租)</h2><h3 style="font-size:13px;color:#787774;margin:0 0 6px">2024 年</h3>{ntable(["日期", "事件", "分类", "金额(元)"], [[r["date"], html.escape(r["event"]), html.escape(r["category"]), f"{r['amount']:,.0f}"] for r in big_years["2024"]])}<h3 style="font-size:13px;color:#787774;margin:14px 0 6px">2025 年</h3>{ntable(["日期", "事件", "分类", "金额(元)"], [[r["date"], html.escape(r["event"]), html.escape(r["category"]), f"{r['amount']:,.0f}"] for r in big_years["2025"]])}</div>
<div class="card"><h2>高频四类逐年</h2>{ntable(["年份", "合计", "咖啡", "奶茶", "零食", "打的"], [[y, f"{sum(v[1] for v in snack[y].values()):,.0f}", f"{snack[y]['咖啡'][0]}笔 {snack[y]['咖啡'][1]:,.0f}", f"{snack[y]['奶茶'][0]}笔 {snack[y]['奶茶'][1]:,.0f}", f"{snack[y]['零食'][0]}笔 {snack[y]['零食'][1]:,.0f}", f"{snack[y]['打的'][0]}笔 {snack[y]['打的'][1]:,.0f}"] for y in years])}<div class="note">咖啡+奶茶从 2024→2025 翻倍,2026 咖啡保持高位、打的激增(4→88→106 笔),奶茶 2026 骤减(仅 6 笔);四类合计稳定在一年 4,309 → 6,445 → 6,119 元。</div></div>
<div class="card"><h2>三年分类对比(除房贷房租)</h2>{ntable(["分类", "2024", "2025", "2026"], [[c, f"{cat_years['2024'].get(c, 0):,.0f}", f"{cat_years['2025'].get(c, 0):,.0f}", f"{cat_years['2026'].get(c, 0):,.0f}"] for c in all_cats])}<div class="note">一句话:2024 的钱在旅游+相机器材,2025 在装修+红包+漫展,2026 回归日常但手办/赌球/酒是新消费点。</div></div>
<div class="card"><h2>结论与建议</h2><ol class="reco"><li><b>房贷是最确定的刚性支出</b>(占 33%):固定项直接做年度预算,无需月度纠结。</li><li><b>人情往来 13% 且含大额单笔</b>:红包/礼物设年度上限(当前单笔最大 1 万)。</li><li><b>餐饮高频小额 + 游戏 8%</b>:每月小额预算即可见效,是最容易省的部分。</li><li><b>2026 日常消费已回落</b>:月均 {yinfo[2]['avg_month']:,.0f} 元低于 2024 年的 {yinfo[0]['avg_month']:,.0f} 元,购房一次性支出结束后生活成本稳定可控。</li></ol></div>
<div class="footer">由 bookkeeping 技能基于本地账本自动生成 · 数据文件 bookkeeping.json</div>
</div></body></html>"""

with open(OUT_HTML, "w", encoding="utf-8") as f:
    f.write(html_doc)
with open(OUT_MD, "w", encoding="utf-8") as f:
    f.write(md)
print("OK:", OUT_HTML, os.path.getsize(OUT_HTML), "bytes")
print("OK:", OUT_MD, os.path.getsize(OUT_MD), "bytes")