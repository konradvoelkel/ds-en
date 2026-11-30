#!/usr/bin/env python3
"""What this theme's hydration throws away, and how it comes back.

    python3 tools/hydration.py <site-url> <html-dir> [--base BASE_URL] [--lang en]
    python3 tools/hydration.py --check <html-dir> [--base BASE_URL] [--lang en]
    python3 tools/hydration.py --check-rendered <html-dir> [--lang en] [--pages N]

Ported from the EiDL edition's tools/hydration.py (2026-11-29).

Run it as the **last** step of the `pages` job that touches HTML: after `freshness.py`,
`llms_txt.py`, `hreflang.py`, `vendor_assets.py`, `head_meta.py`, `inject_jsonld.py`,
`thebe_gate.py`, `trailing_slash.py` and `stable_card.py` (the last of them rewrites the card
URL in every HTML file). It reads back the tags and nodes those steps wrote into the head and
builds its guard from them. Before any step that compresses or hashes the artifact, like
every step that changes HTML.


Why this script exists
----------------------

The `<head>` belongs to the React tree, and the client renders it anew from the hydration
payload. Whatever a step after the build wrote into the markup is gone after the first
frame -- *unless MyST itself wrote the same tag*. What MyST sets itself survives; what a
step adds does not.

Measured on ds-en with theme 2.1.1 / mystmd 1.x, 2026-11-30, in the Browser pane against
the artifact the chain produces (served locally, 5 s after load; the raw head is fetched
again with `cache: reload` and parsed with DOMParser, then compared element by element with
the live `document.head`):

| tag                                            | shipped | rendered |
|---|---|---|
| `link rel="canonical"`                         | there   | **gone** |
| `meta property="og:url"`, `og:site_name`, `og:type`, `og:locale`, `og:locale:alternate` | there | **gone** |
| `meta name="twitter:card"`                     | there   | **gone** |
| `meta property="article:modified_time"`        | there   | **gone** |
| `link rel="alternate" type="text/markdown"`    | there   | **gone** |
| `link rel="alternate" hreflang=...` (en, de, x-default) | there | **gone** |
| `meta property="og:image"`, `meta name="image"` | absolute | **root-relative again** |
| `link rel="preload" as="font"` (two fonts)     | there   | gone (deliberately not restored, below) |
| `link rel="preload" as="image"` (figures)      | dropped by head_meta | stays dropped |
| `<link rel="modulepreload">` x15               | dropped by head_meta | **back** (payload carries them) |
| `<dialog id="myst-no-css">`                    | there (no step removes it) | there |
| `<html lang>`, `<title>`, `ld+json`, `meta name="description"`, `og:title`, `og:description` | there | there |
| link to the KaTeX stylesheet                   | `/vendor/...`, no `integrity` | `/vendor/...` **with** `integrity` and `crossorigin` (payload still has the CDN-era attributes) |

(The modulepreload and KaTeX rows are not this tool's business: modulepreload is a `head_meta.py`
trade-off, the KaTeX integrity is `vendor_assets.py`'s. They are listed because a reader of
the rendered DOM will see them and wonder.)

Per page type the tag counts are in the report that came with this port; the rule below is
the part that has to be kept.

**Whoever raises the theme or mystmd re-surveys this list on the rendered DOM.** The list
below is a survey of one theme, not a property of React. In the EiDL edition it was
incomplete for two audits after the move to theme 2.1.1: ten OG tags shipped, seven stood
after hydration, and `og:image:width`, `og:image:height`, `og:image:alt` and
`twitter:image:alt` were missing without any gate noticing. They are in `GESCHUETZT` here
from the start. (ds-en writes none of the four today, so on this edition they match nothing;
the day a step starts writing them they are already covered.) Re-survey with
`--check-rendered`, and by comparing the count of tags in the raw head against the live
DOM, as the measurement above did.


Why the guard watches `document` and not `document.head`
--------------------------------------------------------

The EiDL edition measured that React can **replace** `documentElement`, with its `<head>`,
under theme 1.4.x: a `MutationObserver` on the old head fires four times and is then an
observer on a detached node. `document` is never replaced. The guard therefore observes
`document` with `subtree:true` and looks `document.head` and `document.documentElement` up
afresh on every run instead of holding them. Under theme 2.1.1 *on ds-en* the replacement
was not observed (`lang`, `<title>` and the `ld+json` block survive without any guard), so
this is precaution rather than necessity -- the same status it has in the German edition
since mystmd 1.13.0 / theme 1.4.1. It costs nothing and covers the theme that changes its
mind.


Which way for which tag
-----------------------

Where the theme renders a field of the payload, the field is set -- then React renders the
right thing by itself and there is no mismatch. **Where there is none, only the guard
remains.**

Exactly one case has a field: `og:image` (and `<meta name="image">`). The theme builds it
from `page.frontmatter.thumbnailOptimized || thumbnail` (chapters) or the same pair under
`project` (landing page). `head_meta.py` puts the card in there, but **root-relative**
(`/_public/social-card.png`; measured in the decoded payload). OpenGraph wants an absolute
URL, and that is why Google's rendering of a page of the sibling editions showed a relative
`og:image`. `absolute_card()` makes the fields absolute; the guard does **not** carry
`og:image`. Nothing else in the payload is touched: `project.pages[]` carries a `thumbnail`
too, but that is the small preview on hovering an internal link, not a card.

`page.domain` needs nothing here: `head_meta.py` already sets it to the origin.

**The two font preloads are not carried**, and that is a decision. A preload acts in the
shipped document before the stylesheet is parsed; by the time of hydration both `woff2` have
long been requested. Re-attaching one afterwards does nothing but make a measurement look
green. The same goes for the figure preloads and modulepreloads that `head_meta.py` drops:
they are not re-dropped here, because removing a node after the browser has acted on it
saves nothing.


Guarded tags and kept nodes
---------------------------

`GESCHUETZT` are tags that can be rebuilt from their attributes. `BEWAHRT` are nodes with
*content* that can only be hung back: on ds-en that is the `ld+json` block. (The German
edition also keeps two `<style>` nodes there; ds-en writes its figure sizes and the outline
reserve into `myst-theme.css`, which the theme itself re-adds, so there is nothing to keep.
Measured: no `<style id=...>` of ours exists in any head.) The guard grabs the kept nodes by
selector at parse time and hangs them back as soon as they are detached -- that is why it
stands at the **end** of the head, behind them.


The title
---------

The guard carries the built `<title>` as data and restores it. On the chapters this idles,
because the theme builds the same title; on the landing page it is what `head_meta.py` left.
It is carried *unescaped*: `<title>` and the tag attributes are read out of markup, where
`&#x27;` stands for `'`, and `setAttribute` / `document.title` want the character.


The trap from ds-en's own past, and why every write is checked
---------------------------------------------------------------

`json.JSONDecoder().raw_decode` returns the **absolute index** of the end of the JSON in the
document, not the number of characters consumed. Whoever reads it as a length and slices
`doc[start + end:]` cuts `start` too far -- past the end of the document, and the rest
silently becomes `""` (SEO-NOTES.md §15: every page 315 characters short, without `</script>`,
`</body>`, `</html>` and without the module script that boots the client; browsers close open
tags, so nothing looked wrong). The turbo-stream helpers in `tools/turbostream.py` avoid it;
this script still asks, after every write, whether the document ends in `</html>` and the
payload is readable, and `--check` asks it again over everything.


What `--check` cannot do
------------------------

It checks the **artifact**: the guard is there, it fits its head, the document is whole, the
card in the payload is absolute. It does **not** check what the browser makes of it -- the
gap that hid this finding for two audits in the sibling edition. `--check-rendered` loads
pages in the Chromium that Playwright ships, waits for hydration, and compares the live DOM
with the guarded tags of the raw head one by one. It needs a package, so it does **not** run
in CI (the image installs no Python package) but by hand after a theme or mystmd update:

    uv run --only-group dev python tools/hydration.py --check-rendered _build/html

Without Playwright it says so and exits 2, not 0 -- "not measured" is not success.


Running twice
-------------

Idempotent. In the payload only what is not yet set is set. The guard is recognised by its
marker and **replaced**, not appended a second time: it carries data, and the data may have
changed. It always moves to the end of the head.
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import sys

import artefakt
import turbostream

# Marker of the head guard. A second run replaces it by this.
MARKER = "/*head-guard*/"
GUARD_RE = re.compile(r"<script>" + re.escape(MARKER) + r".*?</script>", re.S)

# Tags that hydration throws away and that the guard rebuilds from their attributes, each
# as (pattern in the head, the attributes that make up the tag's identity).
#
# The values are *not* written here but read from the built head: otherwise this would be a
# second source of truth next to freshness.py, llms_txt.py, hreflang.py, head_meta.py and
# stable_card.py, and drift. og:image is missing on purpose -- it has a payload field, see
# absolute_card().
#
# The four image tags (og:image:width, og:image:height, og:image:alt, twitter:image:alt) are
# in because the EiDL edition lost them silently after the move to theme 2.1.1 (fourth
# audit, 2026-11-29). Whoever raises the theme or mystmd re-surveys this list on the
# rendered DOM -- see the docstring.
GESCHUETZT = (
    (re.compile(r'<link\b[^>]*\brel="canonical"[^>]*>', re.I), ("rel",)),
    (
        re.compile(
            r'<meta\b[^>]*\bproperty="(?:og:url|og:site_name|og:type|og:locale'
            r"|og:locale:alternate"
            r"|og:image:width|og:image:height|og:image:alt"
            r'|article:modified_time)"[^>]*>',
            re.I,
        ),
        ("property",),
    ),
    (
        re.compile(r'<meta\b[^>]*\bname="(?:twitter:card|twitter:image:alt)"[^>]*>', re.I),
        ("name",),
    ),
    (re.compile(r'<link\b[^>]*\btype="text/markdown"[^>]*>', re.I), ("rel", "type")),
    (re.compile(r'<link\b[^>]*\bhreflang="[^"]*"[^>]*>', re.I), ("rel", "hreflang")),
)

# Nodes with content that the guard can only hang back. The order is the one in which it
# re-attaches them; it does not matter for any of them.
BEWAHRT = ('script[type="application/ld+json"]',)
BEWAHRT_RE = {
    'script[type="application/ld+json"]': re.compile(
        r'<script\b[^>]*\btype="application/ld\+json"', re.I
    ),
}

ATTR_RE = re.compile(r'([a-zA-Z:_-]+)\s*=\s*"([^"]*)"')
TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)


def head_slice(doc: str, f: pathlib.Path) -> str:
    """Only the head. The rest of the document carries the payload -- the whole page once
    more -- and a pattern run over it would find strings that are data."""
    i = doc.find("</head>")
    if i < 0:
        sys.exit(f"ERROR: {f} has no </head>")
    return doc[:i]


def collect_tags(head: str, f: pathlib.Path) -> list[dict]:
    """Read the guarded tags out of the head, as data for the guard.

    The selector names only the identity attributes (`rel`, `property`, `name`, `type`,
    `hreflang`), not `href` or `content`: otherwise a tag with a wrong value would not be
    corrected but get a second one beside it. Attribute values are unescaped (`&#x27;`).
    """
    tags: list[dict] = []
    seen: set[str] = set()
    for pattern, ident in GESCHUETZT:
        for m in pattern.finditer(head):
            tag = m.group(0)
            name = "link" if tag.lower().startswith("<link") else "meta"
            attrs = {k: html.unescape(v) for k, v in ATTR_RE.findall(tag)}
            missing = [k for k in ident if k not in attrs]
            if missing:
                sys.exit(f"ERROR: {f}: {tag} lacks {missing} -- no selector can be built")
            sel = name + "".join(f'[{k}="{attrs[k]}"]' for k in ident)
            if sel in seen:
                sys.exit(
                    f"ERROR: {f}: two tags with the same selector {sel} -- the guard"
                    " could not tell them apart"
                )
            seen.add(sel)
            tags.append({"n": name, "s": sel, "a": attrs})
    return tags


def kept_nodes(head: str) -> list[str]:
    """The selectors from BEWAHRT for which this head holds a node at all."""
    return [s for s in BEWAHRT if BEWAHRT_RE[s].search(head)]


def js_literal(obj) -> str:
    """JSON as a JavaScript literal inside a `<script>`.

    A bare `<` could close the tag early, and U+2028/U+2029 are ordinary characters in JSON
    but line terminators in JavaScript.
    """
    out = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    return out.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def guard_script(path: str, tags: list[dict], keep: list[str], lang: str, title: str) -> str:
    """The guard.

    `location.pathname` is checked against the path this data set was built for. In a
    static build every click is a real page load, so the case does not arise; if it did,
    the page would carry *no* tags rather than the wrong ones, which is the right way
    round -- a canonical pointing at the previous page is worse than none.

    `document` as the observation target, and looking up `document.head` and
    `document.documentElement` afresh on every run, are the core: see the docstring.
    """
    data = js_literal({"p": path, "t": tags, "k": keep, "l": lang, "ti": title})
    js = (
        "(function(){var D=" + data + ",b=false,K=[];"
        # Grab the kept nodes at parse time -- afterwards they are detached and
        # querySelector no longer finds them.
        "for(var j=0;j<D.k.length;j++){var n=document.head.querySelector(D.k[j]);"
        "if(n)K.push(n)}"
        'function p(){var x=location.pathname;return x.charAt(x.length-1)==="/"?x:x+"/"}'
        "function f(){if(b||p()!==D.p)return;b=true;try{"
        "var h=document.head,e=document.documentElement;"
        'if(e.getAttribute("lang")!==D.l)e.setAttribute("lang",D.l);'
        "if(document.title!==D.ti)document.title=D.ti;"
        "for(var i=0;i<D.t.length;i++){var t=D.t[i],x=h.querySelector(t.s);"
        "if(!x){x=document.createElement(t.n);h.appendChild(x)}"
        "for(var k in t.a){if(x.getAttribute(k)!==t.a[k])x.setAttribute(k,t.a[k])}}"
        "for(var j=0;j<K.length;j++){if(!K[j].isConnected)h.appendChild(K[j])}"
        "}finally{b=false}}f();"
        "new MutationObserver(f).observe(document,{childList:true,subtree:true,"
        'attributes:true,attributeFilter:["lang"]});})();'
    )
    return f"<script>{MARKER}{js}</script>"


def edit_payload(doc: str, mutate) -> tuple[str, int]:
    """Hand the turbo-stream payload to `mutate` and write it back if it changed."""
    return turbostream.bearbeiten(doc, mutate)


def absolute_card(doc: str, site: str, base: str) -> tuple[str, int]:
    """Make the preview card in the payload absolute.

    Only what points root-relative under the base path into the artifact's file folder
    (`/build/` or `/_public/`, see `tools/artefakt.py`) is rewritten -- so a second run is
    idle and a foreign URL stays untouched. The two fields are the ones the theme builds
    `og:image` from, in `page.frontmatter` and `project` (`turbostream.kartenknoten`).
    """
    prefixes = tuple(f"{base}/{o}/" for o in artefakt.ORDNER)

    def carry(data: list) -> int:
        cache: dict[str, int] = {}
        n = 0
        for node in turbostream.kartenknoten(data):
            for key in ("thumbnail", "thumbnailOptimized"):
                found = turbostream.hole(data, node, key)
                if found is None or not isinstance(found[1], str):
                    continue
                url = found[1]
                if not url.startswith(prefixes):
                    continue
                turbostream.setze(data, node, key, site + url[len(base):], cache)
                n += 1
        return n

    return edit_payload(doc, carry)


def whole(doc: str, f: pathlib.Path) -> None:
    """The postcondition the raw_decode accident cost: is the document whole?"""
    if not doc.rstrip().endswith("</html>"):
        sys.exit(f"ERROR: {f} does not end in </html> -- the cut was too far")
    if not turbostream.vorhanden(doc):
        sys.exit(f"ERROR: {f} has no turbo-stream payload any more")
    if turbostream.lesen(doc) is None:
        sys.exit(f"ERROR: {f} has no readable turbo-stream payload any more")


def page_title(head: str, f: pathlib.Path) -> str:
    m = TITLE_RE.search(head)
    if not m:
        sys.exit(f"ERROR: {f} has no <title>")
    return html.unescape(m.group(1)).strip()


def page_path(base: str, rel: pathlib.PurePath) -> str:
    """The path the page is served under -- with the trailing slash."""
    return f"{base}/" if str(rel) == "." else f"{base}/{rel}/"


def guard_for(doc: str, f: pathlib.Path, base: str, root: pathlib.Path, lang: str) -> str:
    head = head_slice(doc, f)
    return guard_script(
        page_path(base, f.parent.relative_to(root)),
        collect_tags(head, f),
        kept_nodes(head),
        lang,
        page_title(head, f),
    )


def check(root: pathlib.Path, base: str, lang: str) -> int:
    """Once more over everything, on the artifact. What that cannot do: see docstring."""
    pages = sorted(root.rglob("index.html"))
    if not pages:
        sys.exit(f"ERROR: no page under {root}")
    n_tags = n_keep = 0
    prefixes = tuple(f"{base}/{o}/" for o in artefakt.ORDNER)
    for f in pages:
        doc = f.read_text(encoding="utf-8")
        whole(doc, f)
        head = head_slice(doc, f)
        if guard_for(doc, f, base, root, lang) not in doc:
            sys.exit(
                f"ERROR: {f} carries no guard that fits its head -- did a step after"
                " hydration.py write tags?"
            )
        tags = collect_tags(head, f)
        keep = kept_nodes(head)
        if not any(t["s"] == 'link[rel="canonical"]' for t in tags):
            sys.exit(f"ERROR: {f} has no canonical for the guard to hold")
        for sel in keep:
            if BEWAHRT_RE[sel].search(head).start() > head.find(MARKER):
                sys.exit(
                    f"ERROR: {f}: {sel} stands behind the guard -- the guard grabs the"
                    " kept nodes at parse time, so this one would not be among them"
                )
        if 'script[type="application/ld+json"]' not in keep:
            sys.exit(f"ERROR: {f} has no ld+json for the guard to keep")
        n_tags += len(tags)
        n_keep += len(keep)
        data = turbostream.lesen(doc)
        for node in turbostream.kartenknoten(data):
            for key in ("thumbnail", "thumbnailOptimized"):
                found = turbostream.hole(data, node, key)
                if found is not None and isinstance(found[1], str) and found[1].startswith(prefixes):
                    sys.exit(
                        f"ERROR: {f}: {key} in the payload is still relative"
                        f" ({found[1]}) -- og:image would be relative again after hydration"
                    )
    print(
        f"OK {len(pages)} pages: document whole, payload readable, card absolute; "
        f"{n_tags} tags and {n_keep} kept nodes in the guards, each fitting its head"
    )
    print("  (measured on the artifact -- what the browser makes of it is --check-rendered)")
    return 0


# Run in the page after hydration. Takes the guarded tags of the *raw* head and reports
# which of them the live DOM lacks or carries with other attributes. Kept as one string so
# that the same text can be run by hand in any browser console.
RENDERED_JS = """(tags) => {
  const bad = [];
  for (const t of tags) {
    const x = document.head.querySelector(t.s);
    if (!x) { bad.push('missing ' + t.s); continue; }
    for (const k in t.a) if (x.getAttribute(k) !== t.a[k]) bad.push('changed ' + t.s + ' ' + k);
  }
  const og = document.head.querySelector('meta[property="og:image"]');
  return {
    bad,
    live: tags.length - bad.length,
    lang: document.documentElement.lang,
    ldjson: document.querySelectorAll('script[type="application/ld+json"]').length,
    title: document.title,
    ogimage: og ? og.getAttribute('content') : null,
  };
}"""


def check_rendered(root: pathlib.Path, lang: str, n_pages: int) -> int:
    """Look in a real browser, after hydration. Not for CI, see docstring."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "ERROR: --check-rendered needs Playwright, and the image installs no Python"
            " package.\n"
            "  uv run --only-group dev python tools/hydration.py --check-rendered"
            " _build/html\n"
            '"not measured" is not success, hence exit code 2.'
        )
        return 2
    import functools
    import http.server
    import socketserver
    import threading

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as srv:
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        # Landing page first, then evenly spread over the rest: one of each page type.
        all_pages = sorted(root.rglob("index.html"))
        step = max(1, len(all_pages) // max(1, n_pages))
        targets = all_pages[::step][:n_pages]
        bad_pages = 0
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            for f in targets:
                rel = f.parent.relative_to(root)
                # The landing page as "/" and not "/./".
                path = "" if str(rel) == "." else f"{rel}/"
                page.goto(f"http://127.0.0.1:{port}/" + path, wait_until="load")
                page.wait_for_timeout(6000)
                doc = f.read_text(encoding="utf-8")
                head = head_slice(doc, f)
                tags = collect_tags(head, f)
                is_ = page.evaluate(RENDERED_JS, tags)
                want_title = page_title(head, f)
                errors = list(is_["bad"])
                if is_["lang"] != lang:
                    errors.append(f"lang={is_['lang']!r}")
                if is_["ldjson"] != 1:
                    errors.append(f"{is_['ldjson']} ld+json")
                if is_["title"] != want_title:
                    errors.append(f"title {is_['title']!r} instead of {want_title!r}")
                if not str(is_["ogimage"] or "").startswith("http"):
                    errors.append(f"og:image not absolute: {is_['ogimage']!r}")
                if errors:
                    bad_pages += 1
                    print(f"FAIL /{path} after hydration: {'; '.join(errors)}")
                else:
                    print(f"OK /{path}  ({is_['live']}/{len(tags)} guarded tags live)")
            browser.close()
        srv.shutdown()
    if bad_pages:
        print(f"ERROR: {bad_pages} of {len(targets)} pages lose head data")
        return 1
    print(
        f"OK {len(targets)} pages keep language, every guarded tag, an absolute og:image,"
        " ld+json and the title after hydration"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("site", nargs="?", help="site URL with base path, i.e. $SITE")
    ap.add_argument("html_dir")
    ap.add_argument("--base", default="", help="BASE_URL, the path the site lives under")
    ap.add_argument("--lang", default="en", help="language the guard holds")
    ap.add_argument("--check", action="store_true", help="measure the artifact only")
    ap.add_argument(
        "--check-rendered",
        action="store_true",
        help="measure in a browser after hydration (needs Playwright)",
    )
    ap.add_argument("--pages", type=int, default=4, help="how many pages --check-rendered loads")
    args = ap.parse_args()

    root = pathlib.Path(args.html_dir)
    base = args.base.rstrip("/")

    if args.check_rendered:
        return check_rendered(root, args.lang, args.pages)
    if args.check:
        return check(root, base, args.lang)

    if not args.site:
        sys.exit("ERROR: without --check the site URL is required")
    site = args.site.rstrip("/")
    if base and not site.endswith(base):
        sys.exit(f"ERROR: {site} does not end in {base} -- the origin would be a guess")

    pages = sorted(root.rglob("index.html"))
    if not pages:
        sys.exit(f"ERROR: no page under {root}")

    n_card = n_tags = n_keep = 0
    for f in pages:
        doc = f.read_text(encoding="utf-8")
        doc, card = absolute_card(doc, site, base)
        n_card += card

        # Always at the **end** of the head, even if one is already there: the guard grabs
        # the kept nodes at parse time, so they must stand in front of it. Replacing in
        # place could leave it in front of a node a later step wrote.
        if MARKER in doc:
            doc = GUARD_RE.sub("", doc, count=1)
        head = head_slice(doc, f)
        tags = collect_tags(head, f)
        keep = kept_nodes(head)
        script = guard_script(
            page_path(base, f.parent.relative_to(root)), tags, keep, args.lang,
            page_title(head, f),
        )
        doc = doc.replace("</head>", script + "</head>", 1)
        n_tags += len(tags)
        n_keep += len(keep)

        whole(doc, f)
        f.write_text(doc, encoding="utf-8")

    print(
        f"hydration: {len(pages)} pages, card in the payload made absolute ({n_card}), "
        f"{n_tags} tags and {n_keep} kept nodes in the guards"
    )
    return check(root, base, args.lang)


if __name__ == "__main__":
    raise SystemExit(main())
