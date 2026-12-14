"""Aggregate numbered GPT diagnosis grades without changing their score meanings."""

import argparse
import json
import re
from collections.abc import Mapping


_GRADE = re.compile(r"(\d+)\.\s*(.+):\s*score\s+([+-]?\d+)\.?", re.IGNORECASE)
_NUMBERED = re.compile(r"\d+\b")
_SCORE_MARKER = re.compile(r":\s*score\b", re.IGNORECASE)


def parse_scores(evaluation):
    """Return scores in rank order; reject ambiguous or incomplete grade lists.

    Entries follow the grader's ``1. Disease name: score X;`` format, separated
    by newlines or semicolons. Unnumbered commentary is ignored. Ranks must be
    unique and contiguous from 1; a shorter complete list is allowed.
    """
    if not isinstance(evaluation, str):
        raise ValueError("eval must be a string")
    grades = {}
    for entry in re.split(r"[;\n]", evaluation):
        entry = entry.strip()
        if not entry:
            continue
        # Markdown/bullet wrappers and missing punctuation must not disguise
        # a malformed numbered grade as ignorable commentary.
        numbered = _NUMBERED.match(entry.lstrip(" *#>`+-"))
        if numbered and len(_SCORE_MARKER.findall(entry)) > 1:
            raise ValueError("multiple grades in one entry; separate grades with semicolons or newlines")
        match = _GRADE.fullmatch(entry)
        if match is None:
            if numbered:
                raise ValueError("malformed numbered grade; expected '1. Disease: score X;'")
            continue
        if not match[2].strip():
            raise ValueError("diagnosis name must not be empty")
        rank, score = int(match[1]), int(match[3])
        if rank < 1:
            raise ValueError("ranks must start at 1")
        if score not in (0, 1, 2):
            raise ValueError("score at rank {} must be 0, 1 or 2".format(rank))
        if rank in grades:
            raise ValueError("duplicate rank {}".format(rank))
        grades[rank] = score
    if not grades:
        raise ValueError("no numbered diagnosis grades found")
    ranks = sorted(grades)
    if ranks != list(range(1, len(ranks) + 1)):
        raise ValueError("ranks must be contiguous from 1; missing diagnosis grades")
    return [grades[rank] for rank in ranks]


def calculate_metrics(records):
    """Return case-level Top-1/Top-5 category distributions and total recall.

    Every input record contributes once. Invalid records stop calculation;
    they are never silently excluded or converted to score-zero cases.
    """
    counts = {"top1": [0, 0, 0], "top5": [0, 0, 0]}
    n_cases = 0
    for n_cases, record in enumerate(records, 1):
        try:
            if not isinstance(record, Mapping) or "eval" not in record:
                raise ValueError("record must be an object containing eval")
            scores = parse_scores(record["eval"])
        except ValueError as error:
            raise ValueError("record {}: {}".format(n_cases, error)) from error
        counts["top1"][scores[0]] += 1
        counts["top5"][max(scores[:5])] += 1
    if n_cases == 0:
        raise ValueError("input contains no cases")
    result = {"n_cases": n_cases}
    for name, bins in counts.items():
        result[name] = {
            "counts": bins,
            "fractions": [count / n_cases for count in bins],
            "total_recall": (bins[1] + bins[2]) / n_cases,
        }
    return result


def read_records(path):
    """Read JSONL with actionable physical line numbers on invalid input."""
    with open(path, encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                raise ValueError("line {}: blank JSONL record".format(line_number))
            try:
                record = json.loads(line)
                if not isinstance(record, Mapping) or "eval" not in record:
                    raise ValueError("record must be an object containing eval")
                parse_scores(record["eval"])
            except ValueError as error:
                raise ValueError("line {}: {}".format(line_number, error)) from error
            yield record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="JSONL file containing numbered grades in eval")
    parser.add_argument("--json", action="store_true", help="emit a JSON metrics report")
    args = parser.parse_args()
    try:
        metrics = calculate_metrics(read_records(args.input))
    except (OSError, ValueError) as error:
        parser.exit(2, "error: {}\n".format(error))
    if args.json:
        print(json.dumps(metrics, indent=2))
    else:
        print(metrics["n_cases"])
        for key, label in (("top1", "Top 1"), ("top5", "Top 5")):
            print(label + " (score 0, 1, 2):")
            print(metrics[key]["fractions"])
            print("Total recall (score 1 + 2):", metrics[key]["total_recall"])


if __name__ == "__main__":
    main()
