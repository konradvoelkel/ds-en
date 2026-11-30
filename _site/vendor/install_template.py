#!/usr/bin/env python3
"""Fetch book-theme 2.1.1, check it against a pinned hash, patch it, put it where MyST looks.

    python3 _site/vendor/install_template.py          # before `myst build`

Why this exists
---------------
`myst.yml` used to point `site.template` at a commit archive of myst-templates/book-theme
(v1.4.1). That kept the layout stable but left the theme's own markup untouchable, and the
EiDL audit of 2026-11-29 found three things in that markup that only a patch can fix: the
box headers vanish from text extraction, the heading anchor puts a real "¶" into every
extraction, and the boxes are `<aside>`s, which the accessibility tree reads as landmarks.
React re-renders the page from the *bundle* on hydration, so a fix made only in the served
HTML is gone after the first frame. The bundle has to be patched, before MyST builds.

So the build fetches the **release asset** of `jupyter-book/myst-theme` for tag
`myst-to-react@2.1.1`, refuses it unless its SHA-256 is the one below, unpacks it where MyST
caches a site template (`_build/templates/site/myst/book-theme`) and patches the bundles
there. `myst.yml` says `template: book-theme`, and MyST, finding the directory, does not
download its own. The archive is not kept in the repository: 23.5 MB per theme bump, for a
file that can be re-fetched and verified.

What it patches
---------------
Everything below is matched by structure, not by minified names, must occur the same number
of times in the server bundle as in the browser bundles, and fails the install if it does
not occur at all -- then the theme moved. A second run is a no-op (each patch leaves a
marker comment).

* `STRUKTUR`: the admonition and the prf boxes stop being `<aside>`s. They become `<div>`s
  with `role="note"` (admonitions) or `role="group"` plus `aria-labelledby` (prf boxes),
  and the header of both becomes a `<p>` instead of a `<div>` of `<span>`s. The header was
  not a block element, so trafilatura dropped 98 of 101 headers while keeping the bodies;
  classes and `id` stay, the `id` carries the `aria-labelledby` relation. Not an `<h3>`:
  that would add 111 headings to the outline.
* `ANKER`: the heading anchor carries a real "¶" text node, which lands in every text
  extraction, once per heading. The default for `children` becomes empty and the anchor gets
  the class `ds-anchor`, on which `_site/custom-style.css` puts the character back as
  `::after`.

What it does not patch (the EiDL version does, because it translates the German edition):
interface strings, box names, breadcrumbs.

Ported from the EiDL edition's `_site/vendor/install_template.py` (2026-11-27), see
`devnotes/build-log-2026-11-27-theme2x.md` there.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
ZIEL = ROOT / "_build" / "templates" / "site" / "myst" / "book-theme"
CACHE = ROOT / "_build" / "cache" / "book-theme.zip"

URL = ("https://github.com/jupyter-book/myst-theme/releases/download/"
       "myst-to-react%402.1.1/book-theme.zip")
SIZE = 23_487_865
SHA256 = "9104dd5eb5f94726cdc46e750dfcaab8332cfe55d40e91ce9db65e25d010128a"

# MyST treats the template as present if this file sits at the top of ZIEL. A level too deep
# and it downloads its own copy, which is why the archive's wrapper (1.x) is removed.
MARKER = "template.yml"


def tolerant(pattern: str) -> str:
    """Leave open which quote character is meant.

    Theme 2.x's bundler writes strings in backticks, 1.4.x in double quotes; attribute names
    stay double-quoted in both. Every `"` in a pattern may therefore also be `` ` `` or `'`.
    """
    return pattern.replace('"', '["\'`]')


# (pattern, replacement, marker): the marker stands in the bundle after replacing and says a
# previous run did it. Patterns are regular expressions; groups carry over. Boxes are told
# apart by the shape of their props object, which is the same in both bundles: the admonition
# has `{className:...}`, prf and exercise have `{id:...}`.
STRUKTUR = [
    (r'\?\(0,([\w$]+)\.jsx\)\("details",\{([^{}]*)\}\):\(0,([\w$]+)\.jsx\)\("aside",\{className:',
     r'?(0,\1.jsx)("details",{\2}):(0,\3.jsx)("div"/*ds:box-div-note*/,{role:"note",className:',
     "/*ds:box-div-note*/"),
    # A: the box container passes unknown props on to the div (prf and exercise)
    (r'\(\{id:([\w$]+),dropdown:([\w$]+),className:([\w$]+),children:([\w$]+)\}\)=>\2\?'
     r'\(0,([\w$]+)\.jsx\)\("details",\{id:\1,className:\3,children:\4\}\):'
     r'\(0,\5\.jsx\)\("aside",\{id:\1,className:\3,children:\4\}\)',
     r'({id:\1,dropdown:\2,className:\3,children:\4,...DSX})=>\2?'
     r'(0,\5.jsx)("details",{id:\1,className:\3,children:\4}):'
     r'(0,\5.jsx)("div"/*ds:box-div-props*/,{id:\1,...DSX,className:\3,children:\4})',
     "/*ds:box-div-props*/"),
    # B: the prf render site assigns role, label and the id of the header line
    (r'\(\{title:([\w$]+),kind:([\w$]+),colorScheme:([\w$]+)="proof",dropdown:([\w$]+),'
     r'children:([\w$]+),identifier:([\w$]+),enumerator:([\w$]+),className:([\w$]+)\}\)\{'
     r'([\s\S]{0,200}?)\{id:\6,dropdown:\4,className:(\(0,[\w$]+\.default\)\("myst-proof my-5)'
     r'([\s\S]{0,600}?)\("div",\{className:(\(0,[\w$]+\.default\)\("myst-proof-title)',
     r'({title:\1,kind:\2,colorScheme:\3="proof",dropdown:\4,'
     r'children:\5,identifier:\6,enumerator:\7,className:\8}){'
     r'\9{id:\6,role:"group","aria-labelledby":("prf-"+\2+"-"+\7+"-title"),dropdown:\4,className:\10'
     r'\11("p"/*ds:box-title-p*/,{id:("prf-"+\2+"-"+\7+"-title"),'
     r'/*ds:box-title-id*/className:\12',
     "/*ds:box-title-p*/"),
    # C: the admonition's header becomes a paragraph, for the same reason as B
    (r'\(0,([\w$]+)\.jsx\)\("div",\{className:\(0,([\w$]+)\.default\)\(("?)'
     r'(myst-admonition-header-text)',
     r'(0,\1.jsx)("p"/*ds:admonition-title-p*/,{className:(0,\2.default)(\3\4',
     "/*ds:admonition-title-p*/"),
]

# The heading anchor carries a real "¶" text node (329 in the EiDL book, one per heading).
ANKER = [
    (r'children:([\w$]+)="¶"',
     r'children:\1=""/*ds:pilcrow-css*/',
     "/*ds:pilcrow-css*/"),
    (r'\(0,([\w$]+)\.default\)\(("?)(no-underline text-inherit hover:text-inherit)',
     r'/*ds:anchor-class*/(0,\1.default)(\2ds-anchor \3',
     "/*ds:anchor-class*/"),
]


def fetch() -> Path:
    """The release archive, from the cache or the network, verified either way."""
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    if not CACHE.is_file() or hashlib.sha256(CACHE.read_bytes()).hexdigest() != SHA256:
        print(f"Fetching {URL}")
        tmp = CACHE.with_suffix(".part")
        with urllib.request.urlopen(URL, timeout=120) as r, tmp.open("wb") as f:
            shutil.copyfileobj(r, f)
        tmp.replace(CACHE)
    data = CACHE.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != SHA256 or len(data) != SIZE:
        CACHE.unlink()
        sys.exit(f"ERROR: {URL}\n  sha256 {got}, {len(data)} bytes; pinned: {SHA256}, {SIZE}. "
                 f"The pin is the 2.1.1 release asset; moving it is a port of tools/ "
                 f"(SEO-NOTES.md, 'Theme 2.1.1').")
    return CACHE


def server_bundle() -> Path:
    """The bundle for server rendering, in both layouts."""
    for rel in ("build/index.js", "renderer/server/index.js"):
        p = ZIEL / rel
        if p.is_file():
            return p
    sys.exit(f"ERROR: no server bundle in {ZIEL.relative_to(ROOT)} -- layout moved?")


def browser_bundles() -> list[Path]:
    """The bundles for hydration in the browser, in both layouts."""
    for rel in ("public/build", "renderer/client"):
        d = ZIEL / rel
        if d.is_dir():
            return sorted(d.rglob("*.js"))
    sys.exit(f"ERROR: no browser bundles in {ZIEL.relative_to(ROOT)} -- layout moved?")


def apply(table: list, what: str) -> int:
    """Apply a replacement list, the same number of times in server and browser bundles."""
    server = server_bundle()
    browser = browser_bundles()
    texts = {p: p.read_text(encoding="utf-8", errors="surrogateescape") for p in [server, *browser]}
    bad = 0
    for pattern, repl, marker in table:
        rx = re.compile(tolerant(pattern))
        n_server = len(rx.findall(texts[server]))
        n_browser = sum(len(rx.findall(texts[p])) for p in browser)
        if n_server == n_browser == 0:
            if marker in texts[server] and any(marker in texts[p] for p in browser):
                continue  # already patched
            print(f"ERROR: {what}: {pattern!r} not found -- the theme moved, or "
                  f"{ZIEL.relative_to(ROOT)} comes from an older patch (delete it once)",
                  file=sys.stderr)
            bad += 1
        elif n_server != n_browser:
            print(f"ERROR: {pattern!r} {n_server}x in the server, {n_browser}x in the browser "
                  f"bundles", file=sys.stderr)
            bad += 1
        else:
            for p in texts:
                texts[p] = rx.sub(repl, texts[p])
    if bad:
        return 1
    for p, t in texts.items():
        if t != p.read_text(encoding="utf-8", errors="surrogateescape"):
            p.write_text(t, encoding="utf-8", errors="surrogateescape")
            print(f"{what} patched: {p.relative_to(ROOT)}")
    return 0


def patch() -> int:
    return apply(STRUKTUR, "box markup") or apply(ANKER, "heading anchor")


def main() -> int:
    if (ZIEL / MARKER).is_file():
        print(f"Template already in {ZIEL.relative_to(ROOT)}.")
        return patch()

    archive = fetch()
    ZIEL.parent.mkdir(parents=True, exist_ok=True)
    if ZIEL.exists():
        shutil.rmtree(ZIEL)
    raw = ZIEL.parent / "_unpacked"
    if raw.exists():
        shutil.rmtree(raw)
    with zipfile.ZipFile(archive) as z:
        z.extractall(raw)

    # Two shapes: template.yml at the top of the archive (2.x) -- then what was unpacked is
    # the target -- or one directory deeper (1.x).
    if (raw / MARKER).is_file():
        raw.rename(ZIEL)
    else:
        inner = [p for p in raw.iterdir() if p.is_dir()]
        if len(inner) != 1:
            print(f"ERROR: no {MARKER} at the top and not exactly one directory, found "
                  f"{[p.name for p in inner]}", file=sys.stderr)
            return 1
        inner[0].rename(ZIEL)
        shutil.rmtree(raw)

    if not (ZIEL / MARKER).is_file():
        print(f"ERROR: {MARKER} missing after unpacking", file=sys.stderr)
        return 1
    print(f"Template unpacked to {ZIEL.relative_to(ROOT)}")
    return patch()


if __name__ == "__main__":
    raise SystemExit(main())
