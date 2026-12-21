"""WSL command construction (the HMMER search failed with ``exec: : not found``)."""

import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from ppigfinder.infrastructure.backends import wsl_bash_command

ROOT = Path(__file__).resolve().parents[1]
ARGV = [
    "hmmsearch", "--domtblout", "/mnt/c/Users/ana maria/tmp/r.domtbl",
    "-E", "10.0", "/mnt/c/a b/profile.hmm", "/mnt/c/it's $HOME/orfs.fasta",
]


class WslCommandTests(unittest.TestCase):

    def test_uses_exec_and_one_command_string(self):
        cmd = wsl_bash_command(ARGV)
        self.assertEqual(cmd[:4], ["wsl", "--exec", "bash", "-lc"])
        self.assertEqual(len(cmd), 5)
        self.assertNotIn("$@", cmd[4])

    def test_quoting_round_trips(self):
        self.assertEqual(shlex.split(wsl_bash_command(ARGV)[4]), ARGV)

    @unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "needs POSIX bash")
    def test_bash_receives_arguments_intact(self):
        with tempfile.TemporaryDirectory() as tmp:
            tool = Path(tmp, "hmmsearch")
            tool.write_text('#!/bin/sh\nfor a in "$@"; do printf "%s\\n" "$a"; done\n')
            tool.chmod(0o755)
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ["PATH"])
            out = subprocess.run(wsl_bash_command(ARGV)[2:], capture_output=True,
                                 text=True, env=env, check=True).stdout
            self.assertEqual(out.splitlines(), ARGV[1:])

    def test_no_default_shell_reparsing_left_in_active_gui(self):
        source = (ROOT / "ppigfinder" / "legacy_v29_14.py").read_text(encoding="utf-8")
        self.assertNotIn("exec \"$@\"", source)
        self.assertNotIn("['wsl', 'bash'", source)


if __name__ == "__main__":
    unittest.main()
