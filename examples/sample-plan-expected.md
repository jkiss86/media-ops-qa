**8 issues: 6 High, 2 Medium, 0 Low** (8 rows, 68 checks)

Biggest dollar item: $17,647.06, Gross total, Row 10: Total

| Severity | Row | Check | Reported | Expected | $ impact | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| High | Row 10: Total | Gross total | $368,999.99 | $386,647.05 | $17,647.06 | Rows add up to $386,647.05. The gap equals row 8, so the sum range may skip it. |
| High | Row 4: HPC_Winter_TikTok_InFeed | Gross-up | $69,000 | $70,588.24 | $1,588.24 | Used net x (1 + 15%). Commission is a share of gross, so use net / (1 - 15%). |
| High | Row 6: HPC_Winter_Pinterest_Pins | Monthly split | $19,000 | $20,000 | $1,000 | The months don't add up to the net. |
| High | Row 7: HPC_Winter_YouTube_Video | Rate | $0.0200 | $0.0500 |  | Should be net / completed views, not all views on a CPCV buy. |
| High | Row 5: HPC_Winter_Snap_Story | UTM source mismatch | https://www.harborpinecoffee.example/winter?utm_source=google&utm_medium=paid_social&ut... | Working, tagged URL |  | utm_source=google on a Snapchat row. |
| High | Row 6: HPC_Winter_Pinterest_Pins | Two ? in URL | https://www.harborpinecoffee.example/winter?ref=pins?utm_source=pinterest&utm_medium=pa... | Working, tagged URL |  | Use ? once, then & between parameters. |
| Medium | Row 5: HPC_Winter_Snap_Story | Flight days | 69 | 70 |  | Count both the first and last day. |
| Medium | Row 3: HPC_Winter_Meta_Retargeting | utm_source casing | Facebook | facebook |  | GA4 is case-sensitive and will split these into two lines. |
