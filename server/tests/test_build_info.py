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
