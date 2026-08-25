#!/usr/bin/env python3
"""
Zetamac Progression Analyzer (CLI)

    python analyze.py                     # summary + dashboard for the default vault
    python analyze.py "C:\\path\\to\\vault"  # a different folder
    python analyze.py --last              # per-question breakdown of the most recent game
    python analyze.py --last 3            # ...of the game 3 runs ago
    python analyze.py --no-open           # build the dashboard without launching a browser
"""

import os
import sys
import argparse
import textwrap
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import zetamac_core as core
import zetamac_insights as insights
from zetamac_dashboard import generate_dashboard, OUTPUT_HTML_NAME

if sys.platform == "win32":
    import io

    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

BAR = "=" * 62
DASH = "-" * 62


def sparkline(values, width=48):
    blocks = "\u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588"
    if not values:
        return ""
    vals = values[-width:]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    return "".join(blocks[min(7, int((v - lo) / span * 7.99))] for v in vals)


def print_summary(sessions):
    scored = [s for s in sessions if not s["abandoned"]]
    if not scored:
        print("[-] No scored sessions found.")
        return
    scores = [s["score"] for s in scored]
    speeds = [s["avg_time_ms"] for s in scored if s["avg_time_ms"]]
    pb = max(scores)
    pb_session = next(s for s in scored if s["score"] == pb)

    print("\n" + BAR)
    print("   ZETAMAC PROGRESSION SUMMARY")
    print(BAR)
    print("  Runs logged        %d  (%d abandoned)" % (len(scored), len(sessions) - len(scored)))
    print("  Personal best      %d      set %s" % (pb, pb_session["datetime_display"]))
    print("  Average score      %.1f" % (sum(scores) / len(scores)))
    print("  Average solve      %.2fs per answer" % (core.mean(speeds) / 1000.0))
    last10 = scores[-10:]
    prev10 = scores[-20:-10] or last10
    delta = core.mean(last10) - core.mean(prev10)
    print("  Last 10 runs       %.1f  (%+.1f vs the 10 before)" % (core.mean(last10), delta))
    print("  Trend              %s" % sparkline(scores))
    print(DASH)

    pool = insights.collect_problems([s for s in scored if s["problems"]][-60:])
    if not pool:
        print("  (no per-question data yet)")
        print(BAR + "\n")
        return
    baselines = insights.build_baselines(pool)
    per_run = insights.questions_per_run(scored[-60:])
    print("  OPERATIONS (last 60 runs)")
    for op in core.OPS:
        items = [p["ms"] for p in pool if p["op"] == op]
        if not items:
            continue
        print(
            "   %-15s %5d solved   median %.2fs   p90 %.2fs"
            % (op.capitalize(), len(items), core.median(items) / 1000, core.percentile(items, 90) / 1000)
        )
    print(DASH)
    print("  COSTLIEST PROBLEM SHAPES")
    for w in insights.find_weaknesses(pool, baselines, top_n=6, per_run=per_run):
        print(
            "   %-34s median %.2fs  (%+.2fs)  ~%.1fs/run"
            % (w["label"], w["median_ms"] / 1000, w["excess_ms"] / 1000, w["per_run_ms"] / 1000)
        )
    print(BAR + "\n")


def print_last_game(sessions, back=0):
    detailed = [s for s in sessions if not s["abandoned"] and s["problems"]]
    if not detailed:
        print("[-] No session with per-question detail found.")
        return
    idx = len(detailed) - 1 - back
    if idx < 0:
        print("[-] Only %d detailed sessions available." % len(detailed))
        return
    session = detailed[idx]
    baselines = insights.build_baselines(insights.baseline_pool(sessions, session["index"]))
    a = insights.analyze_session(session, baselines)

    print("\n" + BAR)
    print("   GAME BREAKDOWN  -  %s   score %d" % (a["label"], a["score"]))
    print(BAR)
    print(
        "  median %.2fs   mean %.2fs   fastest %.2fs   slowest %.2fs   p90 %.2fs"
        % (
            a["median_ms"] / 1000,
            a["mean_ms"] / 1000,
            a["fastest_ms"] / 1000,
            a["slowest_ms"] / 1000,
            a["p90_ms"] / 1000,
        )
    )
    print(
        "  lost to slow solves %.1fs  (~%.1f questions)   stalls %d   best streak %d"
        % (a["lost_ms"] / 1000, a["score_if_par"], a["stall_count"], a["best_streak"])
    )
    print(DASH)

    width = 34
    peak = max(r["ms"] for r in a["rows"]) or 1
    print("  #   PROBLEM            TIME    PAR   DELTA   PROFILE")
    for r in a["rows"]:
        bar = "\u2588" * max(1, int(r["ms"] / peak * width))
        mark = " !" if r["stall"] else ("  " if r["delta_ms"] <= 0 else " .")
        print(
            "  %-3d %-16s %6.2f %6.2f %+7.2f%s %s"
            % (
                r["n"],
                r["text"],
                r["ms"] / 1000,
                r["par_ms"] / 1000,
                r["delta_ms"] / 1000,
                mark,
                bar,
            )
        )
    print(DASH)
    print("  PACE ACROSS THE CLOCK")
    for s in a["splits"]:
        print(
            "   %-10s %2d answers   avg %.2fs  %s"
            % (s["label"], s["count"], s["avg_ms"] / 1000, "\u2588" * s["count"])
        )
    print(DASH)
    print("  MOST EXPENSIVE ANSWERS (vs your own par)")
    for r in a["costliest"][:5]:
        if r["lost_ms"] <= 0:
            continue
        print(
            "   %-16s %5.2fs   par %.2fs   +%.2fs   [%s]"
            % (r["text"], r["ms"] / 1000, r["par_ms"] / 1000, r["lost_ms"] / 1000, r["label"])
        )
    print(DASH)

    pool = insights.collect_problems([s for s in sessions if not s["abandoned"] and s["problems"]][-60:])
    recent_baselines = insights.build_baselines(pool)
    detailed_recent = [s for s in sessions if not s["abandoned"] and s["problems"]][-60:]
    per_run = insights.questions_per_run(detailed_recent)
    weaknesses = insights.find_weaknesses(pool, recent_baselines, per_run=per_run)
    print("  HOW TO GET FASTER")
    for i, tip in enumerate(
        insights.coaching(sessions, a, weaknesses, pool, recent_baselines, per_run=per_run)[:6], 1
    ):
        print("   %d. %s" % (i, tip["title"]))
        for line in textwrap.wrap(tip["detail"], width=68):
            print("      " + line)
    print(BAR + "\n")


def prune_abandoned(sessions, vault_path, apply=False):
    """List (or move) accidental starts.

    Notes are moved into <vault>/abandoned/, never deleted - scan_vault does not
    recurse, so relocating a note is enough to take it out of the analysis, and
    dragging it back undoes this completely.
    """
    junk = [s for s in sessions if s["abandoned"]]
    if not junk:
        print("[+] No accidental starts found.")
        return 0

    print("\n" + BAR)
    print("   ACCIDENTAL STARTS  -  %d note%s" % (len(junk), "" if len(junk) == 1 else "s"))
    print(BAR)
    for s in junk:
        why = "nothing solved" if s["score"] == 0 else (
            "%d solved at %.1fs each" % (s["score"], s["avg_time_ms"] / 1000.0)
        )
        print("  %-22s  %s" % (s["datetime_display"], why))
    print(DASH)

    if not apply:
        print("  Dry run. Re-run with --prune --yes to move these into:")
        print("    %s" % os.path.join(vault_path, "abandoned"))
        print(BAR + "\n")
        return 0

    dest = os.path.join(vault_path, "abandoned")
    os.makedirs(dest, exist_ok=True)
    moved = 0
    for s in junk:
        target = os.path.join(dest, s["file"])
        if os.path.exists(target):
            print("  [skip] already present: %s" % s["file"])
            continue
        try:
            os.replace(s["path"], target)
            moved += 1
        except OSError as e:
            print("  [fail] %s: %s" % (s["file"], e))
    print("  Moved %d note%s to %s" % (moved, "" if moved == 1 else "s", dest))
    print(BAR + "\n")
    return moved


def main():
    ap = argparse.ArgumentParser(add_help=True, description="Zetamac progression analyzer")
    ap.add_argument("vault", nargs="?", default=core.DEFAULT_VAULT_PATH)
    ap.add_argument("--last", nargs="?", const=0, type=int, metavar="N",
                    help="print a per-question breakdown of the most recent game (or N runs back)")
    ap.add_argument("--no-open", action="store_true", help="do not launch the browser")
    ap.add_argument("--no-dashboard", action="store_true", help="terminal output only")
    ap.add_argument("--prune", action="store_true",
                    help="list accidental starts (0 solved, or a few answers at a walked-away pace)")
    ap.add_argument("--yes", action="store_true",
                    help="with --prune, actually move those notes into <vault>/abandoned/")
    args = ap.parse_args()

    vault = args.vault
    if not os.path.isdir(vault):
        print("[-] Directory does not exist: %s" % vault)
        sys.exit(1)

    sessions = core.scan_vault(vault)
    if not sessions:
        print("[-] No Zetamac session notes found in %s" % vault)
        sys.exit(0)

    if args.prune:
        prune_abandoned(sessions, vault, apply=args.yes)
        if not args.yes:
            sys.exit(0)
        sessions = core.scan_vault(vault)

    if args.last is not None:
        print_last_game(sessions, back=args.last)
    else:
        print_summary(sessions)

    if not args.no_dashboard:
        out = os.path.join(vault, "analysis", OUTPUT_HTML_NAME)
        generate_dashboard(sessions, out)
        print("[+] Dashboard: %s" % out)
        if not args.no_open:
            try:
                webbrowser.open("file:///" + os.path.abspath(out).replace("\\", "/"))
            except Exception:
                print("[*] Open it manually to view the charts.")


if __name__ == "__main__":
    main()
