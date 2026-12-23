"""Read-only provider connectivity test in a disposable cloud runner."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from prism.settings import now
from prism.sources import bond, market, social, valuation


def probe(task):
    name, fn, args = task
    try:
        data = fn(*args)
        dates = [r.get("date", r.get("published_at", "")) for r in data["rows"]]
        print(
            name,
            "rows",
            len(dates),
            "last",
            max(dates, default="-"),
            "warnings",
            data.get("warnings", [])[:3],
            flush=True,
        )
    except Exception as exc:
        print(name, type(exc).__name__, flush=True)


if __name__ == "__main__":
    today = now().date()
    lo, hi = (today - timedelta(days=8)).isoformat(), today.isoformat()
    tasks = [
        (code, valuation.fetch, (code, lo, hi)) for code in ("000300", "000905", "000852", "000001")
    ]
    tasks += [
        ("SSE/Cboe", market.fetch, ("ALL", lo, hi)),
        ("CSI reports", market.fetch, ("000300", lo, hi)),
        ("10Y", bond.fetch, ("ALL", lo, hi)),
        ("V2EX", social.fetch, ()),
    ]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(probe, tasks))
