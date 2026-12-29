import unittest

from sample_regression import find_unresolved_markers


class SampleRegressionMarkerTests(unittest.TestCase):
    def test_complete_looking_source_has_no_known_markers(self):
        source = "local function f(x) return x + 1 end\nreturn f(2)\n"
        self.assertEqual(find_unresolved_markers(source), [])

    def test_devirtualizer_error_is_detected(self):
        self.assertIn(
            "devirtualizer error",
            find_unresolved_markers('error("devirt: unstructured block")'),
        )

    def test_closure_and_runtime_stubs_are_detected(self):
        source = "local f = function(...) --[[ closure ]] end\nlocal function luraph_runtime2() end"
        markers = find_unresolved_markers(source)
        self.assertIn("closure placeholder", markers)
        self.assertIn("runtime stub", markers)

    def test_unstructured_control_flow_is_detected(self):
        self.assertIn(
            "unstructured control flow",
            find_unresolved_markers("-- error: unstructured jump to block_3"),
        )


if __name__ == "__main__":
    unittest.main()
