"""No network or real user data."""
import io
import json
import zipfile
from datetime import date, datetime

import pytest

from cloud import daily
from prism.db import Store


def test_restore_only_cloud_files(tmp_path):
    source = tmp_path / "source"
    db = Store(source)
    (source / "private.txt").write_text("skip me")
    cal = source / "szse-calendar"
    cal.mkdir()
    (cal / "2027-01.json").write_text("{}")
    data = daily.archive(source)
    dest = tmp_path / "dest"
    daily.restore(dest, data)
    assert Store(dest).salt == db.salt
    assert (dest / "szse-calendar" / "2027-01.json").exists()
    assert not (dest / "private.txt").exists()
    with pytest.raises(ValueError):
        daily.restore(dest, data)
    buf = io.BytesIO(data)
    with zipfile.ZipFile(buf, "a") as z:
        z.writestr("../extra", b"x")
    with pytest.raises(ValueError):
        daily.restore(tmp_path / "clean", buf.getvalue())
    assert not (tmp_path / "extra").exists()


def test_market_cutoff():
    days = (date(2026, 12, 18), date(2026, 12, 21))
    assert daily.expected(datetime(2026, 12, 21, 15, 14), days) == "2026-12-18"
    assert daily.expected(datetime(2026, 12, 21, 15, 15), days) == "2026-12-21"
    assert daily.expected(datetime(2026, 12, 20, 21), days) == "2026-12-18"
    with pytest.raises(ValueError):
        daily.expected(datetime(2027, 1, 4, 21), days)


def test_pack_offsets(tmp_path):
    (tmp_path / "b.bin").write_bytes(b"123")
    (tmp_path / "a.bin").write_bytes(b"ab")
    (tmp_path / "prism.sqlite").write_bytes(b"secret")
    blob = daily.pack(tmp_path, previous="seed")
    p = 4 + int.from_bytes(blob[:4], "big")
    assert json.loads(blob[4:p]) == {
        "previous": "seed",
        "entries": {"a.bin": 2, "b.bin": 3},
    }
    assert blob[p:] == b"ab123"


def test_redirect_does_not_forward_credentials(monkeypatch):
    def reject(method, url, **kwargs):
        assert method == "GET" and url.startswith(daily.SITE + "/api/")
        assert kwargs["allow_redirects"] is False
        return type("Response", (), {"status_code": 307})()

    monkeypatch.setattr(daily.requests, "request", reject)
    with pytest.raises(RuntimeError, match="307"):
        daily.request("/api/checkpoint/seed", "placeholder")
