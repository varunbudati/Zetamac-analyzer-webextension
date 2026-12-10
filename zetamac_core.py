#!/usr/bin/env python3
"""
zetamac_core - parsing + analytics for Zetamac session notes.

Single source of truth shared by analyze.py (CLI) and native-host/write_file.py
(the Chrome native messaging host). Nothing in here prints to stdout: the native
host speaks a length-prefixed binary protocol on stdout, so chatter goes to stderr.
"""

import os
import re
import sys
import math
from datetime import datetime

# Override with the ZETAMAC_VAULT_DIR environment variable.
DEFAULT_VAULT_PATH = os.environ.get("ZETAMAC_VAULT_DIR") or r"C:\Users\varun\OneDrive\Documents\Obsidian\Me\DailyLogs\Zetamac"

OPS = ["addition", "subtraction", "multiplication", "division"]
OP_EMOJI = {
    "addition": "\u2795",
    "subtraction": "\u2796",
    "multiplication": "\u2716\ufe0f",
    "division": "\u2797",
}
# How many recent sessions get full per-question detail embedded in the dashboard.
# Older sessions still feed baselines, trends and pattern analysis.
DETAIL_SESSIONS = 40

# An accidental start - the page was opened and the clock ran out with nobody
# there. Detected by rate rather than raw score so a legitimate short game is
# never mistaken for one: real runs sit around 2-4s per answer, a walked-away
# tab sits above 10s. Both conditions must hold.
ABANDONED_MAX_SCORE = 10
ABANDONED_MIN_AVG_MS = 10000


def log(msg):
    """Progress chatter. stderr only - stdout is reserved for the native host."""
    sys.stderr.write(str(msg) + "\n")


# ---------------------------------------------------------------- parsing ----

FRONTMATTER_RE = re.compile(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n", re.S)


def _coerce(val):
    val = val.strip()
    if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
        val = val[1:-1]
    if val.startswith("[") and val.endswith("]"):
        return [x.strip() for x in val[1:-1].split(",") if x.strip()]
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        pass
    return val


def parse_frontmatter(content):
    """Parse the leading YAML block only - unlike a naive split on '---'."""
    m = FRONTMATTER_RE.match(content)
    if not m:
        return None
    data = {}
    for line in m.group(1).split("\n"):
        line = line.rstrip()
        if not line or line.lstrip().startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        data[key.strip()] = _coerce(val)
    return data


def _to_int(text):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return None


def _to_ms(text):
    """'2.8s' / '2.8' / '2800ms' -> 2800.0"""
    if text is None:
        return None
    t = str(text).strip()
    if not t or t in {"-", "\u2013", "\u2014"}:
        return None
    m = re.match(r"^([\d.]+)\s*(ms|s)?$", t)
    if not m:
        return None
    val = float(m.group(1))
    return val if m.group(2) == "ms" else val * 1000.0


PROBLEM_RE = re.compile(r"^\s*(\d+)\s*([+\-\u2212*x\u00d7/\u00f7])\s*(\d+)\s*$")

OP_FROM_CHAR = {
    "+": "addition",
    "-": "subtraction",
    "\u2212": "subtraction",
    "*": "multiplication",
    "x": "multiplication",
    "\u00d7": "multiplication",
    "/": "division",
    "\u00f7": "division",
}


def parse_problem_text(text):
    m = PROBLEM_RE.match(text.replace(",", ""))
    if not m:
        return None
    return {"a": int(m.group(1)), "b": int(m.group(3)), "op": OP_FROM_CHAR[m.group(2)]}


def _split_row(line):
    line = line.strip()
    if not line.startswith("|"):
        return None
    return [c.strip() for c in line.strip("|").split("|")]


def parse_full_log(content):
    """Per-question rows from the '## Full Log' table.

    The column layout is read from the header row, so the original 4-column notes
    and the newer extended ones (think / type / keys / fixes) both parse.
    """
    idx = content.find("Full Log")
    if idx == -1:
        return []
    body = content[idx:]
    end = body.find("\n## ", 1)
    if end != -1:
        body = body[:end]

    header = None
    problems = []
    for line in body.split("\n"):
        cells = _split_row(line)
        if not cells:
            continue
        if set("".join(cells)) <= set("-: "):
            continue  # separator row
        low = [c.lower() for c in cells]
        if header is None:
            if "problem" in low:
                header = low
            continue
        row = dict(zip(header, cells))
        parsed = parse_problem_text(row.get("problem", ""))
        if not parsed:
            continue
        ms = _to_ms(row.get("time"))
        if ms is None:
            continue
        answer = _to_int(row.get("answer"))
        problems.append(
            {
                "n": _to_int(row.get("#")) or (len(problems) + 1),
                "text": row.get("problem", "").strip(),
                "op": parsed["op"],
                "a": parsed["a"],
                "b": parsed["b"],
                "answer": answer if answer is not None else 0,
                "ms": ms,
                "think_ms": _to_ms(row.get("think")),
                "type_ms": _to_ms(row.get("type")),
                "keys": _to_int(row.get("keys")),
                "fixes": _to_int(row.get("fixes")) or 0,
            }
        )
    return problems


def parse_session(filepath):
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except OSError as e:
        log("[-] Could not read %s: %s" % (filepath, e))
        return None

    fm = parse_frontmatter(content)
    if not fm or "score" not in fm or "date" not in fm:
        return None

    date_str = str(fm.get("date", "")).strip()
    time_str = str(fm.get("time", "00:00")).replace("-", ":").strip()
    try:
        stamp = datetime.strptime("%s %s" % (date_str, time_str[:5]), "%Y-%m-%d %H:%M")
    except ValueError:
        stamp = None

    session = {
        "file": os.path.basename(filepath),
        "path": filepath,
        "date": date_str,
        "time": time_str,
        "datetime_display": "%s %s" % (date_str, time_str),
        "sort_key": stamp.isoformat() if stamp else "%s %s" % (date_str, time_str),
        "hour": stamp.hour if stamp else None,
        "weekday": stamp.strftime("%a") if stamp else None,
        "score": int(fm.get("score", 0) or 0),
        "duration": int(fm.get("duration", 120) or 120),
        "avg_time_ms": float(fm.get("avg_time_ms", 0) or 0),
        "config_key": str(fm.get("config_key", "") or ""),
        "mode": str(fm.get("mode", "") or ""),
        "problems": parse_full_log(content),
    }
    for op in OPS:
        session["%s_count" % op] = int(fm.get("%s_count" % op, 0) or 0)
        session["%s_avg_ms" % op] = float(fm.get("%s_avg_ms" % op, 0) or 0)
    session["rate"] = (
        session["score"] / session["duration"] * 60.0 if session["duration"] else 0.0
    )
    session["abandoned"] = is_abandoned(session)
    return session


def scan_vault(vault_path):
    sessions = []
    if not os.path.isdir(vault_path):
        log("[-] Vault path does not exist: %s" % vault_path)
        return sessions
    log("[+] Scanning %s" % vault_path)
    for filename in sorted(os.listdir(vault_path)):
        if not filename.endswith(".md"):
            continue
        if not filename.startswith("Zetamac") or filename == "Template.md":
            continue
        if "Test Connection" in filename:
            continue
        s = parse_session(os.path.join(vault_path, filename))
        if s:
            sessions.append(s)
    sessions.sort(key=lambda s: s["sort_key"])
    for i, s in enumerate(sessions):
        s["index"] = i
    return sessions


# ------------------------------------------------------- problem features ----


def carries_in_addition(a, b):
    """Number of digit positions that generate a carry."""
    n, carry = 0, 0
    while a > 0 or b > 0:
        total = (a % 10) + (b % 10) + carry
        carry = 1 if total >= 10 else 0
        n += carry
        a //= 10
        b //= 10
    return n


def borrows_in_subtraction(a, b):
    """Number of digit positions that require a borrow for a - b."""
    n, borrow = 0, 0
    while b > 0 or borrow:
        top = (a % 10) - borrow
        bottom = b % 10
        if top < bottom:
            borrow, n = 1, n + 1
        else:
            borrow = 0
        a //= 10
        b //= 10
    return n


def digits(n):
    return len(str(abs(int(n))))


def describe(p):
    """Structural features of one problem - drives bucketing, tips and drills."""
    op, a, b, ans = p["op"], p["a"], p["b"], p["answer"]
    f = {"op": op}
    if op == "addition":
        f["carries"] = carries_in_addition(a, b)
        f["size"] = digits(max(a, b))
        f["bucket"] = "add|c%d|d%d" % (f["carries"], f["size"])
        f["label"] = "%d-digit addition, %s" % (
            f["size"],
            "no carry" if not f["carries"]
            else ("1 carry" if f["carries"] == 1 else "%d carries" % f["carries"]),
        )
    elif op == "subtraction":
        f["borrows"] = borrows_in_subtraction(a, b)
        f["size"] = digits(a)
        f["bucket"] = "sub|b%d|d%d" % (f["borrows"], f["size"])
        f["label"] = "%d-digit subtraction, %s" % (
            f["size"],
            "no borrow" if not f["borrows"]
            else ("1 borrow" if f["borrows"] == 1 else "%d borrows" % f["borrows"]),
        )
    elif op == "multiplication":
        f["factor"], f["other"] = a, b
        f["size"] = digits(b)
        f["bucket"] = "mul|f%d|d%d" % (a, f["size"])
        f["label"] = "%d \u00d7 %d-digit" % (a, f["size"])
    else:
        f["factor"], f["other"] = b, a
        f["size"] = digits(ans) if ans else digits(a)
        f["bucket"] = "div|f%d|d%d" % (b, f["size"])
        f["label"] = "\u00f7 %d, %d-digit quotient" % (b, f["size"])
    return f


# ------------------------------------------------------------- statistics ----


def median(values):
    vals = sorted(values)
    n = len(vals)
    if n == 0:
        return 0.0
    mid = n // 2
    return float(vals[mid]) if n % 2 else (vals[mid - 1] + vals[mid]) / 2.0


def percentile(values, p):
    vals = sorted(values)
    if not vals:
        return 0.0
    k = (len(vals) - 1) * (p / 100.0)
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    if lo == hi:
        return float(vals[lo])
    return vals[lo] * (hi - k) + vals[hi] * (k - lo)


def stdev(values):
    n = len(values)
    if n < 2:
        return 0.0
    mean = sum(values) / n
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))


def mean(values):
    return sum(values) / len(values) if values else 0.0


def is_abandoned(session):
    """True for accidental starts: nothing solved, or a couple of answers at a
    pace that means the tab was left running rather than played."""
    if session["score"] <= 0:
        return True
    return (
        session["score"] < ABANDONED_MAX_SCORE
        and session["avg_time_ms"] > ABANDONED_MIN_AVG_MS
    )


def played(sessions):
    """Sessions that represent an actual attempt."""
    return [s for s in sessions if not s["abandoned"]]
