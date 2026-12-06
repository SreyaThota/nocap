"""The reference review sheet: every eval reference on one page, with a box to tick per case.

Why it exists: docs/EVAL.md says the references are "hand-checked by: TODO(Sreya)", and until that
is true no model score means anything (a model can only be as right as the answers it's compared
with). Reading data/eval/references.json means reading JSON; this sheet shows each case the way a
reviewer needs it: what the model is given (the official rule text, or KoSIT's masked message),
then the reference answer in German and English, then the words the "grounded" check looks for.

    cd backend && python -m nocap.review_sheet ../docs/EVAL_REVIEW.md

The generator never ticks a box. When OUT already exists, the review is carried over: every
`Note:` line stays under its case, and a tick stays where the case is unchanged (a changed reference
must be checked again, so its tick is dropped and named on stdout). Regenerating never throws away
a note; if a case with notes no longer exists, it refuses to write. tests/test_review_sheet.py
fails when the committed sheet differs from what the generator gives (ticks and notes aside).

The ticks are also what switches written explanations on (nocap.written): after writing the sheet,
the generator writes the ticked case ids into `checked` in references.json, and only those cases
may ever be shown to a user. Nothing else writes that list; a test checks it equals the ticks.

After the cases come the templates for schema and XML errors (data/eval/templates.json, P2-89):
each shows its text with {placeholders}, the pattern a message must match, and the text filled in
for one real message, so a tick covers the template for every name, not only the example.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path

from nocap.cli import Parser, missing_folder, parse, refuse
from nocap.evaluation import LANGUAGES, REFERENCES, Case, load_references
from nocap.explanation import ExplanationDraft
from nocap.written import FIELDS, TEMPLATES, Template, load_templates

BOX = "- [ ] Checked: correct for this rule, nothing invented, who_should_fix_it right"
TICKED = BOX.replace("- [ ]", "- [x]", 1)
NOTE = "Note:"
LANGUAGE_NAMES = {"de": "Deutsch", "en": "English"}
_HEADING = re.compile(r"^## (\S+)$", re.MULTILINE)


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def case_section(case: Case) -> str:
    item = case.input
    lines = [f"## {case.id}", "", BOX, ""]
    lines.append(
        f"Step `{item.step}` · category `{item.category}` · tolerated: {'yes' if item.tolerated else 'no'}"
        f" · from: {', '.join(f'`{s}`' for s in case.sources)}"
    )
    if item.business_terms:
        lines += ["", f"Business terms: {', '.join(item.business_terms)}"]
    lines += ["", "**What the model is given**", ""]
    if item.rule_texts:
        lines += [f"> {text}" for text in item.rule_texts]
    else:
        lines.append(f"> KoSIT's message, masked: {item.kosit_message}")
    lines += ["", f"**who_should_fix_it:** `{case.reference.who_should_fix_it}`", ""]
    lines += _table(case.reference)
    words = {lang: " · ".join(" / ".join(group) for group in case.must_mention[lang]) or "(none)" for lang in LANGUAGES}
    lines += ["", f"Grounded check looks for (one word per group): DE {words['de']} | EN {words['en']}"]
    return "\n".join(lines)


def _table(draft: ExplanationDraft) -> list[str]:
    lines = ["| | Deutsch | English |", "|---|---|---|"]
    for name in FIELDS:
        de, en = (getattr(getattr(draft, lang), name) for lang in LANGUAGES)
        lines.append(f"| {name} | {_cell(de)} | {_cell(en)} |")
    return lines


def template_section(template: Template) -> str:
    example = template.filled(template.example_message)
    if example is None:
        raise ValueError(f"{template.id}: its example message does not fill the template")
    lines = [f"## {template.id}", "", BOX, ""]
    filled = (
        " Each `{placeholder}` is filled with a name copied from the validator's message, and only if"
        " that name is defined in the pinned XML schemas (`schema_names.json`; `{type}` may also be an"
        " XML Schema built-in type such as `date`; `{attribute}` only an attribute name); otherwise the"
        " user sees KoSIT's own message."
        " Tick only if the text is right whatever name is filled in."
        if template.placeholders()
        else " No placeholders: every message that matches gets exactly this text."
    )
    lines.append(f"Template for every `{template.rule_id}` error (step `{template.step}`), not for one file.{filled}")
    lines += ["", f"Used only when KoSIT's masked message matches, as a whole: `{template.pattern.pattern}`"]
    lines += ["", f"**who_should_fix_it:** `{template.text.who_should_fix_it}`", "", *_table(template.text)]
    lines += ["", f"**Filled in for a real message** (from `{template.example_source}`):", ""]
    lines += [f"> KoSIT's message, masked: {template.example_message}", "", *_table(example)]
    return "\n".join(lines)


def review_sheet(cases: Iterable[Case], templates: Iterable[Template] = ()) -> str:
    cases, templates = list(cases), list(templates)
    counted = f"{len(cases)} cases" + (f" and {len(templates)} templates" if templates else "")
    lines = [
        "# Reference review sheet",
        "",
        "Generated from `data/eval/references.json` by `python -m nocap.review_sheet ../docs/EVAL_REVIEW.md`",
        "(run in `backend/`); do not edit the text by hand, only the boxes (a test checks the rest against",
        "the references). Regenerating keeps every tick whose case did not change, and every note.",
        "",
        f"{counted}. For each case, read what the model is given, then the reference answer, and tick",
        "the box only if all three hold:",
        "",
        "1. **Correct:** the answer says what this rule text (or message) says, no more and no less.",
        "2. **Nothing invented:** no invoice value, no law or deadline, no rule id that is not in the input.",
        "3. **who_should_fix_it:** `sender` if the sender has to change the invoice (the usual case), `both`",
        "   if the sender needs something only the recipient knows, `recipient` only if the rule is about",
        "   something the recipient controls (the same definitions the model gets).",
        "",
        "Something wrong? Leave the box empty and add a line starting with `Note:` under the case;",
        "regenerating keeps every `Note:` line. The German text is also",
        "marked TODO(de-review) for the native reviewer; this sheet checks content, not style.",
        "When every box is ticked, `hand_checked_by` in references.json and EVAL.md can name the reviewer.",
    ]
    if templates:
        lines += [
            "",
            "The templates at the end are for schema and XML errors with the API off: one text per error",
            "code, with the element or type names the validator printed filled in. Same three checks, for",
            "every name that could be filled in; the filled example shows one.",
        ]
    for case in cases:
        lines += ["", case_section(case)]
    for template in templates:
        lines += ["", template_section(template)]
    return "\n".join(lines) + "\n"


def _sections(text: str) -> dict[str, str]:
    """Case id → its section, as written in a sheet (the text up to the next case heading)."""
    starts = list(_HEADING.finditer(text))
    ends = [m.start() for m in starts[1:]] + [len(text)]
    return {m.group(1): text[m.start() : end].rstrip("\n") for m, end in zip(starts, ends, strict=True)}


def _review(section: str) -> tuple[bool, list[str], list[str]]:
    """(ticked, the reviewer's Note: lines, the generated lines) of one case section. Blank lines
    are ignored, so a note added anywhere doesn't make an unchanged case look changed."""
    lines = section.split("\n")
    notes = [line for line in lines if line.startswith(NOTE)]
    body = [line.replace(TICKED, BOX) for line in lines if line.strip() and not line.startswith(NOTE)]
    return TICKED in section, notes, body


class ReviewLost(Exception):
    """Regenerating would drop a reviewer's note."""


def keep_review(new: str, old: str) -> tuple[str, list[str]]:
    """`new` with the old sheet's review carried over: every Note: line is kept under its case, a
    tick only where the case is unchanged. Returns the sheet and the ids whose tick was dropped.
    Raises ReviewLost if a case with notes no longer exists."""
    new_sections = _sections(new)
    dropped = []
    for case_id, section in _sections(old).items():
        ticked, notes, body = _review(section)
        if case_id not in new_sections:
            if notes:
                raise ReviewLost(f"{case_id} has notes but is no longer a case; move them first")
            continue
        fresh = new_sections[case_id]
        unchanged = body == _review(fresh)[2]
        if ticked and not unchanged:
            dropped.append(case_id)
        reviewed = fresh.replace(BOX, TICKED, 1) if ticked and unchanged else fresh
        if notes:
            reviewed = "\n".join([reviewed, "", *notes])
        new = new.replace(fresh, reviewed, 1)
    return new, dropped


def generated_part(text: str) -> str:
    """What the generator wrote in a sheet: ticks undone, Note: lines and blank lines dropped."""
    lines = (line.replace(TICKED, BOX) for line in text.split("\n"))
    return "\n".join(line for line in lines if line.strip() and not line.startswith(NOTE))


def ticked(text: str) -> list[str]:
    """The case ids whose box is ticked in a sheet, in sheet order."""
    return [case_id for case_id, section in _sections(text).items() if _review(section)[0]]


def write_checked(ids: list[str], path: Path = REFERENCES) -> bool:
    """Set `checked` in references.json to these ids; True if the file changed. Keeps the file's
    format (2-space indent, UTF-8 as is), so the diff shows only the list."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["checked"] == ids:
        return False
    data["checked"] = ids
    path.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return True


def main(argv: list[str], references: Path = REFERENCES, templates: Path = TEMPLATES) -> int:
    parser = Parser(
        "python -m nocap.review_sheet",
        "Write every eval reference on one page with a box to tick per case. An existing OUT keeps its"
        " ticks (where the case is unchanged) and every Note: line.",
    )
    parser.add_argument("out", type=Path, metavar="OUT.md", help="the sheet, e.g. ../docs/EVAL_REVIEW.md")
    args = parse(parser, argv)
    if isinstance(args, int):
        return args
    out: Path = args.out
    if problem := missing_folder(out):
        return refuse(parser.prog, problem)
    text = review_sheet(load_references(references), load_templates(templates))
    if out.exists():
        try:
            text, dropped = keep_review(text, out.read_text(encoding="utf-8"))
        except ReviewLost as exc:
            print(exc, file=sys.stderr)
            return 1
        for case_id in dropped:
            print(f"{case_id}: tick removed, the case changed since it was checked")
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {out} ({text.count(TICKED)} of {text.count(BOX) + text.count(TICKED)} ticked)")
    checked = ticked(text)
    if write_checked(checked, references):
        print(f"wrote {references.name}: checked = {', '.join(checked) or '(none)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
