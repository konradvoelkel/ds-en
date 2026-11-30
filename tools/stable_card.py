#!/usr/bin/env python3
"""Put the preview card under a file name that does not change with every build.

    python3 tools/stable_card.py <html-dir>
    python3 tools/stable_card.py --check <html-dir>

Run in the `pages` job **after `head_meta.py` and `inject_jsonld.py`** (and after
`llms_txt.py`/`zitierzeile.py`) and **before `image_dims.py` and `hydration.py`**. Standard
library only. Ported from the EiDL edition's `tools/stable_card.py` (2026-11-27); the
measurements below are EiDL's, marked as such, and the one measured here is marked too.

Why this script exists
----------------------

MyST names every file it copies like this (`hashAndCopyStaticFile` in the shipped
`myst.cjs`):

    const { mtime, size } = fs.fstatSync(fd);
    const hash = computeHash(`${file}${mtime.toString()}${size.toString()}`);
    const fileHash = `${name.slice(0, 20)}-${hash}${ext}`;

That is md5 over **absolute path, mtime and size** -- not over the content. Two consequences,
both measured in the EiDL book on 2026-11-16:

* Local and CI never agree, because the path goes in (`/builds/.../` against `/home/...`).
* Most CI runs disagree with each other, because the file is restamped at checkout: over
  eleven pipelines, eight of ten transitions changed the name. The mtime can be computed back
  out of the hash (path and size are known); it was 9 to 18 seconds after the pipeline start
  each time.

The source `images/social-card.png` stays the same while the built file is byte-identical
to it (MyST does not re-encode). The *name* wanders all the same, and the URL of the previous
run answers 404. Whoever stored the **image URL** and does not re-read the page sees no image
afterwards. (Whoever refetches the page notices nothing -- which is why the finding is LOW.)

Measured here, on the raw v2 artifact of 2026-11-30 (before head_meta.py): the card is in
`_public/` under **two** hashes of identical bytes (`social-card-1130885a...` and
`social-card-162f417f...`, 40541 bytes, 1200x630), and exactly one of them is referenced --
**76 times in 35 files**: the landing page, 29 chapter pages, `index.json`, `config.json`
and others. head_meta.py then adds the card to every chapter whose first figure is too small.

How, and why this way
---------------------

Only the **file name** is swapped, not the URL: every occurrence of
`social-card-<32 hex>.png` becomes `social-card.png`. Absolute stays absolute, a base path
stays untouched, and it does not matter in how many places the card stands. They are
several, and a look at the landing page's `og:image` alone would miss most:

1. `og:image` and `name="image"` in the markup -- on *every* page (head_meta.py inserts the
   general card where a chapter's first figure is too small for one),
2. `image` in the landing page's JSON-LD (`inject_jsonld.py`),
3. `thumbnail` and `thumbnailOptimized` in the hydration payload (the turbo stream of theme
   2.x; the file name is a string in the stream and is shared, so a text replacement over the
   document reaches every node that uses it) -- the theme rebuilds `og:image` from it after
   hydration -- plus `config.json`, `index.json` and the other page JSONs.

There is no `twitter:image` and there should be none: X falls back to `og:image`, and
`head_meta.py` sets only `twitter:card` of the card tags.

The stable file goes **into the artifact's file folder** (`build/` with theme 1.4.x,
`_public/` with 2.x, see `tools/artefakt.py`), not into the root. That is the reason
`hydration.py` needs no change: its card step only rewrites what points root-relative into
that folder, and a name in the root falls out of that pattern.

The hashed file stays. It costs 40 kB, nothing points at it afterwards, and as long as it is
there the URL of *this* run keeps answering 200.

Order
-----

After `head_meta.py`, which *determines* the card from the landing page's `og:image` and
insists on the hashed name (`social_card()`: "not the social card" otherwise) -- **so
`head_meta.py` must not run again after this step**, its own idempotent re-run would stop at
the stable name. After `inject_jsonld.py` and `llms_txt.py` (which carry the name on). Before
`image_dims.py` (which measures the replaced figures and has to find the stable file) and
`hydration.py` (so the head guard freezes the stable name, not the hashed one).

Overlap with the existing steps: `head_meta.py` and `social_card.py` produce and *choose* the
card; nothing in them gives it a stable name. This step is the delta.

What `--check` cannot do
------------------------

It checks the artifact. That the name is the same across *two runs* only the next deploy
shows.
"""
from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import sys

import artefakt

STABIL = "social-card.png"
GEHASHT = re.compile(r"social-card-[0-9a-f]{32}\.png")

# Text files of the artifact in which a card address can stand. `.json` are the theme's page
# data, `.txt` is llms.txt and llms-full.txt, `.xml` the sitemap.
ENDUNGEN = (".html", ".json", ".txt", ".xml")

# The card rule: no platform shows a smaller one. Same values as social_card.py.
SOLL = (1200, 630)


def png_masse(f: pathlib.Path) -> tuple[int, int]:
    """Width and height from the IHDR, without Pillow -- as in social_card.py."""
    data = f.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        sys.exit(f"ERROR: {f} is not a PNG")
    i = 8
    while i + 8 <= len(data):
        laenge = int.from_bytes(data[i: i + 4], "big")
        kind = data[i + 4: i + 8]
        nutz = data[i + 8: i + 8 + laenge]
        if kind == b"IHDR":
            return (int.from_bytes(nutz[:4], "big"), int.from_bytes(nutz[4:8], "big"))
        i += 12 + laenge
    sys.exit(f"ERROR: {f} has no IHDR")


def karte_aus_landingpage(root: pathlib.Path) -> str | None:
    """The card's file name, from the landing page's og:image.

    The same source as `head_meta.social_card()`: the landing page has no figure of its own,
    so it carries the project thumbnail, and that *is* the card. Not globbed, because the
    build holds several `social-card-*.png` (two hashes of identical bytes, measured above)
    and a glob would have to guess which one is meant.

    Returns None if the stable name is already there -- then there is nothing to do.
    """
    f = root / "index.html"
    if not f.is_file():
        sys.exit(f"ERROR: {f} is missing; run after the HTML build")
    m = re.search(r'<meta property="og:image" content="([^"]+)"', f.read_text(encoding="utf-8"))
    if not m:
        sys.exit("ERROR: the landing page has no og:image to read the card name from "
                 "-- did head_meta.py run before?")
    name = m.group(1).rsplit("/", 1)[-1]
    if name == STABIL:
        return None
    if not GEHASHT.fullmatch(name):
        sys.exit(f"ERROR: the landing page's og:image is called {name!r}, which is neither the "
                 f"stable name {STABIL!r} nor a hashed one -- did MyST change its naming?")
    return name


def dateien(root: pathlib.Path) -> list[pathlib.Path]:
    return sorted(f for f in root.rglob("*") if f.is_file() and f.suffix in ENDUNGEN)


def umschreiben(root: pathlib.Path, gehasht: str) -> tuple[int, int]:
    """Replace every occurrence of the hashed name by the stable one."""
    quelle = artefakt.pfad(root) / gehasht
    if not quelle.is_file():
        sys.exit(f"ERROR: {quelle} is missing although the landing page points at it")
    masse = png_masse(quelle)
    if masse != SOLL:
        sys.exit(f"ERROR: {quelle} is {masse[0]}x{masse[1]}, the card rule demands "
                 f"{SOLL[0]}x{SOLL[1]}")
    shutil.copyfile(quelle, artefakt.pfad(root) / STABIL)

    treffer = beruehrt = 0
    for f in dateien(root):
        alt = f.read_text(encoding="utf-8")
        neu = alt.replace(gehasht, STABIL)
        if neu != alt:
            treffer += alt.count(gehasht)
            beruehrt += 1
            f.write_text(neu, encoding="utf-8")
    return treffer, beruehrt


def pruefen(root: pathlib.Path) -> int:
    ziel = artefakt.pfad(root) / STABIL
    if not ziel.is_file():
        print(f"✗ {ziel} is missing -- did stable_card.py run?")
        return 1
    masse = png_masse(ziel)
    if masse != SOLL:
        print(f"✗ {ziel} is {masse[0]}x{masse[1]} instead of {SOLL[0]}x{SOLL[1]}")
        return 1

    # No hashed reference may be left, or some place still points at a name that answers
    # 404 after the next run.
    rest: list[str] = []
    for f in dateien(root):
        for m in set(GEHASHT.findall(f.read_text(encoding="utf-8"))):
            rest.append(f"{f.relative_to(root)}: {m}")
    if rest:
        print(f"✗ {len(rest)} reference(s) still point at a hashed card name:")
        for z in rest[:5]:
            print(f"    {z}")
        return 1

    m = re.search(r'<meta property="og:image" content="([^"]+)"',
                  (root / "index.html").read_text(encoding="utf-8"))
    if not m:
        print("✗ the landing page has no og:image")
        return 1
    url = m.group(1)
    if not url.startswith("http"):
        print(f"✗ the landing page's og:image is relative: {url}")
        return 1
    if not url.endswith(f"{artefakt.praefix(root)}{STABIL}"):
        print(f"✗ the landing page's og:image does not point at the stable name: {url}")
        return 1

    print(f"✓ {url} is stable and {masse[0]}x{masse[1]}; no hashed card reference "
          f"in {len(dateien(root))} files")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("html_dir")
    ap.add_argument("--check", action="store_true",
                    help="write nothing, only check the postcondition on the built artifact")
    args = ap.parse_args()

    root = pathlib.Path(args.html_dir)
    if not root.is_dir():
        sys.exit(f"ERROR: {root} is not a directory")
    if args.check:
        sys.exit(pruefen(root))

    gehasht = karte_aus_landingpage(root)
    if gehasht is None:
        print(f"stable_card: {STABIL} is already in og:image, nothing to do")
        sys.exit(pruefen(root))

    treffer, beruehrt = umschreiben(root, gehasht)
    print(f"stable_card: {gehasht} -> {STABIL}, {treffer} references in {beruehrt} files")
    sys.exit(pruefen(root))


if __name__ == "__main__":
    main()
