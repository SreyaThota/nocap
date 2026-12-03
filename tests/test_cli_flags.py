"""Checks that the Phase 0 command line runs KoSIT with the same hardening flags as the app.

validator/Makefile and validator/validate.ps1 write the docker command as shell text, so they
can't call nocap.kosit._docker_run. This test reads the flags from that function's source and
checks both scripts carry each one, so a flag added or changed in kosit.py can't silently skip
the command line people use to try the validator. Stdlib only, no make or Docker needed.
"""

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KOSIT = ROOT / "backend" / "nocap" / "kosit.py"
SCRIPTS = (ROOT / "validator" / "Makefile", ROOT / "validator" / "validate.ps1")
# A line continuation: backslash (make) or backtick (PowerShell) at the end of a line.
CONTINUATION = re.compile(r"[\\`][ \t]*\r?\n")


def kosit_flags() -> list[str]:
    """The options between `docker run` and the first mount in _docker_run, each with its value.

    E.g. ["--rm", "--network none", "--read-only", ...]. An option and its value are one entry,
    so "--tmpfs /tmp" can't be satisfied by a "--tmpfs" with another value.
    """
    tree = ast.parse(KOSIT.read_text(encoding="utf-8"))
    func = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_docker_run")
    for node in ast.walk(func):
        if not isinstance(node, ast.List):
            continue
        words = [e.value if isinstance(e, ast.Constant) else None for e in node.elts]
        if words[:2] != ["docker", "run"]:
            continue
        options = words[2 : words.index("-v")]
        flags: list[str] = []
        for word in options:
            assert isinstance(word, str), "a docker run option in _docker_run is not a literal string"
            if word.startswith("--"):
                flags.append(word)
            else:
                flags[-1] += f" {word}"
        return flags
    raise AssertionError("no docker run list found in _docker_run")


def docker_run_command(script: Path) -> str:
    """The script's `docker run ...` command as one line, single spaces between words."""
    text = CONTINUATION.sub(" ", script.read_text(encoding="utf-8"))
    commands = [line for line in text.splitlines() if line.strip().startswith("docker run ")]
    assert len(commands) == 1, f"{script.name}: expected one docker run command, found {len(commands)}"
    return " ".join(commands[0].split())


class CliFlagsTest(unittest.TestCase):
    def test_kosit_flags_are_found(self) -> None:
        # Guards the test below: it would pass on any script if no flags were read from kosit.py.
        flags = kosit_flags()
        self.assertIn("--network none", flags)
        self.assertIn("--read-only", flags)
        tmpfs = [f for f in flags if f.startswith("--tmpfs ")]
        self.assertEqual(tmpfs, ["--tmpfs /tmp", "--tmpfs /jansi:exec,size=4m"])

    def test_scripts_use_every_kosit_flag(self) -> None:
        for script in SCRIPTS:
            command = f"{docker_run_command(script)} "
            for flag in kosit_flags():
                with self.subTest(script=script.name, flag=flag):
                    self.assertIn(f" {flag} ", command)


if __name__ == "__main__":
    unittest.main()
