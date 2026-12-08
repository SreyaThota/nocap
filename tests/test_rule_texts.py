"""Grounding data (backend/nocap/rule_texts.json): official rule texts from the pinned configuration.

1. Pinned (offline): the file says which image and configuration zip it was read from, and those are
   the ones the validator is built from. A new configuration fails here until the file is regenerated.
2. Consistent (offline): every entry is complete, its business terms are exactly the ones its texts
   name, every rule the VAT mapping knows has a text, and every business-rule message in KoSIT's real
   reports (tests/fixtures/kosit-reports) is one of its rule's texts with the placeholders filled.
3. Generated (needs Docker): reading the configuration inside the pinned image again gives exactly
   the committed file, byte for byte. Nobody edited it by hand. And every business-rule message KoSIT
   gives today for the broken files in data/broken has a text.
"""

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ci import slow

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tests"))

from test_kosit import docker_available  # noqa: E402

from nocap.grounding import grounding, matches  # noqa: E402
from nocap.kosit import IMAGE, KositError, KositRun, parse_report, run_kosit_many  # noqa: E402

_spec = importlib.util.spec_from_file_location("rule_texts", ROOT / "validator" / "rule_texts.py")
assert _spec is not None and _spec.loader is not None, "validator/rule_texts.py is missing"
rule_texts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rule_texts)

DATA_FILE = ROOT / "backend" / "nocap" / "rule_texts.json"
DATA = json.loads(DATA_FILE.read_text(encoding="utf-8"))
RULES = DATA["rules"]
RULE_MAP = json.loads((ROOT / "backend" / "nocap" / "rule_map.json").read_text(encoding="utf-8"))["rules"]
REPORTS = sorted((ROOT / "tests" / "fixtures" / "kosit-reports").glob("*-report.xml"))


class PinTest(unittest.TestCase):
    def test_read_from_the_pinned_validator(self) -> None:
        self.assertEqual(DATA["validator"]["image"], IMAGE)
        dockerfile = (ROOT / "validator" / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn(f"--checksum=sha256:{DATA['validator']['configuration_zip_sha256']}", dockerfile)
        self.assertIn(
            "validator-configuration", dockerfile.split(DATA["validator"]["configuration_zip_sha256"])[1][:300]
        )

    def test_same_pin_as_the_vat_mapping(self) -> None:
        # Both files describe the same configuration; regenerate both when it changes.
        rule_map = json.loads((ROOT / "backend" / "nocap" / "rule_map.json").read_text(encoding="utf-8"))
        self.assertEqual(
            rule_map["validator"]["configuration_zip_sha256"], DATA["validator"]["configuration_zip_sha256"]
        )


class ContentTest(unittest.TestCase):
    def test_every_entry_is_complete(self) -> None:
        self.assertGreater(len(RULES), 1000)
        for rule_id, e in RULES.items():
            with self.subTest(rule_id):
                self.assertEqual(set(e), {"layer", "texts", "business_terms"})
                self.assertIn(e["layer"], {"en16931", "xrechnung"})
                self.assertGreater(len(e["texts"]), 0)
                for t in e["texts"]:
                    self.assertTrue(t["text"].strip())
                    self.assertIn(t["flag"], {"fatal", "warning", "information"})
                    prefix = "XRechnung-" if e["layer"] == "xrechnung" else "EN16931-"
                    self.assertTrue(t["files"] and all(f.startswith(prefix) for f in t["files"]), t["files"])

    def test_business_terms_are_exactly_what_the_texts_name(self) -> None:
        # Each term once, in order of first mention across the rule's texts. Written differently from
        # rule_texts.py on purpose: the old copy here had the generator's bug and agreed with it.
        for rule_id, e in RULES.items():
            named = dict.fromkeys(b for t in e["texts"] for b in re.findall(r"\b(B[TG]-\d+)\b", t["text"]))
            with self.subTest(rule_id):
                self.assertEqual(e["business_terms"], list(named))

    def test_no_rule_lists_a_term_twice(self) -> None:
        self.assertEqual(RULES["BR-S-08"]["business_terms"].count("BT-119"), 1)  # its text names BT-119 twice
        for rule_id, e in RULES.items():
            with self.subTest(rule_id):
                self.assertEqual(len(e["business_terms"]), len(set(e["business_terms"])))

    def test_every_rule_in_the_vat_mapping_has_a_text(self) -> None:
        for rule_id, entry in RULE_MAP.items():
            with self.subTest(rule_id):
                g = grounding(rule_id)
                assert g is not None, f"no grounding text for {rule_id}"
                # rule_map.json says "en16931_syntax" for syntax-binding rules (CII-DT-097); same schematron.
                self.assertEqual(g.layer, entry["layer"].removesuffix("_syntax"))
                # Both list each term once (like kosit._business_terms); only the order may differ.
                self.assertEqual(sorted(g.business_terms), sorted(entry["rule_terms"]))

    def test_unknown_rule_has_no_text(self) -> None:
        self.assertIsNone(grounding("BR-NOCAP-1"))
        self.assertIsNone(grounding("cvc-datatype-valid.1.2.1"))  # schema errors are not rules


class ReportMessagesTest(unittest.TestCase):
    """KoSIT's real messages are the grounding texts, so the model sees what the user sees."""

    def test_every_business_rule_message_is_a_rule_text(self) -> None:
        checked = 0
        for path in REPORTS:
            for f in parse_report(path.read_bytes()).findings:
                if f.step != "business_rules":
                    continue
                with self.subTest(f"{path.name} {f.id} {f.rule_id}"):
                    g = grounding(f.rule_id)
                    assert g is not None, f"no grounding text for {f.rule_id}"
                    self.assertTrue(any(matches(t.text, f.kosit_message) for t in g.texts), f.kosit_message)
                    checked += 1
        self.assertGreater(checked, 0)

    def test_placeholder_matches_a_filled_value_only(self) -> None:
        template = 'Das Element {name()} "Tender or lot reference" (BT-17) muss übermittelt werden.'
        self.assertTrue(
            matches(template, 'Das Element cbc:ID "Tender or lot reference" (BT-17) muss übermittelt werden.')
        )
        self.assertTrue(matches(template, 'Das Element  "Tender or lot reference"\n(BT-17) muss übermittelt werden.'))
        self.assertFalse(matches(template, 'Das Element cbc:ID "Contract reference" (BT-12) muss übermittelt werden.'))
        self.assertFalse(
            matches("[BR-01]-An Invoice shall have (BT-24).", "[BR-01]-An Invoice shall have (BT-24). Extra")
        )
        self.assertTrue(matches("a.b (c)", "a.b (c)"))
        self.assertFalse(matches("a.b (c)", "axb (c)"))  # template text is literal, not a regex


class GeneratorTest(unittest.TestCase):
    def test_pins_are_read_from_the_validator_folder(self) -> None:
        self.assertEqual(rule_texts.pinned_image(), IMAGE)
        self.assertEqual(rule_texts.pinned_configuration_sha256(), DATA["validator"]["configuration_zip_sha256"])

    def test_text_keeps_placeholders_and_collapses_whitespace(self) -> None:
        import xml.etree.ElementTree as ET

        el = ET.fromstring(
            '<svrl:text xmlns:svrl="http://purl.oclc.org/dsdl/svrl" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">\n'
            '   [BR-X] Das Element <xsl:value-of select="name()"/> muss\n   da sein.</svrl:text>'
        )
        self.assertEqual(rule_texts._text(el), "[BR-X] Das Element {name()} muss da sein.")


@slow
@unittest.skipUnless(docker_available(), "Docker is not available")
class GeneratedFromImageTest(unittest.TestCase):
    broken: dict[Path, KositRun | KositError]

    @classmethod
    def setUpClass(cls) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(ROOT / "validator")],
            check=True,
            capture_output=True,
            timeout=600,
        )
        # One container for all broken files (seconds instead of minutes); only business-rule
        # messages are checked below, so the batch's container file names don't matter here.
        cls.broken = run_kosit_many(sorted((ROOT / "data" / "broken").glob("*.xml")))

    def test_committed_file_is_what_the_pinned_image_gives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            name = subprocess.run(
                ["docker", "create", IMAGE], check=True, capture_output=True, text=True
            ).stdout.strip()
            try:
                subprocess.run(["docker", "cp", f"{name}:/opt/kosit/config", tmp], check=True, capture_output=True)
            finally:
                subprocess.run(["docker", "rm", name], capture_output=True)
            fresh = rule_texts.dumps(rule_texts.build(Path(tmp) / "config"))
        self.assertEqual(fresh, DATA_FILE.read_text(encoding="utf-8"))

    def test_every_broken_file_message_is_a_rule_text(self) -> None:
        rules: set[str] = set()
        for path, run in self.broken.items():
            if isinstance(run, KositError):
                self.fail(f"{path.name}: {run}")
            for f in run.report.findings:
                if f.step != "business_rules":
                    continue
                with self.subTest(f"{path.name} {f.rule_id}"):
                    g = grounding(f.rule_id)
                    assert g is not None, f"no grounding text for {f.rule_id}"
                    self.assertTrue(any(matches(t.text, f.kosit_message) for t in g.texts), f.kosit_message)
                    rules.add(f.rule_id)
        self.assertGreaterEqual(rules, set(RULE_MAP) - {"BR-CO-16"})  # BR-CO-16 only appears tolerated (05.01a)


if __name__ == "__main__":
    unittest.main()
