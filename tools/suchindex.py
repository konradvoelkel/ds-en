#!/usr/bin/env python3
"""Take raw LaTeX source out of the search snippets.

    python3 tools/suchindex.py <html-dir>
    python3 tools/suchindex.py --check <html-dir>

Run it in the `pages` job after every step that touches HTML (none of them touches the index,
but the order rule stays), **before `tools/hydration.py`** and before any precompression:
it rewrites `myst.search.json`.

Ported from the EiDL edition's `tools/suchindex.py` (2026-11-27). Same idea, three changes
that this book forced, described under "What differs from EiDL".


Why this script exists
----------------------

The theme's search reads `myst.search.json`, and MyST puts the text of every heading with its
section in there. Mathematics is in it too -- but **without the `$` signs** that marked it as
mathematics. A search hit therefore shows LaTeX source as plain text. In the EiDL book's third
SEO audit (2026-11-18) at least 4 of the 18 hits for "Kreuzentropie" showed things like
`L_{\\text{BCE}}(x, y; w) = -\\frac1N`; counted on that artifact: 180 of 722 entries with a
backslash.

Measured on this book's v2 artifact (`_build/html`, 2026-11-30): **143 of 512 records**
(28 %) carry at least one backslash, **139 distinct commands in 6133 occurrences** --
`\\mathbb` (461), `\\frac` (394), `\\theta` (366), `\\sigma` (248), `\\mu` (226), `\\Omega`
(220), `\\left`/`\\right` (217 each), `\\sum` (206), `\\in` (194), `\\log` (170) and, in this
book's chapters on distributions, whole `\\begin{cases}` and `\\begin{aligned}` environments
with their `\\\\` row breaks. The same class of fault as the alt texts (2026-11-17) and the
`DefinedTermSet`: text meant for display is formed from the source without translating it.


Why it translates, and does not fail loudly
-------------------------------------------

`tools/inject_jsonld.py` fails loudly on an unknown command where a *glossary definition* is
made, because a wrong definition is worse than a red build. Here that cannot work: 139
distinct commands today, and a red deploy at every new formula symbol would be paid for a
search snippet. So the script translates what it knows and **removes the structure** of what
it knows (`\\left`, `\\begin{...}`, braces of arguments). A command it has never seen stays
in the text -- see the next section for why that is the right default here -- and is named in
the output.

This tool is **self-contained**: the EiDL original imports `MATHE_ERSATZ` from its
`inject_jsonld.py`; ds-en's `inject_jsonld.py` has no such table (glossary-free), and a
second copy of a table that has no consumer elsewhere would be dead weight.


What differs from EiDL
----------------------

1. **Code is in the index too, and its backslashes are not LaTeX.** EiDL's postcondition is
   "no backslash left in the index" and its fallback strips every `\\word`. In ds-en the same
   section string mixes a formula and the code cell next to it: `\\d{8}` in a regular
   expression (`data-cleaning`), `"first line\\nsecond line"` (`intro-python`), `"\\n".join`
   (`titanic-eda-numpy`), `\\xfc` (a Windows path). Stripping those would turn a regex
   snippet into a different regex and a string literal into another string. Here only
   commands from a **closed vocabulary of LaTeX names** (`SYMBOLE`, `FUNKTIONEN`, `WEG`, the
   argument commands) are touched; `\\n`, `\\d`, `\\t`, `\\.`, `\\xfc` and everything else are
   left alone. The postcondition is therefore not "no backslash" but **"no command of the
   vocabulary, no `\\\\` row break, no `\\begin`/`\\end` left"** -- searched in the result, not
   believed from the run.
2. **Braces are removed only where they are LaTeX braces.** A field of this index can contain
   an f-string `f"..._{station}"` or `\\d{8}` right beside a formula, so "strip every brace"
   (EiDL) would damage the code. Removed are: the braces of the arguments of the commands
   above, sub- and superscript groups (`_{i=1}` becomes `_(i=1)`, `^{n}` becomes `^n`), and
   a bare group that contains a vocabulary command (`{\\left(...\\right)}^2`).
3. Self-contained table (above).

A field is only touched if it contains a vocabulary command or a `\\\\` row break. That is the
condition for a second run doing nothing: after the first run no such command is left, and
`\\{0, 1\\}` (a set, becoming `{0, 1}`) is not stripped a second time because by then the
field has nothing to match.

What `--check` cannot see: that the *translation* is good. A symbol that reads badly gets an
entry in `SYMBOLE`.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

# --- The vocabulary -----------------------------------------------------------------
# Only names listed here are ever touched (see "What differs from EiDL", 1.).

SYMBOLE = {
    # Greek
    "alpha": "\u03b1", "beta": "\u03b2", "gamma": "\u03b3", "delta": "\u03b4",
    "epsilon": "\u03b5", "varepsilon": "\u03b5", "zeta": "\u03b6", "eta": "\u03b7",
    "theta": "\u03b8", "vartheta": "\u03d1", "iota": "\u03b9", "kappa": "\u03ba",
    "lambda": "\u03bb", "mu": "\u03bc", "nu": "\u03bd", "xi": "\u03be", "pi": "\u03c0",
    "rho": "\u03c1", "sigma": "\u03c3", "tau": "\u03c4", "upsilon": "\u03c5",
    "phi": "\u03c6", "varphi": "\u03c6", "chi": "\u03c7", "psi": "\u03c8", "omega": "\u03c9",
    "Gamma": "\u0393", "Delta": "\u0394", "Theta": "\u0398", "Lambda": "\u039b",
    "Xi": "\u039e", "Pi": "\u03a0", "Sigma": "\u03a3", "Phi": "\u03a6", "Psi": "\u03a8",
    "Omega": "\u03a9", "ell": "\u2113",
    # relations and arrows
    "in": "\u2208", "notin": "\u2209", "to": "\u2192", "rightarrow": "\u2192",
    "leftarrow": "\u2190", "Rightarrow": "\u21d2", "Leftarrow": "\u21d0",
    "Leftrightarrow": "\u21d4", "Longleftrightarrow": "\u21d4", "implies": "\u21d2",
    "mapsto": "\u21a6", "leq": "\u2264", "le": "\u2264", "geq": "\u2265", "ge": "\u2265",
    "neq": "\u2260", "ne": "\u2260", "ll": "\u226a", "gg": "\u226b", "approx": "\u2248",
    "sim": "~", "propto": "\u221d", "mid": "|", "subset": "\u2282", "subseteq": "\u2286",
    # operators and sets
    "pm": "\u00b1", "times": "\u00d7", "cdot": "\u00b7", "otimes": "\u2297",
    "odot": "\u2299", "oplus": "\u2295", "ast": "\u2217", "circ": "\u2218",
    "vee": "\u2228", "lor": "\u2228", "wedge": "\u2227", "land": "\u2227",
    "cup": "\u222a", "cap": "\u2229", "bigcup": "\u22c3", "bigcap": "\u22c2",
    "setminus": "\u2216", "emptyset": "\u2205", "partial": "\u2202", "nabla": "\u2207",
    "infty": "\u221e", "forall": "\u2200", "exists": "\u2203", "neg": "\u00ac",
    "sum": "\u03a3", "prod": "\u220f", "int": "\u222b", "top": "\u1d40",
    "Vert": "\u2016", "lVert": "\u2016", "rVert": "\u2016", "vert": "|", "lvert": "|",
    "rvert": "|", "langle": "\u27e8", "rangle": "\u27e9", "lfloor": "\u230a",
    "rfloor": "\u230b", "lceil": "\u2308", "rceil": "\u2309", "colon": ":",
    "dots": "\u2026", "ldots": "\u2026", "cdots": "\u2026", "measuredangle": "\u2221",
}
#: Function names stay names.
FUNKTIONEN = {"log", "ln", "exp", "sin", "cos", "tan", "tanh", "sinh", "cosh", "det", "dim",
              "deg", "arg", "sup", "inf", "lim", "max", "min", "gcd", "mod", "argmax",
              "argmin", "softmax", "Pr"}
#: Scaffolding without content of its own.
WEG = {"left", "right", "bigl", "bigr", "Bigl", "Bigr", "big", "Big", "biggl", "biggr",
       "displaystyle", "limits", "nonumber", "notag"}
WEITE = {"quad", "qquad"}
#: Commands with one argument, of which the argument is the text.
ARG_TEXT = ("text", "texttt", "textbf", "textit", "mathrm", "mathbf", "mathit", "mathsf",
            "mathcal", "mathfrak", "operatorname", "boldsymbol")
#: The names behind the argument rules below (needed for the postcondition's vocabulary).
ARG_ANDERE = ("mathbb", "frac", "dfrac", "tfrac", "binom", "dbinom", "sqrt", "hat", "tilde",
              "widetilde", "bar", "overline", "vec", "phantom", "xrightarrow", "overset",
              "begin", "end")
VOKABULAR = (set(SYMBOLE) | FUNKTIONEN | WEG | WEITE | set(ARG_TEXT) | set(ARG_ANDERE))

BB = {"R": "\u211d", "N": "\u2115", "Z": "\u2124", "Q": "\u211a", "C": "\u2102",
      "E": "\U0001d53c", "P": "\u2119"}
KOMBI = {"hat": "\u0302", "tilde": "\u0303", "widetilde": "\u0303", "bar": "\u0304",
         "overline": "\u0304", "vec": "\u20d7"}

# Curly braces that are *sets* in the text (`\{0, 1\}`) are parked until the end.
PLATZ_AUF, PLATZ_ZU = "\x00", "\x01"

ARG = r"\{([^{}]*)\}"
RX_CMD = re.compile(r"\\([A-Za-z]+)")
RX_ZEILE = re.compile(r"\\\\(?=\s|$)")        # row break; never a bare `\\` in code


def verklebt(name: str) -> tuple[str, str] | None:
    """`circC` to (`circ`, `C`): a symbol with one capital glued on.

    The index flattens `^\\circ\\text{C}` to `^\\circC` (the argument's braces go, the space
    never was there). Measured on this artifact: `\\circC` x6 and `\\varepsilonN` x1. Narrow on
    purpose: a symbol name of 3+ letters plus exactly one capital, nothing else.
    """
    m = re.fullmatch(r"([a-z]{3,})([A-Z])", name)
    return (m.group(1), m.group(2)) if m and m.group(1) in SYMBOLE else None


def vokabular_reste(s: str) -> list[str]:
    """What of the vocabulary (and row breaks) is still in this string."""
    out = [m.group(0) for m in RX_CMD.finditer(s)
           if m.group(1) in VOKABULAR or verklebt(m.group(1))]
    out += ["\\\\" for _ in RX_ZEILE.finditer(s)]
    return out


def _klein(s: str) -> str:
    """Parenthesise a multi-token argument, leave a single token bare."""
    s = s.strip()
    return s if re.fullmatch(r"[\w\u0370-\u03ff]+|\\[A-Za-z]+", s) else f"({s})"


#: Commands with arguments, and how many groups each takes.
ARGZAHL = {n: 1 for n in ARG_TEXT}
ARGZAHL.update({"mathbb": 1, "sqrt": 1, "hat": 1, "tilde": 1, "widetilde": 1, "bar": 1,
                "overline": 1, "vec": 1, "phantom": 1, "xrightarrow": 1,
                "frac": 2, "dfrac": 2, "tfrac": 2, "binom": 2, "dbinom": 2, "overset": 2})


def _gruppe(s: str, i: int) -> tuple[str, int] | None:
    """The balanced `{...}` group starting at s[i] (after blanks): (content, end), or None."""
    while i < len(s) and s[i] in " \t":
        i += 1
    if i >= len(s):
        return None
    if s[i] != "{":
        # TeX takes a single token without braces: `\frac1k`, `\bar x`, `\sqrt 2`.
        m = re.compile(r"[A-Za-z0-9]|\\[A-Za-z]+").match(s, i)
        return (m.group(0), m.end()) if m else None
    tiefe, j = 1, i + 1
    while j < len(s) and tiefe:
        if s[j] == "\\" and j + 1 < len(s) and s[j + 1] in "{}":
            j += 2
            continue
        tiefe += {"{": 1, "}": -1}.get(s[j], 0)
        j += 1
    return (s[i + 1:j - 1], j) if not tiefe else None


def _ersetze_befehl(name: str, a: list[str]) -> str:
    if name == "mathbb":
        return BB.get(a[0], a[0])
    if name in ARG_TEXT:
        return a[0]
    if name in ("frac", "dfrac", "tfrac"):
        return f"{_klein(a[0])}/{_klein(a[1])}"
    if name in ("binom", "dbinom"):
        return f"({a[0]} choose {a[1]})"
    if name == "sqrt":
        return f"\u221a({a[0]})"
    if name in KOMBI:
        return a[0] + KOMBI[name] if len(a[0]) == 1 else a[0]
    if name == "phantom":
        return ""
    if name == "xrightarrow":
        return "\u2192"
    if name == "overset":
        return a[1]
    raise AssertionError(name)


def _argumente(s: str) -> str:
    """Resolve the commands with arguments, balanced braces, nesting inside out."""
    out, i = [], 0
    while i < len(s):
        m = RX_CMD.match(s, i) if s[i] == "\\" else None
        if m and m.group(1) in ARGZAHL:
            name, pos, args = m.group(1), m.end(), []
            if s[pos:pos + 1] == "*":                                  # `\operatorname*{..}`
                pos += 1
            wurzel = ""
            if name in ("xrightarrow", "sqrt") and pos < len(s) and s[pos] == "[":  # optional [..]
                k = s.find("]", pos)
                if k > 0:
                    wurzel, pos = s[pos + 1:k], k + 1
            for _ in range(ARGZAHL[name]):
                g = _gruppe(s, pos)
                if g is None:
                    break
                args.append(_argumente(g[0]))
                pos = g[1]
            if len(args) == ARGZAHL[name]:
                text = _ersetze_befehl(name, args)
                if name == "sqrt" and wurzel:
                    text = f"\u221a[{wurzel}]" + text[1:]
                out.append(text)
                i = pos
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def _gruppen(s: str) -> str:
    """Remove the braces of `_{..}` / `^{..}` groups, with matching, one level at a time."""
    while True:
        m = re.search(r"([_^])\{", s)
        if not m:
            return s
        i, tiefe, j = m.end(), 1, m.end()
        while j < len(s) and tiefe:
            tiefe += {"{": 1, "}": -1}.get(s[j], 0)
            j += 1
        if tiefe:                      # unbalanced: leave it, and do not loop forever
            return s[:m.start()] + m.group(1) + PLATZ_AUF + s[m.end():]
        inner = s[i:j - 1]
        einfach = re.fullmatch(r"[\w\u0370-\u03ff+\-]{1,3}", inner) is not None
        s = s[:m.start()] + m.group(1) + (inner if einfach else f"({inner})") + s[j:]


def _nackte_gruppen(s: str) -> str:
    """`{ ... \\left( ... }` : a bare group that contains a vocabulary command.

    Only a group that is *not* the argument of something (not preceded by a word character,
    `}`, `_` or `^`), and only if a vocabulary command is inside. A code `{x}` has none.
    """
    out, i = [], 0
    while i < len(s):
        if s[i] == "{" and (i == 0 or not re.match(r"[\w}_^\\]", s[i - 1])):
            tiefe, j = 1, i + 1
            while j < len(s) and tiefe:
                tiefe += {"{": 1, "}": -1}.get(s[j], 0)
                j += 1
            inner = s[i + 1:j - 1]
            if not tiefe and any(m.group(1) in VOKABULAR for m in RX_CMD.finditer(inner)):
                out.append(_nackte_gruppen(inner))
                i = j
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def klartext(s: str) -> str:
    """One text field of the index without LaTeX source (vocabulary only, see docstring)."""
    s = _nackte_gruppen(s)
    s = re.sub(r"\\\{", PLATZ_AUF, s)
    s = re.sub(r"\\\}", PLATZ_ZU, s)
    s = RX_ZEILE.sub(" ", s)
    s = re.sub(r"\\(?:begin|end)\{[^{}]*\}(?:\{[^{}]*\})?", " ", s)
    s = _argumente(s)
    s = re.sub(r"\\(?:frac|dfrac|tfrac)(\d)(\d)", r"\1/\2", s)   # `\frac12`
    s = _gruppen(s)

    def cmd(m: re.Match) -> str:
        n = m.group(1)
        if n in SYMBOLE:
            return SYMBOLE[n]
        if n in FUNKTIONEN:
            return n
        if n in WEG:
            return ""
        if n in WEITE:
            return " "
        v = verklebt(n)
        if v:
            return SYMBOLE[v[0]] + v[1]
        return m.group(0)                       # not ours: code escape or unknown command

    s = RX_CMD.sub(cmd, s)
    s = re.sub(r"\\[,;: ]", " ", s)
    s = re.sub(r"\\!", "", s)
    s = re.sub(r"\\\|", lambda m: "\u2016", s)
    s = s.replace(PLATZ_AUF, "{").replace(PLATZ_ZU, "}")
    # Only within a line: the snippets carry paragraphs as "\n\n", and those separate heading
    # and section in the result list.
    s = re.sub(r"[ \t]{2,}", " ", s)
    return re.sub(r" +([,.;:)\u2026])", r"\1", s)


# --- The index ----------------------------------------------------------------------

def felder(record: dict):
    """The text fields of an entry, as (container, key)."""
    for k, v in record.items():
        if isinstance(v, str) and k != "url":
            yield record, k
    h = record.get("hierarchy")
    if isinstance(h, dict):
        for k, v in h.items():
            if isinstance(v, str):
                yield h, k


def index(root: pathlib.Path) -> pathlib.Path:
    f = root / "myst.search.json"
    if not f.exists():
        sys.exit(f"ERROR: {f} does not exist -- run after the HTML build")
    return f


def lies(f: pathlib.Path) -> tuple[dict, list]:
    data = json.loads(f.read_text(encoding="utf-8"))
    records = data.get("records") if isinstance(data, dict) else None
    if not isinstance(records, list) or not records:
        sys.exit(f"ERROR: {f} has no list 'records' -- did MyST change the format?")
    return data, records


def reste(records: list) -> list[tuple[str, str, str]]:
    """(url, field, rest) for every vocabulary command still in the index."""
    out = []
    for r in records:
        for behaelter, k in felder(r):
            for rest in vokabular_reste(behaelter[k]):
                out.append((r.get("url", "?"), k, rest))
    return out


def unbekannt(records: list) -> dict[str, int]:
    """Backslash words left over that are not in the vocabulary (code escapes, or news)."""
    z: dict[str, int] = {}
    for r in records:
        for behaelter, k in felder(r):
            for m in RX_CMD.finditer(behaelter[k]):
                z[m.group(1)] = z.get(m.group(1), 0) + 1
    return z


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("html_dir")
    ap.add_argument("--check", action="store_true", help="only measure, write nothing")
    args = ap.parse_args()

    f = index(pathlib.Path(args.html_dir))
    data, records = lies(f)

    vorher = sum(1 for r in records for b, k in felder(r) if vokabular_reste(b[k]))
    betroffen = n_felder = 0
    for r in records:
        geaendert = False
        for behaelter, k in felder(r):
            # Only fields with a vocabulary command: the condition for a second run to do
            # nothing (see the docstring). Code-only backslashes never qualify.
            if not vokabular_reste(behaelter[k]):
                continue
            neu = klartext(behaelter[k])
            if neu != behaelter[k]:
                behaelter[k] = neu
                n_felder += 1
                geaendert = True
        betroffen += geaendert

    # Postcondition, searched in the result: no command of the vocabulary left. A second run
    # changes nothing and has to be green all the same.
    rest = reste(records)
    if rest:
        url, k, r = rest[0]
        sys.exit(f"ERROR: {f}: {len(rest)} LaTeX command(s) of the vocabulary survive, first "
                 f"{r!r} in {url} ({k}) -- klartext() has a gap")

    if args.check:
        if betroffen:
            sys.exit(f"ERROR: {f} still carries LaTeX source in {betroffen} of "
                     f"{len(records)} entries -- did tools/suchindex.py run?")
        print(f"\u2713 suchindex: {len(records)} entries, no LaTeX source")
        return 0

    if not vorher:
        # Zero on a raw artifact of this formula-heavy book would mean MyST stopped indexing
        # formulas (or moved them); zero on a second run is the normal idempotent case. The
        # two cannot be told apart from the file, so this is a note and not an error.
        print("note: no LaTeX in the index before this run (already cleaned, or MyST no longer "
              "indexes formulas)")
    f.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    ubrig = unbekannt(records)
    print(f"suchindex: {len(records)} entries, {betroffen} cleaned, {n_felder} fields")
    if ubrig:
        top = ", ".join(f"\\{k} x{n}" for k, n in sorted(ubrig.items(), key=lambda t: -t[1])[:12])
        print(f"note: left untouched (code escapes or commands not in the vocabulary): {top}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
