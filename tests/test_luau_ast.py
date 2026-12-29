import os
from pathlib import Path
import subprocess
import tempfile
import unittest

AST = Path(os.environ.get(
    "LUAU_AST_BIN",
    "/opt/luraph/src/bin/linux-x86_64/luau-ast",
))


@unittest.skipUnless(AST.is_file(), "patched Luau AST binary is not installed")
class LuauSyntaxIntegrationTests(unittest.TestCase):
    def parse(self, source: str) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.luau"
            path.write_text(source, encoding="utf-8")
            return subprocess.run(
                [str(AST), str(path)],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )

    def test_valid_luau_passes(self):
        result = self.parse("local value = 42\nprint(value)\n")
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)

    def test_malformed_luau_fails(self):
        result = self.parse("local value =\n")
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
