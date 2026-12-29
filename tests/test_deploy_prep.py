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
    def test_only_caddy_has_host_ports_and_only_80_and_443(self) -> None:
        self.assertEqual(set(SERVICES), {"caddy", "postgres", "kosit", "api", "worker", "web"})
        self.assertEqual(SERVICES["caddy"]["ports"], ["80:80", "443:443"])
        self.assertEqual(SERVICES["api"]["ports"], [])
        self.assertEqual(SERVICES["web"]["ports"], [])
        self.assertTrue(BASE["services"]["postgres"]["volumes"])

    def test_caddy_image_is_pinned_and_writes_no_access_log(self) -> None:
        self.assertRegex(SERVICES["caddy"]["image"], r"^caddy:[0-9.]+-alpine@sha256:[0-9a-f]{64}$")
        caddyfile = (ROOT / "infra" / "Caddyfile").read_text(encoding="utf-8")
        sites = [
            (ROOT / "infra" / "caddy" / f"{mode}.caddy").read_text(encoding="utf-8") for mode in ("preview", "public")
        ]
        for text in [caddyfile, *sites]:
            lines = [line.split("#")[0].strip() for line in text.splitlines()]
            self.assertNotIn("log", [line.split(" ")[0] for line in lines if line])
            self.assertNotIn("trusted_proxies", text.split("#")[0])
        self.assertIn("admin off", caddyfile)
        self.assertIn("basic_auth", sites[0])
        self.assertNotIn("basic_auth", sites[1])

    def test_web_is_the_only_trusted_proxy_on_a_private_network(self) -> None:
        proxy = PRODUCTION["networks"]["proxy"]
        self.assertTrue(proxy["internal"])
        self.assertNotIn("internal", PRODUCTION["networks"]["edge"] or {})
        self.assertEqual(set(SERVICES["caddy"]["networks"]), {"edge", "proxy"})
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
        self.assertEqual(secret_check.validate(valid_env()), [])
        for password in ("", "localdevonly", "replace-me-123456789012345678901234"):
            with self.subTest(password=password):
                self.assertTrue(secret_check.validate(valid_env(POSTGRES_PASSWORD=password)))
        self.assertTrue(secret_check.validate(valid_env(ANTHROPIC_API_KEY="replace-me-placeholder-api-key")))

    def test_a_claude_key_needs_a_cap_the_worker_can_count(self) -> None:
        self.assertTrue(secret_check.CLAUDE_CAP_BUILT)
        key = "sk-" + "x" * 40
        self.assertEqual(secret_check.validate(valid_env(ANTHROPIC_API_KEY=key, NOCAP_USD_PER_EUR="1.07")), [])
        refused = [
            {"ANTHROPIC_API_KEY": key},  # no exchange rate
            {"ANTHROPIC_API_KEY": key, "NOCAP_USD_PER_EUR": "1.07", "NOCAP_CLAUDE_CAP_EUR": "50"},
            {"ANTHROPIC_API_KEY": key, "NOCAP_USD_PER_EUR": "1.07", "NOCAP_MODEL": "some-other-model"},
        ]
        for changes in refused:
            with self.subTest(changes=changes):
                self.assertTrue(secret_check.validate(valid_env(**changes)))

    def test_the_priced_models_match_the_price_table(self) -> None:
        sys.path.insert(0, str(ROOT / "backend"))
        from nocap.costs import PRICES

        self.assertEqual(set(secret_check.PRICED_MODELS), set(PRICES))

    def test_preview_mode_needs_a_login_and_a_domain(self) -> None:
        for name in ("NOCAP_DOMAIN", "NOCAP_PREVIEW_USER", "NOCAP_PREVIEW_HASH"):
            with self.subTest(missing=name):
                self.assertTrue(secret_check.validate(valid_env(**{name: ""})))
        # A hash whose $ signs a shell already expanded is shorter and must be refused.
        self.assertTrue(secret_check.validate(valid_env(NOCAP_PREVIEW_HASH="a$14" + "x" * 53)))
        self.assertTrue(secret_check.validate(valid_env(NOCAP_SITE_MODE="open")))

    def test_public_mode_is_refused_while_a_legal_page_has_a_todo(self) -> None:
        errors = secret_check.validate(valid_env(NOCAP_SITE_MODE="public"))
        self.assertEqual(len(errors), 2, errors)
        self.assertTrue(all("TODO" in error for error in errors))
        self.assertEqual(secret_check.unfinished_legal_pages(), list(secret_check.LEGAL_PAGES))

    def test_compose_wrapper_checks_secrets_before_running_docker(self) -> None:
        wrapper = (ROOT / "scripts" / "production-compose.sh").read_text(encoding="utf-8")
        self.assertLess(wrapper.index("check_production_secrets.py"), wrapper.index("docker compose"))
        self.assertIn("infra/production.compose.yml", wrapper)

    def test_ci_validates_the_merged_compose_without_starting_services(self) -> None:
        workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
        scripts = [step.get("run", "") for step in workflow["jobs"]["tests"]["steps"]]
        command = next(script for script in scripts if "production-compose.sh config --quiet" in script)
        self.assertIn("POSTGRES_PASSWORD=", command)
        self.assertIn("NOCAP_DOMAIN=", command)
        self.assertNotIn("up ", command)


class MonitorWorkflowTest(unittest.TestCase):
    path = ROOT / ".github" / "workflows" / "monitor.yml"
    workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=ComposeLoader)
    text = path.read_text(encoding="utf-8")

    def test_daily_or_by_hand_and_inert_without_the_secrets(self) -> None:
        self.assertEqual(set(self.workflow[True]), {"schedule", "workflow_dispatch"})
        self.assertIn("Monitor skipped", self.text)
        steps = self.workflow["jobs"]["health"]["steps"]
        later = [step for step in steps if step.get("if") not in (None, "always()")]
        self.assertTrue(later)
        self.assertTrue(all(step["if"] == "steps.health.outputs.go == 'true'" for step in later))

    def test_runs_the_health_script_and_prunes_only_when_told(self) -> None:
        self.assertIn("sh scripts/server-health.sh", self.text)
        self.assertIn('if [ "$MODE" = apply ]; then apply=--apply; fi', self.text)
        self.assertIn('--protect "$LIVE" --protect "$PREVIOUS"', self.text)

    def test_least_privilege_and_its_own_concurrency_group(self) -> None:
        self.assertEqual(self.workflow["permissions"], {})
        self.assertEqual(self.workflow["jobs"]["health"]["permissions"], {"packages": "write"})
        self.assertEqual(self.workflow["concurrency"]["group"], "monitor")
        self.assertIn("StrictHostKeyChecking=yes", self.text)
        self.assertNotIn("AWS_", self.text)


class DeployWorkflowTest(unittest.TestCase):
    workflow = yaml.load(
        (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8"), Loader=ComposeLoader
    )
    text = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")

    def test_runs_only_after_ci_passed_on_a_push_to_main_or_by_hand(self) -> None:
        triggers = self.workflow[True]  # PyYAML reads the key `on` as True
        self.assertEqual(set(triggers), {"workflow_run", "workflow_dispatch"})
        self.assertEqual(triggers["workflow_run"]["workflows"], ["ci"])
        self.assertEqual(triggers["workflow_run"]["branches"], ["main"])
        condition = self.workflow["jobs"]["ready"]["if"]
        self.assertIn("conclusion == 'success'", condition)
        self.assertIn("event == 'push'", condition)
        self.assertIn("merge-base --is-ancestor", self.text)

    def test_does_nothing_until_the_three_secrets_exist(self) -> None:
        jobs = self.workflow["jobs"]
        self.assertEqual(jobs["images"]["if"], "needs.ready.outputs.go == 'true'")
        self.assertEqual(jobs["deploy"]["needs"], ["ready", "images"])
        for name in ("DEPLOY_HOST", "DEPLOY_SSH_KEY", "DEPLOY_KNOWN_HOSTS"):
            self.assertIn(f"secrets.{name}", self.text)
        self.assertIn("Deploy skipped", self.text)

    def test_least_privilege_and_no_aws_keys(self) -> None:
        self.assertEqual(self.workflow["permissions"], {})
        self.assertEqual(self.workflow["jobs"]["images"]["permissions"]["packages"], "write")
        self.assertEqual(self.workflow["jobs"]["deploy"]["permissions"], {"packages": "read"})
        self.assertNotIn("AWS_", self.text)
        self.assertIn("StrictHostKeyChecking=yes", self.text)
        self.assertFalse(self.workflow["concurrency"]["cancel-in-progress"])

    def test_deploy_script_rolls_back_to_the_live_commit(self) -> None:
        script = (ROOT / "scripts" / "deploy.sh").read_text(encoding="utf-8")
        self.assertIn("previous=$(cat .deployed", script)
        self.assertIn('start "$previous"', script)
        self.assertIn("scripts/smoke.sh", script)
        body = script[script.index("start() {") : script.index("\n}\n", script.index("start() {"))]
        steps = [
            line
            for line in body.splitlines()
            if line.strip().startswith(("compose ", "git checkout", "sh scripts/smoke"))
        ]
        self.assertTrue(steps)
        for line in steps:
            self.assertTrue(line.rstrip().endswith("|| return 1"), line)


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


def valid_env(**changes: str) -> dict[str, str]:
    env = {
        "POSTGRES_PASSWORD": VALID_PASSWORD,
        "NOCAP_DOMAIN": "nocap.example",
        "NOCAP_PREVIEW_USER": "preview",
        "NOCAP_PREVIEW_HASH": "$2a$14$" + "A" * 53,
    }
    env.update(changes)
    return env


def json_file(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
