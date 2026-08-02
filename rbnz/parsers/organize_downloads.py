"""One-off: sort downthemall's flat download folder into data/raw/<code>/<date>/.

Run after a manual browser + downthemall bulk download lands in
data/raw/downthemall/. Moves each file into the project's dated-snapshot layout,
keyed by RBNZ series code from the Data file index page.
"""

import shutil
from datetime import date
from pathlib import Path

from lxml import html

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
INDEX_HTML = (
    PROJECT_ROOT / "data" / "raw" / "index"
    / "Statistical series data files page - Reserve Bank of New Zealand - Te Pūtea Matua.html"
)
DOWNLOADS_DIR = PROJECT_ROOT / "data" / "raw" / "downthemall"
RAW_DIR = PROJECT_ROOT / "data" / "raw"


def build_filename_to_code(path: Path) -> dict[str, str]:
    table = html.parse(str(path)).getroot().xpath("//table")[0]
    mapping: dict[str, str] = {}
    for tr in table.xpath(".//tbody/tr"):
        cells = [c.text_content().strip() for c in tr.xpath("./td")]
        if not cells:
            continue
        code = cells[2].strip().lower()
        for href in tr.xpath(".//a[contains(@href, '.xlsx')]/@href"):
            fname = Path(href).name
            existing = mapping.get(fname)
            if existing is not None and existing != code:
                raise ValueError(f"{fname} maps to both {existing!r} and {code!r}")
            mapping[fname] = code
    return mapping


def organize(dry_run: bool = True) -> None:
    mapping = build_filename_to_code(INDEX_HTML)
    files = sorted(DOWNLOADS_DIR.glob("*.xlsx"))

    for src in files:
        with open(src, "rb") as f:
            magic = f.read(2)
        if magic != b"PK":
            raise ValueError(f"{src} does not start with PK zip magic bytes")

        code = mapping.get(src.name)
        if code is None:
            raise ValueError(f"{src.name} not found in index page {INDEX_HTML}")

        snapshot_date = date.fromtimestamp(src.stat().st_mtime)
        dest_dir = RAW_DIR / code / snapshot_date.isoformat()
        dest = dest_dir / src.name

        overwrite = dest.exists()
        tag = " (overwrite)" if overwrite else ""
        print(f"{src.name} -> {dest}{tag}")

        if not dry_run:
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dest))

    print(f"\n{'[dry run] ' if dry_run else ''}{len(files)} files processed")


#%%
if __name__ == "__main__":
    organize(dry_run=True)
    input("Press enter to move the files above for real (Ctrl-C to abort)... ")
    organize(dry_run=False)
