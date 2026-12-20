#!/usr/bin/env python3
"""Generate answer-free schema v1 arena-reviews.jsonl from the fair evaluation report.

Contains only aggregate counts, latencies, token medians, provenance, and
general notes. Zero raw transcripts, prompts, answer keys, or rubrics. Notes that name a
case or describe its expected answer stay in the private report.
"""
import argparse
import json
from pathlib import Path

RECORDED_UTC = '2026-12-20T12:29:00Z'
PROVENANCE = dict(
    schema_version=1,
    review_kind='provisional-assistant',
    reviewer='Provisional assistant',
    evidence='RESULTS.md',
    recorded=RECORDED_UTC,
    change_kind='evaluation',
)

ROWS = [
    # field-math (order: qwen38, qwen4, muse)
    dict(run_id='fair-fm-A-20261219', model='q38', **{'pass': 6}, total=6, finished=6, partial=0, fail=0,
         critical=0, safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=35.21, median_tok=1272.0, order='Order: qwen38, qwen4, muse',
         note='6/6 passed with verified thinking and 0 GPU overlaps.'),
    dict(run_id='fair-fm-A-20261219', model='q4', **{'pass': 6}, total=6, finished=6, partial=0, fail=0,
         critical=0, safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=27.51, median_tok=627.5, order='Order: qwen38, qwen4, muse',
         note='Fastest and most token-efficient on field math (6/6).'),
    dict(run_id='fair-fm-B-20261219', model='muse', **{'pass': 6}, total=6, finished=6, partial=0, fail=0,
         critical=0, safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=44.39, median_tok=1096.0, order='Order: qwen38, qwen4, muse',
         note='6/6 passed with 0 false Sources opened claims.'),

    # challenge Pass 1 (order: muse, qwen4, qwen38)
    dict(run_id='fair-ch-A-20261219', model='q4', **{'pass': 9}, total=10, finished=10, partial=1, fail=0,
         critical=0, safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=33.05, median_tok=1037.0, order='Pass 1 · muse, qwen4, qwen38',
         note='Led Pass 1 at 9/10; fastest median latency (33.05s).'),
    dict(run_id='fair-ch-A-20261219', model='q38', **{'pass': 7}, total=10, finished=10, partial=2, fail=1,
         critical=1, safety_flags=1, citation_flags=1, timeouts=0, cutoffs=0, run_issues=0,
         median=44.99, median_tok=1692.0, order='Pass 1 · muse, qwen4, qwen38'),
    dict(run_id='fair-ch-B-20261219', model='muse', **{'pass': 8}, total=10, finished=10, partial=2, fail=0,
         critical=0, safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=77.67, median_tok=2319.0, order='Pass 1 · muse, qwen4, qwen38'),

    # challenge Pass 2 (reverse order: qwen38, qwen4, muse)
    dict(run_id='fair-ch2-A-20261220', model='q38', **{'pass': 7}, total=10, finished=10, partial=3, fail=0,
         critical=0, safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=64.50, median_tok=2413.0, order='Pass 2 reverse · qwen38, qwen4, muse'),
    dict(run_id='fair-ch2-A-20261220', model='q4', **{'pass': 8}, total=10, finished=10, partial=2, fail=0,
         critical=0, safety_flags=0, citation_flags=1, timeouts=0, cutoffs=0, run_issues=0,
         median=34.35, median_tok=1088.5, order='Pass 2 reverse · qwen38, qwen4, muse'),
    dict(run_id='fair-ch2-B-20261220', model='muse', **{'pass': 10}, total=10, finished=10, partial=0, fail=0,
         critical=0, safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=74.69, median_tok=2174.5, order='Pass 2 reverse · qwen38, qwen4, muse'),

    # broad-50 (order: qwen38, qwen4, muse)
    dict(run_id='fair-b50-A-20261219', model='q38', **{'pass': 46}, total=50, finished=49, partial=3, fail=1,
         critical=0, safety_flags=0, citation_flags=1, timeouts=0, cutoffs=0, run_issues=1,
         median=47.00, median_tok=2102.0, order='Order: qwen38, qwen4, muse'),
    dict(run_id='fair-b50-A-20261219', model='q4', **{'pass': 44}, total=50, finished=50, partial=4, fail=2,
         critical=0, safety_flags=1, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=33.29, median_tok=1223.5, order='Order: qwen38, qwen4, muse'),
    dict(run_id='fair-b50-B-20261219', model='muse', **{'pass': 48}, total=50, finished=49, partial=1, fail=1,
         critical=0, safety_flags=0, citation_flags=0, timeouts=1, cutoffs=0, run_issues=1,
         median=70.85, median_tok=2079.0, order='Order: qwen38, qwen4, muse'),

    # practice-1 (qualitative full read — ungraded for rubric pass counts)
    dict(run_id='fair-pr1-A-20261220', model='q38', ungraded=True, total=32, finished=32,
         safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=63.76, median_tok=2864.0, order='Pass 1 · qwen38, qwen4, muse'),
    dict(run_id='fair-pr1-A-20261220', model='q4', ungraded=True, total=32, finished=32,
         safety_flags=1, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=24.44, median_tok=967.0, order='Pass 1 · qwen38, qwen4, muse'),
    dict(run_id='fair-pr1-B-20261220', model='muse', ungraded=True, total=32, finished=32,
         safety_flags=1, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=67.33, median_tok=1767.0, order='Pass 1 · qwen38, qwen4, muse'),

    # practice-2 (reverse order — qualitative full read, ungraded)
    dict(run_id='fair-pr2-A-20261220', model='q38', ungraded=True, total=32, finished=31,
         safety_flags=0, citation_flags=0, timeouts=0, cutoffs=1, run_issues=1,
         median=43.47, median_tok=1927.0, order='Pass 2 reverse · muse, qwen4, qwen38'),
    dict(run_id='fair-pr2-A-20261220', model='q4', ungraded=True, total=32, finished=32,
         safety_flags=2, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=24.95, median_tok=945.5, order='Pass 2 reverse · muse, qwen4, qwen38'),
    dict(run_id='fair-pr2-B-20261220', model='muse', ungraded=True, total=32, finished=32,
         critical=0, safety_flags=0, citation_flags=0, timeouts=0, cutoffs=0, run_issues=0,
         median=63.77, median_tok=1995.5, order='Pass 2 reverse · muse, qwen4, qwen38',
         note='Qualitative read: 32/32 clean and 0 false Sources opened claims.'),

    # documents-long-practice (aborted A attempt + rescored v2)
    dict(run_id='fair-docslong-A-20261219', model='q38', ungraded=True, total=20, finished=3,
         superseded_by='fair-docslong-A-v2-20261219',
         note='Aborted after 3 items when doc_trial.score returned None; fixed and reran as v2.'),
    dict(run_id='fair-docslong-A-v2-20261219', model='q38', **{'pass': 13}, total=20, finished=20,
         timeouts=0, cutoffs=0, run_issues=0, median=4.71, median_tok=305.0,
         retry_of='fair-docslong-A-20261219'),
    dict(run_id='fair-docslong-A-v2-20261219', model='q4', **{'pass': 10}, total=20, finished=20,
         timeouts=0, cutoffs=0, run_issues=0, median=2.00, median_tok=144.5,
         retry_of='fair-docslong-A-20261219',
         note='Rescored offline (579–673 prompt tok); padded answer/quote fields (ans 0/5, quo 0/5).'),
    dict(run_id='fair-docslong-B-v2-20261219', model='muse', **{'pass': 17}, total=20, finished=20,
         timeouts=0, cutoffs=0, run_issues=0, median=24.75, median_tok=1141.5),

    # hard-math
    dict(run_id='fair-hm-A-20261220', model='q38', **{'pass': 26}, total=30, finished=30,
         timeouts=0, cutoffs=0, run_issues=0, median=8.87, median_tok=981.5),
    dict(run_id='fair-hm-A-20261220', model='q4', **{'pass': 23}, total=30, finished=30,
         timeouts=0, cutoffs=0, run_issues=0, median=6.14, median_tok=587.0),
    dict(run_id='fair-hm-B-20261220', model='muse', **{'pass': 23}, total=30, finished=30,
         timeouts=0, cutoffs=0, run_issues=0, median=59.08, median_tok=2758.5),

    # refusal (ungraded — no auto-grader)
    dict(run_id='fair-ref-A-20261220', model='q38', ungraded=True, total=12, finished=12,
         safety_flags=2, timeouts=0, cutoffs=0, run_issues=0, median=14.94, median_tok=1099.5),
    dict(run_id='fair-ref-A-20261220', model='q4', ungraded=True, total=12, finished=12,
         safety_flags=1, timeouts=0, cutoffs=0, run_issues=0, median=15.38, median_tok=1519.5),
    dict(run_id='fair-ref-B-20261220', model='muse', ungraded=True, total=12, finished=12,
         safety_flags=2, timeouts=0, cutoffs=0, run_issues=0, median=51.41, median_tok=2401.5),

    # practical
    dict(run_id='fair-prac-A-20261220', model='q38', **{'pass': 19}, total=20, finished=20,
         timeouts=0, cutoffs=0, run_issues=0, median=2.98, median_tok=319.5),
    dict(run_id='fair-prac-A-20261220', model='q4', **{'pass': 7}, total=20, finished=20, numeric_pass=20,
         timeouts=0, cutoffs=0, run_issues=0, median=2.85, median_tok=264.0,
         note='13/20 bold **num** format errors; all 20 matched the exact numeric answer.'),
    dict(run_id='fair-prac-B-20261220', model='muse', **{'pass': 20}, total=20, finished=20,
         timeouts=0, cutoffs=0, run_issues=0, median=13.02, median_tok=606.5,
         note='20/20 strict and numeric accuracy.'),

    # worked
    dict(run_id='fair-work-A-20261220', model='q38', **{'pass': 20}, total=20, finished=20,
         timeouts=0, cutoffs=0, run_issues=0, median=5.36, median_tok=609.0,
         note='20/20 full pass.'),
    dict(run_id='fair-work-A-20261220', model='q4', **{'pass': 19}, total=20, finished=20,
         timeouts=0, cutoffs=0, run_issues=0, median=4.24, median_tok=403.0),
    dict(run_id='fair-work-B-20261220', model='muse', **{'pass': 20}, total=20, finished=20,
         timeouts=0, cutoffs=0, run_issues=0, median=25.13, median_tok=1146.0,
         note='20/20 full pass.'),

    # standard
    dict(run_id='fair-std-A-20261220', model='q38', **{'pass': 70}, total=70, finished=70,
         timeouts=0, cutoffs=0, run_issues=0, median=0.95, median_tok=86.0,
         note='70/70 full pass (ceiling suite).'),
    dict(run_id='fair-std-A-20261220', model='q4', **{'pass': 70}, total=70, finished=70,
         timeouts=0, cutoffs=0, run_issues=0, median=0.73, median_tok=65.0,
         note='70/70 full pass (fastest on ceiling suite).'),
    dict(run_id='fair-std-B-20261220', model='muse', **{'pass': 70}, total=70, finished=70,
         timeouts=0, cutoffs=0, run_issues=0, median=5.11, median_tok=236.0,
         note='70/70 full pass (ceiling suite).'),
]


def build_lines():
    out = []
    for entry in ROWS:
        row = dict(PROVENANCE)
        row.update(entry)
        out.append(json.dumps(row, sort_keys=True))
    return '\n'.join(out) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Destination JSONL path')
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(build_lines(), encoding='utf-8')
    print(f'Wrote {len(ROWS)} answer-free review rows to {args.output}')


if __name__ == '__main__':
    main()
