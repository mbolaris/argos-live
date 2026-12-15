import importlib.util
import json
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location("parity", Path(__file__).resolve().parents[1] / "scripts/check_practice_parity.py")
parity = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(parity)


class ParityTests(unittest.TestCase):
    def test_matching_and_differences(self):
        def row(run, score=1):
            return json.dumps(dict(model="m", run_id=run, suite="s", score=score))
        result = parity.compare([row("1"), row("2"), row("3"), row("3", 2), "bad"],
                                [row("1"), row("2", 2), row("4")])
        self.assertEqual(result["left"], dict(identities=3, duplicates=1, conflicts=1, invalid=1))
        self.assertEqual([result[k] for k in ("left_only", "right_only", "matching", "conflicting")], [1, 1, 1, 1])

    def test_invalid_and_identical_duplicates(self):
        row = '{"model":"m","run_id":"r","suite":"s"}'
        rows, stats = parity.read_ledger([row, row, "null", "[]", "{}"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(stats, dict(duplicates=1, conflicts=0, invalid=3))


if __name__ == "__main__":
    unittest.main()
