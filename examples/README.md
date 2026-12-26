# Sample files

Harbor Pine Coffee is made up. So are the numbers.

Both files have planted errors, plus rows that look wrong but aren't. A good QA catches the first group and leaves the second alone.

## sample-plan.csv: a plan about to go to a client

```bash
python3 scripts/qa_check.py examples/sample-plan.csv
```

| Row | Planted error |
| --- | --- |
| 3 | `utm_source=Facebook`, while the other Meta row uses `facebook` |
| 4 | TikTok gross-up used net x 1.15. Commission is a share of gross. $1,588.24 short. |
| 5 | Flight days leave out the last day |
| 5 | Snapchat row tagged `utm_source=google` |
| 6 | Pinterest months add up to $19,000, not $20,000 |
| 6 | Two `?` in the URL |
| 7 | CPCV worked out on all views. It says $0.02. It's $0.05. |
| 10 | Gross total skips the $17,647.06 Reddit takeover |

**Leave alone:** `{{ad.name}}` and `__CID_NAME__` macros, the flat fee takeover, and the $0 added value row.

## sample-tracker.csv: mid-flight, spend through February 14, 2026

```bash
python3 scripts/qa_check.py examples/sample-tracker.csv --as-of 2026-02-14
```

| Row | Planted error |
| --- | --- |
| 4 | TikTok is at 132% of plan and heading for $19,418 over budget |
| 4 | CTR of 9.00% is a decimal slip. It's 0.90%. |
| 5 | Snapchat is at 65% of plan |
| 5 | ROAS of 1.95 should be 1.50 |
| 6 | CPA of $26.50 should be $62.50 (swapped digits) |
| 8 | Blended CPM averages the row rates |

**Leave alone:** Retargeting has more purchases than clicks because view-through is counted (noted as Low, to confirm). Total reach is below the sum of the rows because it's deduplicated. Reddit spends nearly everything in February because the plan says to.

Full output: [plan](sample-plan-expected.md), [tracker](sample-tracker-expected.md).
