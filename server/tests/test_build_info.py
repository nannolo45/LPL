# SPDX-License-Identifier: GPL-3.0-or-later
"""The build the server reports: the image's VERSION.json wins over (stale) environment variables."""
import json


def test_version_file_wins_over_env(tmp_path, monkeypatch):
    from lpl import api
    f = tmp_path / "VERSION.json"
    f.write_text(json.dumps({"sha": "d926804abcdef", "date": "2026-12-03T18:18:00Z"}))
    monkeypatch.setenv("LPL_VERSION_FILE", str(f))
    monkeypatch.setenv("LPL_GIT_SHA", "ef89485aaaaaa")  # left over from the first container
    assert api.build_info() == {"sha": "d926804", "date": "2026-12-03T18:18:00Z"}
    monkeypatch.setenv("LPL_VERSION_FILE", str(tmp_path / "missing.json"))
    assert api.build_info()["sha"] == "ef89485"


def test_diag_times_the_usual_questions(client):
    """GET /api/diag: seconds for the library's queries and the disk, load, memory, the last scan (for "LPL is slow")."""
    d = client.get("/api/diag").json()
    for k in ("query_all", "query_3_stars", "status", "stat_200_photo_files", "read_40_thumbnails"):
        assert "seconds" in d[k], d[k]
    assert d["query_all"]["photos"] >= 3 and d["query_all"]["rows"] >= 3
    assert d["scan"].get("last_seconds") is not None and "build" in d
