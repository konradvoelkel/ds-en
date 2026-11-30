#!/usr/bin/env python3
"""Do not link the two stylesheets this book cannot use.

    python3 tools/dead_css.py <html-directory>
    python3 tools/dead_css.py <html-directory> --check

Ported from the EiDL edition's `tools/dead_css.py` (2026-11-27), adapted to this book:
the premise is the same, the guard that protects it is not (see "What guards the
premise").

The theme links two rendering stylesheets for Jupyter *widgets* into **every** page, and
this book has no widget:

    .../font-awesome/css/font-awesome.css  37 kB  icons of ipywidgets views
    .../jupyter-matplotlib/mpl_widget.css  911 B   ipympl canvas

Since theme 2.1.1 there are two of them and not three: `thebe-core.css` (87 kB) is **no
longer a linked stylesheet** (the file is still in the tree, nothing points at it, its
rules live in the root stylesheet `_assets/root-*.css`). So that cut is not on offer any
more, and what remains is small: two requests and about 14 kB on the wire per page, both
render-blocking, one of them (Font Awesome) from a CDN until `vendor_assets.py` has
rewritten it. It does not make the site measurably faster in the field -- there is no
field data for this domain (SEO-NOTES §17ff.) -- it removes two requests and two
render-blocking stylesheets from every page, measured on the artifact.


Why Font Awesome is dead here although SEO-NOTES §9d says it is not
--------------------------------------------------------------------
§9d (2026-10-16, theme 1.4.x) kept Font Awesome because the client bundle contains
`fa fa-play`, `fa-stop`, `fa-pause`, `fa-retweet` and said these were "thebe's run/stop/
restart controls" that appear once a reader makes a notebook live. Read in the 2.1.1
bundle (`_assets/dist-*.js`, 2026-11-30), the one place that creates these elements is
the **ipywidgets `Play` view** (`widget-play`, `playPauseButton`, `jupyter-button`), which
needs a `application/vnd.jupyter.widget-view+json` output; this book has none. And the
"make it live" route needs a kernel: the pages carry no `thebe` key (checked in the
payload of all 30), `myst.yml` configures no server, and `tools/thebe_gate.py` already
says "this site configures no kernel server, so nothing can be run anywhere". So there is
no reader and no page for which these icons could appear.

**This is a change of an earlier decision, and it is the lead's to take**, not this
tool's: `tools/vendor_assets.py` (`ASSETS`, lines 116-131 and its "referenced" check),
`_site/vendor/` (font-awesome, jupyter-matplotlib, `PROVENANCE.txt`) and the guard in
`.github/workflows/pages.yml` ("the Font Awesome face is missing", "vendor/font-awesome
... is missing", the licence loop) all still assume both sheets are shipped.


What was measured in the EiDL edition, and what was not repeated here
----------------------------------------------------------------------
Ablation, not "does the class occur in the markup" (a sheet can act through CSS
variables another sheet uses): switch each sheet off in the browser (`sh.disabled =
true`), compare geometry and every property the sheets set, with `::before`/`::after`,
four pages, light and dark; as a control, the same measurement for the sheets that *must*
act (`root-*.css` changes all elements, `katex.min.css` 10,025 on a maths page and zero on
a page without a formula) -- without the control a zero is worthless (the first EiDL run
read `getComputedStyle(el).cssText`, which is the empty string in Chromium, compared empty
strings and reported zero for every sheet). Result there: `mpl_widget.css` 0 elements,
`font-awesome.css` 2 (two `span.sr-only` whose invisible `border-color` changes, picture
byte-identical). **That measurement was made on the EiDL book, not on this one**; for
this book the evidence is the one above (no widget output, no thebe key, no `fa-` class
on any page -- SEO-NOTES §9d itself recorded "not one element with a `fa-` class" on all
thirty pages). Repeat the ablation on two pages before relying on it if that matters.


Why it has to be in the JavaScript and not only in the markup
-------------------------------------------------------------
Same trap as in `tools/vendor_assets.py`: the `<head>` is rendered from the `links()`
export of the root route module, which is an array in the client bundle,

    ()=>[{rel:`stylesheet`,href:`https://cdn.jsdelivr.net/npm/jupyter-matplotlib@0.11.3/css/
    mpl_widget.css`},{rel:`stylesheet`,href:`https://cdnjs.cloudflare.com/ajax/libs/
    font-awesome/4.7.0/css/font-awesome.css`}]

(in 2.x it holds *only* these two; the root stylesheet hangs in the markup). Removing only
the `<link>` tags would make the page load without them and hydration add them again --
nothing gained, plus a difference between the first frame and the rest. So both. An
emptied `()=>[]` is no usable pattern (half the bundles contain such an arrow), therefore
the emptied array carries a marker comment, `/*ds:dead_css*/`, which lets `--check` and a
second run find the same file again.


What guards the premise (and why it fails loudly)
-------------------------------------------------
Two things can move and neither may pass silently:

* **The theme.** A mystmd update can rebuild the array or add a third sheet. Required:
  the array found exactly once, each target exactly once per page, and the file shorter by
  exactly the removed text. What is left over is named in the message.
* **The book.** The EiDL edition aborts when a page carries `jupyter-output`, `myst-jp`
  or an output node, because there that means "this book now has executed content". **This
  book has executed content on 18 pages** (stored notebook outputs: text, matplotlib
  PNGs), and that is not what the sheets are for -- so those markers are not used.
  The markers that *would* make the sheets necessary are the ones used instead: a
  widget view (`vnd.jupyter.widget-view`), an ipympl canvas (`ipympl`), or a `thebe`
  configuration in the payload (a live-run button). Any of them aborts this step and
  names page and marker: a book with widgets and without their CSS would look broken and
  nothing downstream would notice. Font Awesome and jupyter-matplotlib then have to be
  fetched again (they are in `_site/vendor/` and in the history until the lead removes
  them).

**Before `tools/vendor_assets.py`**, whose postcondition is that every vendored sheet is
linked: after this step there are two fewer, and `vendor_assets.py` then carries KaTeX
only. This step therefore checks itself that **nothing** in the artifact links the two
sheets any more: finding one afterwards would turn a privacy promise into luck.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

# Per target: a speaking name and a pattern that matches the URL in **either** form --
# the CDN's and the one `vendor_assets.py` rewrites it to, with any BASE_URL in front.
# That makes this step robust against the order, even if it ran after vendor_assets.
ZIELE = {
    "font-awesome": re.compile(
        r"(?:https://cdnjs\.cloudflare\.com/ajax/libs/font-awesome/[\d.]+/css"
        r"|[\w./-]*/vendor/font-awesome/css)/font-awesome\.css"
    ),
    "mpl_widget": re.compile(
        r"(?:https://cdn\.jsdelivr\.net/npm/jupyter-matplotlib@[\d.]+/css"
        r"|[\w./-]*/vendor/jupyter-matplotlib)/mpl_widget\.css"
    ),
}

# A whole <link rel="stylesheet" ...> tag.
LINK = re.compile(r'<link\b[^>]*\brel="stylesheet"[^>]*>', re.I)
HREF = re.compile(r'\bhref="([^"]*)"', re.I)

# The links() export of the root route module: an arrow function returning an array of
# {rel:"stylesheet",href:...}. Anchored on the shape, not on names -- those are minified
# and change with every theme version. `Q` and not a fixed quote: the bundler of theme
# 1.4.x writes strings double-quoted, the one of 2.x in backticks (measured 2026-11-27 and
# again 2026-11-30 on this book's build).
Q = r"[\"'`]"
ARRAY = re.compile(
    r"\(\)=>\[(\{rel:" + Q + r"stylesheet" + Q + r",href:[^}]+\}"
    r"(?:,\{rel:" + Q + r"stylesheet" + Q + r",href:[^}]+\})*)\]"
)
EINTRAG = re.compile(
    r"\{rel:" + Q + r"stylesheet" + Q + r",href:"
    r"(?P<href>\"[^\"]*\"|`[^`]*`|[A-Za-z0-9_$]+)\}"
)

# In theme 2.x the array holds only the two targets, and after clearing it is empty. The
# cleared array carries this marker so that `--check` and a second run find the file again.
GERAEUMT = "/*ds:dead_css*/"

# Markers that the book has something that *needs* these sheets. NOT `jupyter-output`,
# `myst-jp` or an output node (EiDL's markers): this book has static notebook outputs on
# 18 pages. Checked in the page text, with the `<link>` tags left out (the mpl sheet's URL
# itself contains "jupyter-matplotlib").
MARKER = {
    "vnd.jupyter.widget-view": "an ipywidgets output",
    "ipympl": "an ipympl figure",
    '\\"thebe\\"': "a thebe configuration (live-run buttons) in the escaped payload",
    '"thebe"': "a thebe configuration (live-run buttons) in the payload",
}


def seiten(wurzel: pathlib.Path) -> list[pathlib.Path]:
    """The pages of the book: every `index.html`, in the root or in a slug folder.

    **Not `*.html`.** The `pages` job's artifact also holds the Google verification file
    (`google<token>.html`, one line of text, no head), and with it there are 31 files
    instead of 30. The EiDL edition's first deploy of this step failed on exactly that
    ("thebe-core was in 33 of 34 pages, expected in all or none", pipeline #185807): the
    postcondition was right and the lesson is the count.
    """
    return sorted(wurzel.rglob("index.html"))


def stylesheet_hrefs(seite: pathlib.Path) -> list[str]:
    """The href of every `<link rel="stylesheet">` of a page, in order."""
    if not seite.is_file():
        return []
    text = seite.read_text(encoding="utf-8", errors="replace")
    out = []
    for tag in LINK.findall(text):
        m = HREF.search(tag)
        if m:
            out.append(m.group(1))
    return out


def ziel_von(url: str) -> str | None:
    """Which target this href is, or None."""
    for name, muster in ZIELE.items():
        if muster.fullmatch(url):
            return name
    return None


def pruefe_marker(dateien: list[pathlib.Path], wurzel: pathlib.Path) -> list[str]:
    """Pages that carry something that needs these sheets -- one line per hit.

    With the path relative to the root, not the file name: they are all index.html.
    """
    funde = []
    for f in dateien:
        text = LINK.sub("", f.read_text(encoding="utf-8", errors="replace"))
        for marker, was in MARKER.items():
            if marker in text:
                funde.append(f"{f.relative_to(wurzel)}: {marker} -- {was}")
    return funde


def links_im_markup(dateien: list[pathlib.Path]) -> dict[str, int]:
    """How often each target is linked, over all pages."""
    zahl = {name: 0 for name in ZIELE}
    for f in dateien:
        for tag in LINK.findall(f.read_text(encoding="utf-8", errors="replace")):
            m = HREF.search(tag)
            if m and (name := ziel_von(m.group(1))):
                zahl[name] += 1
    return zahl


def raeume_markup(dateien: list[pathlib.Path]) -> tuple[dict[str, int], list[str]]:
    """Take the `<link>` tags of the targets out of every page."""
    zahl = {name: 0 for name in ZIELE}
    schief = []
    for f in dateien:
        text = f.read_text(encoding="utf-8")
        hier = {name: 0 for name in ZIELE}

        def weg(m: re.Match) -> str:
            h = HREF.search(m.group(0))
            if h and (name := ziel_von(h.group(1))):
                hier[name] += 1
                return ""
            return m.group(0)

        neu = LINK.sub(weg, text)
        for name, n in hier.items():
            if n > 1:
                schief.append(f"{f.parent.name or '/'}: {name} linked {n} times, "
                              "expected once")
            zahl[name] += n
        if neu != text:
            f.write_text(neu, encoding="utf-8")
    return zahl, schief


def aufloesen(js: str, href: str) -> str:
    """Turn the href of an array entry into a URL: a string, or a variable."""
    if href[:1] in ('"', "`"):
        return href[1:-1]
    m = re.search(
        r"(?:var|let|const)\s+" + re.escape(href) + r"\s*=\s*" + Q + r"([^\"'`]*)" + Q,
        js,
    )
    return m.group(1) if m else ""


def chunk_mit_array(wurzel: pathlib.Path) -> pathlib.Path:
    """Find the one client chunk that carries the `links()` array."""
    kandidaten = []
    for f in sorted(wurzel.rglob("*.js")):
        text = f.read_text(encoding="utf-8", errors="replace")
        if ARRAY.search(text) or GERAEUMT in text:
            kandidaten.append(f)
    if len(kandidaten) != 1:
        sys.exit(
            f"::error::dead_css: {len(kandidaten)} chunks with a links() stylesheet "
            f"array found, expected exactly one {[str(f) for f in kandidaten]}\n"
            "  The theme has rebuilt its head links. Read the docstring: this step has "
            "to fail rather than silently ship rendering sheets."
        )
    return kandidaten[0]


def ziele_im_bundle(ziel: pathlib.Path) -> dict[str, int]:
    """How often the targets are in the links() array -- read only, for --check."""
    js = ziel.read_text(encoding="utf-8", errors="replace")
    m = ARRAY.search(js)
    if m is None:
        # Either cleared (marker) or not there; both mean none of the targets is in the
        # array any more. Whether this is the right file `chunk_mit_array` has settled.
        return {name: 0 for name in ZIELE}
    zahl = {name: 0 for name in ZIELE}
    for e in EINTRAG.finditer(m.group(1)):
        if name := ziel_von(aufloesen(js, e.group("href"))):
            zahl[name] += 1
    return zahl


def raeume_bundle(wurzel: pathlib.Path) -> tuple[pathlib.Path, dict[str, int], list[str]]:
    """Take the entries of the targets out of the links() array of the root chunk."""
    ziel = chunk_mit_array(wurzel)
    js = ziel.read_text(encoding="utf-8")
    if ARRAY.search(js) is None and GERAEUMT in js:
        return ziel, {name: 0 for name in ZIELE}, []

    treffer = list(ARRAY.finditer(js))
    if len(treffer) != 1:
        sys.exit(
            f"::error::dead_css: {ziel.name} contains the array {len(treffer)} times, "
            "expected once"
        )

    m = treffer[0]
    eintraege = list(EINTRAG.finditer(m.group(1)))
    if not eintraege:
        sys.exit(f"::error::dead_css: {ziel.name}: array without entries")

    zahl = {name: 0 for name in ZIELE}
    bleibt = []
    for e in eintraege:
        url = aufloesen(js, e.group("href"))
        if not url:
            sys.exit(
                f"::error::dead_css: {ziel.name}: href {e.group('href')} cannot be "
                "resolved -- no var definition for it in the same file"
            )
        if name := ziel_von(url):
            zahl[name] += 1
        else:
            bleibt.append((e.group(0), url))

    if not bleibt:
        # In theme 1.4.x the main stylesheet itself was in this array, so an empty array
        # would have been an accident. In 2.x the array holds only the two targets and
        # the main stylesheet hangs in the markup -- empty is then right. The condition
        # that is checked is: the start page still links a stylesheet that is not a target.
        fremd = [u for u in stylesheet_hrefs(wurzel / "index.html")
                 if ziel_von(u) is None]
        if not fremd:
            sys.exit(
                f"::error::dead_css: {ziel.name}: after clearing, neither the array nor "
                "the markup of the start page would hold a stylesheet. That is not what "
                "was meant -- the main stylesheet carries the whole theme."
            )

    neues_array = ("()=>[" + ",".join(t for t, _ in bleibt) + "]" if bleibt
                   else "()=>[" + GERAEUMT + "]")
    neu = js[: m.start()] + neues_array + js[m.end():]
    entfernt = len(js) - len(neu)
    erwartet = len(m.group(0)) - len(neues_array)
    if entfernt != erwartet:
        sys.exit(
            f"::error::dead_css: {ziel.name} changed by {entfernt} bytes, expected "
            f"{erwartet} -- the replacement hit more than the array"
        )
    if neu != js:
        ziel.write_text(neu, encoding="utf-8")
    return ziel, zahl, [u for _, u in bleibt]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("verzeichnis")
    p.add_argument("--check", action="store_true",
                   help="only check that neither sheet is linked")
    args = p.parse_args()

    wurzel = pathlib.Path(args.verzeichnis)
    dateien = seiten(wurzel)
    if not dateien:
        print(f"ERROR: no index.html under {wurzel}")
        return 1

    if args.check:
        # Markup and bundle both: a theme update could bring the links back in only one
        # of them, and in the bundle it would show only after hydration.
        zahl = links_im_markup(dateien)
        chunk = chunk_mit_array(wurzel)
        im_js = ziele_im_bundle(chunk)
        uebrig = {n: (zahl[n], im_js[n]) for n in ZIELE if zahl[n] or im_js[n]}
        if uebrig:
            print("dead_css --check: still linked: " + ", ".join(
                f"{n} {k} times in the markup, {j} times in {chunk.name}"
                for n, (k, j) in uebrig.items()))
            return 1
        print(f"dead_css --check: neither of the {len(ZIELE)} sheets is linked by the "
              f"{len(dateien)} pages or by {chunk.name}")
        return 0

    funde = pruefe_marker(dateien, wurzel)
    if funde:
        print("::error::dead_css: this book now has something that needs these sheets:")
        for f in funde[:10]:
            print(f"  {f}")
        print(
            "  So: take this step out of the pages job and put font-awesome and "
            "jupyter-matplotlib back into ASSETS of tools/vendor_assets.py."
        )
        return 1

    markup, schief = raeume_markup(dateien)
    if schief:
        print("::error::dead_css: unexpected number of links:")
        for s in schief[:10]:
            print(f"  {s}")
        return 1

    ziel, bundle, bleibt = raeume_bundle(wurzel)

    rest = links_im_markup(dateien)
    if any(rest.values()):
        print("::error::dead_css: after clearing, the artifact still links: "
              + ", ".join(f"{n} {k} times" for n, k in rest.items() if k))
        return 1

    for name in ZIELE:
        if markup[name] and markup[name] != len(dateien):
            print(f"::error::dead_css: {name} was in {markup[name]} of "
                  f"{len(dateien)} pages, expected in all or none")
            return 1

    bleibt_text = ", ".join(bleibt) or "nothing (array empty)"
    if sum(markup.values()) + sum(bundle.values()):
        je_ziel = ", ".join(f"{n}={markup[n]}+{bundle[n]}" for n in ZIELE)
        print(f"✓ dead_css: removed {sum(markup.values())} <link> from {len(dateien)} pages "
              f"and {sum(bundle.values())} entries from {ziel.name} ({je_ziel}); "
              f"still linked by the bundle: {bleibt_text}")
    elif GERAEUMT in ziel.read_text(encoding="utf-8"):
        print(f"✓ dead_css: already done -- neither sheet in the {len(dateien)} pages, "
              f"{ziel.name} carries {GERAEUMT}")
    else:
        # Nothing to remove and no trace that this step ever ran: the theme does not
        # link these sheets (any more?), or the patterns above do not match its markup.
        print(f"::error::dead_css: found nothing to remove in {len(dateien)} pages and "
              f"{ziel.name}, and no {GERAEUMT} marker -- did the theme change its links?")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
