"""Offline regression tests using handcrafted grades, never clinical cases."""
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from metric import calculate_metrics, parse_scores


SCRIPT = Path(__file__).resolve().parents[1] / "metric.py"
FIXTURE = Path(__file__).parent / "fixtures" / "grades.jsonl"


class MetricTests(unittest.TestCase):
    def test_explicit_ranks_survive_reordering(self):
        self.assertEqual(parse_scores("2. Beta: score 2; 1. Alpha: score 0."), [0, 2])

    def test_commentary_cannot_supply_a_grade(self):
        self.assertEqual(parse_scores("Summary: score 2;\n1. Alpha: score 0;"), [0])

    def test_case_and_line_endings(self):
        self.assertEqual(parse_scores("1. Alpha: SCORE 1;\r\n2. Beta: score 2."), [1, 2])

    def test_reject_ambiguous_or_missing_grades(self):
        for value in ("2. Beta: score 2;", "1. A: score 0; 3. B: score 2;",
                      "1. A: score 0; 1. B: score 2;", "0. A: score 2;",
                      "1. A: score 9;", "1. A: score -1;", "1. A: score 1.5;",
                      "1. A: score X;", "1. A: score 2 extra;", "", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_scores(value)

    def test_malformed_entries_cannot_become_shorter_lists(self):
        for entry in ("**2. Beta: score 2;**", "- 2. Beta: score X;",
                      "2 Beta: score 2;", "1. Alpha: score 0 2. Beta: score 2;",
                      "1. : score 0;"):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                parse_scores("1. Alpha: score 0;\n" + entry)

    def test_rank_six_cannot_enter_top_five(self):
        text = ";".join("{}. Disease: score {}".format(i, 2 if i == 6 else 0)
                        for i in range(1, 7))
        metrics = calculate_metrics([{"eval": text}])
        self.assertEqual(metrics["top5"]["counts"], [1, 0, 0])

    def test_fixture_counts_and_totals(self):
        records = [json.loads(line) for line in FIXTURE.read_text().splitlines()]
        report = calculate_metrics(records)
        self.assertEqual(report["n_cases"], 4)
        self.assertEqual(report["top1"]["counts"], [3, 0, 1])
        self.assertEqual(report["top5"]["counts"], [1, 1, 2])
        self.assertEqual(report["top1"]["total_recall"], 0.25)
        self.assertEqual(report["top5"]["total_recall"], 0.75)

    def test_all_zero_bins_are_stable(self):
        self.assertEqual(calculate_metrics([{"eval": "1. None: score 0;"}])
                         ["top1"]["fractions"], [1.0, 0.0, 0.0])

    def test_invalid_case_is_not_dropped(self):
        with self.assertRaisesRegex(ValueError, "record 2"):
            calculate_metrics([{"eval": "1. A: score 2;"}, {"eval": ""}])
        for records in ([], [{}], [None]):
            with self.subTest(records=records), self.assertRaises(ValueError):
                calculate_metrics(records)

    def test_exhaustive_five_rank_recall_invariants(self):
        for scores in itertools.product((0, 1, 2), repeat=5):
            text = ";".join("{}. D: score {}".format(i, s)
                            for i, s in reversed(list(enumerate(scores, 1))))
            result = calculate_metrics([{"eval": text}])
            self.assertEqual(result["top1"]["counts"][scores[0]], 1)
            self.assertEqual(result["top5"]["counts"][max(scores)], 1)
            self.assertLessEqual(result["top1"]["total_recall"], result["top5"]["total_recall"])
            for key in ("top1", "top5"):
                self.assertEqual(sum(result[key]["counts"]), 1)
                self.assertEqual(sum(result[key]["fractions"]), 1.0)

    def test_cli_json(self):
        result = subprocess.run([sys.executable, str(SCRIPT), str(FIXTURE), "--json"],
                                capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["top5"]["total_recall"], 0.75)

    def test_cli_failures_have_line_context_and_no_partial_report(self):
        for content in ('{"eval": "1. A: score 2;"}\n{"eval": "2. B: score 2;"}\n',
                        '{"eval": "1. A: score 2;"}\nnot json\n',
                        '{"eval": "1. A: score 2;"}\n\n'):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "grades.jsonl"
                path.write_text(content)
                result = subprocess.run([sys.executable, str(SCRIPT), str(path), "--json"],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("line 2", result.stderr)
                self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
