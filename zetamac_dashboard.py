#!/usr/bin/env python3
"""
zetamac_dashboard - renders the interactive HTML dashboard.

The template is a plain string with a single __PAYLOAD__ token so the HTML/CSS/JS
below needs no brace escaping.
"""

import io
import json
import os
from datetime import datetime

from zetamac_core import OPS, DETAIL_SESSIONS
import zetamac_insights as zi

OUTPUT_HTML_NAME = "zetamac_progression.html"

# Chart.js 4.4.1 (MIT, licence in vendor/LICENSE-chartjs.md) is inlined so the
# dashboard is a single file that works offline.
CHARTJS_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "vendor", "chart.umd.min.js"
)


def _read_chartjs():
    with io.open(CHARTJS_PATH, "r", encoding="utf-8") as f:
        return f.read()


def _light_session(s):
    out = {
        "i": s["index"],
        "date": s["date"],
        "time": s["time"],
        "label": s["datetime_display"],
        "score": s["score"],
        "duration": s["duration"],
        "avg": s["avg_time_ms"],
        "rate": round(s["rate"], 2),
        "hour": s["hour"],
        "wd": s["weekday"],
        "file": s["file"],
        "mode": s["mode"],
        "detail": bool(s["problems"]),
    }
    for op in OPS:
        out[op[:3] + "_n"] = s["%s_count" % op]
        out[op[:3] + "_ms"] = round(s["%s_avg_ms" % op])
    return out


def _slim_row(r):
    return {
        "n": r["n"],
        "t": r["text"],
        "op": r["op"][:3],
        "ans": r["answer"],
        "ms": round(r["ms"]),
        "par": round(r["par_ms"]),
        "d": round(r["delta_ms"]),
        "cum": round(r["cum_ms"]),
        "lab": r["label"],
        "stall": 1 if r["stall"] else 0,
        "think": round(r["think_ms"]) if r["think_ms"] is not None else None,
        "type": round(r["type_ms"]) if r["type_ms"] is not None else None,
        "keys": r["keys"],
        "fix": r["fixes"],
    }


def _slim_analysis(a):
    return {
        "i": a["index"],
        "label": a["label"],
        "file": a["file"],
        "score": a["score"],
        "duration": a["duration"],
        "rows": [_slim_row(r) for r in a["rows"]],
        "ops": {
            k: {
                "n": v["count"],
                "avg": round(v["avg_ms"]),
                "med": round(v["median_ms"]),
                "fast": round(v["fastest_ms"]),
                "slow": round(v["slowest_ms"]),
                "lost": round(v["lost_ms"]),
            }
            for k, v in a["op_rows"].items()
        },
        "splits": [
            {"label": s["label"], "n": s["count"], "avg": round(s["avg_ms"])}
            for s in a["splits"]
        ],
        "median": round(a["median_ms"]),
        "mean": round(a["mean_ms"]),
        "fastest": round(a["fastest_ms"]),
        "slowest": round(a["slowest_ms"]),
        "p90": round(a["p90_ms"]),
        "consistency": round(a["consistency"], 3),
        "lost": round(a["lost_ms"]),
        "net": round(a["net_delta_ms"]),
        "stallMs": round(a["stall_ms"]),
        "stalls": a["stall_count"],
        "streak": a["best_streak"],
        "dead": round(a["dead_time_ms"]),
        "scoreIfPar": round(a["score_if_par"], 1),
        "scoreIfNoStalls": round(a["score_if_no_stalls"], 1),
        "hasKeys": a["has_keystrokes"],
        "think": round(a["think_avg_ms"]) if a["think_avg_ms"] else None,
        "type": round(a["type_avg_ms"]) if a["type_avg_ms"] else None,
        "fixes": a["fixes"],
        "baseMedian": round(a["baseline_median_ms"]),
        "baseN": a["baseline_n"],
    }


def build_payload(sessions):
    scored = [s for s in sessions if not s["abandoned"]]
    detail_targets = [s for s in scored if s["problems"]][-DETAIL_SESSIONS:]

    detail = {}
    for s in detail_targets:
        pool = zi.baseline_pool(sessions, s["index"])
        if not pool:
            continue
        a = zi.analyze_session(s, zi.build_baselines(pool))
        if a:
            detail[str(s["index"])] = _slim_analysis(a)

    recent_pool = zi.collect_problems([s for s in scored if s["problems"]][-60:])
    all_pool = zi.collect_problems([s for s in scored if s["problems"]])
    recent_baselines = zi.build_baselines(recent_pool or all_pool)
    per_run = zi.questions_per_run(scored[-60:] or scored)
    weaknesses = zi.find_weaknesses(recent_pool or all_pool, recent_baselines, per_run=per_run)

    latest = detail_targets[-1] if detail_targets else None
    latest_analysis = None
    if latest is not None:
        latest_analysis = zi.analyze_session(
            latest, zi.build_baselines(zi.baseline_pool(sessions, latest["index"]))
        )

    tips = zi.coaching(
        sessions, latest_analysis, weaknesses, recent_pool or all_pool,
        recent_baselines, per_run=per_run
    )

    return {
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "sessions": [_light_session(s) for s in scored],
        "abandoned": len(sessions) - len(scored),
        "detail": detail,
        "detailIds": [s["index"] for s in detail_targets],
        "weaknesses": [
            {
                "bucket": w["bucket"],
                "op": w["op"],
                "label": w["label"],
                "n": w["n"],
                "med": round(w["median_ms"]),
                "p90": round(w["p90_ms"]),
                "excess": round(w["excess_ms"]),
                "share": round(w["share"], 4),
                "perRun": round(w["per_run_ms"] / 1000.0, 1),
                "tip": w["tip"],
                "examples": [
                    {"t": e["text"], "a": e["answer"], "ms": round(e["ms"])}
                    for e in w["examples"]
                ],
            }
            for w in weaknesses
        ],
        "factors": {
            "multiplication": [
                {
                    "f": r["factor"],
                    "n": r["n"],
                    "med": round(r["median_ms"]),
                    "p90": round(r["p90_ms"]),
                    "tip": r["tip"],
                }
                for r in zi.factor_table(recent_pool or all_pool, "multiplication")
            ],
            "division": [
                {
                    "f": r["factor"],
                    "n": r["n"],
                    "med": round(r["median_ms"]),
                    "p90": round(r["p90_ms"]),
                    "tip": r["tip"],
                }
                for r in zi.factor_table(recent_pool or all_pool, "division")
            ],
        },
        "coaching": [
            {"kind": t["kind"], "title": t["title"], "detail": t["detail"]}
            for t in tips
        ],
        "timeOfDay": [
            {"hour": t["hour"], "n": t["n"], "avg": round(t["avg_score"], 1), "best": t["best"]}
            for t in zi.time_of_day(scored)
        ],
        "baseline": {
            "median": round(recent_baselines["global"]["median"]),
            "p25": round(recent_baselines["global"]["p25"]),
            "p90": round(recent_baselines["global"]["p90"]),
            "n": recent_baselines["global"]["n"],
        },
    }


def generate_dashboard(sessions, output_path):
    payload = build_payload(sessions)
    html = TEMPLATE.replace(
        "/*__PAYLOAD__*/null", json.dumps(payload, separators=(",", ":"))
    )
    html = html.replace("/*__CHARTJS__*/", _read_chartjs(), 1)
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with io.open(output_path, "w", encoding="utf-8") as f:
        f.write(html)
    return output_path


TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Zetamac Progression</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<script>/*__CHARTJS__*/</script>
<style>
:root{
  --bg:#08080d; --panel:#101018; --panel-2:#15151f; --line:#23232f;
  --txt:#f2f2f7; --dim:#8a8aa0; --dimmer:#5c5c72;
  --add:#a78bfa; --sub:#fb7185; --mul:#38bdf8; --div:#fbbf24;
  --good:#34d399; --bad:#f87171; --accent:#8b5cf6;
  --mono:'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,monospace;
}
*{margin:0;padding:0;box-sizing:border-box}
html{scroll-behavior:smooth}
body{background:var(--bg);color:var(--txt);font-family:Inter,system-ui,-apple-system,'Segoe UI',sans-serif;-webkit-font-smoothing:antialiased;padding-bottom:60px}
.wrap{max-width:1360px;margin:0 auto;padding:0 24px}

/* ---- top bar ---- */
header{position:sticky;top:0;z-index:50;background:rgba(8,8,13,.86);backdrop-filter:blur(14px);border-bottom:1px solid var(--line)}
.bar{display:flex;align-items:center;gap:20px;padding:14px 0;flex-wrap:wrap}
.brand{font-size:17px;font-weight:700;letter-spacing:-.02em;display:flex;align-items:center;gap:9px}
.brand .dot{width:9px;height:9px;border-radius:50%;background:linear-gradient(135deg,var(--accent),var(--mul));box-shadow:0 0 12px var(--accent)}
nav{display:flex;gap:2px;background:var(--panel);padding:3px;border-radius:11px;border:1px solid var(--line)}
nav button{background:none;border:0;color:var(--dim);font:600 13px Inter,sans-serif;padding:8px 15px;border-radius:8px;cursor:pointer;transition:.15s;display:flex;align-items:center;gap:7px}
nav button:hover{color:var(--txt)}
nav button.on{background:var(--panel-2);color:var(--txt);box-shadow:0 2px 10px rgba(0,0,0,.4)}
nav button kbd{font:600 10px var(--mono);color:var(--dimmer);border:1px solid var(--line);border-radius:4px;padding:1px 4px}
.meta{margin-left:auto;font-size:12px;color:var(--dimmer);text-align:right;line-height:1.5}

/* ---- layout ---- */
.tab{display:none;padding-top:26px}
.tab.on{display:block}
.grid{display:grid;gap:16px}
.k4{grid-template-columns:repeat(auto-fit,minmax(190px,1fr))}
.k3{grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.c2{grid-template-columns:repeat(auto-fit,minmax(460px,1fr))}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:20px}
.card.pad0{padding:0;overflow:hidden}
h2{font-size:13px;font-weight:600;color:var(--dim);text-transform:uppercase;letter-spacing:.09em;margin:30px 0 14px}
h2:first-child{margin-top:0}
.ct{font-size:13px;font-weight:600;margin-bottom:16px;display:flex;align-items:center;gap:8px;justify-content:space-between}
.ct span.sub{font-weight:500;color:var(--dimmer);font-size:11px}

/* ---- kpi ---- */
.kpi .lab{font-size:10.5px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:var(--dimmer);margin-bottom:9px}
.kpi .val{font:700 30px/1 Inter,sans-serif;letter-spacing:-.03em;font-variant-numeric:tabular-nums}
.kpi .foot{font-size:11.5px;color:var(--dim);margin-top:8px;display:flex;align-items:center;gap:6px}
.chip{font:600 10.5px var(--mono);padding:2px 6px;border-radius:5px}
.up{color:var(--good);background:rgba(52,211,153,.12)}
.down{color:var(--bad);background:rgba(248,113,113,.12)}
.flat{color:var(--dimmer);background:rgba(255,255,255,.05)}

/* ---- charts ---- */
.chart{position:relative;height:270px}
.chart.tall{height:330px}
.chart.short{height:190px}

/* ---- session picker ---- */
.picker{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:18px}
.picker select{background:var(--panel-2);color:var(--txt);border:1px solid var(--line);border-radius:9px;padding:9px 12px;font:600 13px var(--mono);min-width:220px;cursor:pointer}
.nav-btn{background:var(--panel-2);border:1px solid var(--line);color:var(--txt);width:36px;height:36px;border-radius:9px;cursor:pointer;font-size:15px;transition:.15s}
.nav-btn:hover:not(:disabled){background:var(--accent);border-color:var(--accent)}
.nav-btn:disabled{opacity:.3;cursor:not-allowed}
.tagline{font-size:12px;color:var(--dim);margin-left:6px}

/* ---- table ---- */
.scroll{overflow:auto;max-height:620px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
thead th{position:sticky;top:0;background:var(--panel-2);z-index:2;text-align:left;padding:11px 12px;font-size:10.5px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--dim);border-bottom:1px solid var(--line);white-space:nowrap;cursor:pointer;user-select:none}
thead th:hover{color:var(--txt)}
thead th.sorted::after{content:' \25be';color:var(--accent)}
thead th.sorted.asc::after{content:' \25b4'}
tbody td{padding:9px 12px;border-bottom:1px solid rgba(35,35,47,.6);white-space:nowrap}
tbody tr:hover{background:rgba(139,92,246,.06)}
tbody tr.hl{background:rgba(139,92,246,.14)}
.num{font-family:var(--mono);font-variant-numeric:tabular-nums}
.q{font-family:var(--mono);font-weight:600}
.muted{color:var(--dimmer)}
.bad-t{color:var(--bad);font-weight:600}
.good-t{color:var(--good)}
.op-add{color:var(--add)}.op-sub{color:var(--sub)}.op-mul{color:var(--mul)}.op-div{color:var(--div)}
.pill{display:inline-block;font:600 10px var(--mono);padding:2px 7px;border-radius:20px;border:1px solid}
.pill.add{color:var(--add);border-color:rgba(167,139,250,.35);background:rgba(167,139,250,.1)}
.pill.sub{color:var(--sub);border-color:rgba(251,113,133,.35);background:rgba(251,113,133,.1)}
.pill.mul{color:var(--mul);border-color:rgba(56,189,248,.35);background:rgba(56,189,248,.1)}
.pill.div{color:var(--div);border-color:rgba(251,191,36,.35);background:rgba(251,191,36,.1)}
.bar-cell{position:relative;min-width:130px}
.bar-cell .fill{position:absolute;left:0;top:50%;transform:translateY(-50%);height:16px;border-radius:3px;opacity:.24}
.bar-cell .txt{position:relative;padding-left:6px}
.toolbar{display:flex;gap:8px;padding:14px 16px;border-bottom:1px solid var(--line);flex-wrap:wrap;align-items:center}
input.search{background:var(--panel-2);border:1px solid var(--line);border-radius:8px;padding:8px 12px;color:var(--txt);font-size:12.5px;min-width:190px}
input.search:focus{outline:0;border-color:var(--accent)}
.filt{background:var(--panel-2);border:1px solid var(--line);color:var(--dim);border-radius:7px;padding:6px 11px;font:600 11.5px Inter,sans-serif;cursor:pointer;transition:.15s}
.filt:hover{color:var(--txt)}
.filt.on{background:var(--accent);border-color:var(--accent);color:#fff}

/* ---- insight cards ---- */
.tip{background:var(--panel);border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:12px;padding:16px 18px}
.tip h3{font-size:13.5px;font-weight:650;margin-bottom:7px}
.tip p{font-size:12.5px;line-height:1.62;color:var(--dim)}
.wk{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px 18px}
.wk .top{display:flex;justify-content:space-between;align-items:baseline;gap:10px;margin-bottom:6px}
.wk .name{font:650 13.5px Inter,sans-serif;line-height:1.5}
.wk .cost{font:700 13px var(--mono);color:var(--bad);white-space:nowrap;flex-shrink:0}
.wk .stat{font-size:11.5px;color:var(--dimmer);font-family:var(--mono);margin-bottom:10px}
.wk .tipbody{font-size:12.5px;line-height:1.6;color:var(--dim);border-top:1px solid var(--line);padding-top:10px}
.wk .egs{margin-top:10px;display:flex;gap:6px;flex-wrap:wrap}
.eg{font:600 11px var(--mono);background:var(--panel-2);border:1px solid var(--line);border-radius:6px;padding:3px 8px;color:var(--dim)}
.eg b{color:var(--txt)}

/* ---- factor strip ---- */
.fstrip{display:grid;grid-template-columns:repeat(auto-fit,minmax(74px,1fr));gap:8px}
.fcell{background:var(--panel-2);border:1px solid var(--line);border-radius:9px;padding:11px 8px;text-align:center;cursor:default;transition:.15s}
.fcell:hover{transform:translateY(-2px);border-color:var(--accent)}
.fcell .f{font:700 17px var(--mono)}
.fcell .m{font:600 11px var(--mono);margin-top:3px}
.fcell .n{font-size:9.5px;color:var(--dimmer);margin-top:2px}
.legend{display:flex;gap:14px;flex-wrap:wrap;font-size:11.5px;color:var(--dim);margin-top:12px}
.legend i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:5px}
.empty{color:var(--dimmer);font-size:13px;padding:40px;text-align:center}
.note{font-size:11.5px;color:var(--dimmer);margin-top:10px;line-height:1.6}
</style>
</head>
<body>
<header>
  <div class="wrap bar">
    <div class="brand"><span class="dot"></span>Zetamac Analyzer</div>
    <nav>
      <button data-tab="last" class="on">Last Game <kbd>1</kbd></button>
      <button data-tab="over">Progress <kbd>2</kbd></button>
      <button data-tab="pat">Patterns <kbd>3</kbd></button>
      <button data-tab="hist">History <kbd>4</kbd></button>
    </nav>
    <div class="meta" id="meta"></div>
  </div>
</header>

<div class="wrap">

  <!-- ============ LAST GAME ============ -->
  <section class="tab on" id="tab-last">
    <div class="picker">
      <button class="nav-btn" id="prev" title="Previous game (left arrow)">&#8592;</button>
      <select id="sessionSel"></select>
      <button class="nav-btn" id="next" title="Next game (right arrow)">&#8594;</button>
      <span class="tagline" id="sessTag"></span>
    </div>

    <div class="grid k4" id="lastKpis"></div>

    <h2>Every question, in order</h2>
    <div class="card">
      <div class="ct">Time per question
        <span class="sub" id="chartHint">bar = seconds spent &middot; dashed = your median &middot; red = stall line (2&times;)</span>
      </div>
      <div class="chart tall"><canvas id="qChart"></canvas></div>
      <div class="legend">
        <span><i style="background:var(--add)"></i>Addition</span>
        <span><i style="background:var(--sub)"></i>Subtraction</span>
        <span><i style="background:var(--mul)"></i>Multiplication</span>
        <span><i style="background:var(--div)"></i>Division</span>
        <span><i style="background:var(--bad)"></i>Stall (&ge;2&times; median)</span>
      </div>
    </div>

    <div class="grid c2" style="margin-top:16px">
      <div class="card">
        <div class="ct">Pace against par <span class="sub">where the run gained or lost ground</span></div>
        <div class="chart"><canvas id="paceChart"></canvas></div>
        <div class="note" id="paceNote"></div>
      </div>
      <div class="card">
        <div class="ct">Where the time went <span class="sub">seconds lost vs your par, by operation</span></div>
        <div class="chart"><canvas id="opChart"></canvas></div>
      </div>
    </div>

    <div class="grid c2" style="margin-top:16px" id="splitWrap">
      <div class="card">
        <div class="ct">Pace across the clock <span class="sub">30-second blocks</span></div>
        <div class="chart short"><canvas id="splitChart"></canvas></div>
      </div>
      <div class="card" id="thinkCard">
        <div class="ct">Think vs type <span class="sub">time before the first keystroke vs entering digits</span></div>
        <div class="chart short"><canvas id="thinkChart"></canvas></div>
        <div class="note" id="thinkNote"></div>
      </div>
    </div>

    <h2>Question-by-question</h2>
    <div class="card pad0">
      <div class="toolbar">
        <input class="search" id="qSearch" placeholder="Filter problems (e.g. 12, div, 8)&hellip;">
        <button class="filt on" data-op="all">All</button>
        <button class="filt" data-op="add">&#43; Addition</button>
        <button class="filt" data-op="sub">&#8722; Subtraction</button>
        <button class="filt" data-op="mul">&#215; Multiplication</button>
        <button class="filt" data-op="div">&#247; Division</button>
        <button class="filt" data-op="stall">Stalls only</button>
      </div>
      <div class="scroll"><table id="qTable"></table></div>
    </div>

    <h2>What this game cost you</h2>
    <div class="grid k3" id="lastTips"></div>
  </section>

  <!-- ============ PROGRESS ============ -->
  <section class="tab" id="tab-over">
    <div class="picker">
      <button class="filt on" data-range="all">All time</button>
      <button class="filt" data-range="50">Last 50</button>
      <button class="filt" data-range="20">Last 20</button>
      <button class="filt" data-range="10">Last 10</button>
    </div>
    <div class="grid k4" id="overKpis"></div>
    <div class="grid c2" style="margin-top:16px">
      <div class="card">
        <div class="ct">Score trend <span class="sub">bar = run &middot; line = 10-run average</span></div>
        <div class="chart"><canvas id="scoreChart"></canvas></div>
      </div>
      <div class="card">
        <div class="ct">Average solve time <span class="sub">seconds per answer, lower is better</span></div>
        <div class="chart"><canvas id="speedChart"></canvas></div>
      </div>
      <div class="card">
        <div class="ct">Speed by operation <span class="sub">10-run rolling average</span></div>
        <div class="chart"><canvas id="opTrendChart"></canvas></div>
      </div>
      <div class="card">
        <div class="ct">Score by time of day <span class="sub">when you actually perform</span></div>
        <div class="chart"><canvas id="todChart"></canvas></div>
      </div>
    </div>
  </section>

  <!-- ============ PATTERNS ============ -->
  <section class="tab" id="tab-pat">
    <h2>Your costliest problem shapes</h2>
    <p class="note" style="margin:-6px 0 14px">Ranked by total time lost per run: how much slower than your own median a shape
      is, multiplied by how often it appears. Based on your most recent 60 logged games.</p>
    <div class="grid k3" id="weakGrid"></div>

    <h2>Multiplication, factor by factor</h2>
    <div class="card">
      <div class="fstrip" id="mulStrip"></div>
      <div class="note">Median solve time when the left factor is <em>n</em>. Green is faster than your overall median, red slower.</div>
    </div>

    <h2>Division, divisor by divisor</h2>
    <div class="card">
      <div class="fstrip" id="divStrip"></div>
      <div class="note">Median solve time when dividing by <em>n</em>.</div>
    </div>

    <h2>Drill deck</h2>
    <p class="note" style="margin:-6px 0 14px">Real problems from your logs that you were slowest on. Work these until they are reflex.</p>
    <div class="card" id="drillDeck"></div>
  </section>

  <!-- ============ HISTORY ============ -->
  <section class="tab" id="tab-hist">
    <div class="card pad0">
      <div class="toolbar">
        <input class="search" id="hSearch" placeholder="Search by date, score&hellip;">
        <span class="tagline" id="hCount"></span>
      </div>
      <div class="scroll"><table id="hTable"></table></div>
    </div>
  </section>
</div>

<script>
const D = /*__PAYLOAD__*/null;

/* ------------------------------------------------------------------ util */
const $ = s => document.querySelector(s);
const $$ = s => Array.from(document.querySelectorAll(s));
const S = ms => (ms/1000).toFixed(2) + 's';
const S1 = ms => (ms/1000).toFixed(1) + 's';
const OPNAME = {add:'Addition', sub:'Subtraction', mul:'Multiplication', div:'Division'};
const OPCSS  = {add:'--add', sub:'--sub', mul:'--mul', div:'--div'};
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const OPCOL = () => ({add:css('--add'), sub:css('--sub'), mul:css('--mul'), div:css('--div')});
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const mean = a => a.length ? a.reduce((x,y)=>x+y,0)/a.length : 0;

Chart.defaults.color = css('--dim');
Chart.defaults.font.family = 'Inter, system-ui, sans-serif';
Chart.defaults.font.size = 11;
Chart.defaults.animation.duration = 340;

const charts = {};
function draw(id, cfg){ if(charts[id]) charts[id].destroy(); charts[id] = new Chart($('#'+id), cfg); return charts[id]; }

function axes(extra){
  return Object.assign({
    x:{grid:{color:'rgba(255,255,255,.045)'},ticks:{maxRotation:0,autoSkipPadding:14}},
    y:{grid:{color:'rgba(255,255,255,.045)'},beginAtZero:true}
  }, extra||{});
}
const baseOpts = {
  responsive:true, maintainAspectRatio:false,
  interaction:{mode:'index', intersect:false},
  plugins:{
    legend:{display:false},
    tooltip:{backgroundColor:'#15151f',borderColor:'#2c2c3d',borderWidth:1,padding:11,
      titleFont:{weight:'600'},cornerRadius:8,displayColors:true,boxPadding:4}
  }
};

function kpi(lab, val, foot, chip, cls){
  return '<div class="card kpi"><div class="lab">'+lab+'</div><div class="val">'+val+'</div>'+
    '<div class="foot">'+(chip?'<span class="chip '+(cls||'flat')+'">'+chip+'</span>':'')+
    '<span>'+foot+'</span></div></div>';
}

/* ------------------------------------------------------------------ tabs */
const TABS = ['last','over','pat','hist'];
$$('nav button').forEach(b => b.onclick = () => showTab(b.dataset.tab));
function showTab(name){
  if(!TABS.includes(name)) name = 'last';
  try { if(location.hash.slice(1) !== name) history.replaceState(null,'','#'+name); } catch(e){}
  $$('nav button').forEach(b => b.classList.toggle('on', b.dataset.tab===name));
  $$('.tab').forEach(t => t.classList.toggle('on', t.id==='tab-'+name));
  if(name==='over') renderOverview();
  if(name==='pat')  renderPatterns();
  if(name==='hist') renderHistory();
  if(name==='last') { const c=charts.qChart; if(c) c.resize(); }
}
const TABKEY = {'1':'last','2':'over','3':'pat','4':'hist'};
document.addEventListener('keydown', e => {
  if(e.target.tagName==='INPUT' || e.target.tagName==='SELECT') return;
  if(TABKEY[e.key]) { showTab(TABKEY[e.key]); return; }
  if($('#tab-last').classList.contains('on')){
    if(e.key==='ArrowLeft')  { e.preventDefault(); step(-1); }
    if(e.key==='ArrowRight') { e.preventDefault(); step(1); }
  }
  if(e.key==='/'){ e.preventDefault(); ($('#tab-hist').classList.contains('on')?$('#hSearch'):$('#qSearch')).focus(); }
});

/* ================================================================ LAST GAME */
const ids = D.detailIds.slice();
let cur = ids.length ? ids[ids.length-1] : null;

(function initPicker(){
  const sel = $('#sessionSel');
  sel.innerHTML = ids.slice().reverse().map(i => {
    const a = D.detail[String(i)];
    return '<option value="'+i+'">'+esc(a.label)+'  —  '+a.score+'</option>';
  }).join('');
  sel.onchange = () => { cur = +sel.value; renderLast(); };
  $('#prev').onclick = () => step(-1);
  $('#next').onclick = () => step(1);
})();

function step(dir){
  const at = ids.indexOf(cur);
  const to = at + dir;
  if(to < 0 || to >= ids.length) return;
  cur = ids[to];
  $('#sessionSel').value = cur;
  renderLast();
}

let qFilter = 'all', qSearch = '', qSort = {key:'n', asc:true};

function renderLast(){
  if(cur === null){ $('#tab-last').innerHTML = '<div class="empty">No games with per-question detail yet. Play a run and re-open this dashboard.</div>'; return; }
  const a = D.detail[String(cur)];
  const at = ids.indexOf(cur);
  $('#prev').disabled = at <= 0;
  $('#next').disabled = at >= ids.length-1;
  $('#sessionSel').value = cur;

  const scores = D.sessions.map(s=>s.score);
  const pb = Math.max.apply(null, scores);
  const recent = D.sessions.filter(s => s.i < a.i).slice(-10).map(s=>s.score);
  const base = mean(recent);
  const dScore = base ? a.score - base : 0;

  $('#sessTag').textContent = at===ids.length-1 ? 'most recent run' : (ids.length-1-at)+' runs ago';

  $('#lastKpis').innerHTML =
    kpi('Score', a.score,
        base ? 'vs '+base.toFixed(1)+' recent avg' : 'questions solved',
        a.score===pb ? 'personal best' : (base ? (dScore>=0?'+':'')+dScore.toFixed(1) : ''),
        (a.score===pb || dScore>=0) ? 'up':'down') +
    kpi('Median answer', S(a.median),
        'mean '+S(a.mean)+' &middot; fastest '+S1(a.fastest),
        a.median<=a.baseMedian ? 'at pace' : '+'+S1(a.median-a.baseMedian),
        a.median<=a.baseMedian?'up':'down') +
    kpi('Lost to slow solves', S1(a.lost),
        'worth about '+a.scoreIfPar.toFixed(1)+' more questions',
        a.stalls+(a.stalls===1?' stall':' stalls'), a.stalls?'down':'up') +
    kpi('Best streak', a.streak,
        'answers in a row at or under your median', '', 'flat');

  drawQChart(a);
  drawPace(a);
  drawOpLost(a);
  drawSplits(a);
  drawThink(a);
  renderQTable(a);
  renderLastTips(a);
}

function drawQChart(a){
  const col = OPCOL();
  const labels = a.rows.map(r => r.n);
  const data   = a.rows.map(r => +(r.ms/1000).toFixed(2));
  const stall  = a.baseMedian*2/1000;
  const bg = a.rows.map(r => r.stall ? css('--bad') : col[r.op]);
  draw('qChart', {
    type:'bar',
    data:{ labels, datasets:[
      { label:'Seconds', data, backgroundColor:bg, borderRadius:3, borderSkipped:false, order:3 },
      { label:'Your median', type:'line', data:labels.map(()=>+(a.baseMedian/1000).toFixed(2)),
        borderColor:'rgba(242,242,247,.55)', borderDash:[5,4], borderWidth:1.4, pointRadius:0, order:1 },
      { label:'Stall line', type:'line', data:labels.map(()=>+stall.toFixed(2)),
        borderColor:'rgba(248,113,113,.5)', borderDash:[2,4], borderWidth:1.2, pointRadius:0, order:2 }
    ]},
    options: Object.assign({}, baseOpts, {
      onClick:(e,els)=>{ if(els.length) highlightRow(a.rows[els[0].index].n); },
      scales: axes({
        x:{title:{display:true,text:'Question number',color:css('--dimmer'),font:{size:10.5}},grid:{display:false},ticks:{autoSkip:true,maxTicksLimit:30}},
        y:{grid:{color:'rgba(255,255,255,.045)'},beginAtZero:true,title:{display:true,text:'Seconds',color:css('--dimmer'),font:{size:10.5}}}
      }),
      plugins: Object.assign({}, baseOpts.plugins, { tooltip:{
        backgroundColor:'#15151f',borderColor:'#2c2c3d',borderWidth:1,padding:11,cornerRadius:8,
        filter: it => it.datasetIndex===0,
        callbacks:{
          title: it => '#'+a.rows[it[0].dataIndex].n+'  '+a.rows[it[0].dataIndex].t+' = '+a.rows[it[0].dataIndex].ans,
          label: it => {
            const r = a.rows[it.dataIndex];
            const out = [S(r.ms)+'  (par '+S(r.par)+', '+(r.d>=0?'+':'')+S1(r.d)+')', r.lab];
            if(r.think!=null) out.push('think '+S(r.think)+' · type '+S(r.type)+(r.fix?' · '+r.fix+' fixes':''));
            return out;
          }
        }}})
    })
  });
}

function drawPace(a){
  const labels = a.rows.map(r=>r.n);
  let par = 0;
  const parCum = a.rows.map(r => { par += r.par; return +(par/1000).toFixed(1); });
  const youCum = a.rows.map(r => +(r.cum/1000).toFixed(1));
  const ahead = parCum[parCum.length-1] - youCum[youCum.length-1];
  draw('paceChart', {
    type:'line',
    data:{ labels, datasets:[
      { label:'You', data:youCum, borderColor:css('--accent'), backgroundColor:'rgba(139,92,246,.12)',
        fill:true, tension:.25, pointRadius:0, borderWidth:2 },
      { label:'Par pace', data:parCum, borderColor:'rgba(242,242,247,.4)', borderDash:[5,4],
        tension:.25, pointRadius:0, borderWidth:1.4 }
    ]},
    options: Object.assign({}, baseOpts, {
      plugins: Object.assign({}, baseOpts.plugins, {legend:{display:true,labels:{boxWidth:10,boxHeight:10,usePointStyle:true,pointStyle:'line'}}}),
      scales: axes({
        x:{grid:{display:false},ticks:{autoSkip:true,maxTicksLimit:12,maxRotation:0},title:{display:true,text:'Question number',color:css('--dimmer'),font:{size:10.5}}},
        y:{grid:{color:'rgba(255,255,255,.045)'},beginAtZero:true,title:{display:true,text:'Elapsed seconds',color:css('--dimmer'),font:{size:10.5}}}
      })
    })
  });
  $('#paceNote').innerHTML = ahead >= 0
    ? 'You finished <b class="good-t">'+ahead.toFixed(1)+'s ahead</b> of your own par pace — this was a good run.'
    : 'You finished <b class="bad-t">'+Math.abs(ahead).toFixed(1)+'s behind</b> your own par pace, roughly '+a.scoreIfPar.toFixed(1)+' questions.';
}

function drawOpLost(a){
  const col = OPCOL();
  const keys = ['addition','subtraction','multiplication','division'].filter(k => a.ops[k]);
  draw('opChart', {
    type:'bar',
    data:{ labels: keys.map(k => OPNAME[k.slice(0,3)]),
      datasets:[{ data: keys.map(k => +(a.ops[k].lost/1000).toFixed(1)),
        backgroundColor: keys.map(k => col[k.slice(0,3)]), borderRadius:5, borderSkipped:false }]},
    options: Object.assign({}, baseOpts, {
      indexAxis:'y',
      scales:{ x:{grid:{color:'rgba(255,255,255,.045)'},beginAtZero:true,title:{display:true,text:'Seconds lost vs par',color:css('--dimmer'),font:{size:10.5}}}, y:{grid:{display:false}} },
      plugins: Object.assign({}, baseOpts.plugins, { tooltip:{
        backgroundColor:'#15151f',borderColor:'#2c2c3d',borderWidth:1,padding:11,cornerRadius:8,
        callbacks:{ label: it => {
          const o = a.ops[keys[it.dataIndex]];
          return [it.parsed.x+'s lost', o.n+' solved · median '+S(o.med), 'fastest '+S1(o.fast)+' · slowest '+S1(o.slow)];
        }}}})
    })
  });
}

function drawSplits(a){
  draw('splitChart', {
    type:'bar',
    data:{ labels: a.splits.map(s=>s.label), datasets:[
      { label:'Answers', data:a.splits.map(s=>s.n), backgroundColor:css('--accent'), borderRadius:5, borderSkipped:false, yAxisID:'y' },
      { label:'Avg time', type:'line', data:a.splits.map(s=>+(s.avg/1000).toFixed(2)),
        borderColor:css('--div'), borderWidth:2, tension:.3, pointRadius:3, yAxisID:'y1' }
    ]},
    options: Object.assign({}, baseOpts, {
      plugins: Object.assign({}, baseOpts.plugins, {legend:{display:true,labels:{boxWidth:10,boxHeight:10}}}),
      scales:{
        x:{grid:{display:false}},
        y:{position:'left',beginAtZero:true,grid:{color:'rgba(255,255,255,.045)'},title:{display:true,text:'Answers',color:css('--dimmer'),font:{size:10}}},
        y1:{position:'right',beginAtZero:true,grid:{display:false},title:{display:true,text:'Avg s',color:css('--dimmer'),font:{size:10}}}
      }
    })
  });
}

function drawThink(a){
  const card = $('#thinkCard');
  if(!a.hasKeys){
    card.querySelector('.chart').style.display = 'none';
    $('#thinkNote').innerHTML = 'Keystroke timing is not in this note. Newer runs split each answer into '+
      '<b>think time</b> (problem shown &rarr; first digit typed) and <b>type time</b> (first digit &rarr; answer complete), '+
      'which tells you whether you are losing time to arithmetic or to the keyboard.';
    return;
  }
  card.querySelector('.chart').style.display = '';
  const col = OPCOL();
  draw('thinkChart', {
    type:'bar',
    data:{ labels:a.rows.map(r=>r.n), datasets:[
      { label:'Think', data:a.rows.map(r=>+((r.think||0)/1000).toFixed(2)), backgroundColor:css('--accent'), borderRadius:2, stack:'s' },
      { label:'Type',  data:a.rows.map(r=>+((r.type||0)/1000).toFixed(2)),  backgroundColor:css('--mul'),    borderRadius:2, stack:'s' }
    ]},
    options: Object.assign({}, baseOpts, {
      plugins: Object.assign({}, baseOpts.plugins, {legend:{display:true,labels:{boxWidth:10,boxHeight:10}}}),
      scales:{ x:{stacked:true,grid:{display:false},ticks:{autoSkip:true,maxTicksLimit:20}},
               y:{stacked:true,beginAtZero:true,grid:{color:'rgba(255,255,255,.045)'}} }
    })
  });
  const share = a.type/(a.think+a.type)*100;
  $('#thinkNote').innerHTML = 'Average <b>'+S(a.think)+'</b> thinking, <b>'+S(a.type)+'</b> typing — '+
    share.toFixed(0)+'% of each answer is keyboard time'+(a.fixes?', with <b>'+a.fixes+'</b> corrections':'')+'.';
}

const SORTERS = {
  n:  r=>r.n, t:r=>r.t, op:r=>r.op, ms:r=>r.ms, par:r=>r.par, d:r=>r.d,
  cum:r=>r.cum, think:r=>(r.think==null?-1:r.think), type:r=>(r.type==null?-1:r.type), lab:r=>r.lab
};

function renderQTable(a){
  const hasKeys = a.hasKeys;
  const max = Math.max.apply(null, a.rows.map(r=>r.ms));
  let rows = a.rows.filter(r => {
    if(qFilter==='stall') { if(!r.stall) return false; }
    else if(qFilter!=='all' && r.op!==qFilter) return false;
    if(qSearch){
      const hay = (r.t+' '+r.ans+' '+r.lab+' '+OPNAME[r.op]).toLowerCase();
      if(!hay.includes(qSearch)) return false;
    }
    return true;
  });
  const f = SORTERS[qSort.key] || SORTERS.n;
  rows = rows.slice().sort((x,y) => {
    const A=f(x), B=f(y);
    const c = (typeof A==='string') ? A.localeCompare(B) : A-B;
    return qSort.asc ? c : -c;
  });

  const th = (k,l,extra) => '<th data-k="'+k+'" class="'+(qSort.key===k?'sorted '+(qSort.asc?'asc':''):'')+'"'+(extra||'')+'>'+l+'</th>';
  let html = '<thead><tr>'+
    th('n','#')+th('t','Problem')+'<th>Answer</th>'+th('ms','Time')+th('par','Your par')+th('d','Delta')+
    (hasKeys? th('think','Think')+th('type','Type')+'<th>Keys</th>' : '')+
    th('cum','At')+th('lab','Shape')+'</tr></thead><tbody>';

  for(const r of rows){
    const w = Math.round(r.ms/max*100);
    const dcls = r.d > 400 ? 'bad-t' : (r.d < -400 ? 'good-t' : 'muted');
    html += '<tr data-n="'+r.n+'">'+
      '<td class="num muted">'+r.n+'</td>'+
      '<td class="q op-'+r.op+'">'+esc(r.t)+(r.stall?' <span class="pill '+r.op+'">stall</span>':'')+'</td>'+
      '<td class="num muted">'+r.ans+'</td>'+
      '<td class="num bar-cell"><span class="fill" style="width:'+w+'%;background:var('+OPCSS[r.op]+')"></span>'+
        '<span class="txt'+(r.stall?' bad-t':'')+'">'+S(r.ms)+'</span></td>'+
      '<td class="num muted">'+S(r.par)+'</td>'+
      '<td class="num '+dcls+'">'+(r.d>=0?'+':'')+S1(r.d)+'</td>'+
      (hasKeys? '<td class="num">'+(r.think==null?'&mdash;':S(r.think))+'</td>'+
                '<td class="num">'+(r.type==null?'&mdash;':S(r.type))+'</td>'+
                '<td class="num muted">'+(r.keys==null?'&mdash;':r.keys+(r.fix?' <span class="bad-t">+'+r.fix+'</span>':''))+'</td>' : '')+
      '<td class="num muted">'+(r.cum/1000).toFixed(0)+'s</td>'+
      '<td class="muted">'+esc(r.lab)+'</td></tr>';
  }
  html += '</tbody>';
  const t = $('#qTable');
  t.innerHTML = html;
  t.querySelectorAll('th[data-k]').forEach(el => el.onclick = () => {
    const k = el.dataset.k;
    qSort = (qSort.key===k) ? {key:k, asc:!qSort.asc} : {key:k, asc:(k==='n'||k==='t'||k==='lab')};
    renderQTable(a);
  });
}

function highlightRow(n){
  const tr = $('#qTable').querySelector('tr[data-n="'+n+'"]');
  if(!tr) return;
  $$('#qTable tr.hl').forEach(e=>e.classList.remove('hl'));
  tr.classList.add('hl');
  tr.scrollIntoView({block:'center', behavior:'smooth'});
}

$('#qSearch').oninput = e => { qSearch = e.target.value.trim().toLowerCase(); renderQTable(D.detail[String(cur)]); };
$$('.toolbar .filt[data-op]').forEach(b => b.onclick = () => {
  $$('.toolbar .filt[data-op]').forEach(x=>x.classList.remove('on'));
  b.classList.add('on'); qFilter = b.dataset.op; renderQTable(D.detail[String(cur)]);
});

function renderLastTips(a){
  const out = [];
  const costliest = a.rows.slice().sort((x,y)=>y.d-x.d).slice(0,5).filter(r=>r.d>0);
  if(costliest.length){
    out.push('<div class="tip"><h3>The five answers that cost you most</h3><p>'+
      costliest.map(r => '<b>'+esc(r.t)+'</b> — '+S(r.ms)+' against a '+S(r.par)+' par ('+
        '<span class="bad-t">+'+S1(r.d)+'</span>), '+esc(r.lab)).join('<br>')+
      '</p></div>');
  }
  out.push('<div class="tip"><h3>Rhythm</h3><p>Median <b>'+S(a.median)+'</b>, 90th percentile <b>'+S(a.p90)+
    '</b>, spread '+(a.consistency*100).toFixed(0)+'% of the mean. Longest clean streak: <b>'+a.streak+
    '</b> answers. '+(a.dead>1500?'<br><b>'+S1(a.dead)+'</b> of the clock is unaccounted for — the final unsolved problem plus any freeze.':'')+
    '</p></div>');
  const tips = D.coaching.slice(0,4).map(t =>
    '<div class="tip"><h3>'+esc(t.title)+'</h3><p>'+esc(t.detail)+'</p></div>');
  $('#lastTips').innerHTML = out.concat(tips).join('');
}

/* ================================================================ OVERVIEW */
let range = 'all';
$$('#tab-over .filt[data-range]').forEach(b => b.onclick = () => {
  $$('#tab-over .filt[data-range]').forEach(x=>x.classList.remove('on'));
  b.classList.add('on'); range = b.dataset.range; renderOverview();
});

function rollingAvg(arr, w){
  return arr.map((_,i) => { const s = arr.slice(Math.max(0,i-w+1), i+1); return +(mean(s)).toFixed(2); });
}

function renderOverview(){
  const all = D.sessions;
  const set = range==='all' ? all : all.slice(-parseInt(range,10));
  if(!set.length) return;
  const scores = set.map(s=>s.score);
  const pb = Math.max.apply(null, all.map(s=>s.score));
  const pbS = all.find(s=>s.score===pb);
  const avg = mean(scores);
  const prior = all.slice(0, all.length-set.length);
  const dAvg = prior.length ? avg - mean(prior.map(s=>s.score)) : 0;
  const speeds = set.map(s=>s.avg).filter(Boolean);
  const avgSpeed = mean(speeds)/1000;
  const priorSpeed = prior.length ? mean(prior.map(s=>s.avg).filter(Boolean))/1000 : 0;
  const dSpeed = priorSpeed ? avgSpeed - priorSpeed : 0;
  const days = new Set(all.map(s=>s.date)).size;

  $('#overKpis').innerHTML =
    kpi('Runs logged', set.length, days+' distinct days'+(D.abandoned?' · '+D.abandoned+' abandoned':''), '', 'flat') +
    kpi('Personal best', pb, pbS ? 'set '+esc(pbS.label) : '', '', 'up') +
    kpi('Average score', avg.toFixed(1),
        prior.length ? 'vs '+mean(prior.map(s=>s.score)).toFixed(1)+' before' : 'questions per run',
        prior.length ? (dAvg>=0?'+':'')+dAvg.toFixed(1) : '', dAvg>=0?'up':'down') +
    kpi('Average solve', avgSpeed.toFixed(2)+'s',
        priorSpeed ? 'vs '+priorSpeed.toFixed(2)+'s before' : 'per answer',
        priorSpeed ? (dSpeed<=0?'':'+')+dSpeed.toFixed(2)+'s' : '', dSpeed<=0?'up':'down');

  const labels = set.map(s => s.date.slice(5));
  // Full timestamp in the tooltip, short date on the axis.
  const dateTip = src => ({
    backgroundColor:'#15151f',borderColor:'#2c2c3d',borderWidth:1,padding:11,cornerRadius:8,
    callbacks:{ title: it => src[it[0].dataIndex] ? src[it[0].dataIndex].label : '' }
  });
  const xAxis = {grid:{display:false},ticks:{autoSkip:true,maxTicksLimit:10,maxRotation:0}};

  draw('scoreChart', {
    type:'bar',
    data:{ labels, datasets:[
      { label:'Score', data:scores, backgroundColor:scores.map(v=>v===pb?css('--good'):'rgba(139,92,246,.55)'), borderRadius:3, borderSkipped:false },
      { label:'10-run avg', type:'line', data:rollingAvg(scores,10), borderColor:css('--div'), borderWidth:2, tension:.3, pointRadius:0 }
    ]},
    options: Object.assign({}, baseOpts, {
      scales: axes({x:xAxis}),
      plugins: Object.assign({}, baseOpts.plugins, {tooltip: dateTip(set)})
    })
  });

  // Accidental starts are already excluded upstream; this just guards against a
  // note that somehow carries no average.
  const speedSet = set.filter(s => s.avg);
  const sLabels = speedSet.map(s => s.date.slice(5));
  draw('speedChart', {
    type:'line',
    data:{ labels:sLabels, datasets:[
      { label:'Avg solve (s)', data:speedSet.map(s=>+(s.avg/1000).toFixed(2)), borderColor:css('--mul'),
        backgroundColor:'rgba(56,189,248,.1)', fill:true, tension:.3, pointRadius:0, borderWidth:1.6 },
      { label:'10-run avg', data:rollingAvg(speedSet.map(s=>s.avg/1000),10), borderColor:css('--div'), borderWidth:2, tension:.3, pointRadius:0 }
    ]},
    options: Object.assign({}, baseOpts, {
      scales: axes({x:xAxis, y:{beginAtZero:false,grid:{color:'rgba(255,255,255,.045)'}}}),
      plugins: Object.assign({}, baseOpts.plugins, {tooltip: dateTip(speedSet)})
    })
  });

  const col = OPCOL();
  draw('opTrendChart', {
    type:'line',
    data:{ labels:sLabels, datasets:['add','sub','mul','div'].map(k => ({
      label:OPNAME[k], borderColor:col[k], borderWidth:1.8, tension:.3, pointRadius:0,
      data: rollingAvg(speedSet.map(s => (s[k+'_ms']||0)/1000), 10)
    }))},
    options: Object.assign({}, baseOpts, {
      plugins: Object.assign({}, baseOpts.plugins, {
        legend:{display:true,labels:{boxWidth:10,boxHeight:10,usePointStyle:true,pointStyle:'line'}},
        tooltip: dateTip(speedSet)}),
      scales: axes({x:xAxis, y:{beginAtZero:false,grid:{color:'rgba(255,255,255,.045)'}}})
    })
  });

  draw('todChart', {
    type:'bar',
    data:{ labels: D.timeOfDay.map(t => String(t.hour).padStart(2,'0')+':00'),
      datasets:[{ data: D.timeOfDay.map(t=>t.avg), backgroundColor:css('--accent'), borderRadius:5, borderSkipped:false }]},
    options: Object.assign({}, baseOpts, {
      scales: axes({x:{grid:{display:false}}}),
      plugins: Object.assign({}, baseOpts.plugins, { tooltip:{ backgroundColor:'#15151f',borderColor:'#2c2c3d',borderWidth:1,padding:11,cornerRadius:8,
        callbacks:{ label: it => { const t=D.timeOfDay[it.dataIndex]; return ['avg '+t.avg, 'best '+t.best, t.n+' runs']; } }}})
    })
  });
}

/* ================================================================ PATTERNS */
let patDone = false;
function renderPatterns(){
  if(patDone) return; patDone = true;
  $('#weakGrid').innerHTML = D.weaknesses.map(w =>
    '<div class="wk"><div class="top"><span class="name"><span class="pill '+w.op.slice(0,3)+'">'+
      OPNAME[w.op.slice(0,3)]+'</span> '+esc(w.label)+'</span>'+
      '<span class="cost">~'+w.perRun.toFixed(1)+'s / run</span></div>'+
    '<div class="stat">median '+S(w.med)+' · p90 '+S(w.p90)+' · '+(w.excess>=0?'+':'')+S1(w.excess)+
      ' vs your overall · '+(w.share*100).toFixed(1)+'% of questions · n='+w.n+'</div>'+
    '<div class="tipbody">'+esc(w.tip)+'</div>'+
    '<div class="egs">'+w.examples.map(e=>'<span class="eg"><b>'+esc(e.t)+'</b> = '+e.a+' &middot; '+S1(e.ms)+'</span>').join('')+'</div></div>'
  ).join('') || '<div class="empty">Not enough per-question data yet.</div>';

  const med = D.baseline.median;
  const strip = rows => rows.map(r => {
    const rel = (r.med - med)/med;
    const c = rel > .25 ? css('--bad') : (rel < -.15 ? css('--good') : css('--dim'));
    return '<div class="fcell" title="'+esc(r.tip)+'"><div class="f">'+r.f+'</div>'+
      '<div class="m" style="color:'+c+'">'+S1(r.med)+'</div><div class="n">n='+r.n+'</div></div>';
  }).join('') || '<div class="empty">No data</div>';
  $('#mulStrip').innerHTML = strip(D.factors.multiplication);
  $('#divStrip').innerHTML = strip(D.factors.division);

  const deck = [];
  D.weaknesses.forEach(w => w.examples.forEach(e => deck.push({t:e.t, a:e.a, ms:e.ms, lab:w.label, op:w.op})));
  deck.sort((x,y)=>y.ms-x.ms);
  const seen = new Set();
  const uniq = deck.filter(d => seen.has(d.t) ? false : (seen.add(d.t), true)).slice(0,24);
  $('#drillDeck').innerHTML = '<div class="fstrip" style="grid-template-columns:repeat(auto-fit,minmax(140px,1fr))">'+
    uniq.map(d => '<div class="fcell" title="'+esc(d.lab)+'"><div class="f" style="font-size:14px;color:var('+OPCSS[d.op.slice(0,3)]+')">'+
      esc(d.t)+'</div><div class="m">= '+d.a+'</div><div class="n">took '+S1(d.ms)+'</div></div>').join('')+'</div>';
}

/* ================================================================= HISTORY */
let hSearch = '', hSort = {key:'i', asc:false};
$('#hSearch').oninput = e => { hSearch = e.target.value.trim().toLowerCase(); renderHistory(true); };

function renderHistory(force){
  const HS = {i:s=>s.i, label:s=>s.label, score:s=>s.score, avg:s=>s.avg, rate:s=>s.rate,
              add:s=>s.add_ms, sub:s=>s.sub_ms, mul:s=>s.mul_ms, div:s=>s.div_ms};
  let rows = D.sessions.filter(s => !hSearch || (s.label+' '+s.score).toLowerCase().includes(hSearch));
  const f = HS[hSort.key] || HS.i;
  rows = rows.slice().sort((x,y)=>{ const A=f(x),B=f(y); const c=(typeof A==='string')?A.localeCompare(B):A-B; return hSort.asc?c:-c; });
  const pb = Math.max.apply(null, D.sessions.map(s=>s.score));
  const th=(k,l)=>'<th data-k="'+k+'" class="'+(hSort.key===k?'sorted '+(hSort.asc?'asc':''):'')+'">'+l+'</th>';
  let html = '<thead><tr>'+th('label','When')+th('score','Score')+th('avg','Avg solve')+th('rate','Per min')+
    th('add','&#43;')+th('sub','&#8722;')+th('mul','&#215;')+th('div','&#247;')+'<th></th></tr></thead><tbody>';
  for(const s of rows){
    html += '<tr>'+
      '<td class="num">'+esc(s.label)+(s.score===pb?' <span class="pill mul">PB</span>':'')+'</td>'+
      '<td class="num" style="font-weight:600">'+s.score+'</td>'+
      '<td class="num">'+S(s.avg)+'</td>'+
      '<td class="num muted">'+s.rate.toFixed(1)+'</td>'+
      ['add','sub','mul','div'].map(k=>'<td class="num op-'+k+'">'+s[k+'_n']+' <span class="muted">'+S1(s[k+'_ms'])+'</span></td>').join('')+
      '<td>'+(s.detail && D.detail[String(s.i)] ? '<button class="filt" data-open="'+s.i+'">open</button>' : '')+'</td></tr>';
  }
  html += '</tbody>';
  const t = $('#hTable'); t.innerHTML = html;
  $('#hCount').textContent = rows.length+' runs';
  t.querySelectorAll('th[data-k]').forEach(el => el.onclick = () => {
    const k = el.dataset.k;
    hSort = (hSort.key===k) ? {key:k, asc:!hSort.asc} : {key:k, asc:false};
    renderHistory(true);
  });
  t.querySelectorAll('button[data-open]').forEach(b => b.onclick = () => {
    cur = +b.dataset.open; $('#sessionSel').value = cur; showTab('last'); renderLast();
  });
}

/* ==================================================================== boot */
$('#meta').innerHTML = D.sessions.length+' runs · '+D.baseline.n+' questions analysed<br>generated '+D.generated;
renderLast();
{
  const start = (typeof location !== 'undefined' && location.hash) ? location.hash.slice(1) : '';
  if(TABS.includes(start) && start !== 'last') showTab(start);
}
</script>
</body>
</html>
"""
