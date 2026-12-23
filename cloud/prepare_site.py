"""Prepare a new, clean Sites source directory. Never upload a personal Facet workspace."""

import argparse
import gzip
import json
import shutil
from pathlib import Path

from cloud.daily import validate

ROOT = Path(__file__).resolve().parents[1]
SHARED = (
    "charts.js",
    "desk.css",
    "grain.svg",
    "hero.css",
    "mark.svg",
    "report.css",
    "vendor",
)
DOCS = (
    "ai",
    "backtesting",
    "bond",
    "data-dictionary",
    "frenzy-sources",
    "frenzy",
    "bottom",
    "indicators",
    "market-sources",
    "opinion-sources",
    "pb-archive",
    "research",
    "sentiment",
    "setup",
    "social-datasets",
    "social-sources",
    "valuation-sources",
)


def prepare(target, feed):
    asof = json.loads(gzip.decompress((feed / "000300-desk.bin").read_bytes()))["asof"]
    validate(feed, asof)
    if not target.is_dir() or not (target / ".openai/hosting.json").is_file():
        raise ValueError(
            "Initialize the Sites project with its own hosting manifest first"
        )
    if any((target / d).exists() for d in ("public", "worker", "tools")):
        raise ValueError("Use a clean staging directory")
    src = ROOT / "cloud/site"
    for name in ("public", "worker", "tools"):
        shutil.copytree(src / name, target / name)
    shutil.copyfile(src / "package.json", target / "package.json")
    public = target / "public"
    for name in SHARED:
        path = ROOT / "web" / name
        if path.is_dir():
            shutil.copytree(path, public / name)
        else:
            shutil.copyfile(path, public / name)
    (public / "terminal").mkdir()
    shutil.copyfile(public / "index.html", public / "terminal/index.html")
    (public / "docs").mkdir()
    for key in DOCS:
        shutil.copyfile(ROOT / f"docs/{key}.md", public / f"docs/{key}.md")
    (public / "feed").mkdir()
    for item in feed.glob("*.bin"):
        shutil.copyfile(item, public / "feed" / item.name)
    stamp = json.loads(gzip.decompress((feed / "meta.bin").read_bytes()))["now"]
    worker = target / "worker/index.js"
    lines = worker.read_text("utf8").splitlines()
    idx = next(i for i, line in enumerate(lines) if line.startswith("const seed = "))
    lines[idx] = (
        "const seed = " + json.dumps(dict(id="seed", asof=asof, generated=stamp)) + ";"
    )
    worker.write_text("\n".join(lines) + "\n", encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path)
    parser.add_argument("feed", type=Path)
    args = parser.parse_args()
    prepare(args.target, args.feed)
