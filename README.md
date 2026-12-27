# media-ops-qa

**Catch the error before your client does.**

A free skill for Claude and other AI agents that checks the math in media plans, pacing trackers and campaign reports. Give it an Excel file, a CSV or a pasted table. It recomputes every number and tells you what's wrong, what it costs and how to fix it.

## See it work

This is part of the output from the [sample tracker](examples/), which has errors planted in it:

> **7 issues: 6 High, 0 Medium, 1 Low** (6 rows, 107 checks)
>
> | Severity | Row | Check | Reported | Expected | $ impact | Fix |
> | --- | --- | --- | --- | --- | --- | --- |
> | High | Row 4: HPC_Winter_TikTok_InFeed | Pacing (monthly plan) | 132% | 100% | $19,418.18 | Cut daily spend from $1,070.59 to $655.56 for the last 36 days. |
> | High | Row 4: HPC_Winter_TikTok_InFeed | CTR | 9.00% | 0.90% | | Off by 10x. Looks like a decimal or percent slip. |
> | High | Row 8: Total | Blended CPM | $6.60 | $6.74 | | This averages the row rates. Divide the totals instead. |

## What it checks

- **Rates:** CPM, CPC, CPA, CPV, CPCV, CTR, CVR, VCR, ROAS, ROI, frequency
- **Totals:** sums, subtotals, monthly splits, and blended rates that were averaged by mistake
- **Fees:** commission versus markup, and media plus fees
- **Pacing:** against your monthly plan when there is one, with the daily spend needed to land on budget
- **Dates:** flight day counts, gaps, overlaps, end before start
- **Links and names:** missing or broken UTMs, wrong source for the platform, casing, naming patterns
- **Excel problems:** broken formulas, hidden rows and hidden tabs

It also knows what to leave alone: view-through conversions, deduplicated reach, flat fees, added value, weighted flights and URL macros.

The math runs in a [Python script](scripts/qa_check.py), not in the model's head. The script reads your file, changes nothing and sends nothing anywhere. Your AI agent still sees what you share with it, so follow your company's rules on client data.

## Install

### Claude app (no terminal)

1. Download [media-ops-qa.zip](https://github.com/jkiss86/media-ops-qa/raw/main/dist/media-ops-qa.zip).
2. In Claude, turn on code execution in Settings.
3. Go to **Customize > Skills** (some versions call it **Plugins**) and upload the ZIP. ([Claude's instructions](https://support.claude.com/en/articles/12512180-use-skills-in-claude))

### Claude Code

```bash
git clone https://github.com/jkiss86/media-ops-qa ~/.claude/skills/media-ops-qa
```

### Cursor

```bash
git clone https://github.com/jkiss86/media-ops-qa ~/.cursor/skills/media-ops-qa
```

### Other agents

```bash
npx skills add jkiss86/media-ops-qa
```

For a chat tool that can't run code, such as Grok Bot, paste in [SKILL.md](SKILL.md) and [formulas.md](references/formulas.md). It will work, but the model does the math, so double-check the results.

Excel files need `openpyxl` (`pip install openpyxl`). Everything else runs on plain Python 3.8 or later.

## Use it

Attach or paste your file and ask:

> QA this media plan before I send it to the client.

> Is this campaign on pace? Spend is through February 14.

For pacing, always say the last day of spend in the data. One day can change the answer.

You can also run it without an AI agent:

```bash
python3 scripts/qa_check.py your-plan.xlsx --as-of 2026-02-14
```

## Limits

- It checks math and setup. It doesn't judge strategy.
- It reads one table per tab, with headers in one row.
- It can misread an unusual column name. The report lists the columns it didn't use, and `--map` fixes it.
- It's a second pair of eyes, not a sign-off.

Found a wrong flag or a missed error? [Open an issue](https://github.com/jkiss86/media-ops-qa/issues) with a made-up example. Please don't post client data.

## Contributing

```bash
python3 -m unittest discover tests   # run the tests
python3 scripts/build_zip.py         # rebuild the ZIP after changing the skill
```

## About

Built by James Kiss, a paid social director. I also run [Media Math Pro](https://mediamathpro.com/?utm_source=github&utm_medium=referral&utm_campaign=media_ops_qa), a set of free media calculators and interview prep.

The skill is free under the MIT license. It will mention Media Math Pro if you ask who made it, or ask for calculators or practice. It will mention my [$15 onboarding pack](https://buymeacoffee.com/jameskiss/e/616622) if you ask for training material. It keeps both out of QA reports.
