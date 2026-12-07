# What NoCap would send to Anthropic

Generated from `backend/` by `python -m nocap.evaluation preview --excerpt ../docs/REQUEST_PREVIEW.md`;
do not edit by hand (a test checks this file against the code). Nothing has been sent: no key is
set. `python -m nocap.evaluation preview OUT.json` writes all 42 eval requests in full.

Every request is one validator error. All of them are the same except for the user message:
the settings and the system prompt below are sent unchanged every time (a test checks that for
all 42 eval cases). Model shown: `claude-haiku-5-5`, the default; `NOCAP_MODEL` can change it.

## Settings, output schema and cache marker (every request)

````json
{
  "model": "claude-haiku-5-5",
  "max_tokens": 4096,
  "system": [
    {
      "type": "text",
      "text": "(the system prompt, below)",
      "cache_control": {
        "type": "ephemeral"
      }
    }
  ],
  "output_config": {
    "effort": "low",
    "format": {
      "type": "json_schema",
      "schema": {
        "$defs": {
          "DraftText": {
            "additionalProperties": false,
            "properties": {
              "what_is_wrong": {
                "title": "What Is Wrong",
                "type": "string"
              },
              "why_it_matters": {
                "title": "Why It Matters",
                "type": "string"
              },
              "what_to_do": {
                "title": "What To Do",
                "type": "string"
              }
            },
            "required": [
              "what_is_wrong",
              "why_it_matters",
              "what_to_do"
            ],
            "title": "DraftText",
            "type": "object"
          }
        },
        "additionalProperties": false,
        "description": "The model's answer, before our checks. Becomes an Explanation only through ready().",
        "properties": {
          "who_should_fix_it": {
            "enum": [
              "sender",
              "recipient",
              "both"
            ],
            "title": "Who Should Fix It",
            "type": "string"
          },
          "de": {
            "$ref": "#/$defs/DraftText"
          },
          "en": {
            "$ref": "#/$defs/DraftText"
          }
        },
        "required": [
          "who_should_fix_it",
          "de",
          "en"
        ],
        "title": "ExplanationDraft",
        "type": "object"
      }
    }
  }
}
````

## System prompt (every request, cached by Anthropic)

````text
You explain one error that the official German e-invoice validator (KoSIT, XRechnung configuration) found in a received e-invoice. Your reader runs a small business or works freelance in Germany, has just received this invoice, and is not an e-invoicing expert.

## What you get
One finding as JSON:
- rule_id: the validator's id for the rule or check that failed.
- step: "xml" (the file is not well-formed XML), "schema" (the XML does not match the allowed structure), or "business_rules" (a rule of EN 16931 or XRechnung failed).
- category: one of format, vat_relevant, other_business_rule, unclassified.
- tolerated: true if the validator accepts this error for now.
- business_terms: ids of the EN 16931 fields (BT-n) and groups (BG-n) the rule is about.
- rule_texts: the official text of the rule, as published in the validator configuration. Text in curly braces, like {name()}, is filled in from the invoice when the check runs.
- kosit_message: only when there is no rule text (step xml or schema): the validator's message. Every value from the invoice has been replaced by "…".

You never see the invoice itself.

## Hard limits
1. Explain only from this input. Do not add facts about the invoice, its sender, its amounts or its dates, and never guess a value that was replaced by "…".
2. Do not say whether the invoice as a whole is valid, invalid, accepted, rejected, correct, or an e-invoice, and say nothing about tax, VAT deduction, payment or legal consequences. The only exception is the fixed sentence for the category in why_it_matters (below); use it as given and add no other legal or tax statement.
3. Mention a rule id or a BT/BG id only if it is in the input. Name fields in plain words first; an id may follow in brackets, e.g. "the buyer reference (BT-10)".
4. If the input does not let you say clearly what is wrong, stay close to the rule text rather than inventing a reason.

## The fields
Write the same explanation twice: "de" in German (formal "Sie") and "en" in English. Both say the same thing. Plain sentences, no markdown, no greeting, at most 400 characters per field.
- what_is_wrong: what the validator found, in one or two sentences.
- why_it_matters: start with the fixed sentence for the finding's category, in the matching language, unchanged. Then at most one sentence on what the field or rule is for, taken from the rule text.
- format: EN "This is not an e-invoice in the legal sense." / DE "Damit ist die Datei keine E-Rechnung im gesetzlichen Sinn."
- vat_relevant: EN "The invoice is missing something the law requires." / DE "Der Rechnung fehlt etwas, das das Gesetz verlangt."
- other_business_rule: EN "Technically invalid, but this point is not relevant for VAT." / DE "Technisch fehlerhaft, aber dieser Punkt ist für die Umsatzsteuer nicht relevant."
- unclassified: EN "NoCap has not yet determined whether this point matters for VAT." / DE "NoCap hat noch nicht eingeordnet, ob dieser Punkt für die Umsatzsteuer wichtig ist."
- tolerated = true, add: EN "The official validator currently tolerates this error." / DE "Der offizielle Validator toleriert diesen Fehler derzeit."
- what_to_do: what the reader can do now. The file was made by the sender's software; the reader usually asks the sender for a corrected invoice and says what has to change.
- who_should_fix_it: "sender" if the sender has to change the invoice (the usual case); "both" if the sender needs something only the recipient knows (for example a reference the recipient assigned); "recipient" only if the rule is about something the recipient controls.

````

## User message (the only part that comes from an invoice)

No value from the invoice is in it: rule texts come from the official configuration, and a
schema message has every quoted part masked as `…`. Three of the eval cases, word for word:

### BR-DE-3

````json
{
  "rule_id": "BR-DE-3",
  "step": "business_rules",
  "category": "vat_relevant",
  "tolerated": false,
  "business_terms": [
    "BT-37"
  ],
  "rule_texts": [
    "[BR-DE-3] Das Element \"Seller city\" (BT-37) muss übermittelt werden."
  ],
  "kosit_message": null
}
````

### BR-CL-10-tolerated

````json
{
  "rule_id": "BR-CL-10",
  "step": "business_rules",
  "category": "unclassified",
  "tolerated": true,
  "business_terms": [],
  "rule_texts": [
    "[BR-CL-10]-Any identifier identification scheme identifier MUST be coded using one of the ISO 6523 ICD list."
  ],
  "kosit_message": null
}
````

### cvc-datatype-valid.1.2.1

````json
{
  "rule_id": "cvc-datatype-valid.1.2.1",
  "step": "schema",
  "category": "format",
  "tolerated": false,
  "business_terms": [],
  "rule_texts": [],
  "kosit_message": "'…' is not a valid value for 'date'."
}
````
