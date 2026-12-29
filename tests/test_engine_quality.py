from pathlib import Path
import tempfile
import unittest

from engine_quality import (
    is_partial_recovery, match_unstructured_jumps, parse_lift_summary,
    recovery_message, route_for_version, scan_output,
)


class VersionRoutingTests(unittest.TestCase):
    def test_v14_uses_native_v14_model(self):
        for version in ("14.7", "14.8", "14.9"):
            with self.subTest(version=version):
                route = route_for_version(f"Luraph v{version}")
                self.assertTrue(route["supported"])
                self.assertEqual(route["profile"], "native-v14")

    def test_unverified_v14_version_is_rejected(self):
        route = route_for_version("Luraph v14.6")
        self.assertFalse(route["supported"])
        self.assertIn("verified support range", route["reason"])

    def test_v15_uses_native_v15_model(self):
        for version in ("15", "15.0", "15.1"):
            with self.subTest(version=version):
                route = route_for_version(f"Luraph v{version}")
                self.assertTrue(route["supported"])
                self.assertEqual(route["profile"], "native-v15")

    def test_v152_uses_separate_linux_engine(self):
        route = route_for_version("Luraph v15.2")
        self.assertTrue(route["supported"])
        self.assertEqual(route["profile"], "node-v152")
        self.assertIn("experimental", route["engine"].lower())

    def test_headerless_input_uses_auto_detection(self):
        route = route_for_version("Luraph VM signature (headerless)")
        self.assertIsNone(route["supported"])
        self.assertEqual(route["profile"], "native-auto")


class LiftMetricTests(unittest.TestCase):
    def test_parse_lift_summary(self):
        line = "[*] 16 functions, 10 unlifted blocks, 2 unstructured jumps, 0 new constants"
        self.assertEqual(parse_lift_summary(line), {
            "functions": 16, "unlifted": 10, "fallbacks": 2,
        })

    def test_fallback_metric_matches_final_stats(self):
        rounds = [
            {"functions": 12, "unlifted": 4, "fallbacks": 3},
            {"functions": 16, "unlifted": 2, "fallbacks": 2},
            {"functions": 16, "unlifted": 2, "fallbacks": 1},
        ]
        self.assertEqual(match_unstructured_jumps(rounds, 16, 2), 1)
        self.assertIsNone(match_unstructured_jumps(rounds, 16, 0))

    def test_scan_counts_tokens_split_across_chunks(self):
        content = (
            b'error("devirt: broken")\n'
            b'local function luraph_runtime(...) end\n'
            b'function(...) --[[ closure ]] end\n'
            b'error("Luraph runtime function, not lifted")'
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "partial.lua"
            path.write_bytes(content)
            counts = scan_output(path, chunk_size=7)
        self.assertEqual(counts, {
            "lift_markers": 1, "runtime_stubs": 1, "closure_stubs": 1,
            "runtime_errors": 1,
        })

    def test_unknown_control_flow_metric_fails_closed(self):
        self.assertTrue(is_partial_recovery(
            trace=False, unlifted=0, unstructured_jumps=None,
            counts={"lift_markers": 0, "runtime_stubs": 0, "closure_stubs": 0, "runtime_errors": 0},
            syntax_valid=True,
        ))

    def test_complete_result_requires_every_gate(self):
        counts = {"lift_markers": 0, "runtime_stubs": 0, "closure_stubs": 0, "runtime_errors": 0}
        self.assertFalse(is_partial_recovery(
            trace=False, unlifted=0, unstructured_jumps=0,
            counts=counts, syntax_valid=True,
        ))
        self.assertIn("passed syntax", recovery_message(
            trace=False, unlifted=0, unstructured_jumps=0,
            counts=counts, syntax_valid=True,
        ))


if __name__ == "__main__":
    unittest.main()
