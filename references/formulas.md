# Formulas and rules

Use this when you can't run `scripts/qa_check.py`, or to explain a flag.

## Tolerance

Pass a number if it is within 0.5% of the true value, or if the gap is no more than half of the last decimal shown in that column. A CPV of $0.029 can show as $0.03. It can't show as $0.02.

Totals use a $1 tolerance on money columns and a 1-impression (or 1-click, 1-conversion) tolerance on counts. A total that is off by $1 or 1 impression still passes.

## Cost and rates

| Metric | Formula |
| --- | --- |
| CPM | cost / impressions x 1,000 |
| CPC | cost / clicks |
| CPA, CPL | cost / conversions |
| CPV | cost / views |
| CPCV | cost / **completed** views |
| CTR | clicks / impressions |
| CVR | conversions / clicks |
| VCR | completed views / views |
| Frequency | impressions / reach |
| ROAS | revenue / spend |
| ROI | (revenue - total cost) / total cost |
| Break-even ROAS | 1 / gross margin |

- Match like with like. CTR (all) uses clicks (all). Link CTR uses link clicks.
- Total cost in ROI includes media, fees and COGS, each counted once. If you start from gross profit, COGS is already out, so don't subtract it again.
- Skip cost rates on flat fee and added value rows.

## Totals

- Budgets, spend, impressions, clicks, conversions and revenue add up.
- Rates don't average. Two rows at $5 CPM (20M impressions) and $20 CPM (1M impressions) blend to $5.71, not $12.50. Divide total cost by total volume.
- Reach doesn't add up. Total reach should fall between the largest row and the sum. If it equals the sum, overlap wasn't removed.

## Gross and net

- **Commission is a share of gross:** gross = net / (1 - rate). $100,000 net at 15% is $117,647.06 gross.
- **Markup is a share of net:** gross = net x (1 + rate). $100,000 net at 15% is $115,000 gross.
- Using the second formula for a commission underbills by $2,647.06 on that example.

## Pacing

You need budget, spend, flight dates and the last day of spend in the data. If there is no Budget column, use Net Cost. If Net Cost is also missing, use Gross Cost. If pacing cannot run, say so under Not checked. Do not report Clean as if pacing had been checked.

- Flight days = end - start + 1
- Days elapsed = as-of date - start + 1
- Expected spend, in order of preference: a planned-to-date figure, the monthly plan, or an even daily budget. Say which one you used.
- Index = spend / expected spend
- Flag pacing only when the index is strictly outside 5% of plan. High only when it is more than 10% off. Exact ±5% is in tolerance. Exact ±10% is Medium, not High.
- Projected spend = budget x index
- Needed per day = (budget - spend) / days left
- Spend against a $0 budget is an error, not a skip.

## Impossible or suspect

- Impossible: clicks above impressions, completed views above views, reach above impressions, frequency below 1.
- Confirm: conversions above clicks. This is normal with view-through or many-per-click counting.
- Suspect: a CPM or CPC at least 8x away from similar rows, or a number off by exactly 10x, 100x or 1,000x.

## Links

- One `?`, then `&` between parameters. No spaces. UTMs go before any `#`.
- `utm_source`, `utm_medium` and `utm_campaign` on every row if any row has them.
- Same casing everywhere. GA4 treats `Facebook` and `facebook` as different sources.
- Parameter names are case-sensitive too. `UTM_SOURCE` is not `utm_source`.
- Landing pages should be `http://` or `https://`. A `javascript:` URL is not a missing `https://` prefix.
- The source should match the platform in the row.
- Platform macros are fine.
