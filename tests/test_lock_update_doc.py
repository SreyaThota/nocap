"""backend/README.md "Updating Python packages by hand" can be followed word for word.

1. Every `make <target>` it names is a target in the root Makefile.
2. Its Windows lock command is the Makefile's `lock` recipe with `UPGRADE=all` ($up = "--upgrade"): same image digest,
   same pip-tools version, same pip-compile flags, both locks, `$up` in both calls.
3. Its audit, lint and test lines are the ones CI runs (.github/workflows/ci.yml), with Windows paths.
4. Its venv lines are the ones in docs/FIRST_RUN.md "Set up once", and every file it names exists.
5. What it says to check in the diff holds today: every pin has hashes, both locks were made with
   Python 3.12, and a package in both locks has the same version in both.

That `make lock UPGRADE=...` passes the right flags is checked with make in tests/test_makefile.py.
Needs PyYAML (backend/requirements-dev.lock); skipped (not passed) without it. CI fails on any skip
(tests/ci.py).
"""

import re
import unittest
from pathlib import Path

try:
    import yaml  # type: ignore[import-untyped]  # no hints in PyYAML; types-PyYAML not locked
except ImportError as exc:  # pragma: no cover - only without the dev lock
    raise unittest.SkipTest(f"needs the locked dependencies (make venv): {exc}") from exc

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "backend" / "README.md"
TEXT = DOC.read_text(encoding="utf-8")
SECTION = TEXT.split("## Updating Python packages by hand", 1)[1]
MAKEFILE = (ROOT / "Makefile").read_text(encoding="utf-8")
BLOCKS = re.findall(r"^```(?:sh|powershell)\n(.*?)^```", SECTION, re.MULTILINE | re.DOTALL)
LINES = [line for block in BLOCKS for line in block.splitlines()]
LOCK_NAMES = ("requirements.lock", "requirements-dev.lock")
LOCKS = {name: (ROOT / "backend" / name).read_text(encoding="utf-8") for name in LOCK_NAMES}
PIN = re.compile(r"^([a-z0-9][a-z0-9._-]*)==(\S+)", re.MULTILINE)


def variable(name: str) -> str:
    match = re.search(rf"^{name}\s*:=\s*(.*)$", MAKEFILE, re.MULTILINE)
    assert match, name
    return match[1].strip()


def ci_steps() -> list[str]:
    jobs = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))["jobs"]
    return [step["run"] for job in jobs.values() for step in job["steps"] if "run" in step]


def windows(command: str) -> str:
    """A CI command as the page writes it for PowerShell from the repo root."""
    command = re.sub(r"\.venv/bin/(\S+)", lambda m: rf".venv\Scripts\{m[1]}.exe", command)
    return re.sub(r"(backend|tests)/(\S+)", lambda m: rf"{m[1]}\{m[2]}".replace("/", "\\"), command)


def pins(lock: str) -> dict[str, str]:
    return dict(PIN.findall(lock))


class LockUpdateDocTest(unittest.TestCase):
    def test_every_make_target_it_names_exists(self) -> None:
        named = re.findall(r"\bmake (\w[\w-]*)", SECTION)
        self.assertIn("lock", named)
        for target in named:
            with self.subTest(target=target):
                self.assertRegex(MAKEFILE, rf"(?m)^{re.escape(target)}:")
        self.assertIn('make lock UPGRADE=all\nmake lock UPGRADE="', SECTION)

    def test_it_says_plain_make_lock_moves_nothing(self) -> None:
        self.assertIn("**`make lock` alone updates nothing.**", SECTION)
        self.assertIn("this alone updates nothing", MAKEFILE)  # and the Makefile's own comment agrees

    def test_the_windows_command_is_the_make_recipe_with_upgrade_all(self) -> None:
        docker = [line for line in LINES if line.startswith("docker run ")]
        self.assertEqual(len(docker), 1, docker)
        line = docker[0]
        self.assertIn(f" {variable('PYTHON_IMAGE')} ", line)
        self.assertIn(f"pip install -q --root-user-action=ignore {variable('PIP_TOOLS')} && ", line)
        self.assertIn('-v "${PWD}\\backend:/src" -w /src ', line)
        recipe = re.search(r"^lock:\n((?:\t.*\n?)+)", MAKEFILE, re.MULTILINE)
        assert recipe
        compile_flags = variable("COMPILE")
        made = re.findall(r"\$\(COMPILE\) \$\(UPGRADE_ARGS\) (.*?) pyproject\.toml", recipe[1])
        self.assertEqual(made, ["-o requirements.lock", "--extra dev -o requirements-dev.lock"])
        for outputs in made:
            with self.subTest(outputs=outputs):
                self.assertIn(f"{compile_flags} $up {outputs} pyproject.toml", line)
        self.assertEqual(line.count("pip-compile "), 2)
        # $up is set right before the docker line, to --upgrade as written (= UPGRADE=all)
        self.assertEqual(LINES[LINES.index(line) - 1], '$up = "--upgrade"')
        self.assertIn('`$up = "--upgrade-package anthropic --upgrade-package pydantic"`', SECTION)

    def test_the_checks_are_the_ones_ci_runs(self) -> None:
        steps = ci_steps()
        audit = next(s for s in steps if "pip-audit" in s)
        lint = [s.replace(" --output-format github", "") for s in steps if "ruff" in s]
        self.assertEqual(len(lint), 2)
        for command in [audit, *lint]:
            with self.subTest(command=command):
                self.assertIn(windows(command), LINES)
        self.assertTrue(any("tests/ci.py" in s for s in steps))
        self.assertIn(r".venv\Scripts\python.exe tests\ci.py", LINES)
        self.assertTrue(any(s.strip() == "../.venv/bin/mypy" for s in steps))
        self.assertIn(r"from `backend/`: `..\.venv\Scripts\mypy.exe`", SECTION)

    def test_the_venv_is_made_as_in_first_run(self) -> None:
        first_run = (ROOT / "docs" / "FIRST_RUN.md").read_text(encoding="utf-8")
        self.assertIn("## Set up once: the Python environment", first_run)
        self.assertIn("FIRST_RUN.md#set-up-once-the-python-environment", SECTION)
        for line in ("py -3.12 -m venv .venv", r".venv\Scripts\python.exe -m pip install"):
            made = next(x for x in LINES if x.startswith(line))
            with self.subTest(line=line):
                self.assertIn(f"\n{made}\n", first_run)

    def test_every_file_it_names_exists(self) -> None:
        links = [link for link in re.findall(r"\]\(([^)#]+)", TEXT) if "://" not in link]
        named = re.findall(r"`((?:backend|docs|tests)/[\w./-]+)`", TEXT)
        self.assertGreaterEqual(len(links) + len(named), 4)
        for path in [(DOC.parent / link).resolve() for link in links] + [ROOT / name for name in named]:
            with self.subTest(path=path):
                self.assertTrue(path.exists(), path)

    def test_the_commit_is_a_build_deps_commit(self) -> None:
        self.assertRegex(SECTION, r'git commit -m "build\(deps\): ')


class LocksTest(unittest.TestCase):
    """What the page says to check in a lock diff, true for the locks on this branch."""

    def test_every_pin_has_a_hash(self) -> None:
        for name, lock in LOCKS.items():
            with self.subTest(lock=name):
                self.assertGreater(len(pins(lock)), 5)
                for package in pins(lock):
                    entry = re.search(rf"(?m)^{re.escape(package)}==\S+ \\\n\s+--hash=sha256:[0-9a-f]{{64}}", lock)
                    self.assertTrue(entry, package)

    def test_both_locks_were_made_with_python_3_12(self) -> None:
        for name, lock in LOCKS.items():
            with self.subTest(lock=name):
                self.assertIn("autogenerated by pip-compile with Python 3.12\n", lock)

    def test_a_package_in_both_locks_has_the_same_version(self) -> None:
        runtime, dev = (pins(lock) for lock in LOCKS.values())
        self.assertLessEqual(set(runtime), set(dev))  # the dev lock is the runtime lock plus tools
        self.assertEqual({p: dev[p] for p in runtime}, runtime)

    def test_a_version_drift_would_be_caught(self) -> None:
        runtime = pins(LOCKS["requirements.lock"])
        package, version = next(iter(runtime.items()))
        drifted = {**pins(LOCKS["requirements-dev.lock"]), package: version + ".1"}
        self.assertNotEqual({p: drifted[p] for p in runtime}, runtime)


if __name__ == "__main__":
    unittest.main()
