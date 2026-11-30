#!/usr/bin/env python3
"""Read and edit the hydration payload of theme 2.x.

Theme 1.4.x put the payload into the page as a plain JSON object:

    window.__remixContext = {"state":{"loaderData":{...}}}

and several steps in `tools/` corrected fields in it, because after hydration React renders
the markup anew from the **payload**, and a value corrected only in the markup is gone
again after the first frame.

Theme 2.x (React Router 8) sends the same data as a **turbo stream**:

    window.__reactRouterContext.streamController.enqueue("[{\\"_1\\":2},\\"loaderData\\",…]")

That is a **flat** array. An object names its keys and values by indices into the same
array: `{"_363":364}` means "the key is at 363, the value at 364". Strings exist once and
are shared by many nodes. A text replacement like `"url":"…"` finds nothing in it, because
key and value do not stand together.

This module wraps that: it decodes, hands out the nodes as Python objects and writes back.
**Anything new is appended at the end** -- the indices of existing entries stay valid, and a
node nobody touches stays byte for byte the same.

Negative values are special cases of the format (`-5`, `-7`: undefined, null); they are
never read as an index.

Ported from the EiDL edition's `tools/turbostream.py` (2026-11-27), where the problem was
measured: without the payload entry, `<picture>` after hydration went from 5 of 5 to 0 of 5
and two figures were fetched twice.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Iterator

#: The call that brings the payload into the page, with its string literal.
#:
#: The literal is read **completely** (`"(?:[^"\\]|\\.)*"`), not with `".*?"`: the payload
#: holds HTML, and an alt text or a code snippet can contain `\");` -- a lazy `".*?"` then
#: ends in the middle of the literal. Measured in the EiDL book: 20 of 33 pages, and the
#: payload was unreadable afterwards.
RX = re.compile(r'(streamController\.enqueue\()("(?:[^"\\]|\\.)*")(\);)', re.S)


def vorhanden(doc: str) -> bool:
    """Does this document carry a turbo-stream payload?"""
    return RX.search(doc) is not None


def js_literal(daten: list) -> str:
    """The array as a JS string literal, the way the theme writes it itself.

    Every `<` becomes `\\u003c`: a literal `</script>` in an alt text would close the
    `<script>` element early. U+2028 and U+2029 are ordinary characters in JSON but line
    terminators in JavaScript.
    """
    text = json.dumps(daten, separators=(",", ":"), ensure_ascii=False)
    literal = json.dumps(text, ensure_ascii=False)
    return (literal.replace("<", "\\u003c")
                   .replace(" ", "\\u2028")
                   .replace(" ", "\\u2029"))


def bearbeiten(doc: str, fn: Callable[[list], int]) -> tuple[str, int]:
    """Apply `fn` to every payload of the document; it returns the number of changes.

    Written only if `fn` changed something; a payload that cannot be decoded stays
    untouched (and does not count as a change).
    """
    total = 0

    def one(m: re.Match[str]) -> str:
        nonlocal total
        try:
            daten = json.loads(json.loads(m.group(2)))
        except (json.JSONDecodeError, TypeError):
            return m.group(0)
        if not isinstance(daten, list):
            return m.group(0)
        n = fn(daten)
        if not n:
            return m.group(0)
        total += n
        return m.group(1) + js_literal(daten) + m.group(3)

    return RX.sub(one, doc), total


def lesen(doc: str) -> list | None:
    """The first payload as a flat array, unchanged. None if there is none."""
    m = RX.search(doc)
    if m is None:
        return None
    try:
        daten = json.loads(json.loads(m.group(2)))
    except (json.JSONDecodeError, TypeError):
        return None
    return daten if isinstance(daten, list) else None


# --- Working with the nodes ----------------------------------------------------------

def schluessel(daten: list, name: str) -> int | None:
    """The index of the key string `name`, or None."""
    try:
        return daten.index(name)
    except ValueError:
        return None


def schluessel_oder_neu(daten: list, name: str) -> int:
    """Like `schluessel()`, but appends the key if it is missing."""
    i = schluessel(daten, name)
    if i is None:
        i = len(daten)
        daten.append(name)
    return i


def hole(daten: list, knoten: dict, name: str) -> tuple[int, Any] | None:
    """`(value index, value)` of a field of this node, or None.

    None also when the value is a special case of the format (a negative index).
    """
    i = schluessel(daten, name)
    if i is None:
        return None
    w = knoten.get(f"_{i}")
    if not isinstance(w, int) or not 0 <= w < len(daten):
        return None
    return w, daten[w]


def setze(daten: list, knoten: dict, name: str, wert: Any,
          cache: dict[Any, int] | None = None) -> None:
    """Set a field of this node; key and value are appended.

    `cache` saves duplicates when the same value goes to many nodes.
    """
    i = schluessel_oder_neu(daten, name)
    if cache is not None and wert in cache:
        knoten[f"_{i}"] = cache[wert]
        return
    j = len(daten)
    daten.append(wert)
    if cache is not None:
        cache[wert] = j
    knoten[f"_{i}"] = j


def verwaist_leeren(daten: list, index: int) -> bool:
    """Blank the string at `index` if nothing points at it any more.

    After `setze()` repoints one node, the old value stays in the array, orphaned. For
    ordinary values that is harmless, but a build gate that greps the page text for a
    placeholder (`http://pre.render`) still finds it. The slot is blanked rather than
    deleted: deleting would shift every later index.
    """
    for eintrag in daten:
        if isinstance(eintrag, dict):
            if any(v == index for v in eintrag.values() if isinstance(v, int)):
                return False
        elif isinstance(eintrag, list):
            if any(isinstance(v, int) and not isinstance(v, bool) and v == index
                   for v in eintrag):
                return False
    if isinstance(daten[index], str):
        daten[index] = ""
        return True
    return False


def knoten_mit(daten: list, name: str) -> Iterator[tuple[dict, int, Any]]:
    """Every node that carries the field `name`, with value index and value."""
    i = schluessel(daten, name)
    if i is None:
        return
    marke = f"_{i}"
    for eintrag in daten:
        if not isinstance(eintrag, dict) or marke not in eintrag:
            continue
        w = eintrag[marke]
        if isinstance(w, int) and 0 <= w < len(daten):
            yield eintrag, w, daten[w]


def bildknoten(daten: list) -> Iterator[tuple[dict, str]]:
    """Every mdast image node (`"type":"image"`) with its address."""
    for knoten, _, typ in knoten_mit(daten, "type"):
        if typ != "image":
            continue
        gefunden = hole(daten, knoten, "url")
        if gefunden is None or not isinstance(gefunden[1], str):
            continue
        yield knoten, gefunden[1]


def routen(daten: list) -> Iterator[dict]:
    """The data per route from `loaderData` -- what `routes()` did on the JSON payload.

    Structure: `daten[0]` is the root, its field `loaderData` an object whose values are
    the route data (`root`, `routes/_index`, …). `page` and `project` hang off those.
    """
    if not daten or not isinstance(daten[0], dict):
        return
    gefunden = hole(daten, daten[0], "loaderData")
    if gefunden is None or not isinstance(gefunden[1], dict):
        return
    for w in gefunden[1].values():
        if isinstance(w, int) and 0 <= w < len(daten) and isinstance(daten[w], dict):
            yield daten[w]


def kartenknoten(daten: list) -> Iterator[dict]:
    """The nodes the theme builds `og:image` from: `page.frontmatter` and `project`.

    **Not** `project.pages[]` or `config.projects[0].pages[]`: their `thumbnail` is the
    small preview when hovering an internal link, not a card. The same restriction as in
    `tools/head_meta.py` for the old payload.
    """
    for route in routen(daten):
        seite = hole(daten, route, "page")
        if seite is not None and isinstance(seite[1], dict):
            front = hole(daten, seite[1], "frontmatter")
            if front is not None and isinstance(front[1], dict):
                yield front[1]
        projekt = hole(daten, route, "project")
        if projekt is not None and isinstance(projekt[1], dict):
            yield projekt[1]
