#!/usr/bin/env python3
"""Serve the book's figures as WebP instead of PNG and JPG.

    python3 tools/webp.py <html-directory>
    python3 tools/webp.py <html-directory> --check

Ported from the EiDL edition's `tools/webp.py` (2026-11-27), and changed where this book
differs. Needs Pillow **with WebP support** for the run (it is in `requirements.txt`, the
`pages` job installs it for `optimize_images.py` and `webp_for_pdf.py` anyway; the wheel
carries libwebp). `--check` is stdlib only.

Run it in the `pages` job **after** `optimize_images.py` (it encodes the files that are in
the artifact at that moment) and after `head_meta.py` and `trailing_slash.py`, **before**
the search index and the hydration guard. Before `precompress`, like every step that
writes into the artifact.


What the win is (measured 2026-11-30 on the theme-2.1.1 build, 30 pages)
------------------------------------------------------------------------
187 distinct PNG/JPG figures are on the pages (the artifact holds 224 PNGs, MyST stores
many twice under different hashes):

    as built by MyST                      12.9 MB
    after tools/optimize_images.py         6.3 MB   (palette PNG, the existing step)
    after this tool, on top of that        3.8 MB   (-39 % again, -70 % against MyST)

Per image the smaller of lossless and lossy q90 wins, gated by a measured error bound (see
`kodiere`). Lossless alone would be 5.1 MB, q90 alone 5.0 MB: the choice per image is what
makes 3.8.


Why two mechanisms, and not one
-------------------------------
The theme re-renders the page from its hydration payload (React), so markup that exists
only in the delivered HTML is gone after the first frame. Both kinds of figure therefore
have to be changed **in the markup and in the payload**, consistently. And they are two
kinds, because this book has two:

* **Figures of the text** (`![](images/x.png)`, 36 of them): an `image` node in the
  payload. The theme renders `<picture><source srcSet={urlOptimized} type="image/webp">
  <img src={url}></picture>` when the node carries `urlOptimized` -- its own mechanism, no
  bundle patch. So the PNG stays `src` (the fallback, and what every other tool that reads
  the node keeps seeing), `urlOptimized` gets the WebP, and the markup gets the same
  `<picture>`. Two sizes where the page shows the figure smaller than the file (below).

* **Notebook output** (`safe-output-image`, 150 of them): the theme renders a bare
  `<img src={image.path}>` and **has no `urlOptimized` for it** (read in the bundle,
  `OutputImage`). A `<picture>` in the markup would not be rendered again after hydration
  and React would report a mismatch. So here the address itself is exchanged: the `path` of
  the output node in the payload, the `<img src>` in the markup, and the same field in the
  page's `.json`. WebP is read by every browser since 2020 (Safari 14), so an unconditional
  exchange has no fallback to lose -- the same reasoning as in the EiDL edition. The mime
  type in the node stays `image/png`: the theme picks the renderer by that key, and the
  browser reads the file by its content.

**What is deliberately not touched** (the EiDL edition replaces the filename in the whole
artifact; here that would be wrong): every other place a figure's address can stand --
`og:image`, `twitter:image` and the JSON-LD of the three pages whose card is a figure
(`dimensionality-reduction`, `model-selection`, `relative-entropy`; social networks read no
WebP), `llms.txt`, the `.md` twins, the sitemap, `thumbnail` in the payload (link preview
on hover). Those are separate fields and strings; the exchange goes through the two node
shapes above and the `<img>` tags of the page, never through a text replacement of a
filename. The header logo stays PNG for the same reason (the Organization logo in JSON-LD
points at it; 18 kB, one request, cached).

**The PDF cannot be touched by this**: it works on `<html-directory>` only, the artifact
of the HTML build, which the `pages` job produces *after* the PDF export (and the export
is attached from `exports/`, not from here). The PNGs also stay in the artifact -- the
page `.md`/`.ipynb` twins and every `src` fallback still point at them.


Two sizes, and which (new: the EiDL edition halves every file of 700 px or more)
--------------------------------------------------------------------------------
That rule suits a book whose figures are all 2x of a 644 px column. This one has figures
of 1600 px shown at `width: 480px`, of 567 px shown at 567, and one of 2031 px shown at
the column (721 px, measured 2026-11-30 at 1440 px viewport). So the display width N is
read, not assumed: the node's `width` (`480px`, or a percentage of the column), else the
column width, capped by the file's own width; with a `height` and no width it is not known
and the figure gets one file. Then:

    file width W <= 1.2 N        one file (`x.webp`), `srcset="x.webp"`
    otherwise                    `x@1x.webp` N px wide  +  `x.webp` min(W, 2N) px wide,
                                 `srcset="x@1x.webp 1x, x.webp 2x"`

`1x`/`2x` (and not `w` descriptors) because the small file *is* the display width, so the
descriptor tells the truth and the browser needs no `sizes`. The four figures that are WebP
already in the repository (`images/*.webp`, SEO-NOTES §9d) get the same treatment from the
decoded file: `ds-process-oneill` is 1600 px wide and shown at 480.

Notebook output gets one file only: matplotlib wrote it at the size the notebook asked for
(547 x 413 mostly), and a smaller copy of a plot would be a worse plot, not a smaller
file.


The preload
-----------
`head_meta.py` keeps a `<link rel="preload" as="image">` for the first figure (the LCP
element). For a figure with two sizes it gets the same `srcset` as `imagesrcset` -- else the
preload scanner fetches one file and the `<picture>` a second (EiDL measured 563 kB wasted
on 19 pages). For an exchanged output image the `href` is exchanged. `--check` fails when a
preload names a PNG that is no longer what the page loads.


Quality gate
------------
WebP lossy blurs coloured text on white (4:2:0 chroma), and this book's figures are
mostly text and flat colour. A lossy candidate is only accepted if it is within
`MAE_LIMIT` mean and `P999_LIMIT` 99.9th-percentile error against the source (same bounds
as `optimize_images.py`); otherwise the lossless file is used. Either way the **smaller**
acceptable one is written. Deterministic only for one Pillow version, which
`requirements.txt` pins: another libwebp would re-encode every file at once.


Why it fails loudly
-------------------
`--check` and the end of a run both demand: at least one figure found; every `image` node
of every page carries `urlOptimized` and every output node a `.webp` path (the payload is
what the page is rendered from); the markup says the same (`<picture>` per figure, no
`<img>` with a PNG address left except the ones named in `KEEP`); every WebP address that
a `srcset`, a preload, an `<img>` or an output node names is a file in the artifact and
starts with the WebP magic bytes. A
theme update that renames `urlOptimized`, `safe-output-image` or the node fields turns
into a message here and not into a page that quietly serves the heavy files again --
or worse, serves the light ones to the server-rendered page and the heavy ones after
hydration.
"""

from __future__ import annotations

import argparse
import io
import pathlib
import re
import sys

import artefakt
import turbostream

#: Width of the text column on desktop in px, measured 2026-11-30 (model-selection at a
#: 1440 px viewport: figures wider than the column are shown at 721). Only used for a
#: figure that has no width of its own.
COLUMN_PX = 721

#: A file at most this much wider than its display width gets one file, not two.
SCHWELLE = 1.2

QUALITAET = 90
MAE_LIMIT = 1.5
P999_LIMIT = 40.0

QUELLEN = (".png", ".jpg", ".jpeg")
AUSGABE_TYPEN = ("image/png", "image/jpeg")

#: `<img>` whose PNG/JPG address legitimately stays: the header logo (JSON-LD and
#: `logo_raster.py` name the PNG).
KEEP = re.compile(r"/logo[^/]*\.(?:png|jpe?g)$")

IMG = re.compile(r"<picture\b.*?</picture>|<img\b[^>]*>", re.S)
AUSGABE_IMG = re.compile(r'(data-name="safe-output-image"[^>]*><img src=")([^"]+)(")')
PRELOAD = re.compile(r'<link\b[^>]*?\brel="preload"[^>]*?/?>', re.I)


def halb(name: str) -> str:
    """`x.webp` -> `x@1x.webp`, the same rule as in the EiDL edition."""
    return re.sub(r"\.webp$", "@1x.webp", name)


def ist_quelle(url: str) -> bool:
    return artefakt.spalte(url) is not None and url.lower().endswith(QUELLEN)


def datei(html: pathlib.Path, url: str) -> pathlib.Path:
    """The file in the artifact that an address names."""
    teile = artefakt.spalte(url)
    if teile is None:
        sys.exit(f"::error::webp: {url} points into no file folder of the artifact")
    return html / teile[1] / teile[2]


def nachbar(url: str, name: str) -> str:
    """The address of a file next to `url` (same folder, same prefix)."""
    return url[: url.rfind("/") + 1] + name


def webp_magic(p: pathlib.Path) -> bool:
    with p.open("rb") as f:
        kopf = f.read(12)
    return kopf[:4] == b"RIFF" and kopf[8:12] == b"WEBP"


# --- Reading what the pages say -------------------------------------------------------

PX = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(px|%)\s*$")


def seiten(html: pathlib.Path) -> list[pathlib.Path]:
    """The pages: every `index.html` (the Google verification file is also `*.html`)."""
    return sorted(html.rglob("index.html"))


def knoten_der_seite(daten: list) -> tuple[dict[str, dict], set[str]]:
    """`(image nodes by address with their display size, output addresses)` of a payload."""
    bilder: dict[str, dict] = {}
    for knoten, url in turbostream.bildknoten(daten):
        breite = turbostream.hole(daten, knoten, "width")
        hoehe = turbostream.hole(daten, knoten, "height")
        bilder.setdefault(url, {"breite": [], "hoehe": False})
        bilder[url]["breite"].append(breite[1] if breite else None)
        bilder[url]["hoehe"] |= hoehe is not None
    ausgaben: set[str] = set()
    for knoten, _, typ in turbostream.knoten_mit(daten, "content_type"):
        if typ not in AUSGABE_TYPEN:
            continue
        pfad = turbostream.hole(daten, knoten, "path")
        if pfad is not None and isinstance(pfad[1], str):
            ausgaben.add(pfad[1])
    return bilder, ausgaben


def anzeige_px(eintrag: dict, breite_datei: int) -> float | None:
    """The width a figure is shown at, or None when that is not known."""
    px = []
    for b in eintrag["breite"]:
        m = PX.match(b) if isinstance(b, str) else None
        if m:                 # a percentage is a share of the column
            px.append(float(m.group(1)) * (COLUMN_PX / 100 if m.group(2) == "%" else 1))
    if px:
        return max(px)
    if eintrag["hoehe"] or any(b is not None for b in eintrag["breite"]):
        return None       # a height and no width, or some other unit: not known
    return float(min(breite_datei, COLUMN_PX))


# --- Encoding -------------------------------------------------------------------------

def kodiere(im, breite: int | None = None) -> tuple[bytes, str]:
    """The smaller acceptable WebP of an image, optionally resized to `breite` px wide."""
    from PIL import Image, ImageChops

    if breite is not None and breite != im.width:
        im = im.resize((breite, max(1, round(im.height * breite / im.width))),
                       Image.LANCZOS)
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA" if "transparency" in im.info or im.mode in ("LA", "PA")
                        else "RGB")
    if im.mode == "RGBA" and im.getchannel("A").getextrema()[0] == 255:
        im = im.convert("RGB")

    lossless = io.BytesIO()
    im.save(lossless, "WEBP", lossless=True, method=6)
    kandidaten = [(lossless.getvalue(), "lossless")]

    lossy = io.BytesIO()
    im.save(lossy, "WEBP", quality=QUALITAET, method=6)
    zurueck = Image.open(io.BytesIO(lossy.getvalue())).convert("RGB")
    diff = ImageChops.difference(im.convert("RGB"), zurueck)
    mae = sum(sum(i * n for i, n in enumerate(diff.getchannel(c).histogram()))
              for c in range(3)) / (3 * im.width * im.height)
    hist = diff.convert("L").histogram()
    ziel, summe, p999 = 0.999 * im.width * im.height, 0, 0
    for i, n in enumerate(hist):
        summe += n
        if summe >= ziel:
            p999 = i
            break
    if mae <= MAE_LIMIT and p999 <= P999_LIMIT:
        kandidaten.append((lossy.getvalue(), f"q{QUALITAET}"))
    return min(kandidaten, key=lambda k: len(k[0]))


def planen(html: pathlib.Path, bilder: dict[str, dict], ausgaben: set[str]) -> dict[str, dict]:
    """For each address on the pages: what is written and what the pages are told.

    `art` is `ausgabe` (exchanged address) or `bild` (`<picture>` + `urlOptimized`); an
    address that is both gets `bild`'s files and both rewrites, which cannot disagree
    because they touch different node shapes.
    """
    from PIL import Image

    plan: dict[str, dict] = {}
    alle = {u: "bild" for u in bilder} | {u: "ausgabe" for u in ausgaben if u not in bilder}
    for url, art in sorted(alle.items()):
        quelle = datei(html, url)
        if not quelle.is_file():
            sys.exit(f"::error::webp: {url} is on a page but not in the artifact ({quelle})")
        webp_quelle = url.lower().endswith(".webp")
        if not ist_quelle(url) and not (webp_quelle and art == "bild"):
            continue
        with Image.open(quelle) as im:
            im.load()
            breite = im.width
            bild = im.copy()
        eintrag = {"art": art, "quelle": quelle, "bild": bild, "breite": breite,
                   "klein": None, "gross": None, "srcset": None}
        n = anzeige_px(bilder[url], breite) if art == "bild" else None
        name = quelle.name
        stamm = name[: name.rfind(".")]
        if n is not None and breite > SCHWELLE * n:
            klein_b = max(1, round(n))
            gross_b = min(breite, round(2 * n))
            eintrag["klein"] = (stamm + "@1x.webp", klein_b)
            if webp_quelle:
                eintrag["gross"] = (name, None) if gross_b == breite else (stamm + "@2x.webp", gross_b)
            else:
                eintrag["gross"] = (stamm + ".webp", None if gross_b == breite else gross_b)
            gross_url = nachbar(url, eintrag["gross"][0])
            eintrag["srcset"] = f"{nachbar(url, eintrag['klein'][0])} 1x, {gross_url} 2x"
        elif webp_quelle:
            continue                      # already one WebP at display size: nothing to do
        else:
            eintrag["gross"] = (stamm + ".webp", None)
            eintrag["srcset"] = nachbar(url, stamm + ".webp")
        if art == "ausgabe":
            eintrag["klein"], eintrag["srcset"] = None, None
            eintrag["neu"] = nachbar(url, eintrag["gross"][0])
        plan[url] = eintrag
    return plan


def schreiben(html: pathlib.Path, plan: dict[str, dict]) -> tuple[int, int, int]:
    """Write the files of the plan; returns (files, bytes before, bytes after).

    "Before" is the PNG/JPG of each *address on a page* -- the files it replaces for a
    visitor -- and "after" is what a visitor on 1x gets for it.
    """
    n = vorher = nachher = 0
    for url, e in plan.items():
        gesamt = e["quelle"].stat().st_size
        e.pop("_geschrieben", None)
        for rolle in ("klein", "gross"):
            if e[rolle] is None:
                continue
            name, breite = e[rolle]
            ziel = e["quelle"].with_name(name)
            if ziel == e["quelle"]:
                continue                  # the source is the 2x file
            daten, _ = kodiere(e["bild"], breite)
            ziel.write_bytes(daten)
            n += 1
            e[rolle + "_bytes"] = len(daten)
        vorher += gesamt
        nachher += e.get("klein_bytes") or e.get("gross_bytes") or gesamt
    return n, vorher, nachher


# --- Rewriting the pages --------------------------------------------------------------

def markup_picture(text: str, srcset: dict[str, str]) -> tuple[str, int, set[str]]:
    """Wrap each `<img>` with a `srcset` in a `<picture>`, as the theme renders it.

    The class moves to the `<picture>`, the `<img>` keeps `id`, `style`, `src`, `alt`,
    `data-canonical-url`. What the markup says has to be what React renders afterwards, or
    the browser loads two files instead of one. A `<picture>` that is already there is left
    as it is (a second run).
    """
    n = 0
    benutzt: set[str] = set()

    def ein(m: re.Match[str]) -> str:
        nonlocal n
        tag = m.group(0)
        if tag.startswith("<picture"):
            return tag
        q = re.search(r'\ssrc="([^"]+)"', tag)
        if q is None or q.group(1) not in srcset:
            return tag
        kl = re.search(r'\sclass="([^"]*)"', tag)
        klasse = kl.group(1) if kl else ""
        ohne = tag.replace(kl.group(0), "") if kl else tag
        n += 1
        benutzt.add(q.group(1))
        return (f'<picture class="{klasse}"><source srcset="{srcset[q.group(1)]}" '
                f'type="image/webp"/>{ohne}</picture>')

    return IMG.sub(ein, text), n, benutzt


def preload_srcset(text: str, plan: dict[str, dict]) -> tuple[str, int]:
    """Make the image preloads say what the page will load (see the docstring)."""
    n = 0

    def ein(m: re.Match[str]) -> str:
        nonlocal n
        tag = m.group(0)
        if 'as="image"' not in tag or "imagesrcset=" in tag:
            return tag
        q = re.search(r'\shref="([^"]+)"', tag)
        if q is None or q.group(1) not in plan:
            return tag
        e = plan[q.group(1)]
        n += 1
        if e["art"] == "ausgabe":
            return tag[:q.start()] + f' href="{e["neu"]}"' + tag[q.end():]
        return tag[:q.start()] + f' imagesrcset="{e["srcset"]}"' + tag[q.start():]

    return PRELOAD.sub(ein, text), n


def nutzlast_turbostream(text: str, plan: dict[str, dict]) -> tuple[str, int, int]:
    """`urlOptimized` on image nodes, new `path` on output nodes, in the payload."""
    zaehler = [0, 0]

    def tragen(daten: list) -> int:
        cache_o: dict[str, int] = {}
        cache_p: dict[str, int] = {}
        for knoten, url in turbostream.bildknoten(daten):
            e = plan.get(url)
            if e is None or e["srcset"] is None:
                continue
            if turbostream.hole(daten, knoten, "urlOptimized") is not None:
                continue
            turbostream.setze(daten, knoten, "urlOptimized", e["srcset"], cache_o)
            zaehler[0] += 1
        for knoten, _, typ in list(turbostream.knoten_mit(daten, "content_type")):
            if typ not in AUSGABE_TYPEN:
                continue
            pfad = turbostream.hole(daten, knoten, "path")
            if pfad is None or not isinstance(pfad[1], str):
                continue
            e = plan.get(pfad[1])
            if e is None or e["art"] != "ausgabe":
                continue
            turbostream.setze(daten, knoten, "path", e["neu"], cache_p)
            zaehler[1] += 1
        return zaehler[0] + zaehler[1]

    neu, _ = turbostream.bearbeiten(text, tragen)
    return neu, zaehler[0], zaehler[1]


def seite_json(text: str, plan: dict[str, dict]) -> tuple[str, int]:
    """The same two edits in a page's `.json` (client-side navigation renders from it)."""
    n = 0
    for url, e in plan.items():
        if e["art"] == "bild" and e["srcset"] is not None:
            feld = f'"type":"image","url":"{url}"'
            neu, k = re.subn(re.escape(feld) + r'(?!,"urlOptimized")',
                             lambda m: m.group(0) + f',"urlOptimized":"{e["srcset"]}"', text)
            text, n = neu, n + k
        pfad = f'"path":"{url}"'
        if e["art"] == "ausgabe" and pfad in text:
            text = text.replace(pfad, f'"path":"{e["neu"]}"')
            n += 1
    return text, n


def umschreiben(html: pathlib.Path, plan: dict[str, dict]) -> dict[str, int]:
    """Apply the plan to every page and every page `.json`."""
    srcset = {u: e["srcset"] for u, e in plan.items()
              if e["art"] == "bild" and e["srcset"] is not None}
    ausgabe = {u: e["neu"] for u, e in plan.items() if e["art"] == "ausgabe"}
    z = {"urlOptimized": 0, "path": 0, "picture": 0, "img": 0, "preload": 0, "json": 0}
    for p in seiten(html):
        text = p.read_text(encoding="utf-8")
        neu, z_u, z_p = nutzlast_turbostream(text, plan)
        z["urlOptimized"] += z_u
        z["path"] += z_p
        neu, k, _ = markup_picture(neu, srcset)
        z["picture"] += k

        def tausch(m: re.Match[str]) -> str:
            if m.group(2) not in ausgabe:
                return m.group(0)
            z["img"] += 1
            return m.group(1) + ausgabe[m.group(2)] + m.group(3)

        neu = AUSGABE_IMG.sub(tausch, neu)
        neu, k = preload_srcset(neu, plan)
        z["preload"] += k
        if neu != text:
            p.write_text(neu, encoding="utf-8")
    dateiordner = artefakt.pfad(html)
    for p in sorted(html.rglob("*.json")):
        if dateiordner in p.parents:
            continue
        text = p.read_text(encoding="utf-8")
        neu, k = seite_json(text, plan)
        z["json"] += k
        if neu != text:
            p.write_text(neu, encoding="utf-8")
    return z


# --- The guard ------------------------------------------------------------------------

def pruefen(html: pathlib.Path) -> tuple[list[str], dict[str, int]]:
    """Every figure on every page is served as WebP, in markup and payload. (stdlib only)"""
    fehler: list[str] = []
    zahl = {"bild": 0, "ausgabe": 0, "dateien": 0}
    benannt: set[str] = set()
    praefix = artefakt.praefix(html)
    for p in seiten(html):
        rel = p.relative_to(html)
        text = p.read_text(encoding="utf-8")
        daten = turbostream.lesen(text)
        if daten is None:
            fehler.append(f"{rel}: no readable turbo-stream payload (theme changed?)")
            continue
        bilder, ausgaben = knoten_der_seite(daten)
        opt_knoten = 0
        for knoten, url in turbostream.bildknoten(daten):
            zahl["bild"] += 1
            o = turbostream.hole(daten, knoten, "urlOptimized")
            if ist_quelle(url) and o is None:
                fehler.append(f"{rel}: image node {url} has no urlOptimized")
            if o is not None:
                opt_knoten += 1
                benannt |= set(re.findall(rf"{re.escape(praefix)}[\w.@-]+\.webp", str(o[1])))
        for url in ausgaben:
            zahl["ausgabe"] += 1
            if ist_quelle(url):
                fehler.append(f"{rel}: output node still points at {url}")
            elif url.lower().endswith(".webp"):
                benannt.add(url)
        bilder_markup = [m.group(0) for m in IMG.finditer(text)]
        pics = sum(1 for t in bilder_markup if t.startswith("<picture"))
        if pics != opt_knoten:
            fehler.append(f"{rel}: {pics} <picture> in the markup, {opt_knoten} urlOptimized "
                          f"in the payload -- the page would change on hydration")
        for t in bilder_markup:
            if t.startswith("<picture"):
                benannt |= set(re.findall(rf"{re.escape(praefix)}[\w.@-]+\.webp", t))
                continue
            q = re.search(r'\ssrc="([^"]+)"', t)
            if q and ist_quelle(q.group(1)) and not KEEP.search(q.group(1)):
                fehler.append(f"{rel}: <img> still serves {q.group(1)}")
            elif q and q.group(1).lower().endswith(".webp") and artefakt.spalte(q.group(1)):
                benannt.add(q.group(1))
        for tag in PRELOAD.findall(text):
            if 'as="image"' not in tag:
                continue
            q = re.search(r'\shref="([^"]+)"', tag)
            if q and ist_quelle(q.group(1)) and not KEEP.search(q.group(1)) \
                    and "imagesrcset=" not in tag:
                fehler.append(f"{rel}: preload of {q.group(1)}, which the page no longer loads")
            for s in re.findall(rf"{re.escape(praefix)}[\w.@-]+\.webp", tag):
                benannt.add(s)
    for url in sorted(benannt):
        zahl["dateien"] += 1
        f = datei(html, url)
        if not f.is_file():
            fehler.append(f"{url}: named by a page, not in the artifact")
        elif not webp_magic(f):
            fehler.append(f"{url}: not a WebP file")
    if zahl["bild"] + zahl["ausgabe"] == 0:
        fehler.append("no figure found in any payload -- node shapes changed?")
    return fehler, zahl


def sammeln(html: pathlib.Path) -> tuple[dict[str, dict], set[str]]:
    bilder: dict[str, dict] = {}
    ausgaben: set[str] = set()
    for p in seiten(html):
        daten = turbostream.lesen(p.read_text(encoding="utf-8"))
        if daten is None:
            sys.exit(f"::error::webp: {p.relative_to(html)} has no readable payload")
        b, a = knoten_der_seite(daten)
        for u, e in b.items():
            alt = bilder.setdefault(u, {"breite": [], "hoehe": False})
            alt["breite"] += e["breite"]
            alt["hoehe"] |= e["hoehe"]
        ausgaben |= a
    return bilder, ausgaben


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("html", type=pathlib.Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    html = args.html
    artefakt.pfad(html)            # fails with a message if this is no artifact

    if not args.check:
        try:
            from PIL import features
            if not features.check("webp"):
                sys.exit("::error::webp: this Pillow has no WebP support")
        except ImportError:
            sys.exit("::error::webp: Pillow is not installed (pip install pillow, "
                     "the version from requirements.txt)")
        bilder, ausgaben = sammeln(html)
        plan = planen(html, bilder, ausgaben)
        n_dateien, vorher, nachher = schreiben(html, plan)
        z = umschreiben(html, plan)
        print(f"webp: {n_dateien} files written for {len(plan)} figures "
              f"({sum(e['art'] == 'bild' for e in plan.values())} text figures, "
              f"{sum(e['art'] == 'ausgabe' for e in plan.values())} outputs); "
              f"{z['urlOptimized']} urlOptimized, {z['picture']} <picture>, "
              f"{z['path']} output paths, {z['img']} output <img>, "
              f"{z['preload']} preloads, {z['json']} JSON edits; "
              f"{vorher / 1048576:.2f} MB -> {nachher / 1048576:.2f} MB for a 1x visitor")

    fehler, zahl = pruefen(html)
    for f in fehler:
        print(f"✗ {f}")
    if fehler:
        print(f"webp --check: {len(fehler)} problems")
        return 1
    print(f"✓ webp --check: {zahl['bild']} image nodes and {zahl['ausgabe']} output nodes "
          f"served as WebP, {zahl['dateien']} WebP files named by the pages, all present")
    return 0


if __name__ == "__main__":
    sys.exit(main())
