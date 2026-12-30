# SPDX-License-Identifier: GPL-3.0-or-later
"""The Date filter: years, months, days and "none" (no capture time); OR within, AND with the rest."""
import pytest

from lpl import db


@pytest.fixture()
def dated(client):
    rows = [("a", "2025-12-31T23:59:59", 5), ("b", "2026-01-01T00:00:00", 1), ("c", "2026-12-01T10:00:00", 5),
            ("d", "2026-12-30T08:00:00", 1), ("e", "2026-12-30T23:59:59", 5), ("f", None, 0)]
    with db.write_lock:
        c = db.conn()
        for n, taken, rating in rows:
            c.execute("INSERT INTO photos(relpath, folder, filename, ext, size, mtime, taken, rating, first_seen, import_ts) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("dates/" + n, "dates", n, "raf", 1, 1.0, taken, rating, 1.0, 1.0))
        c.commit()
    yield client
    with db.write_lock:
        db.conn().execute("DELETE FROM photos WHERE folder='dates'")
        db.conn().commit()


def names(c, *dates, **f):
    r = c.post("/api/photos/query", json={"filters": dict(folder="dates", dates=list(dates), **f), "limit": 100}).json()
    return "".join(sorted(p["filename"] for p in r["items"]))


def test_year_month_day(dated):
    assert names(dated, "2026") == "bcde"
    assert names(dated, "2026-12") == "cde"
    assert names(dated, "2026-12-30") == "de"
    assert names(dated) == "abcdef"


def test_any_of_them_and_other_filters(dated):
    assert names(dated, "2025", "2026-12-01") == "ac"
    assert names(dated, "none") == "f"
    assert names(dated, "none", "2025") == "af"
    assert names(dated, "2026", ratings=[5]) == "ce"


def test_malformed_dates_are_ignored(dated):
    assert names(dated, "20", "2026-1", "x' OR 1", "2025") == "a"


def test_facets_and_series_match(dated):
    d = {x["v"]: x["n"] for x in dated.get("/api/facets").json()["dates"]}
    assert d["2026-12-30"] == 2 and d["2025-12-31"] == 1 and d["none"] >= 1
    sid = dated.post("/api/series", json={"name": "dates-s", "ids": []}).json()["id"]
    r = dated.post("/api/series/%d/match" % sid, json={"filters": {"dates": ["2026"]}})
    assert r.status_code == 200, r.text
