# Changelog

## 1.1.1

**Fixed**
- Pacing falls back to Net Cost, then Gross Cost, when Budget is absent.
- Spend against a $0 budget is flagged instead of skipped.
- Skipped pacing is always listed under Not checked.
- Tech Fee % is checked against fee dollars even when Gross is absent.
- Stacked fee columns (ad serving, verification, tech, DSP, data) are added before media + fees.
- A reported rate with a zero denominator is flagged.
- NaN and inf cells are flagged instead of treated as blank.
- Exact ±5% pacing stays in tolerance, and exact ±10% is Medium, not High.
- Damaged Excel files print a clean error. Malformed CSV quotes and short rows are flagged.
- Bare ROI values use revenue and cost math instead of treating 8 as 800%.
- Uppercase UTM parameter names and non-http URLs are flagged clearly.

## 1.1.0

**Fixed**
- Conversions above clicks is now a note to confirm, not an impossible ratio. View-through counting makes it normal.
- Total reach is no longer expected to equal the sum of the rows.
- Rounding tolerance now follows the decimals shown. The old $0.01 allowance hid 31% errors on a $0.02 CPV.
- CPCV uses completed views.
- Pacing needs an as-of date and says which day it runs through.
- Pacing follows the monthly plan or planned-to-date column when there is one.
- ROI counts each cost once.

**Added**
- `scripts/qa_check.py`, so the math is computed and not estimated
- Excel support, including broken formulas, hidden rows and hidden tabs
- Blended rate, subtotal, monthly split, duplicate row and outlier checks
- Flat fee, added value and CPCV buys
- Meta and Google export headers
- URL macro support and UTM casing checks
- Sample files with an answer key, tests, and a ZIP for the Claude app

## 1.0.0

- First version
