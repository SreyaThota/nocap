# UI

How the web app looks and behaves, and the words it uses. The screens are in `frontend/src/`, every
text in `frontend/messages/de.json` (default) and `en.json`.

## Screens

| Route | What it shows |
|---|---|
| `/` | Upload: drop a file or choose one (`.xml` or `.pdf`, at most 10 MB) |
| `/check/{id}` | Progress (format, official check, explanations), then the result |
| `/privacy` | Privacy text, a draft with marked gaps |
| `/imprint` | Imprint, with marked gaps |

The result, top to bottom: KoSIT's verdict, what has to be fixed (grouped by who must fix it), the
official check's other messages (folded), NoCap's own hints (dashed border, outside the official
result), what was read from the invoice, the downloads, delete, check another file.

## Rules the screens keep

- The colour of the headline comes only from `validation.outcome`: green for `valid` and
  `valid_with_notes`, red for `invalid`, grey for `not_covered`. The notes of an accepted invoice are
  listed, not coloured.
- The headline sentence is the API's own. The web app never writes a judgement of its own.
- A problem card shows the plain explanation. Rule ID, KoSIT's message and the place in the file are
  folded under "Details". Without an explanation, KoSIT's message is shown unfolded.
- Errors nobody can be named for stand in their own group, "Not assigned yet". NoCap does not guess.
- An explanation says whether an AI wrote it.
- "Checks against official rules. Not tax advice." on every page. "Keep your original file" next to
  delete.

## Look

Calm and plain, like a good banking or tax app: light grey page, white cards, one deep blue, the
device's own font (nothing is loaded from elsewhere), monospace only for rule IDs and file locations.
No gradients, sparkles or robot icons. One column, at most 42 rem wide.

Colours are defined once, in `frontend/src/app/globals.css`. Contrast, computed from those values with
the WCAG formula (text needs 4.5:1, borders of controls 3:1):

| Pair | Ratio |
|---|---|
| Text `#0F172A` on page `#F8FAFC` | 17.1 : 1 |
| Muted text `#475569` on page / on card | 7.2 / 7.6 : 1 |
| White on blue `#1E4E8C` (main button) | 8.3 : 1 |
| Blue on card / on page (links, buttons) | 8.3 / 8.0 : 1 |
| Green `#065F46` on `#ECFDF5` (accepted) | 7.3 : 1 |
| Red `#9F1239` on `#FFF1F2` (rejected) | 7.3 : 1 |
| Grey `#334155` on `#F1F5F9` (not covered) | 9.5 : 1 |
| Text on yellow `#FEF3C7` (TODO marks) | 16.0 : 1 |
| Control border `#64748B` on card / on page | 4.8 / 4.5 : 1 |

## Motion

Motion only shows that work is going on: the spinner of the active step, and nothing else. With
"reduce motion" set on the device it stands still; the words still say which step is running.

## Accessibility

- Every status has an icon and words, never colour alone.
- Buttons, links in the header and footer, and the fold-out headings are at least 44 px high.
- Everything works with the keyboard; focus is visible. A skip link leads to the content.
  Focus keeps its place when buttons replace each other and after a refused file.
- Progress and confirmations are announced politely, failures as alerts. On a result, focus moves to
  the headline so a screen reader starts there.
- `<html lang>` follows the chosen language.

Checked by `npx playwright test` (axe rules for WCAG 2.2 AA on every screen state, at phone and desktop
width, with fold-outs open) and `npm run lighthouse`. Tools find only part of the problems: no test
with a real screen reader has been done.

## Words

One German word per thing, used everywhere. All of them still need a native speaker's yes
([DE_REVIEW.md](DE_REVIEW.md)).

| Thing | German | English |
|---|---|---|
| E-invoice | E-Rechnung | e-invoice |
| The official validator | der offizielle Validator (KoSIT) | the official validator |
| The check | Prüfung | check |
| KoSIT accepts / rejects | angenommen / abgelehnt | accepted / rejected |
| Finding that rejects | Fehler | error |
| Rule | Regel | rule |
| Sender of the invoice | Absender | sender |
| The reader | Sie ("Bei Ihnen") | you |
| NoCap's own remarks | Hinweise | hints |
| KoSIT's report | KoSIT-Bericht | KoSIT's report |
| Delete | löschen | delete |
| Your own file | Originaldatei | original file |

## Not built

A landing page, a page listing past checks and an amber "technical errors only" result were sketched in
November. Phase D follows its brief instead: the upload page is the first page, there is no history
page, and the verdict is green, red or grey. See [BACKLOG.md](BACKLOG.md).
