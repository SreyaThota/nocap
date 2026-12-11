"""Every German string the backend shows, on one page for the native reviewer.

Why it exists: every German text in backend/ is marked `# TODO(de-review)` until a native speaker
has read it (P0-04). Asking the reviewer to read Python is asking too much; this lists each string
with its English twin and where it lives, so the review is one page and the fix is easy to find.

    cd backend && python -m nocap.de_strings ../docs/DE_REVIEW.md

How strings are found: in every backend module, each (English, German) pair written as a tuple of
two string literals (or of two tuples of literals, like singular/plural) whose German side carries a
`TODO(de-review)` comment. tests/test_de_strings.py fails when a TODO(de-review) comment is not part
of a listed pair (a new German string nobody added) or the committed page differs from the code.
The eval's reference answers are not here: they are reviewed in docs/EVAL_REVIEW.md.

The web app keeps its texts in frontend/messages/de.json and en.json, all of them to be reviewed.
The page lists the ones named in frontend/messages/de-review.json, with why each one is in doubt.
"""

from __future__ import annotations

import ast
import io
import json
import sys
import tokenize
from dataclasses import dataclass
from pathlib import Path

from nocap.cli import Parser, missing_folder, parse, refuse

BACKEND = Path(__file__).resolve().parents[1]
MARKER = "TODO(de-review)"
WEB = BACKEND.parent / "frontend" / "messages"


@dataclass(frozen=True)
class Pair:
    path: str  # relative to backend/, with forward slashes
    line: int  # first line of the German string
    en: tuple[str, ...]
    de: tuple[str, ...]
    marker_lines: tuple[int, ...]  # the lines of the review comments this pair covers


def marker_lines(source: str) -> list[int]:
    """Lines with a TODO(de-review) comment (comments only, not strings that mention it)."""
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    return [t.start[0] for t in tokens if t.type == tokenize.COMMENT and MARKER in t.string]


def _strings(node: ast.expr) -> tuple[str, ...] | None:
    """The text of a string literal, or the texts of a tuple of string literals; else None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, ast.Tuple) and node.elts:
        texts = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        if len(texts) == len(node.elts):
            return tuple(texts)
    return None


def _lines(node: ast.expr) -> range:
    return range(node.lineno, (node.end_lineno or node.lineno) + 1)


def _span(node: ast.expr) -> tuple[tuple[int, int], tuple[int, int]]:
    """(start, end) as (line, column), so nesting on one line is seen too."""
    return (node.lineno, node.col_offset), (node.end_lineno or node.lineno, node.end_col_offset or 0)


def pairs_in(path: Path, root: Path = BACKEND) -> list[Pair]:
    """Each (English, German) pair: a 2-tuple of literals (or of literal tuples) whose German side
    carries the review mark and whose English side has no mark of its own (only one it shares with
    the German, when both are on one line). Of nested pairs the outermost wins: in
    `(("error", "errors"), ("Fehler", "Fehler"))` the pair is EN forms vs DE forms, not "error" vs
    "errors". A (headline, detail) tuple is never a pair: its English side, the headline, has its
    own mark on the headline's German line."""
    source = path.read_text(encoding="utf-8")
    markers = marker_lines(source)
    candidates = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Tuple) and len(node.elts) == 2):
            continue
        en_node, de_node = node.elts
        en, de = _strings(en_node), _strings(de_node)
        if en is None or de is None:
            continue
        en_lines, de_lines = _lines(en_node), _lines(de_node)
        covered = tuple(n for n in markers if n in de_lines)
        if covered and all(n in de_lines for n in markers if n in en_lines):
            candidates.append((_span(node), Pair(path.relative_to(root).as_posix(), de_node.lineno, en, de, covered)))
    outermost = [
        pair
        for span, pair in candidates
        if not any(o != span and o[0] <= span[0] and span[1] <= o[1] for o, _ in candidates)
    ]
    return sorted(outermost, key=lambda p: p.line)


def all_pairs(root: Path = BACKEND) -> list[Pair]:
    return [pair for path in sorted((root / "nocap").glob("*.py")) for pair in pairs_in(path, root)]


def unlisted_markers(root: Path = BACKEND) -> list[str]:
    """`path:line` of every TODO(de-review) comment that no listed pair covers."""
    covered = {(p.path, n) for p in all_pairs(root) for n in p.marker_lines}
    missing = []
    for path in sorted((root / "nocap").glob("*.py")):
        rel = path.relative_to(root).as_posix()
        missing += [f"{rel}:{n}" for n in marker_lines(path.read_text(encoding="utf-8")) if (rel, n) not in covered]
    return missing


def message(messages: object, key: str) -> str:
    """The text at a dotted key of a message file. A key that is gone is an error, never skipped."""
    for part in key.split("."):
        if not isinstance(messages, dict) or part not in messages:
            raise KeyError(f"no message {key}")
        messages = messages[part]
    if not isinstance(messages, str):
        raise KeyError(f"no message {key}")
    return messages


def web_rows(folder: Path = WEB) -> list[tuple[str, str, str, str]]:
    """(key, English, German, why) for each web app text named in de-review.json."""
    doubts = json.loads((folder / "de-review.json").read_text(encoding="utf-8"))
    en, de = (json.loads((folder / f"{lang}.json").read_text(encoding="utf-8")) for lang in ("en", "de"))
    return [(key, message(en, key), message(de, key), why) for key, why in doubts.items()]


def _cell(texts: tuple[str, ...]) -> str:
    return " / ".join(texts).replace("|", "\\|")


def review_page(pairs: list[Pair], web: list[tuple[str, str, str, str]]) -> str:
    lines = [
        "# German strings for review",
        "",
        "Written from the code by `python -m nocap.de_strings ../docs/DE_REVIEW.md` (run in `backend/`);",
        "do not edit by hand (a test checks this page against the code). Every German text the backend",
        f"can show, {len(pairs)} entries, each next to the English it must say the same as. Singular and",
        "plural forms are separated by ` / `. The English is the reference: the German may be worded",
        "differently, but must not say more or less.",
        "",
        'Please check: natural, formal German ("Sie"); a small business owner without tax training',
        "understands it; same meaning as the English. Write corrections next to the line number; the",
        "team changes the code and removes the TODO(de-review) mark. The explanations in the eval are",
        "reviewed separately in [EVAL_REVIEW.md](EVAL_REVIEW.md).",
        "",
        "| Where | English | Deutsch |",
        "|---|---|---|",
    ]
    for pair in pairs:
        where = f"[`{pair.path}:{pair.line}`](../backend/{pair.path}#L{pair.line})"
        lines.append(f"| {where} | {_cell(pair.en)} | {_cell(pair.de)} |")
    lines += [
        "",
        "## Web app",
        "",
        "Every text in [`frontend/messages/de.json`](../frontend/messages/de.json) needs the same check, next",
        f"to [`en.json`](../frontend/messages/en.json). These {len(web)} are the ones in most doubt (the list is",
        "[`de-review.json`](../frontend/messages/de-review.json)).",
        "",
        "| Key | English | Deutsch | Why |",
        "|---|---|---|---|",
    ]
    lines += [f"| `{key}` | {_cell((en,))} | {_cell((de,))} | {_cell((why,))} |" for key, en, de, why in web]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    parser = Parser(
        "python -m nocap.de_strings",
        "Write every German string the backend shows, next to its English twin, as one Markdown page"
        " for the native reviewer (docs/DE_REVIEW.md).",
    )
    parser.add_argument("out", type=Path, metavar="OUT.md", help="the page to write, e.g. ../docs/DE_REVIEW.md")
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    if problem := missing_folder(args.out):
        return refuse(parser.prog, problem)
    missing = unlisted_markers(BACKEND)
    if missing:
        print(f"TODO(de-review) outside an (English, German) pair: {', '.join(missing)}", file=sys.stderr)
        return 1
    pairs = all_pairs(BACKEND)
    web = web_rows()
    args.out.write_text(review_page(pairs, web), encoding="utf-8", newline="\n")
    print(f"wrote {len(pairs)} German strings and {len(web)} web app doubts to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
