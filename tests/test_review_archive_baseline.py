import unittest

import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "baseline", Path(__file__).resolve().parents[1] / "scripts/review_archive_baseline.py")
baseline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(baseline)
CASES, MODELS, summarize = baseline.CASES, baseline.MODELS, baseline.summarize


def fixture():
    return {"cases": [
        {"model": model, "case_id": case, "returncode": 0,
         "opened_sources": [{"excerpt": "private passage"}]}
        for model in MODELS for case in CASES
    ]}


class BaselineTests(unittest.TestCase):
    def test_retrieval_never_awards_credit(self):
        result = summarize(fixture())
        self.assertTrue(result["valid_attempt_matrix"])
        for model in result["models"].values():
            self.assertEqual(len(model["unreviewed"]), 50)
            self.assertEqual(sum(model["review_verdicts"].values()), 0)
        self.assertNotIn("private passage", str(result))

    def test_missing_duplicate_and_failure(self):
        data = fixture()
        data["cases"].pop()
        data["cases"].append(data["cases"][0].copy())
        data["cases"][1].update(returncode=-1, opened_sources=[])
        result = summarize(data)
        self.assertFalse(result["valid_attempt_matrix"])
        first = result["models"][MODELS[0]]
        self.assertEqual(first["duplicates"], ["Q01"])
        self.assertEqual(first["missing_evidence"], ["Q02"])
        self.assertEqual(first["nonzero_or_missing_returncode"], ["Q02"])
        self.assertEqual(result["models"][MODELS[2]]["missing"], ["Q50"])

    def test_review_verdicts_are_explicit(self):
        review = {"model": MODELS[0], "case_id": "Q01", "verdict": "fail"}
        result = summarize(fixture(), [review])
        self.assertEqual(result["models"][MODELS[0]]["review_verdicts"]["fail"], 1)
        with self.assertRaises(ValueError):
            summarize(fixture(), [review, review])

    def test_unknown_data_is_not_echoed(self):
        data = fixture()
        data["cases"].append({"model": "private text", "case_id": "private text"})
        result = summarize(data)
        self.assertEqual(result["invalid_records"], 1)
        self.assertNotIn("private text", str(result))


if __name__ == "__main__":
    unittest.main()
