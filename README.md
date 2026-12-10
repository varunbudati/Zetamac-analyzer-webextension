# 🧠 Zetamac → Obsidian

Export every [Zetamac](https://arithmetic.zetamac.com/) run to your Obsidian vault as a
markdown note, then analyse **exactly where each second went** — per question, against
your own history.

---

## What it tells you

Zetamac gives you a score. This gives you the reason for it.

**Per question, for any run:**

| | |
|---|---|
| **Time** | total seconds on that problem |
| **Think** | problem appeared → your first keystroke (the arithmetic) |
| **Type** | first keystroke → answer complete (the keyboard) |
| **Keys / Fixes** | keystrokes used, and how many were wasted on corrections |
| **Par** | your own median for problems of that *shape* — not a generic benchmark |
| **Delta** | how far above or below par this answer landed |

Think-vs-type is the useful split: it separates "I could not do the maths" from
"I could not type it fast enough". Zetamac itself reports neither.

**Per run:** a bar chart of every question in order with your median and stall line
drawn across it, cumulative pace against par, 30-second splits, and the answers that
actually cost you the score.

**Across runs:** which *shapes* of problem are slow for you — `÷ 8, 2-digit quotient`,
`12 × 2-digit`, `3-digit subtraction, 2 borrows` — ranked by seconds lost per game, each
with the decomposition trick that fixes it, plus a drill deck of real problems from your
own logs.

---

## Dashboard

Four tabs, keyboard driven (`1`–`4` to switch, `←`/`→` to step through games, `/` to search):

- **Last Game** — the per-question breakdown described above
- **Progress** — score and speed trends with 10-run rolling averages, speed by operation, score by time of day
- **Patterns** — costliest problem shapes, factor-by-factor speed for × and ÷ (2–12), drill deck
- **History** — every run, sortable and searchable; "open" jumps to that game's breakdown

Deep-linkable: `zetamac_progression.html#pat` opens straight to Patterns.

---

## Install

### 1. Load the extension

1. Clone this repo.
2. `chrome://extensions/` → enable **Developer mode** → **Load unpacked** → pick `extension/`.
3. Copy the **Extension ID** from the extension's card.

### 2. Register the native messaging host

```powershell
cd native-host
.\install.ps1 -ExtensionId "YOUR_EXTENSION_ID"
```

Then restart Chrome (`chrome://restart`).

### 3. Configure

Click the extension icon, set **Obsidian Vault Folder** to an absolute path
(e.g. `C:\Users\you\Obsidian\Zetamac`), **Save Settings**, then **Test Connection** —
it should report `✅ Direct Write Success!`.

The popup also shows your last run at a glance: score, median, think/type split, and
your three slowest problems, and carries a **Skip abandoned runs** toggle (on by
default) so accidental starts never reach the vault.

---

## Analysing

**From the extension:** click **📊 View Progression Dashboard**.

**From the terminal:**

```bash
python analyze.py                 # summary + dashboard for the default vault
python analyze.py --last          # per-question breakdown of the most recent game
python analyze.py --last 3        # ...of the game three runs back
python analyze.py --no-open       # build the dashboard, do not launch a browser
python analyze.py --prune         # list accidental starts (dry run)
python analyze.py --prune --yes   # move them into <vault>/abandoned/
python analyze.py "C:\path\to\vault"
```

`--last` prints the whole game in the terminal — every question with its time, your par,
the delta, and an inline bar profile — followed by clock splits, the most expensive
answers, and a ranked list of what to work on.

The dashboard is written to `<vault>/analysis/zetamac_progression.html`.

---

## How the numbers are computed

- **Par** is the median time you have historically taken on problems of the same
  *structure*: operation, operand size, whether a carry or borrow is involved, and for
  × and ÷ which of the 2–12 factors is in play. It is built from the 30 runs preceding
  the game being analysed, so it tracks your current ability rather than where you
  started. Buckets with fewer than 6 samples fall back to the operation median.
- **Stall** = an answer at or above 2× your median. These are usually where a run is lost.
- **Lost to slow solves** = the sum of every answer's time above its par, converted into
  "questions you would have gained" at your median pace.
- **Accidental starts** — the page opened, the clock ran out with nobody playing —
  are excluded from every statistic. They are detected by rate, not raw score: a run
  counts as abandoned if nothing was solved, or if fewer than 10 answers came in at
  worse than 10s each. Real runs sit at 2-4s per answer, so a genuinely bad short
  game is never mistaken for one. The extension refuses to log them at all (toggle
  in the popup), and `--prune` relocates any already in the vault.
- Drill-deck examples are sampled from the p70–p95 band of a bucket, not the single
  slowest entry — one 25-second distraction is not a skill gap.

---

## Layout

```
zetamac_core.py         parsing + shared statistics helpers
zetamac_insights.py     baselines, per-game analysis, weakness buckets, coaching
zetamac_dashboard.py    HTML dashboard renderer
analyze.py              CLI
extension/              Chrome extension (MV3)
  interceptor.js          MAIN world: hooks jQuery.ajax to capture the /log POST
  content.js              isolated world: keystroke timing, config capture, markdown
  background.js           service worker: native messaging + downloads fallback
native-host/            Chrome native messaging host (writes notes, builds dashboards)
```

The analyzer lives in one place — the native host imports the same modules the CLI uses,
so the extension button and `analyze.py` can never drift apart.

---

## Notes on the note format

Each session note carries YAML frontmatter (`score`, `duration`, `median_time_ms`,
`think_avg_ms`, `type_avg_ms`, `stalls`, `config_key`, `mode`, per-operation counts and
averages), a sparkline of every question's time, summary and pace tables, the slowest
problems, the full per-question log, and generated advice. Older notes without the
keystroke columns still parse — the timing panels simply stay empty for those runs.

`mode` records the game's real configuration (operand ranges and duration) read from the
page, so runs played on different settings stay distinguishable.

---

## Running tests

```bash
pip install pytest
python -m pytest
```

The tests use small synthetic notes in `tests/fixtures/`, not your vault.

---

## Credits

Built on [theriley106/zetamac-analyzer](https://github.com/theriley106/zetamac-analyzer),
extended from its HTTP/Lambda export to local Obsidian integration, per-question keystroke
timing, and personal-baseline analysis.
