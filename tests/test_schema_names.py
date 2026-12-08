"""Schema names (backend/nocap/schema_names.json): the only quoted words kept unmasked in a message.

1. Pinned (offline): the file says which image and configuration zip it was read from, and those are the
   ones the validator is built from (same pin as rule_texts.json). A new configuration fails here.
2. Consistent (offline): the lists are sorted and non-empty, the names the masking examples rely on are
   there, and every schema name KoSIT quoted in its real reports (tests/fixtures/kosit-reports) is listed.
3. Generated (needs Docker): reading the schemas inside the pinned image again gives exactly the
   committed file, byte for byte. Nobody edited it by hand.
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
sys.path.insert(0, str(ROOT / "validator"))
sys.path.insert(0, str(ROOT / "tests"))

from test_kosit import docker_available  # noqa: E402

from nocap.kosit import IMAGE  # noqa: E402

_spec = importlib.util.spec_from_file_location("schema_names", ROOT / "validator" / "schema_names.py")
assert _spec is not None and _spec.loader is not None, "validator/schema_names.py is missing"
schema_names = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(schema_names)

DATA_FILE = ROOT / "backend" / "nocap" / "schema_names.json"
DATA = json.loads(DATA_FILE.read_text(encoding="utf-8"))
RULE_TEXTS = json.loads((ROOT / "backend" / "nocap" / "rule_texts.json").read_text(encoding="utf-8"))
REPORTS = sorted((ROOT / "tests" / "fixtures" / "kosit-reports").glob("*-report.xml"))


class PinTest(unittest.TestCase):
    def test_read_from_the_pinned_validator(self) -> None:
        self.assertEqual(DATA["validator"]["image"], IMAGE)
        self.assertEqual(DATA["validator"]["image"], schema_names.pinned_image())
        self.assertEqual(DATA["validator"]["configuration_zip_sha256"], schema_names.pinned_configuration_sha256())

    def test_same_pin_as_the_rule_texts(self) -> None:
        self.assertEqual(DATA["validator"]["image"], RULE_TEXTS["validator"]["image"])
        self.assertEqual(
            DATA["validator"]["configuration_zip_sha256"], RULE_TEXTS["validator"]["configuration_zip_sha256"]
        )


class ContentTest(unittest.TestCase):
    def test_lists_are_sorted_unique_and_not_empty(self) -> None:
        for kind in ("types", "elements", "attributes"):
            with self.subTest(kind):
                self.assertTrue(DATA[kind])
                self.assertEqual(DATA[kind], sorted(set(DATA[kind])))

    def test_both_syntaxes_are_read(self) -> None:
        schemas = DATA["validator"]["schemas"]
        self.assertIn("resources/ubl/2.1/xsd/maindoc/UBL-Invoice-2.1.xsd", schemas)
        self.assertIn("resources/ubl/2.1/xsd/maindoc/UBL-CreditNote-2.1.xsd", schemas)
        self.assertIn("resources/cii/16b/xsd/CrossIndustryInvoice_100pD16B.xsd", schemas)
        # UBL and CII names the masking tests rely on.
        self.assertLessEqual({"IssueDate", "ID", "Note", "UUID", "Name", "IssueDateTime"}, set(DATA["elements"]))
        self.assertLessEqual({"TextType", "AmountType", "CurrencyCodeType"}, set(DATA["types"]))
        self.assertIn("currencyID", DATA["attributes"])

    def test_every_schema_name_kosit_quoted_is_listed(self) -> None:
        # Element names KoSIT really quoted in its schema-error messages.
        quoted = re.compile(r"'(?:cac|cbc|ram|rsm|udt|qdt):([A-Za-z_][\w.\-]*)'")
        found: set[str] = set()
        for path in REPORTS:
            found |= set(quoted.findall(path.read_text(encoding="utf-8")))
        self.assertIn("IssueDate", found)  # guards the scan: ubl-german-date-format quotes 'cbc:IssueDate'
        self.assertLessEqual(found, set(DATA["elements"]))


class GeneratorTest(unittest.TestCase):
    def test_pins_are_read_from_the_validator_folder(self) -> None:
        self.assertEqual(schema_names.pinned_image(), IMAGE)

    def test_imports_and_includes_are_followed_inside_the_configuration_only(self) -> None:
        xs = 'xmlns:xs="http://www.w3.org/2001/XMLSchema"'
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "config"
            (config / "xsd").mkdir(parents=True)
            (config / "scenarios.xml").write_text(
                f'<s xmlns="{schema_names.SCENARIOS}"><validateWithXmlSchema><resource>'
                "<location>xsd/main.xsd</location></resource></validateWithXmlSchema>"
                "<validateWithSchematron><resource><location>xsd/rules.xsl</location></resource>"
                "</validateWithSchematron></s>",
                encoding="utf-8",
            )
            (config / "xsd" / "main.xsd").write_text(
                f'<xs:schema {xs}><xs:import namespace="urn:a" schemaLocation="a.xsd"/>'
                '<xs:element name="Root" type="RootType"/><xs:complexType name="RootType">'
                '<xs:attribute name="lang"/></xs:complexType></xs:schema>',
                encoding="utf-8",
            )
            (config / "xsd" / "a.xsd").write_text(
                f'<xs:schema {xs}><xs:include schemaLocation="b.xsd"/><xs:simpleType name="AType"/></xs:schema>',
                encoding="utf-8",
            )
            (config / "xsd" / "b.xsd").write_text(
                f'<xs:schema {xs}><xs:element name="Leaf"/></xs:schema>', encoding="utf-8"
            )
            (config / "xsd" / "unused.xsd").write_text(
                f'<xs:schema {xs}><xs:element name="Unused"/></xs:schema>', encoding="utf-8"
            )
            built = schema_names.build(config)
            self.assertEqual(built["validator"]["schemas"], ["xsd/a.xsd", "xsd/b.xsd", "xsd/main.xsd"])
            self.assertEqual(built["types"], ["AType", "RootType"])
            self.assertEqual(built["elements"], ["Leaf", "Root"])
            self.assertEqual(built["attributes"], ["lang"])

            (config / "xsd" / "b.xsd").write_text(
                f'<xs:schema {xs}><xs:import schemaLocation="../../outside.xsd"/></xs:schema>', encoding="utf-8"
            )
            (Path(tmp) / "outside.xsd").write_text(f"<xs:schema {xs}/>", encoding="utf-8")
            with self.assertRaises(ValueError):
                schema_names.build(config)


@slow
@unittest.skipUnless(docker_available(), "Docker is not available")
class GeneratedFromImageTest(unittest.TestCase):
    def test_committed_file_is_what_the_pinned_image_gives(self) -> None:
        subprocess.run(
            ["docker", "build", "-q", "-t", IMAGE, str(ROOT / "validator")],
            check=True,
            capture_output=True,
            timeout=600,
        )
        with tempfile.TemporaryDirectory() as tmp:
            name = subprocess.run(
                ["docker", "create", IMAGE], check=True, capture_output=True, text=True
            ).stdout.strip()
            try:
                subprocess.run(["docker", "cp", f"{name}:/opt/kosit/config", tmp], check=True, capture_output=True)
            finally:
                subprocess.run(["docker", "rm", name], capture_output=True)
            fresh = schema_names.dumps(schema_names.build(Path(tmp) / "config"))
        self.assertEqual(fresh, DATA_FILE.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
