#!/usr/bin/env python3
"""
zetamac_insights - turns parsed sessions into per-question timing analysis,
weakness buckets and concrete mental-math technique suggestions.

Everything here is relative to *your own* history: "slow" means slow for you,
not slow against some published benchmark.
"""

from zetamac_core import (
    OPS,
    OP_EMOJI,
    describe,
    median,
    percentile,
    stdev,
    mean,
)

# Sessions used to build the "what is normal for me" baseline for a given game.
BASELINE_WINDOW = 30
# A bucket needs this many samples before it gets its own baseline.
MIN_BUCKET_N = 6
# Anything at or above this multiple of your median is a stall, not a slow solve.
STALL_FACTOR = 2.0


# ------------------------------------------------------------- baselines ----


def questions_per_run(sessions):
    """Typical number of answers in a run - used to express a per-question
    weakness as seconds lost per game."""
    scored = [s["score"] for s in sessions if not s["abandoned"]]
    return median(scored) if scored else 50


def collect_problems(sessions):
    out = []
    for s in sessions:
        for p in s["problems"]:
            q = dict(p)
            q["session_index"] = s["index"]
            q["session_label"] = s["datetime_display"]
            out.append(q)
    return out


def build_baselines(problems):
    """Median solve time per structural bucket, with op-level and global fallbacks."""
    by_bucket, by_op, all_ms = {}, {}, []
    for p in problems:
        f = describe(p)
        by_bucket.setdefault(f["bucket"], []).append(p["ms"])
        by_op.setdefault(p["op"], []).append(p["ms"])
        all_ms.append(p["ms"])

    return {
        "bucket": {
            k: {"median": median(v), "n": len(v), "p25": percentile(v, 25)}
            for k, v in by_bucket.items()
        },
        "op": {k: {"median": median(v), "n": len(v)} for k, v in by_op.items()},
        "global": {
            "median": median(all_ms),
            "p25": percentile(all_ms, 25),
            "p90": percentile(all_ms, 90),
            "n": len(all_ms),
        },
    }


def expected_ms(baselines, problem):
    """Your personal par time for a problem of this shape."""
    f = describe(problem)
    b = baselines["bucket"].get(f["bucket"])
    if b and b["n"] >= MIN_BUCKET_N:
        return b["median"], f, "bucket"
    o = baselines["op"].get(problem["op"])
    if o and o["n"] >= MIN_BUCKET_N:
        return o["median"], f, "operation"
    return baselines["global"]["median"], f, "global"


def baseline_pool(sessions, upto_index, window=BASELINE_WINDOW):
    """Problems from the `window` scored sessions immediately before `upto_index`.

    Falls back to widening the window (and finally to everything available) so a
    freshly-started log still gets usable numbers.
    """
    prior = [s for s in sessions if s["index"] < upto_index and not s["abandoned"]]
    pool = collect_problems(prior[-window:])
    if len(pool) < 200:
        pool = collect_problems(prior)
    if len(pool) < 50:
        pool = collect_problems([s for s in sessions if not s["abandoned"]])
    return pool


# -------------------------------------------------------- session detail ----


def analyze_session(session, baselines):
    """Per-question timing breakdown for one game."""
    problems = session["problems"]
    if not problems:
        return None

    med = baselines["global"]["median"] or 1.0
    stall_line = med * STALL_FACTOR

    rows, cumulative = [], 0.0
    for p in problems:
        par, f, source = expected_ms(baselines, p)
        cumulative += p["ms"]
        delta = p["ms"] - par
        rows.append(
            {
                "n": p["n"],
                "text": p["text"],
                "op": p["op"],
                "a": p["a"],
                "b": p["b"],
                "answer": p["answer"],
                "ms": p["ms"],
                "think_ms": p.get("think_ms"),
                "type_ms": p.get("type_ms"),
                "keys": p.get("keys"),
                "fixes": p.get("fixes") or 0,
                "par_ms": par,
                "delta_ms": delta,
                "lost_ms": max(0.0, delta),
                "ratio": p["ms"] / par if par else 1.0,
                "bucket": f["bucket"],
                "label": f["label"],
                "par_source": source,
                "stall": p["ms"] >= stall_line,
                "cum_ms": cumulative,
                "elapsed_s": cumulative / 1000.0,
            }
        )

    times = [r["ms"] for r in rows]
    lost_total = sum(r["lost_ms"] for r in rows)
    net_delta = sum(r["delta_ms"] for r in rows)
    stalls = [r for r in rows if r["stall"]]

    # 30-second splits: how many questions landed in each block of the clock.
    block = 30.0
    n_blocks = max(1, int(round(session["duration"] / block)))
    splits = []
    for i in range(n_blocks):
        lo, hi = i * block, (i + 1) * block
        in_block = [r for r in rows if lo <= r["elapsed_s"] < hi]
        splits.append(
            {
                "label": "%d-%ds" % (int(lo), int(hi)),
                "count": len(in_block),
                "avg_ms": mean([r["ms"] for r in in_block]) if in_block else 0.0,
            }
        )

    # Longest run of consecutive questions solved at or under your median.
    best_streak = streak = 0
    for r in rows:
        if r["ms"] <= med:
            streak += 1
            best_streak = max(best_streak, streak)
        else:
            streak = 0

    op_rows = {}
    for op in OPS:
        items = [r for r in rows if r["op"] == op]
        if not items:
            continue
        op_rows[op] = {
            "count": len(items),
            "avg_ms": mean([r["ms"] for r in items]),
            "median_ms": median([r["ms"] for r in items]),
            "fastest_ms": min(r["ms"] for r in items),
            "slowest_ms": max(r["ms"] for r in items),
            "lost_ms": sum(r["lost_ms"] for r in items),
            "share": len(items) / len(rows),
        }

    slowest = sorted(rows, key=lambda r: r["ms"], reverse=True)[:8]
    costliest = sorted(rows, key=lambda r: r["lost_ms"], reverse=True)[:8]

    has_keystrokes = any(r["think_ms"] is not None for r in rows)
    think = [r["think_ms"] for r in rows if r["think_ms"] is not None]
    typing = [r["type_ms"] for r in rows if r["type_ms"] is not None]

    return {
        "index": session["index"],
        "file": session["file"],
        "label": session["datetime_display"],
        "date": session["date"],
        "time": session["time"],
        "score": session["score"],
        "duration": session["duration"],
        "rows": rows,
        "op_rows": op_rows,
        "splits": splits,
        "slowest": slowest,
        "costliest": costliest,
        "stalls": stalls,
        "median_ms": median(times),
        "mean_ms": mean(times),
        "fastest_ms": min(times),
        "slowest_ms": max(times),
        "p90_ms": percentile(times, 90),
        "stdev_ms": stdev(times),
        "consistency": (stdev(times) / mean(times)) if mean(times) else 0.0,
        "lost_ms": lost_total,
        "net_delta_ms": net_delta,
        "par_ms": sum(r["par_ms"] for r in rows),
        "stall_ms": sum(r["lost_ms"] for r in stalls),
        "stall_count": len(stalls),
        "best_streak": best_streak,
        "dead_time_ms": max(0.0, session["duration"] * 1000.0 - sum(times)),
        # Questions you would have gained had every solve hit your own par time.
        "score_if_par": (sum(r["lost_ms"] for r in rows) / med) if med else 0.0,
        "score_if_no_stalls": (sum(r["lost_ms"] for r in stalls) / med) if med else 0.0,
        "has_keystrokes": has_keystrokes,
        "think_avg_ms": mean(think) if think else None,
        "type_avg_ms": mean(typing) if typing else None,
        "fixes": sum(r["fixes"] for r in rows),
        "baseline_n": baselines["global"]["n"],
        "baseline_median_ms": med,
    }


# ------------------------------------------------------------ weaknesses ----

BUCKET_TIPS = {
    "mul": {
        2: "Doubling - should be reflex. If it is not, it is reading time, not maths.",
        3: "Double it, then add the original: 3x47 = 94 + 47.",
        4: "Double twice: 4x37 = 74 -> 148.",
        5: "Halve then append a zero: 5x86 = 86/2 = 43 -> 430.",
        6: "x3 then double, or x5 + itself: 6x47 = 235 + 47.",
        7: "Split as x5 + x2: 7x48 = 240 + 96 = 336. The 7s are the classic bottleneck.",
        8: "Double three times, or x10 - x2: 8x91 = 910 - 182 = 728.",
        9: "x10 minus itself: 9x33 = 330 - 33 = 297.",
        10: "Append a zero - this should never be slow.",
        11: "x10 plus itself: 11x76 = 760 + 76 = 836.",
        12: "x10 plus x2: 12x44 = 440 + 88 = 528.",
    },
    "div": {
        2: "Halve. Instant.",
        3: "Chunk the dividend into an obvious multiple of 3 plus the rest.",
        4: "Halve twice: 268/4 = 134 -> 67.",
        5: "Double then drop a zero: 185/5 = 370 -> 37.",
        6: "Divide by 2, then by 3.",
        7: "Learn 7x11..7x14 (77, 84, 91, 98) - the gap most people have. Then chunk: 371/7 = (350+21)/7 = 50+3.",
        8: "Halve three times: 600/8 = 300 -> 150 -> 75.",
        9: "Chunk to the nearest multiple of 9: 531/9 = (450+81)/9 = 50+9 = 59.",
        10: "Drop a zero.",
        11: "Chunk in 11x10 steps: 803/11 = (770+33)/11 = 70+3 = 73.",
        12: "Divide by 4 then by 3, or by 2, 2, 3.",
    },
}

GENERAL_TIPS = {
    "add_carry": (
        "Addition with a carry",
        "Round the awkward number to the nearest 10 or 100 and correct: "
        "81+94 = 81+100-6 = 175. Never add column-by-column right to left.",
    ),
    "add_flat": (
        "Addition without a carry",
        "These should be near-instant. Slow ones here are reading or typing time, "
        "so check whether you are starting to type before you have read both numbers.",
    ),
    "sub_borrow": (
        "Subtraction with a borrow",
        "Use complements instead of borrowing: 183-97 = 183-100+3 = 86. "
        "Alternatively count up from the smaller number.",
    ),
    "sub_flat": (
        "Subtraction without a borrow",
        "Digit-wise, left to right - no intermediate work needed.",
    ),
    "mul_big": (
        "Multiplying a large second operand",
        "Anchor to the nearest round number: 7x94 = 7x100 - 7x6 = 700-42 = 658.",
    ),
    "div_big": (
        "Dividing into a large quotient",
        "Peel off the biggest easy chunk first: 570/6 = (540+30)/6 = 90+5 = 95.",
    ),
}


def _bucket_tip(bucket, feature_label):
    kind = bucket.split("|")[0]
    if kind in ("mul", "div"):
        try:
            factor = int(bucket.split("|")[1][1:])
        except (IndexError, ValueError):
            factor = None
        tip = BUCKET_TIPS[kind].get(factor)
        if tip:
            return tip
        return GENERAL_TIPS["mul_big" if kind == "mul" else "div_big"][1]
    if kind == "add":
        carries = int(bucket.split("|")[1][1:])
        return GENERAL_TIPS["add_carry" if carries else "add_flat"][1]
    borrows = int(bucket.split("|")[1][1:])
    return GENERAL_TIPS["sub_borrow" if borrows else "sub_flat"][1]


def _representative_examples(samples, want=4):
    """Pick *typically* slow problems, not freak ones.

    The single slowest entry in a bucket is usually a one-off distraction (a 25s
    solve on an otherwise 3s shape), which makes a useless drill card. Sampling
    from the p70-p95 band gives problems that are reliably hard for you.
    """
    ordered = sorted(samples)  # (ms, text, answer)
    if not ordered:
        return []
    lo = int(len(ordered) * 0.70)
    hi = max(lo + 1, int(len(ordered) * 0.95))
    band = ordered[lo:hi] or ordered[-want:]
    out, seen = [], set()
    for ms, text, answer in reversed(band):
        if text in seen:
            continue
        seen.add(text)
        out.append({"text": text, "answer": answer, "ms": ms})
        if len(out) == want:
            break
    return out


def find_weaknesses(problems, baselines, top_n=8, min_n=MIN_BUCKET_N, per_run=50):
    """Buckets ranked by how much total time they cost you versus your own par."""
    med = baselines["global"]["median"] or 1.0
    groups = {}
    for p in problems:
        f = describe(p)
        g = groups.setdefault(
            f["bucket"],
            {
                "bucket": f["bucket"],
                "op": p["op"],
                "label": f["label"],
                "times": [],
                "examples": [],
            },
        )
        g["times"].append(p["ms"])
        g["examples"].append((p["ms"], p["text"], p["answer"]))

    out = []
    for g in groups.values():
        n = len(g["times"])
        if n < min_n:
            continue
        med_bucket = median(g["times"])
        # Cost is measured against your own global median: how much slower is a
        # question of this shape than a typical question, times how often it shows up.
        per_q_excess = med_bucket - med
        out.append(
            {
                "bucket": g["bucket"],
                "op": g["op"],
                "label": g["label"],
                "n": n,
                "median_ms": med_bucket,
                "mean_ms": mean(g["times"]),
                "p90_ms": percentile(g["times"], 90),
                "excess_ms": per_q_excess,
                "share": n / max(1, len(problems)),
                "total_cost_ms": per_q_excess * n,
                "per_run_ms": per_q_excess * (n / max(1, len(problems))) * per_run,
                "tip": _bucket_tip(g["bucket"], g["label"]),
                "examples": _representative_examples(g["examples"]),
            }
        )

    out.sort(key=lambda x: x["total_cost_ms"], reverse=True)
    return out[:top_n]


def factor_table(problems, op):
    """Per-factor speed for multiplication (2-12) or division divisors (2-12)."""
    by_factor = {}
    for p in problems:
        if p["op"] != op:
            continue
        f = describe(p)
        by_factor.setdefault(f["factor"], []).append(p["ms"])
    rows = []
    for factor, times in sorted(by_factor.items()):
        if len(times) < 3:
            continue
        rows.append(
            {
                "factor": factor,
                "n": len(times),
                "median_ms": median(times),
                "p90_ms": percentile(times, 90),
                "tip": BUCKET_TIPS["mul" if op == "multiplication" else "div"].get(
                    factor, ""
                ),
            }
        )
    return rows


# ----------------------------------------------------------- global stats ----


def time_of_day(sessions):
    buckets = {}
    for s in sessions:
        if s["hour"] is None or s["abandoned"]:
            continue
        key = s["hour"]
        buckets.setdefault(key, []).append(s["score"])
    return [
        {"hour": h, "n": len(v), "avg_score": mean(v), "best": max(v)}
        for h, v in sorted(buckets.items())
    ]


def rolling(values, window=10):
    out = []
    for i in range(len(values)):
        lo = max(0, i - window + 1)
        chunk = values[lo : i + 1]
        out.append(sum(chunk) / len(chunk))
    return out


def coaching(sessions, analysis, weaknesses, all_problems, baselines, per_run=50):
    """The prioritised 'do this to get faster' list, all derived from the log."""
    tips = []
    med = baselines["global"]["median"] or 1.0
    scored = [s for s in sessions if not s["abandoned"]]

    if analysis:
        # 1. Stalls: the single biggest, most fixable lever.
        if analysis["stall_count"]:
            tips.append(
                {
                    "kind": "stalls",
                    "title": "Kill the stalls before chasing raw speed",
                    "detail": (
                        "%d of your %d answers took over %.1fs (2x your %.1fs median). "
                        "Those alone cost %.1fs - roughly %.1f extra questions. "
                        "When a problem does not resolve within about a second, "
                        "reach for a decomposition instead of grinding it out."
                    )
                    % (
                        analysis["stall_count"],
                        len(analysis["rows"]),
                        med * STALL_FACTOR / 1000.0,
                        med / 1000.0,
                        analysis["stall_ms"] / 1000.0,
                        analysis["score_if_no_stalls"],
                    ),
                    "value_s": analysis["stall_ms"] / 1000.0,
                }
            )

        # 2. Consistency.
        if analysis["consistency"] > 0.55:
            tips.append(
                {
                    "kind": "consistency",
                    "title": "Your spread is wider than your average",
                    "detail": (
                        "Solve times ranged %.1fs to %.1fs (spread %.0f%% of the mean). "
                        "Your ceiling is already fast; the score is being set by the tail. "
                        "Practising at 90%% pace with zero stalls beats sprinting."
                    )
                    % (
                        analysis["fastest_ms"] / 1000.0,
                        analysis["slowest_ms"] / 1000.0,
                        analysis["consistency"] * 100,
                    ),
                    "value_s": 0.0,
                }
            )

        # 3. Fade across the clock.
        splits = [s for s in analysis["splits"] if s["count"]]
        if len(splits) >= 2:
            first, last = splits[0], splits[-1]
            if last["avg_ms"] > first["avg_ms"] * 1.15:
                tips.append(
                    {
                        "kind": "fade",
                        "title": "You slow down as the clock runs out",
                        "detail": (
                            "First %s averaged %.2fs per answer, final %s averaged %.2fs "
                            "(%.0f%% slower). That is fatigue or clock-watching, not maths. "
                            "Try 60s drills to train a flat pace."
                        )
                        % (
                            first["label"],
                            first["avg_ms"] / 1000.0,
                            last["label"],
                            last["avg_ms"] / 1000.0,
                            (last["avg_ms"] / first["avg_ms"] - 1) * 100,
                        ),
                        "value_s": 0.0,
                    }
                )
            elif first["avg_ms"] > last["avg_ms"] * 1.15:
                tips.append(
                    {
                        "kind": "warmup",
                        "title": "You start cold",
                        "detail": (
                            "First %s averaged %.2fs, final %s averaged %.2fs. "
                            "You are spending the opening block warming up - do 20 "
                            "throwaway problems before the run that counts."
                        )
                        % (
                            first["label"],
                            first["avg_ms"] / 1000.0,
                            last["label"],
                            last["avg_ms"] / 1000.0,
                        ),
                        "value_s": 0.0,
                    }
                )

        # 4. Keystroke-level signal, when the note carries it.
        if analysis["has_keystrokes"] and analysis["think_avg_ms"]:
            think = analysis["think_avg_ms"]
            typed = analysis["type_avg_ms"] or 0.0
            share = typed / (think + typed) if (think + typed) else 0.0
            if share > 0.38:
                tips.append(
                    {
                        "kind": "typing",
                        "title": "Typing is a real share of your clock",
                        "detail": (
                            "You averaged %.2fs thinking and %.2fs typing - %.0f%% of "
                            "each answer is keyboard time. Rest your fingers on the "
                            "number row and start typing the leading digit as soon as "
                            "you know it."
                        )
                        % (think / 1000.0, typed / 1000.0, share * 100),
                        "value_s": 0.0,
                    }
                )
            if analysis["fixes"] >= 4:
                tips.append(
                    {
                        "kind": "accuracy",
                        "title": "Corrections are leaking time",
                        "detail": (
                            "%d answers needed a backspace or retype. Each miskey costs "
                            "roughly half a second - about %.1fs across the game."
                        )
                        % (analysis["fixes"], analysis["fixes"] * 0.5),
                        "value_s": analysis["fixes"] * 0.5,
                    }
                )

        # 5. Dead time - clock spent neither thinking nor typing a logged answer.
        if analysis["dead_time_ms"] > 6000:
            tips.append(
                {
                    "kind": "deadtime",
                    "title": "Unaccounted clock time",
                    "detail": (
                        "%.1fs of the %ds run is not covered by a solved answer - the "
                        "final unsolved problem plus any pause. If you froze on one "
                        "problem, skipping is not an option in Zetamac, so train the "
                        "recovery: commit to a decomposition within a second."
                    )
                    % (analysis["dead_time_ms"] / 1000.0, analysis["duration"]),
                    "value_s": 0.0,
                }
            )

    # 6. The top structural weaknesses, phrased as drills.
    for w in weaknesses[:3]:
        if w["excess_ms"] <= 120:
            continue
        tips.append(
            {
                "kind": "bucket",
                "title": "Drill: %s %s" % (OP_EMOJI[w["op"]], w["label"]),
                "detail": (
                    "%.2fs median versus %.2fs overall, and it is %.0f%% of every game "
                    "- about %.1fs per run. %s"
                )
                % (
                    w["median_ms"] / 1000.0,
                    med / 1000.0,
                    w["share"] * 100,
                    w.get("per_run_ms", 0) / 1000.0,
                    w["tip"],
                ),
                "value_s": w.get("per_run_ms", 0) / 1000.0,
            }
        )

    # 7. Time of day.
    tod = time_of_day(scored)
    strong = [t for t in tod if t["n"] >= 8]
    if len(strong) >= 2:
        best = max(strong, key=lambda t: t["avg_score"])
        worst = min(strong, key=lambda t: t["avg_score"])
        if best["avg_score"] - worst["avg_score"] >= 2.0:
            tips.append(
                {
                    "kind": "schedule",
                    "title": "You are measurably better at %02d:00" % best["hour"],
                    "detail": (
                        "%02d:00 runs average %.1f (n=%d); %02d:00 runs average %.1f "
                        "(n=%d). Schedule the runs that matter accordingly."
                    )
                    % (
                        best["hour"],
                        best["avg_score"],
                        best["n"],
                        worst["hour"],
                        worst["avg_score"],
                        worst["n"],
                    ),
                    "value_s": 0.0,
                }
            )

    tips.sort(key=lambda t: t["value_s"], reverse=True)
    return tips
