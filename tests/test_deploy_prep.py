"""Phase E host-independent deployment preparation: Compose, secret checks and launch blockers."""

import importlib.util
import json
import secrets
import sys
import unittest
from pathlib import Path
from typing import Any, cast

try:
    import yaml
    from yaml.nodes import MappingNode, SequenceNode
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


class ComposeLoader(yaml.SafeLoader):
    pass


def construct_override(loader: ComposeLoader, node: MappingNode | SequenceNode) -> Any:
    if isinstance(node, MappingNode):
        return loader.construct_mapping(node)
    return loader.construct_sequence(node)


ComposeLoader.add_constructor("!reset", construct_override)
ComposeLoader.add_constructor("!override", construct_override)
BASE = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
PRODUCTION = yaml.load((ROOT / "infra" / "production.compose.yml").read_text(encoding="utf-8"), Loader=ComposeLoader)
SERVICES: dict[str, Any] = PRODUCTION["services"]
SECRET_SCRIPT = ROOT / "scripts" / "check_production_secrets.py"
spec = importlib.util.spec_from_file_location("check_production_secrets", SECRET_SCRIPT)
assert spec and spec.loader
secret_check: Any = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secret_check)
VALID_PASSWORD = secrets.token_hex(24)


class ProductionComposeTest(unittest.TestCase):
    def test_existing_services_are_used_and_only_web_has_a_published_port(self) -> None:
        self.assertEqual(set(SERVICES), {"postgres", "kosit", "api", "worker", "web"})
        self.assertEqual(SERVICES["api"]["ports"], [])
        self.assertEqual(SERVICES["web"]["ports"], ["127.0.0.1:${NOCAP_WEB_PORT:-3000}:3000"])
        self.assertTrue(BASE["services"]["postgres"]["volumes"])

    def test_web_is_the_only_trusted_proxy_on_a_private_network(self) -> None:
        proxy = PRODUCTION["networks"]["proxy"]
        self.assertTrue(proxy["internal"])
        self.assertEqual(proxy["ipam"]["config"][0]["subnet"], "172.31.0.0/24")
        self.assertEqual(SERVICES["web"]["networks"]["proxy"]["ipv4_address"], "172.31.0.2")
        self.assertEqual(SERVICES["api"]["networks"]["proxy"]["ipv4_address"], "172.31.0.3")
        self.assertEqual(SERVICES["api"]["environment"]["FORWARDED_ALLOW_IPS"], "172.31.0.2")
        self.assertIn("--proxy-headers", (ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8"))

    def test_every_service_has_restart_resource_and_log_limits(self) -> None:
        for name, service in SERVICES.items():
            with self.subTest(service=name):
                self.assertEqual(service["restart"], "unless-stopped")
                self.assertTrue(service.get("mem_limit"))
                self.assertTrue(service.get("cpus"))
                self.assertTrue(service.get("pids_limit"))
                self.assertEqual(service["logging"]["options"]["max-size"], "10m")
                self.assertEqual(service["logging"]["options"]["max-file"], "7")
                effective = service.get("healthcheck") or BASE["services"][name].get("healthcheck")
                self.assertIsNotNone(effective)

    def test_database_password_is_required_in_both_database_consumers(self) -> None:
        required = "${POSTGRES_PASSWORD:?Set a unique production POSTGRES_PASSWORD}"
        self.assertEqual(SERVICES["postgres"]["environment"]["POSTGRES_PASSWORD"], required)
        self.assertIn(required, SERVICES["api"]["environment"]["DATABASE_URL"])
        self.assertIn(required, SERVICES["worker"]["environment"]["DATABASE_URL"])

    def test_secret_check_accepts_a_strong_value_and_rejects_missing_or_placeholders(self) -> None:
        self.assertEqual(secret_check.validate({"POSTGRES_PASSWORD": VALID_PASSWORD}), [])
        for password in ("", "localdevonly", "replace-me-123456789012345678901234"):
            with self.subTest(password=password):
                self.assertTrue(secret_check.validate({"POSTGRES_PASSWORD": password}))
        self.assertTrue(
            secret_check.validate(
                {"POSTGRES_PASSWORD": VALID_PASSWORD, "ANTHROPIC_API_KEY": "replace-me-placeholder-api-key"}
            )
        )

    def test_compose_wrapper_checks_secrets_before_running_docker(self) -> None:
        wrapper = (ROOT / "scripts" / "production-compose.sh").read_text(encoding="utf-8")
        self.assertLess(wrapper.index("check_production_secrets.py"), wrapper.index("docker compose"))
        self.assertIn("infra/production.compose.yml", wrapper)

    def test_ci_validates_the_merged_compose_without_starting_services(self) -> None:
        workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
        scripts = [step.get("run", "") for step in workflow["jobs"]["tests"]["steps"]]
        command = next(script for script in scripts if "production-compose.sh config --quiet" in script)
        self.assertIn("POSTGRES_PASSWORD=", command)
        self.assertNotIn("up ", command)


class LegalLaunchBlockerTest(unittest.TestCase):
    def test_both_legal_pages_keep_todos_and_state_the_launch_blocker(self) -> None:
        pages = (
            ROOT / "frontend" / "src" / "app" / "privacy" / "page.tsx",
            ROOT / "frontend" / "src" / "app" / "imprint" / "page.tsx",
        )
        for page in pages:
            with self.subTest(page=page.name):
                source = page.read_text(encoding="utf-8")
                self.assertIn("<Todo", source)
                self.assertIn('role="alert"', source)
        for locale in ("en", "de"):
            messages = json_file(ROOT / "frontend" / "messages" / f"{locale}.json")
            for page_name in ("privacy", "imprint"):
                self.assertIn(
                    "Pre-launch blocker" if locale == "en" else "Startblocker",
                    messages[page_name]["launchBlocker"],
                )

    def test_runbook_covers_hostless_preparation_and_owner_only_gates(self) -> None:
        text = (ROOT / "docs" / "DEPLOY.md").read_text(encoding="utf-8").lower()
        for item in (
            "eu/eea",
            "dns",
            "tls",
            "backup",
            "restore",
            "rollback",
            "smoke",
            "24 hours",
            "log retention",
            "monitoring",
            "cost",
            "host",
            "domain",
            "legal review",
            "real secrets",
        ):
            with self.subTest(item=item):
                self.assertIn(item, text)


def json_file(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
