import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import zetamac_core as core  # noqa: E402

FIXTURES = os.path.join(ROOT, "tests", "fixtures")


def read(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


def test_timed_note_parses_every_row():
    rows = core.parse_full_log(read("zetamac_timed.md"))
    assert [r["n"] for r in rows] == [1, 2, 3, 4, 5, 6]
    assert [r["op"] for r in rows] == [
        "addition", "addition", "multiplication", "division", "subtraction", "multiplication",
    ]


def test_timed_note_fields():
    rows = core.parse_full_log(read("zetamac_timed.md"))
    first, second = rows[0], rows[1]
    assert (first["a"], first["b"], first["answer"]) == (12, 34, 46)
    assert first["ms"] == 1500.0
    assert first["think_ms"] == 1000.0
    assert first["type_ms"] == 500.0
    assert first["keys"] == 2
    assert first["fixes"] == 0
    assert second["fixes"] == 1


def test_missing_keystroke_cells_become_none():
    row = core.parse_full_log(read("zetamac_timed.md"))[4]
    assert row["ms"] == 3000.0
    assert row["think_ms"] is None
    assert row["type_ms"] is None
    assert row["keys"] is None


def test_legacy_four_column_note_and_skipped_rows():
    rows = core.parse_full_log(read("zetamac_legacy.md"))
    # Unparseable problem text and a row with no time are dropped.
    assert [r["text"] for r in rows] == ["3 + 4", "15 × 3"]
    assert rows[1]["ms"] == 2500.0
    assert rows[0]["think_ms"] is None and rows[0]["keys"] is None


def test_table_after_full_log_section_is_ignored():
    rows = core.parse_full_log(read("zetamac_timed.md"))
    assert len(rows) == 6


def test_no_full_log_returns_empty():
    assert core.parse_full_log("---\nscore: 1\n---\nnothing here") == []
