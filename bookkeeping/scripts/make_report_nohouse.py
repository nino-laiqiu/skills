# -*- coding: utf-8 -*-
"""生成「非住房消费分析」HTML + Markdown:剔除房贷+房租(含一次性置业),只看日常消费端,为结余判断提供参照。"""
import json, collections, datetime, html, os

_SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get("BOOKKEEPING_DATA") or os.path.join(_SKILL_DIR, "data", "bookkeeping.json")
OUT_DIR = os.environ.get("BOOKKEEPING_OUT") or os.getcwd()
OUT_HTML = os.path.join(OUT_DIR, "非住房消费分析.html")
OUT_MD = os.path.join(OUT_DIR, "非住房消费分析.md")

with open(DATA, encoding="utf-8") as f:
    recs = json.load(f)["records"]

EXCL = ("房贷", "房租")
non = [r for r in recs if r["category"] not in EXCL]
excl = [r for r in recs if r["category"] in EXCL]

tot_all = sum(r["amount"] for r in recs)
tot_non = sum(r["amount"] for r in non)
tot_excl = sum(r["amount"] for r in excl)
n_non = len(non)
n_excl = len(excl)

by_year = collections.defaultdict(list)
for r in non:
    by_year[r["date"][:4]].append(r)
years = sorted(by_year)

yinfo = []
for y in years:
    rs = by_year[y]
    tot = sum(r["amount"] for r in rs)
    if y == "2026":
        m11 = sum(r["amount"] for r in rs if r["date"][:7] <= "2026-11")
        avg_month = m11 / 11
        note = "至12/04"
    else:
        avg_month = tot / 12
        note = ""
    yinfo.append({"y": y, "n": len(rs), "tot": tot, "avg_day": tot / 365,
                  "avg_month": avg_month, "note": note})

growth = []
for i in range(1, len(yinfo)):
    a = yinfo[i - 1]["tot"]; b = yinfo[i]["tot"]
    growth.append((yinfo[i]["y"], (b - a) / a * 100))

# 月度序列(剔后)
mon = collections.defaultdict(lambda: [0, 0.0])
for r in non:
    mon[r["date"][:7]][0] += 1
    mon[r["date"][:7]][1] += r["amount"]
mon_keys = sorted(mon)
mon_labels = [k for k in mon_keys]
mon_vals = [mon[k][1] for k in mon_keys]

# 峰值月(剔后,排除 2026-12 半截),按金额构成
peaks = sorted((k for k in mon_keys if k != "2026-12"), key=lambda k: -mon[k][1])[:3]
peak_lines = []
for k in peaks:
    pm = [r for r in non if r["date"][:7] == k]
    c = collections.defaultdict(float)
    for r in pm:
        c[r["category"]] += r["amount"]
    top2 = sorted(c.items(), key=lambda kv: -kv[1])[:2]
    peak_lines.append((k, mon[k][1], mon[k][0], top2))

# 分类聚合
cat = collections.defaultdict(lambda: [0, 0.0])
for r in non:
    cat[r["category"]][0] += 1
    cat[r["category"]][1] += r["amount"]
cat_sorted = sorted(cat.items(), key=lambda kv: -kv[1][1])
cat_top = cat_sorted[:12]

# 房贷月供参考(2026 剔一次性后;2026 无一次性)
m2026 = [r for r in recs if r["category"] == "房贷" and r["date"][:4] == "2026"]
m2026_avg = sum(r["amount"] for r in m2026) / 11
# 可选/必需粗分(总口径提示)
fun = sum(r["amount"] for r in non if r["category"] in
          ("漫展", "手办", "手游", "ps5", "steam", "switch", "电影", "演唱会", "约会", "礼物", "红包"))
fun_pct = fun / tot_non * 100

# ---- SVG 图表工具(与消费分析报告一致) ----
def svg_bars(labels, values, width=760, height=280, title="", fmt="{:,.0f}", color="#2563eb",
             value_prefix="", rotate_labels=False, mark={}):
    n = len(labels)
    if n == 0:
        return ""
    pad_l, pad_r, pad_t, pad_b = 60, 16, 40, (64 if rotate_labels else 40)
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    mx = max(values) or 1
    bw = plot_w / n
    parts = []
    for g in range(0, 5):
        gy = pad_t + plot_h - plot_h * g / 4
        parts.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{width-pad_r}" y2="{gy:.1f}" stroke="#efefed" stroke-width="1"/>')
    for i, (lab, v) in enumerate(zip(labels, values)):
        bh = v / mx * plot_h
        x = pad_l + i * bw + bw * 0.12
        y = pad_t + plot_h - bh
        col = mark.get(lab, color)
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw*0.76:.1f}" height="{max(bh,1):.1f}" fill="{col}" rx="2"/>')
        if v >= mx * 0.06 or values[i] == mx:
            parts.append(f'<text x="{x+bw*0.38:.1f}" y="{y-5:.1f}" text-anchor="middle" font-size="10" fill="#a09e9a">{fmt.format(v)}</text>')
        lx = x + bw * 0.38
        ly = pad_t + plot_h + 14
        lab2 = lab[5:] + ("月" if len(lab) == 7 else lab[2:])
        if rotate_labels:
            parts.append(f'<text x="{lx:.1f}" y="{ly+14:.1f}" text-anchor="end" font-size="10" fill="#9b9a97" transform="rotate(-45 {lx:.1f} {ly:.1f})">{html.escape(lab)}</text>')
        else:
            parts.append(f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="9" fill="#9b9a97">{html.escape(lab)}</text>')
    return f'<svg viewBox="0 0 {width} {height}" width="100%" xmlns="http://www.w3.org/2000/svg">' + "".join(parts) + "</svg>"

def svg_hbars(labels, values, width=760, height=300, fmt="{:,.0f}", color="#2563eb", suffix=""):
    n = len(labels)
    if n == 0:
        return ""
    pad_l, pad_r, pad_t, pad_b = 150, 130, 14, 14
    plot_w, plot_h = width - pad_l - pad_r, height - pad_t - pad_b
    mx = max(values) or 1
    bh = plot_h / n
    parts = []
    for i, (lab, v) in enumerate(zip(labels, values)):
        bw_v = v / mx * plot_w
        y = pad_t + i * bh + bh * 0.16
        parts.append(f'<rect x="{pad_l}" y="{y:.1f}" width="{bw_v:.1f}" height="{bh*0.68:.1f}" fill="{color}" rx="2"/>')
        parts.append(f'<text x="{pad_l-8}" y="{y+bh*0.42:.1f}" text-anchor="end" font-size="12" fill="#37352f">{html.escape(lab)}</text>')
        if v >= mx * 0.05:
            parts.append(f'<text x="{pad_l+bw_v+6:.1f}" y="{y+bh*0.42:.1f}" text-anchor="start" font-size="12" fill="#787774">{fmt.format(v)}</text>')
    return f'<svg viewBox="0 0 {width} {height}" width="100%" xmlns="http://www.w3.org/2000/svg">' + "".join(parts) + "</svg>"

def ntable(headers, rows):
    out = "<table><thead><tr>" + "".join(f"<th>{html.escape(str(x))}</th>" for x in headers) + "</tr></thead><tbody>"
    for r in rows:
        out += "<tr>" + "".join(f"<td>{x}</td>" for x in r) + "</tr>"
    return out + "</tbody></table>"

# ---- 组装 ----
mark = {}
for k in peaks:
    mark[k] = "#d97706"  # 峰值月橙色
for k in ("2025-09",):
    mark[k] = "#0d9488"  # 装修相关月青绿(非前三峰值,单独标注)
ylabels = [i["y"] + ("*" if i["note"] else "") for i in yinfo]
yvals = [i["tot"] for i in yinfo]
cl = [c for c, _ in cat_top]
cv = [v[1] for c, v in cat_top]

ybar = svg_bars(ylabels, yvals, title="")
mbar = svg_bars(mon_labels, mon_vals, title="", rotate_labels=True, mark=mark)
cbar = svg_hbars(cl, cv)

# 峰值月说明(按金额构成)
peak_txt = "；".join(
    f"{k} <b>{mon[k][1]:,.0f} 元</b>({mon[k][0]} 笔,主项 {top2[0][0]} {top2[0][1]:,.0f} 元"
    + (f"、{top2[1][0]} {top2[1][1]:,.0f} 元" if len(top2) > 1 else "") + ")"
    for k, _, _, top2 in peak_lines)

html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>非住房消费分析 · 2024–2026</title>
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
.kpi .tag{{display:inline-block;font-size:11px;font-weight:600;color:#0d9488;background:#e6f7f3;border-radius:999px;padding:1px 8px;margin-left:6px;vertical-align:2px}}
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
<h1>非住房消费分析</h1>
<p class="sub">口径:剔除房贷 + 房租(共 {n_excl} 笔 / {tot_excl:,.0f} 元,含 2025 一次性置业首付/中介/契税)· 剩余 {n_non:,} 笔 / {tot_non:,.0f} 元 · 2024-01 ～ 2026-12-04</p>
</div>
<div class="kpis">
<div class="kpi"><div class="v">{yinfo[0]['tot']:,.0f}</div><div class="l">2024 非住房消费 · {yinfo[0]['n']} 笔 · 月均 {yinfo[0]['avg_month']:,.0f}</div></div>
<div class="kpi"><div class="v">{yinfo[1]['tot']:,.0f}</div><div class="l">2025 非住房消费 · {yinfo[1]['n']} 笔 · 月均 {yinfo[1]['avg_month']:,.0f}</div></div>
<div class="kpi"><div class="v">{yinfo[2]['tot']:,.0f}</div><div class="l">2026 至 12/04 · {yinfo[2]['n']} 笔 · 月均 {yinfo[2]['avg_month']:,.0f}<span class="tag">日常基准</span></div></div>
</div>
<div class="card"><h2>年度总消费(剔房贷房租)</h2>{ybar}<div class="note">2025 相对 2024 {growth[0][1]:+.1f}%(含旅游/装修等一次性);2026 回落到 {yinfo[2]['avg_month']:,.0f} 元/月,是最有参考意义的「日常」水准。</div></div>
<div class="card"><h2>月度消费走势(剔房贷房租)</h2>{mbar}<div class="note">橙柱 = 前三大峰值月:{peak_txt};青绿柱 = 装修相关月(2025-09,装修 6,741 元)。<b>日常基线建议取 2026 年月均 {yinfo[2]['avg_month']:,.0f} 元</b>,把 1.9 万级峰值视为一次性(春节红包/礼物、装修),不纳入日常预算。</div></div>
<div class="card"><h2>分类金额 Top12(剔房贷房租)</h2>{cbar}</div>
<div class="card"><h2>年度明细</h2>{ntable(["年份", "笔数", "总消费(元)", "日均(元)", "月均(元)"],
    [[i["y"], i["n"], f"{i['tot']:,.1f}", f"{i['avg_day']:,.0f}", f"{i['avg_month']:,.0f}"] for i in yinfo])}</div>
<div class="card"><h2>结论:结余空间怎么看</h2><ol class="reco">
<li><b>日常消费端 ≈ {yinfo[2]['avg_month']:,.0f} 元/月</b>(2026 口径,已剔除房贷房租);若再叠加房贷月供参考值 <b>{m2026_avg:,.0f} 元/月</b>,2026 年实际月支出约 <b>{yinfo[2]['avg_month'] + m2026_avg:,.0f} 元</b>。</li>
<li><b>是否结余 = 月收入 − 约 {yinfo[2]['avg_month'] + m2026_avg:,.0f} 元</b>:只要收入稳定高于这条线,就有结余;低于则每月需要从「可选消费」里挤(2026 可选类如游戏/漫展/礼物/旅游合计约 {fun:,.0f} 元/年,即 {fun_pct:.0f}%)。</li>
<li><b>收入端数据缺位</b>:账本只记了支出。如果你告诉我每月到手收入,我可以直接算「月度结余率 + 储蓄建议」;不想透露就按上面这条线自己对照。</li>
</ol></div>
<div class="footer">由 bookkeeping 技能基于本地账本自动生成 · 口径:剔除房贷+房租(含一次性置业)</div>
</div></body></html>"""

md = f"""# 非住房消费分析(2024.01 – 2026.12.04)

口径:剔除**房贷 + 房租**({n_excl} 笔 / {tot_excl:,.0f} 元,含 2025 一次性置业首付/中介/契税,均记在房贷分类下);剩余 **{n_non} 笔 / {tot_non:,.0f} 元**。

## 年度一览
| 年份 | 笔数 | 总消费(元) | 月均(元) |
|---|---:|---:|---:|
""" + "\n".join(f"| {i['y']} | {i['n']} | {i['tot']:,.0f} | {i['avg_month']:,.0f} |" for i in yinfo) + f"""

## 峰值月(剔后)
| 月份 | 金额(元) | 笔数 | 主要构成 |
|---|---:|---:|---|
""" + "\n".join(f"| {k} | {v[1]:,.0f} | {v[0]} | " + ", ".join(f"{c}×{n}" for c, n in top2) + " |" for k, v, top2 in [(k, mon[k], top2) for k, _, _, top2 in peak_lines]) + f"""

## 分类 Top12(三年合计)
| 分类 | 笔数 | 金额(元) |
|---|---:|---:|
""" + "\n".join(f"| {c} | {n} | {a:,.0f} |" for c, (n, a) in cat_top) + f"""

## 结余判断参考
- 2026 日常消费月均 **{yinfo[2]['avg_month']:,.0f} 元**(剔房贷房租)
- 房贷月供参考(**2026 口径**)**{m2026_avg:,.0f} 元/月**(2026 已无一次性置业)
- => 实际月支出 ≈ **{yinfo[2]['avg_month'] + m2026_avg:,.0f} 元**
- **结余 = 月收入 − {yinfo[2]['avg_month'] + m2026_avg:,.0f} 元**;可选类(游戏/漫展/礼物/旅游等)约 {fun:,.0f} 元/年({fun_pct:.0f}%),是挤出结余的主要空间。
- 收入端缺位:账本只记支出;提供月收入后可进一步算结余率与储蓄建议。
"""

with open(OUT_HTML, "w", encoding="utf-8") as f:
    f.write(html_doc)
with open(OUT_MD, "w", encoding="utf-8") as f:
    f.write(md)
print("OK:", OUT_HTML, os.path.getsize(OUT_HTML))
print("OK:", OUT_MD, os.path.getsize(OUT_MD))