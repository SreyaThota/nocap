"""docker-compose.yml, the backend image and the smoke script say the same things as the code.

Read as text, no Docker: `docker compose up` + scripts/smoke.sh is the real test (the CI smoke job).
"""

import re
import sys
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import yaml  # noqa: E402

from nocap.kosit import IMAGE  # noqa: E402

COMPOSE: dict[str, Any] = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES: dict[str, Any] = COMPOSE["services"]
DOCKERFILE = (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
WEB_DOCKERFILE = (ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
PINNED = r"[\w./-]+:[\w.-]+@sha256:[0-9a-f]{64}"


class ComposeTest(unittest.TestCase):
    def test_the_five_services(self) -> None:
        self.assertEqual(set(SERVICES), {"postgres", "kosit", "api", "worker", "web"})

    def test_images_from_outside_are_pinned_by_digest(self) -> None:
        self.assertRegex(SERVICES["postgres"]["image"], f"^{PINNED}$")
        froms = [line for line in (DOCKERFILE + WEB_DOCKERFILE).splitlines() if line.startswith("FROM ")]
        self.assertEqual(len(froms), 4)
        for line in froms:
            self.assertRegex(line, f"^FROM {PINNED}( AS \\w+)?$")

    def test_kosit_is_the_image_the_command_line_uses_run_as_a_locked_down_service(self) -> None:
        kosit = SERVICES["kosit"]
        self.assertEqual(kosit["image"], IMAGE)
        self.assertTrue(kosit["read_only"])
        self.assertEqual(kosit["cap_drop"], ["ALL"])
        self.assertIn("/in:size=16m,uid=10001,mode=0700", kosit["tmpfs"])

    def test_only_the_web_app_and_the_api_are_reachable_and_only_from_this_machine_by_default(self) -> None:
        self.assertEqual({name for name, s in SERVICES.items() if "ports" in s}, {"api", "web"})
        self.assertEqual(SERVICES["api"]["ports"], ["127.0.0.1:${NOCAP_PORT:-8000}:8000"])
        self.assertEqual(SERVICES["web"]["ports"], ["${NOCAP_WEB_BIND:-127.0.0.1}:${NOCAP_WEB_PORT:-3000}:3000"])
        self.assertTrue(COMPOSE["networks"]["internal"]["internal"])
        for name in ("postgres", "kosit"):  # no way out
            self.assertEqual(SERVICES[name]["networks"], ["internal"])

    def test_api_and_worker_share_the_files_the_database_and_the_retention(self) -> None:
        api, worker = SERVICES["api"], SERVICES["worker"]
        self.assertEqual(api["volumes"], ["uploads:/data/uploads"])
        self.assertEqual(worker["volumes"], ["uploads:/data/uploads", "cache:/data/cache"])
        self.assertIn("NOCAP_EXPLANATION_CACHE=/data/cache/", DOCKERFILE)
        for key in ("DATABASE_URL", "NOCAP_RETENTION_HOURS"):
            self.assertEqual(api["environment"][key], worker["environment"][key])
        self.assertEqual(worker["environment"]["KOSIT_VALIDATOR_URL"], "http://kosit:8080")
        self.assertIn("http://127.0.0.1:8080/health", kosit_healthcheck())

    def test_the_web_app_is_locked_down_and_reaches_neither_the_database_nor_kosit(self) -> None:
        web = SERVICES["web"]
        self.assertEqual((web["read_only"], web["cap_drop"], web["networks"]), (True, ["ALL"], ["outside"]))
        self.assertNotIn("environment", web)  # no secret, no database address
        self.assertIn("\nUSER node\n", WEB_DOCKERFILE)

    def test_only_the_worker_gets_the_claude_key(self) -> None:
        holders = {name for name, s in SERVICES.items() if "ANTHROPIC_API_KEY" in s.get("environment", {})}
        self.assertEqual(holders, {"worker"})


def kosit_healthcheck() -> list[str]:
    test: list[str] = SERVICES["kosit"]["healthcheck"]["test"]
    return test


class BackendImageTest(unittest.TestCase):
    def test_everything_it_copies_is_let_through_by_dockerignore(self) -> None:
        ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        allowed = {line[1:] for line in ignore if line.startswith("!")}
        self.assertIn("*", ignore)  # nothing else is sent
        copies = re.findall(r"^COPY (?!--from)(.+) \S+$", DOCKERFILE, re.MULTILINE)
        sources = {source for line in copies for source in line.split()}
        self.assertEqual(sources, allowed)
        for source in sources:
            self.assertTrue((ROOT / source).exists(), source)

    def test_runs_as_its_own_user(self) -> None:
        self.assertIn("\nUSER nocap\n", DOCKERFILE)


class SmokeScriptTest(unittest.TestCase):
    def test_uploads_files_that_are_there_and_expects_one_accept_and_one_reject(self) -> None:
        script = (ROOT / "scripts" / "smoke.sh").read_text(encoding="utf-8")
        checks = re.findall(r"^check (\S+) (accept|reject) ", script, re.MULTILINE)
        self.assertEqual([expected for _, expected in checks], ["accept", "reject"])
        for path, _ in checks:
            self.assertTrue((ROOT / path).is_file(), path)


if __name__ == "__main__":
    unittest.main()
