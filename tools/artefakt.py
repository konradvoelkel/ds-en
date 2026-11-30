#!/usr/bin/env python3
"""Where the built artifact keeps the files MyST copied along -- once, not thirteen times.

Theme 1.4.x puts figures, the card and the stylesheets under **`build/`**
(`/build/vl06-two-neurons-3f2a….png`), theme 2.x under **`_public/`**. Several scripts in
`tools/` build or read that address; before this module `"/build/"` stood in the code as a
literal, and a theme change would have meant finding every place by hand.

**Detected, not configured.** The pages job does not have to know which theme built, and a
step back to 1.4.1 costs no line: which folder it is can be read off the artifact itself.
For plain string work `spalte()` is enough, it accepts both names and needs no directory.

Not in here: the location of the **stylesheet** (`build/_assets/app-<hash>.css` against
`_assets/root-<hash>.css`). `tools/dead_css.py` finds that through its own patterns and
`tools/check_css_assets.py` resolves what is in it -- both hang on the content of the
`<link>` tag, not on a guessed path.

Ported from the EiDL edition's `tools/artefakt.py` (2026-11-27); the function names are kept
so the two stay diffable (`spalte` = split, `ordner` = folder, `pfad` = path).
"""

from __future__ import annotations

import pathlib
import re
import sys

#: The folder names under which the two theme generations put their files.
ORDNER = ("build", "_public")

#: The same names as an address part, both at once, so a string can be split without
#: knowing the directory.
RX = re.compile(r"/(" + "|".join(ORDNER) + r")/")


def ordner(wurzel: pathlib.Path) -> str:
    """The name of this artifact's file folder, detected from the directory."""
    for name in ORDNER:
        if (wurzel / name).is_dir():
            return name
    sys.exit(f"ERROR: {wurzel} holds neither {' nor '.join(ORDNER)} -- not a built "
             f"artifact, or the theme renamed the folder")


def pfad(wurzel: pathlib.Path) -> pathlib.Path:
    """The file folder as a path."""
    return wurzel / ordner(wurzel)


def praefix(wurzel: pathlib.Path) -> str:
    """The file folder as an address part, with slashes: `/build/` or `/_public/`."""
    return f"/{ordner(wurzel)}/"


def spalte(url: str) -> tuple[str, str, str] | None:
    """Split an artifact address at the file folder, at the **last** occurrence.

    Returns `(before, folder_name, after)`, or `None` if the address does not point into
    the file folder. At the last occurrence because the address can be absolute and the
    page's own base path could be called `build`.

    >>> spalte("https://example.org/book/build/card.png")
    ('https://example.org/book', 'build', 'card.png')
    >>> spalte("/_public/fig.webp")
    ('', '_public', 'fig.webp')
    >>> spalte("/images/fig.png") is None
    True
    """
    last = None
    for m in RX.finditer(url):
        last = m
    if last is None:
        return None
    return url[:last.start()], last.group(1), url[last.end():]


if __name__ == "__main__":
    import doctest

    failed = doctest.testmod().failed
    if len(sys.argv) > 1:
        root = pathlib.Path(sys.argv[1])
        print(f"file folder: {ordner(root)} ({pfad(root)})")
    raise SystemExit(1 if failed else 0)
