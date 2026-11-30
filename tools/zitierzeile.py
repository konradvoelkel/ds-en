#!/usr/bin/env python3
"""A visible date and a citable address at the end of every chapter.

    python3 tools/zitierzeile.py <site-url> <html-dir> [--check]

Run **after `tools/llms_txt.py`** (the Markdown delivery must exist so that the line is in it
too; this step stops if it is missing) and after `tools/freshness.py` (same date source, see
below). It touches nothing but the 29 chapter pages; the landing page already says "Stand"
through `freshness.py --stamp-source` and carries the "How to cite" section.

Ported from the EiDL edition's `tools/zitierzeile.py` (2026-11-27). What differs, and why:

* EiDL's chapters end in a *provenance line* (title, genre, author, licence) and the
  tool replaced an anchor string inside it. **ds-en chapters end with their last paragraph**
  and nothing else -- the licence is the theme's header badge, the citation sits on the
  landing page only. So there is no anchor to replace; the line is **appended** as one more
  paragraph, in every place a reader or a machine gets the chapter from.
* The language is English and the date is formatted in English ("18 November 2026").
* The line points at the DOI as well: the landing page says "Please cite the DOI rather
  than the address", and a chapter that offered only its address would contradict it.


## What it writes

    Last updated 18 November 2026 · Address of this chapter: https://datascience.konradvoelkel.com/covariance/ · Cite the book as a whole by its DOI: https://doi.org/10.5281/zenodo.23444644

One plain paragraph (no emphasis, no link nodes: the markup of a text-only paragraph is the
same `<p>…</p>` the theme renders itself, so hydration has nothing to disagree about).


## Why at publish time and not in the source

* **The address must not be in the source.** The book never spells its own domain in a
  chapter (cross-references are relative), so that a move of the site is one setting and not
  29 files. The tool takes the address from its argument, like every other step.
* **The date must not be kept by hand.** It is `tools/freshness.py`'s date -- the date of
  the last commit that touched the source file -- and this tool calls *the same function*
  (`freshness.pages()`), not a second computation. Two sources of dates would be two truths.

Cost, accepted: the PDF has no such line, because no publishing step runs for it.


## Where it is patched, and why in exactly these places

The line is body text, so the markup alone is not enough: after hydration the theme renders
the body anew from the payload, and what is only in the markup is gone after the first frame
(the trap documented in `tools/head_meta.py`). Per chapter `<slug>`:

* `<slug>/index.html`, **twice**: the `<p>` in the markup, immediately before
  `<div class="myst-backmatter-parts">` (the theme's own end-of-article marker, present
  exactly once on all 29 chapters, whether the page is a plain chapter or a notebook), and
  a `paragraph` node appended to the `root` of the turbo-stream payload (`turbostream.py`).
  Appended **to the root, not to the last block**: on the notebook pages the last block
  is a code cell with outputs, on plain chapters it is the one block the whole chapter is
  in; as a root child the node lands in the same place as the markup in both cases.
* `<slug>.json` -- the page JSON the theme renders from on a client-side navigation: the
  same node appended to `mdast.children`.
* `<slug>.md` and `<slug>/index.md` -- the Markdown delivery that answer engines read.
* `llms-full.txt` -- section by section, at the end of each section's body.

Not patched: the landing page (carries the date and the citation already),
`myst.search.json` (date and address in every search snippet would be noise), the hashed
Markdown copies in the files folder (source for download).


## Guard

Every patch site is counted, not searched ("is the mark anywhere" would pass with one of the
two HTML sites missing, which is the one that decides after hydration). A page whose
anchor (`myst-backmatter-parts`) is not found exactly once, a payload without exactly one
`root`, a missing `.md`, or a line with a different date or address than the one expected
now all stop the run. `--check` recomputes the expected line and compares.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import freshness  # noqa: E402  -- the same date source, see the docstring
import turbostream as ts  # noqa: E402

# <script> blocks, any case and any spacing in the closing tag (CodeQL: bad HTML filtering regexp).
SKRIPTE = re.compile(r"<script\b.*?</script[^>]*>", re.S | re.I)

MARKE = "Last updated "
ANKER = '<div class="myst-backmatter-parts">'
DOI = "10.5281/zenodo.23444644"
MONATE = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]


def englisches_datum(iso: str) -> str:
    """`2026-11-18T00:45:57+01:00` to `18 November 2026`.

    A month table, no `locale`: the image of the `pages` job may lack the locale, and a
    table works everywhere.
    """
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso)
    if not m:
        raise SystemExit(f"ERROR: unexpected date from git: {iso!r}")
    jahr, monat, tag = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not 1 <= monat <= 12:
        raise SystemExit(f"ERROR: month {monat} in {iso!r}")
    return f"{tag} {MONATE[monat - 1]} {jahr}"


def zeile(url: str, datum: str) -> str:
    return (f"{MARKE}{datum} · Address of this chapter: {url} · "
            f"Cite the book as a whole by its DOI: https://doi.org/{DOI}")


# --- JSON helpers -------------------------------------------------------------------

def json_kwargs(text: str, data) -> dict:
    """The `json.dumps` spelling that reproduces this file byte for byte, or exit."""
    for kw in (dict(separators=(",", ":"), ensure_ascii=False),
               dict(separators=(",", ":"), ensure_ascii=True),
               dict(ensure_ascii=False)):
        if json.dumps(data, **kw) == text:
            return kw
    raise SystemExit("ERROR: a page JSON does not round-trip through json; "
                     "refusing to rewrite it")


def knoten_json(text: str) -> dict:
    return {"type": "paragraph", "children": [{"type": "text", "value": text}]}


# --- payload ------------------------------------------------------------------------

def _str_idx(daten: list, s: str) -> int:
    for i, v in enumerate(daten):
        if isinstance(v, str) and v == s:
            return i
    daten.append(s)
    return len(daten) - 1


def _root(daten: list) -> tuple[dict, list]:
    roots = [k for k, _, typ in ts.knoten_mit(daten, "type") if typ == "root"]
    if len(roots) != 1:
        raise SystemExit(f"ERROR: {len(roots)} mdast roots in the payload, expected exactly 1 "
                         f"-- did the theme change its payload?")
    kinder = ts.hole(daten, roots[0], "children")
    if kinder is None or not isinstance(kinder[1], list):
        raise SystemExit("ERROR: the payload's mdast root has no children list")
    return roots[0], kinder[1]


def nutzlast_anfuegen(daten: list, text: str) -> int:
    """Append the paragraph to the payload's mdast root. 0 if it is already there."""
    if text in daten:
        return 0
    if any(isinstance(v, str) and v.startswith(MARKE) for v in daten):
        raise SystemExit("ERROR: the payload carries a different 'Last updated' line "
                         "(other date or address?) -- build from clean")
    _, kinder = _root(daten)
    k_type = ts.schluessel_oder_neu(daten, "type")
    k_children = ts.schluessel_oder_neu(daten, "children")
    k_value = ts.schluessel_oder_neu(daten, "value")
    i_text = _str_idx(daten, "text")
    i_par = _str_idx(daten, "paragraph")
    daten.append(text)
    i_val = len(daten) - 1
    daten.append({f"_{k_type}": i_text, f"_{k_value}": i_val})
    i_tnode = len(daten) - 1
    daten.append([i_tnode])
    i_list = len(daten) - 1
    daten.append({f"_{k_type}": i_par, f"_{k_children}": i_list})
    kinder.append(len(daten) - 1)
    return 1


def nutzlast_letzter_absatz(daten: list) -> str | None:
    """The text of the root's last child if that is a one-text paragraph, else None."""
    _, kinder = _root(daten)
    if not kinder:
        return None
    absatz = daten[kinder[-1]]
    if not isinstance(absatz, dict):
        return None
    typ = ts.hole(daten, absatz, "type")
    kids = ts.hole(daten, absatz, "children")
    if typ is None or typ[1] != "paragraph" or kids is None or len(kids[1]) != 1:
        return None
    t = daten[kids[1][0]]
    wert = ts.hole(daten, t, "value") if isinstance(t, dict) else None
    return wert[1] if wert and isinstance(wert[1], str) else None


# --- patching -----------------------------------------------------------------------

def html_patchen(pfad: Path, text: str) -> int:
    """Markup and payload of one chapter page. Returns the number of sites written."""
    doc = pfad.read_text(encoding="utf-8")
    n = 0
    absatz = f"<p>{text}</p>"
    if absatz not in doc:
        if MARKE in SKRIPTE.sub("", doc):
            raise SystemExit(f"ERROR: {pfad}: a '{MARKE}' line exists but is not the expected "
                             f"one (other date or address?) -- build from clean")
        if doc.count(ANKER) != 1:
            raise SystemExit(f"ERROR: {pfad}: {doc.count(ANKER)}x {ANKER!r}, expected 1x -- "
                             f"did the theme move its end-of-article marker?")
        doc = doc.replace(ANKER, absatz + ANKER)
        n += 1
    doc, k = ts.bearbeiten(doc, lambda d: nutzlast_anfuegen(d, text))
    n += k
    if not ts.vorhanden(doc):
        raise SystemExit(f"ERROR: {pfad} has no turbo-stream payload -- theme 1.x artifact?")
    if n:
        pfad.write_text(doc, encoding="utf-8")
    return n


def json_patchen(pfad: Path, text: str) -> int:
    raw = pfad.read_text(encoding="utf-8")
    data = json.loads(raw)
    kinder = data.get("mdast", {}).get("children")
    if not isinstance(kinder, list):
        raise SystemExit(f"ERROR: {pfad} has no mdast.children")
    if kinder and kinder[-1] == knoten_json(text):
        return 0
    kw = json_kwargs(raw, data)
    kinder.append(knoten_json(text))
    pfad.write_text(json.dumps(data, **kw), encoding="utf-8")
    return 1


def md_patchen(pfad: Path, text: str) -> int:
    raw = pfad.read_text(encoding="utf-8")
    if raw.rstrip("\n").endswith(text):
        return 0
    if raw.strip() and raw.rstrip().splitlines()[-1].startswith(MARKE):
        raise SystemExit(f"ERROR: {pfad} ends in a different '{MARKE}' line")
    pfad.write_text(raw.rstrip("\n") + "\n\n" + text + "\n", encoding="utf-8")
    return 1


def abschnitte(text: str) -> list[tuple[str, int, int]]:
    """(url, start, end) per section of `llms-full.txt`; a section starts at its rule."""
    marken = [(m.group(1), m.start())
              for m in re.finditer(r"^={80}\nURL: (\S+)\n", text, re.M)]
    return [(u, s, marken[i + 1][1] if i + 1 < len(marken) else len(text))
            for i, (u, s) in enumerate(marken)]


def llms_full_patchen(pfad: Path, je_url: dict[str, str]) -> int:
    text = pfad.read_text(encoding="utf-8")
    stuecke, letzte, n = [], 0, 0
    for url, start, ende in abschnitte(text):
        stuecke.append(text[letzte:start])
        teil = text[start:ende]
        zl = je_url.get(url.rstrip("/") + "/")
        if zl is not None and zl not in teil:
            kopf = teil.rstrip()
            teil = kopf + "\n\n" + zl + teil[len(kopf):]
            n += 1
        stuecke.append(teil)
        letzte = ende
    stuecke.append(text[letzte:])
    if n:
        pfad.write_text("".join(stuecke), encoding="utf-8")
    return n


# --- check --------------------------------------------------------------------------

def pruefen_html(pfad: Path, text: str) -> list[str]:
    doc = pfad.read_text(encoding="utf-8")
    fehler = []
    ohne_skripte = SKRIPTE.sub("", doc)
    if ohne_skripte.count(f"<p>{text}</p>") != 1 or ohne_skripte.count(MARKE) != 1:
        fehler.append(f"markup: {ohne_skripte.count(f'<p>{text}</p>')}x expected line, "
                      f"{ohne_skripte.count(MARKE)}x '{MARKE}'")
    else:
        i = ohne_skripte.find(f"<p>{text}</p>")
        if not ohne_skripte[i:].startswith(f"<p>{text}</p>{ANKER}"):
            fehler.append("markup: the line is not directly before the end-of-article marker")
    daten = ts.lesen(doc)
    if daten is None:
        fehler.append("no readable turbo-stream payload")
    elif sum(1 for v in daten if isinstance(v, str) and v.startswith(MARKE)) != 1 \
            or nutzlast_letzter_absatz(daten) != text:
        fehler.append("payload: the line is not exactly once, as the root's last paragraph")
    return fehler


# --- main ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("site", help="address of the site, without a trailing slash")
    ap.add_argument("html", type=Path, help="the built directory")
    ap.add_argument("--check", action="store_true", help="only verify, change nothing")
    args = ap.parse_args()
    site, root = args.site.rstrip("/"), args.html

    freshness.refuse_shallow()
    seiten = [(s, z, i) for s, z, i in freshness.pages(root) if s]  # slug "" is the landing page
    if not seiten:
        print("ERROR: no chapter pages found")
        return 1
    je_url: dict[str, str] = {}
    fehlend: list[str] = []
    getan = 0

    for slug, ziel, iso in seiten:
        url = f"{site}/{slug}/"
        text = zeile(url, englisches_datum(iso))
        je_url[url] = text
        md_dateien = [root / f"{slug}.md", root / slug / "index.md"]
        for f in md_dateien:
            if not f.exists():
                print(f"ERROR: {f} is missing -- tools/llms_txt.py must run first")
                return 1
        if args.check:
            fehlend += [f"{ziel.relative_to(root)}: {m}" for m in pruefen_html(ziel, text)]
            j = json.loads((root / f"{slug}.json").read_text(encoding="utf-8"))
            if (j.get("mdast", {}).get("children") or [None])[-1] != knoten_json(text):
                fehlend.append(f"{slug}.json: line missing or not the last node")
            for f in md_dateien:
                if not f.read_text(encoding="utf-8").rstrip("\n").endswith(text):
                    fehlend.append(f"{f.relative_to(root)}: line missing or not at the end")
            continue
        getan += html_patchen(ziel, text)
        getan += json_patchen(root / f"{slug}.json", text)
        for f in md_dateien:
            getan += md_patchen(f, text)

    voll = root / "llms-full.txt"
    if not voll.exists():
        print(f"ERROR: {voll} is missing -- tools/llms_txt.py must run first")
        return 1
    if args.check:
        t = voll.read_text(encoding="utf-8")
        n = sum(1 for z in je_url.values() if t.count(z) == 1)
        if n != len(je_url) or t.count(MARKE) != len(je_url):
            fehlend.append(f"llms-full.txt: {n} of {len(je_url)} sections have the line "
                           f"exactly once ({t.count(MARKE)}x '{MARKE}')")
    else:
        getan += llms_full_patchen(voll, je_url)
        if sum(voll.read_text(encoding="utf-8").count(z) == 1 for z in je_url.values()) \
                != len(je_url):
            print("ERROR: llms-full.txt: not every chapter section carries its line once")
            return 1

    if args.check:
        if fehlend:
            print(f"✗ citation line missing or wrong in {len(fehlend)} place(s):")
            for f in fehlend[:10]:
                print(f"    {f}")
            return 1
        print(f"✓ citation line on {len(je_url)} chapters, in HTML (markup and payload), "
              f"page JSON, Markdown and llms-full.txt")
        return 0
    print(f"✓ date and citable address on {len(je_url)} chapters: {getan} sites written"
          + (" (already in place: nothing to do)" if not getan else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
