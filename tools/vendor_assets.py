#!/usr/bin/env python3
"""Serve the theme's three third-party stylesheets from this origin instead of two CDNs.

**Update 2026-11-30 (theme 2.1.1):** `tools/dead_css.py` runs first and removes the Font
Awesome and jupyter-matplotlib links, so this tool vendors KaTeX only; `ASSETS` has one
entry and `_site/vendor/` one directory. The text below describes the three-stylesheet
situation of theme 1.4.x and is kept as the record of why the rewrite also covers `.js`.

    python3 tools/vendor_assets.py <html-dir> [--base BASE_URL]

Every page fetched three render-blocking stylesheets from `cdn.jsdelivr.net` and
`cdnjs.cloudflare.com`, and any page with mathematics fetched up to twenty font files from
jsdelivr on top of them -- nine on expectation-variance alone, pulled by the KaTeX
stylesheet relative to its own URL. That is a third party holding the IP address of every
reader of a book with a GDPR chapter, which is the argument `_site/fonts/PROVENANCE.txt`
already makes about the Google Fonts `@import`.

The difference is whose markup it is. The `@import` was line 3 of our own stylesheet and
could simply be deleted. These `<link>` tags are the MyST book theme's, so they are
rewritten after the build -- which is this tool. The files themselves are committed in
`_site/vendor/`, unmodified, with hashes and licences.


The part that makes this more than a sed
----------------------------------------

**The URLs are in the client JavaScript as well as in the HTML.** Remix renders `<head>`
links from route modules, so the bundle carries the same three URLs; `root-*.js` and two
shared chunks contain them. Rewriting only the server-rendered markup would have the page
load correctly and then, on hydration, re-add the CDN links -- fetching both copies, which
is worse than before the change and invisible unless you look at the network panel.

This is the same trap `head_meta.py` hit with the title, found the same way: by loading
the rewritten page rather than grepping it. So the rewrite covers `.html` and `.js` alike,
and the deploy guard greps the whole artifact rather than the HTML.


Why it fails instead of falling back
------------------------------------

Each URL is matched by a pattern that allows *any* version, so a MyST upgrade that bumps
KaTeX is reported as exactly that -- "the theme asks for katex@0.16.0, _site/vendor has
0.15.2" -- instead of as a string that could not be found. It then exits non-zero.

That is deliberate. The tempting behaviour is to leave an unknown version pointing at the
CDN so the build keeps working; that silently restores the thing this directory exists to
remove, and the guard in `pages.yml` would catch it only because it greps for the CDN
hostnames at all. Better to stop and be re-vendored.


What this does *not* remove, and must not claim to
--------------------------------------------------

After this runs the two CDN hostnames still appear in three files, and that is correct:

    thebe-lite.min.js   https://cdn.jsdelivr.net/pyodide/v0.27.0/full/pyodide.js
    thebe-core.min.js   cdnjs .../mathjax/2.7.5, .../require.js/2.3.6, cdn.jsdelivr.net/npm/
    build/_shared/chunk-LS4ALTVG.js   the same three

That is thebe's runtime -- the in-browser Python kernel and the loader for Jupyter widget
packages -- and it is fetched only when a reader presses the button that makes a notebook
live. Pyodide alone is tens of megabytes before any package; vendoring it is not on the
table, and a reader who has asked to run Python in their browser has asked for a network
fetch by definition.

So the accurate claim is narrow and worth stating narrowly: **reading the book now
contacts no third party. Running the code in it still does.** The deploy guard therefore
greps for the three stylesheet URLs rather than for the hostnames -- a guard that failed
on any mention of jsdelivr could only be satisfied by deleting thebe.

(`vendor/PROVENANCE.txt` also quotes all three URLs, being the file that explains them.
It is published with the licences, as the OFL requires for the Font Awesome face, and is
not rewritten: only `.html` and `.js` are.)


`integrity` and `crossorigin` are dropped
-----------------------------------------

The theme emits the KaTeX link with an SRI hash and `crossorigin="anonymous"`. The hash
would in fact still validate -- the vendored file is byte-exact, which was confirmed
*against that very hash* at vendor time -- but it is removed anyway, with the attribute
that goes with it. A hash pinned to one version of a file that now lives in this
repository is a tripwire for whoever next updates it: the stylesheet would not fail
loudly, it would simply be blocked, and the site would lose its mathematics typesetting
with nothing in the build log. Same-origin assets here are covered by the repository, not
by SRI.

**From both places, which is the correction of 2026-10-18.** This section described the
decision and the code applied it to the `.html` only, leaving
`integrity:"sha384-…",crossOrigin:"anonymous"` in the props object in
`build/_shared/chunk-*.js` beside the href this tool had just rewritten. That is not a
cosmetic inconsistency, because of the very thing the section above this one is about: the
bundle is what the browser's `<link>` ends up being compared against. React 19 hydrates a
`<link rel="stylesheet">` carrying no `precedence` as an ordinary element and matches it on
**exactly four attributes -- `rel`, `href`, `crossorigin` and `title`**. `crossorigin`
absent in the document against `"anonymous"` in the props is a mismatch; `<head>` is a
host singleton, so React scans the rest of it for a `<link>` that does match, finds none,
and throws **React error #418**. Its answer to that is not to patch the DOM but to discard
the whole server-rendered document and render it again -- which cost this site every
markup-level fix in `SEO-NOTES.md` for a week, on all thirty pages, while looking exactly
like a bug in the theme. The diagnosis is §20 of that file.

So the two keys are stripped from the HTML tag and from the props object, and the
postcondition is the artifact: after this runs, no `.html` tag and no `.js` props object
that names a vendored file may carry either key. `integrity` alone would not break
hydration -- React does not compare it -- but it is removed for the reason in the
paragraph above, and a guard that only covered the attribute that happens to break today
would be the same mistake in a smaller size.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import shutil
import sys

# Each entry: a regex matching the theme's URL with any version, the version actually
# vendored, and the path the rewrite points at (relative to the site root).
ASSETS = [
    (
        r"https://cdn\.jsdelivr\.net/npm/katex@([\d.]+)/dist/katex\.min\.css",
        "0.15.2",
        "vendor/katex/katex.min.css",
    ),
]

VENDOR_SRC = pathlib.Path("_site/vendor")


# The same two keys as they appear in the client bundle's props object, where they are
# property names React reads rather than identifiers a minifier may rename.
#
# Theme 2.x's bundler writes strings in backticks (1.4.x in double quotes), so every quote
# here is `["'`]`. With double quotes only, the HTML lost its `integrity` while the client
# bundle kept it, React rendered a `<link>` the markup did not have, and every page threw
# #418 on hydration (found 2026-11-30 by bisecting the chain; SEO-NOTES.md, "Theme 2.1.1").
Q = "[\"'`]"
JS_SRI = re.compile(r'\b(?:integrity|crossOrigin):' + Q + r'[^"\'`]*' + Q)

# And in the markup. Spelled lower-case there, because HTML attributes are.
HTML_SRI = re.compile(r'\s+(?:integrity|crossorigin)="[^"]*"', re.I)

# How long a props object holding one of these links is allowed to be before this stops
# believing it has found one. The real one is about 150 characters; the bound exists so
# that an href appearing somewhere unexpected cannot make the scan below treat a whole
# function body as an object literal and strip two keys out of the middle of it.
JS_OBJECT_MAX = 400


def strip_integrity(doc: str, local: str) -> str:
    """Drop integrity= and crossorigin= from a <link> now pointing at a local file."""

    def fix(m: re.Match) -> str:
        tag = m.group(0)
        if local not in tag:
            return tag
        return HTML_SRI.sub("", tag)

    return re.sub(r"<link\b[^>]*>", fix, doc)


def strip_integrity_js(doc: str, href: str) -> str:
    """Drop integrity: and crossOrigin: from each props object that now names `href`.

    Scans outwards from the href to the braces of the object literal holding it. These
    are minified props objects whose values are string literals, so there is nothing to
    balance and the nearest `{` behind and `}` ahead are the right ones; an occurrence
    that does not have that shape is left exactly as it is rather than guessed at, and
    the postcondition in `main` is what reports it. Separators are normalised afterwards
    instead of being matched, so that a key in any position -- first, last or between two
    others -- leaves a well-formed object.
    """
    needle_rx = re.compile(r'href:' + Q + re.escape(href) + Q)
    out: list[str] = []
    pos = 0
    while True:
        m = needle_rx.search(doc, pos)
        if m is None:
            out.append(doc[pos:])
            return "".join(out)
        i = m.start()
        needle = m.group(0)
        open_b = doc.rfind("{", pos, i)
        close_b = doc.find("}", i)
        if (
            open_b < 0
            or close_b < 0
            or "{" in doc[i:close_b]
            or close_b + 1 - open_b > JS_OBJECT_MAX
        ):
            out.append(doc[pos : i + len(needle)])
            pos = i + len(needle)
            continue
        obj, n = JS_SRI.subn("", doc[open_b : close_b + 1])
        if n:
            obj = re.sub(r",{2,}", ",", obj).replace("{,", "{").replace(",}", "}")
        out.append(doc[pos:open_b])
        out.append(obj)
        pos = close_b + 1


def sri_survivors(doc: str, suffix: str, local: str, href: str) -> list[str]:
    """Every place in one file that still pins a vendored stylesheet. The postcondition.

    Read back from the written file rather than counted while editing, so that a second
    run is a legitimate no-op that still has to pass, and so that a shape this tool's
    patterns do not reach is reported rather than silently left behind.
    """
    if suffix == ".html":
        return [
            t
            for t in re.findall(r"<link\b[^>]*>", doc)
            if local in t and HTML_SRI.search(t)
        ]
    found = []
    needle_rx = re.compile(r'href:' + Q + re.escape(href) + Q)
    m = needle_rx.search(doc)
    i = m.start() if m else -1
    while i >= 0:
        close_b = doc.find("}", i)
        open_b = doc.rfind("{", 0, i)
        # Same bound as the rewrite, so that this looks at the same text the rewrite
        # looked at: a window the size of a props object, around the href.
        if 0 <= open_b and 0 <= close_b and close_b + 1 - open_b <= JS_OBJECT_MAX:
            obj = doc[open_b : close_b + 1]
        else:
            obj = doc[i : i + JS_OBJECT_MAX]
        if JS_SRI.search(obj):
            found.append(obj[:JS_OBJECT_MAX])
        m = needle_rx.search(doc, i + 1)
        i = m.start() if m else -1
    return found


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("html_dir")
    ap.add_argument("--base", default="", help="BASE_URL, the path the site is served from")
    args = ap.parse_args()

    root = pathlib.Path(args.html_dir)
    if not (root / "index.html").exists():
        sys.exit(f"::error::{root}/index.html does not exist; run this after the HTML build")
    if not VENDOR_SRC.is_dir():
        sys.exit(f"::error::{VENDOR_SRC} is missing; it holds the committed stylesheets")

    shutil.copytree(VENDOR_SRC, root / "vendor", dirs_exist_ok=True)
    vendored = sum(1 for p in (root / "vendor").rglob("*") if p.is_file())

    files = [p for p in root.rglob("*") if p.suffix in (".html", ".js") and p.is_file()]
    counts = {local: 0 for _, _, local in ASSETS}
    referenced = {local: False for _, _, local in ASSETS}

    for f in files:
        try:
            doc = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        before = doc
        for pattern, want, local in ASSETS:
            for version in set(re.findall(pattern, doc)):
                if version != want:
                    sys.exit(
                        f"::error::{f} asks for version {version} of {local.split('/')[1]}, "
                        f"but _site/vendor has {want}. The theme has been upgraded: refetch "
                        f"that stylesheet and its fonts, check the hashes, and update "
                        f"_site/vendor/PROVENANCE.txt and ASSETS in this file."
                    )
            doc, n = re.subn(pattern, f"{args.base}/{local}", doc)
            counts[local] += n
            if f"{args.base}/{local}" in doc:
                referenced[local] = True
        if doc != before:
            # Both halves, every run: the markup's attributes and the bundle's props.
            # They have to agree, or React discards the document -- see the docstring.
            for _, _, local in ASSETS:
                if f.suffix == ".html":
                    doc = strip_integrity(doc, local)
                else:
                    doc = strip_integrity_js(doc, f"{args.base}/{local}")
            f.write_text(doc, encoding="utf-8")

    # Postconditions, not a tally of this run's edits: running twice is a legitimate
    # no-op that must still pass, while a theme that stopped loading one of these -- or
    # started loading it from a URL these patterns miss -- must fail.
    missing = [local for local, ok in referenced.items() if not ok]
    if missing:
        sys.exit(
            "::error::nothing in the build references these, before or after the "
            f"rewrite: {', '.join(missing)}. Either the theme stopped loading them -- in "
            "which case drop them from ASSETS and from _site/vendor -- or it now loads "
            "them from a URL these patterns do not match, and the CDN is still being hit."
        )

    # Every vendored file must be reachable at the path the rewrite now names.
    for _, _, local in ASSETS:
        if not (root / local).is_file():
            sys.exit(f"::error::rewrote references to /{local}, which is not in the artifact")

    # No vendored stylesheet may still be pinned, in the markup or in the bundle. Read
    # back off disk over the whole artifact, because the failure this catches is not a
    # missed edit but a *disagreement* between two files -- which no count of edits sees.
    pinned = 0
    for f in files:
        try:
            doc = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for _, _, local in ASSETS:
            for snippet in sri_survivors(doc, f.suffix, local, f"{args.base}/{local}"):
                print(f"::error::{f} still pins /{local}: {snippet}")
                pinned += 1
    if pinned:
        sys.exit(
            f"::error::{pinned} vendored stylesheet reference(s) still carry integrity or "
            "crossOrigin. If this is the markup, the <link> pattern in strip_integrity no "
            "longer matches the theme's tag. If it is a bundle, the props object has a "
            "shape strip_integrity_js does not reach -- a nested object, or the two keys "
            "spelled some other way by a newer esbuild. Fix it rather than relaxing this: "
            "an HTML tag and a props object that disagree on crossorigin make React "
            "discard the whole server-rendered document (SEO-NOTES.md §20)."
        )

    breakdown = ", ".join(f"{local.split('/')[1]}={counts[local]}" for _, _, local in ASSETS)
    print(
        f"vendor_assets: {vendored} files copied to /vendor, {sum(counts.values())} CDN "
        f"references rewritten across {len(files)} html/js files ({breakdown}); "
        f"0 still pinned by integrity or crossOrigin"
    )


if __name__ == "__main__":
    main()
