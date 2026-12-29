import unittest

from patch_engine import replace_exact


class ReplaceExactTests(unittest.TestCase):
    def test_replaces_one_unique_source_block(self):
        self.assertEqual(
            replace_exact("before\nneedle\nafter\n", "needle", "patched", "fixture"),
            "before\npatched\nafter\n",
        )

    def test_rejects_missing_source_block(self):
        with self.assertRaisesRegex(RuntimeError, "found 0"):
            replace_exact("source", "missing", "patched", "fixture")

    def test_rejects_ambiguous_source_block(self):
        with self.assertRaisesRegex(RuntimeError, "found 2"):
            replace_exact("x x", "x", "y", "fixture")


if __name__ == "__main__":
    unittest.main()
