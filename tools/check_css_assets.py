#!/usr/bin/env python3
"""Check that every url() of the linked stylesheets exists in the artifact.

    python3 tools/check_css_assets.py <html-dir> [--base BASE_URL] [--check]

Ported from the EiDL edition's `tools/check_css_assets.py` (2026-11-27; same lineage as
ds-skript's, where it was written). It is a pure check -- it changes nothing -- so
`--check` is accepted for uniformity with the other tools and is the default and only
mode.

Why this script exists
----------------------

On 2026-10-16 the German edition (ds-skript) ran with the system font while this English
edition showed Inter. Konrad saw it comparing the two pages, not a check -- and the
pipeline was green.

The cause: `custom-style.css` declared `src: url('../fonts/inter-latin.woff2')`. MyST
stores this stylesheet **twice**,

    /myst-theme.css                        <- the HTML links this one
    <file folder>/custom-style-<hash>.css  <- fingerprinted, never loaded

and from the copy in the root path `../fonts/` pointed one level *above* the site base
path, i.e. at the server root. Answer: 302, no font, silent fall back to the system font.
For two storage locations no relative path can be right. (This edition was never exposed:
it writes `__BASE__` and the pages job substitutes it, which is why this tool reports a
surviving `__BASE__` as an error too.)

My first check resolved the path against the *fingerprinted* copy and reported "there".
It asked the right question of the wrong file. This script asks it of the file named in
the `<link>` -- that is the whole difference, and it is the difference between green and
right.

Second use: KaTeX names its twenty woff2 files relative to its own stylesheet
(`_site/vendor/PROVENANCE.txt`), Font Awesome as `../fonts/`. The script checks that
without knowing about it -- it falls under the same rule.


One resolvable source per @font-face is enough
----------------------------------------------

A `@font-face` names four or five formats per face, and `_site/vendor/` deliberately
vendors only the woff2 (reasoning there). Demanding every url() would complain about
intent -- a guard that cannot be satisfied, which people learn to ignore. What the browser
needs is required instead: **at least one** source per @font-face. If the *last* one is
missing, the face fails, and that is what turns this red.

url() outside a @font-face -- background images -- must resolve individually; there is no
alternative there.

Query and fragment are cut off before resolving: Font Awesome appends `?v=4.7.0` and
`#iefix`, which belong to the URL and not to the file name.


Where the stylesheets are (theme 1.4.x and 2.x)
-----------------------------------------------

Not hard-coded: the script reads the `<link rel="stylesheet">` of every page, so it
follows the theme. 1.4.x: `/build/_assets/app-<hash>.css`; 2.x: `/_assets/root-<hash>.css`
(measured 2026-11-30, together with `/myst-theme.css` and, after `vendor_assets.py`,
`/vendor/katex/katex.min.css`). In 2.x the root stylesheet has no font url() of its own
(one `data:` URI), so the fonts it is really about are `/myst-theme.css` (Inter,
JetBrains Mono) and KaTeX; if even those were gone, the count of checked url() would drop
to zero, which this version reports as an error instead of a green "0 checked".


What it does not check
----------------------

Absolute URLs to other hosts are skipped; whether a third party is reachable is not this
script's question (and the pages job forbids the CDN stylesheets anyway). `data:` URIs
likewise.

It checks existence, not content. A font that is there and has the wrong glyphs does not
show up here; that is what the checksums in PROVENANCE.txt are for.
"""

from __future__ import annotations

import argparse
import pathlib
import posixpath
import re
import sys

LINK = re.compile(r'<link\b[^>]*rel="stylesheet"[^>]*>', re.I)
HREF = re.compile(r'\bhref="([^"]*)"', re.I)
URL = re.compile(r"url\(\s*['\"]?([^)'\"]+)['\"]?\s*\)")
FONTFACE = re.compile(r"@font-face\s*\{[^}]*\}", re.I)


def artifact_path(root: pathlib.Path, url: str, base: str) -> pathlib.Path | None:
    """Root-absolute site URL -> path in the artifact, or None when it is outside.

    If BASE_URL is given and the URL does not fall under it, it is **outside this
    edition** -- on the server something else, not the same file one level up. That is the
    difference the error of 2026-10-16 hung on: "../fonts/" from /ds-skript/myst-theme.css
    gives /fonts/, and that is the server root.

    The first version of this function confused exactly that -- it cut off the leading "/"
    and found the file under public/fonts/, although the browser would never look there.
    The checker was green for exactly the error it was written for. Reproduced before it
    went into CI.
    """
    if base:
        if url == base:
            url = "/"
        elif url.startswith(base + "/"):
            url = url[len(base):]
        else:
            return None          # outside this edition
    if not url.startswith("/"):
        return None
    return root / url.lstrip("/")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("html_dir")
    ap.add_argument("--base", default="", help="BASE_URL, the path the site is served under")
    ap.add_argument("--check", action="store_true", help="accepted, this tool only checks")
    args = ap.parse_args()

    root = pathlib.Path(args.html_dir)
    base = args.base.rstrip("/")
    index = root / "index.html"
    if not index.exists():
        sys.exit(f"ERROR: {index} does not exist; run after the HTML build")

    # Which stylesheets does the HTML link? Exactly those count.
    hrefs: set[str] = set()
    for page in root.rglob("index.html"):
        doc = page.read_text(encoding="utf-8", errors="replace")
        for tag in LINK.findall(doc):
            m = HREF.search(tag)
            if m:
                hrefs.add(m.group(1))

    extern = sorted(h for h in hrefs if h.startswith(("http://", "https://", "//")))
    lokal = sorted(h for h in hrefs if h not in extern)
    if not lokal:
        sys.exit("ERROR: no linked stylesheets found; did the theme change its markup?")

    fehler: list[str] = []
    geprueft = 0

    for href in lokal:
        css = artifact_path(root, href, base)
        if css is None:
            fehler.append(f"{href}: not a root-absolute path, cannot be resolved")
            continue
        if not css.is_file():
            fehler.append(f"{href}: linked, but not in the artifact ({css})")
            continue
        text = css.read_text(encoding="utf-8", errors="replace")

        if "__BASE__" in text:
            fehler.append(
                f"{href}: still contains the placeholder __BASE__ -- the pages job did "
                "not replace it, the fonts would point at a literal URL"
            )

        def loest_auf(ref: str) -> tuple[bool, str]:
            """Resolve relative to the URL of *this* stylesheet, the way the browser does."""
            # Query and fragment belong to the URL, not the file name (?v=4.7.0, #iefix).
            pfad = ref.split("?", 1)[0].split("#", 1)[0]
            ziel_url = posixpath.normpath(posixpath.join(posixpath.dirname(href), pfad))
            ziel = artifact_path(root, ziel_url, base)
            return (ziel is not None and ziel.is_file()), ziel_url

        # The @font-face blocks first: one source per block is enough.
        for block in FONTFACE.findall(text):
            refs = [r for r in URL.findall(block)
                    if not r.startswith(("http://", "https://", "//", "data:"))]
            if not refs:
                continue
            geprueft += len(refs)
            treffer = [loest_auf(r) for r in refs]
            if not any(ok for ok, _ in treffer):
                fam = re.search(r"font-family:\s*['\"]?([^;'\"]+)", block)
                fehler.append(
                    f"{href}: @font-face {fam.group(1).strip() if fam else '?'} has not a "
                    f"single resolvable source ({', '.join(u for _, u in treffer)})"
                )

        # And everything outside: no alternative there, every one must hold.
        ausserhalb = URL.findall(FONTFACE.sub("", text))
        for ref in sorted(set(ausserhalb)):
            if ref.startswith(("http://", "https://", "//", "data:")):
                continue
            geprueft += 1
            ok, ziel_url = loest_auf(ref)
            if not ok:
                fehler.append(
                    f"{href}: url({ref}) points at {ziel_url}, which is not in the artifact"
                )

    if not fehler and geprueft == 0:
        fehler.append(
            f"{len(lokal)} stylesheets linked, but not one local url() in them to check -- "
            "the fonts of myst-theme.css and KaTeX should be there; did the stylesheets "
            "or this script's patterns change?"
        )

    if fehler:
        print("ERROR: stylesheets refer to files that are not served:")
        for f in fehler:
            print(f"  {f}")
        print(
            "\n  Reminder: MyST stores custom-style.css twice, and the HTML links the copy\n"
            "  in the root path. A relative url() is therefore wrong; __BASE__ plus the\n"
            "  substitution in the pages job is the way."
        )
        sys.exit(1)

    print(
        f"✓ {len(lokal)} linked stylesheets, {geprueft} url() references checked, "
        f"every face with at least one existing source"
        + (f"; {len(extern)} external skipped" if extern else "")
    )


if __name__ == "__main__":
    main()
