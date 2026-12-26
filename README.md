# media-ops-qa

A free, open-source agent skill (`SKILL.md`) that audits media plans, pacing trackers, and campaign reports for math errors and media-ops slips before they go live or hit a client deck.

Works with **Claude Code**, **Cursor**, and **Grok Bot**.

## What it checks

**Media-Math QA**
- **Efficiency & funnel math:** Recomputes CPM, CPC, CPA/CPL, CPV, CTR, CVR, ROAS, Break-Even ROAS, and ROI from raw inputs (and flags ROAS/ROI mix-ups).
- **Gross-to-net & fee math:** Catches commission (% of gross) vs. markup (% of net) slips, including the classic `Net * (1 + fee%)` gross-up mistake.
- **Flight pacing:** Checks elapsed vs. expected spend %, pacing index, projected final spend, and the exact daily run rate needed to finish on budget.

**Media-Ops QA**
- **Flight & date hygiene:** End-before-start dates, unintended gaps or overlaps between sequential flights, day-count mismatches, and monthly rollups that don't sum to total budget.
- **Budget vs. delivery sanity:** Reconciles budget against `Impressions × CPM / 1000`, checks row totals/subtotals, flags impossible ratios (`Clicks > Impressions`, `Reach > Impressions`, `Frequency < 1`), and spots likely percent/decimal typos.
- **Naming & UTM sanity:** Checks naming consistency across rows, missing core UTMs (`utm_source`, `utm_medium`, `utm_campaign`), broken URL syntax (duplicate `?`, spaces, unencoded characters), and channel/source mismatches.

## Example usage

Paste a media plan table, CSV, or pacing report into your agent and ask:

> Run `media-ops-qa` on this media plan and flag any math, pacing, or UTM issues.

You'll get a short verdict, a prioritized `High / Medium / Low` issues table with `Reported` vs. `Expected` numbers and fixes, plus a pacing rollup when dates/spend are included.

## Install

### Claude Code
Copy `SKILL.md` into your project or personal Claude Code skills folder:
```bash
mkdir -p ~/.claude/skills/media-ops-qa
curl -o ~/.claude/skills/media-ops-qa/SKILL.md https://raw.githubusercontent.com/jkiss86/media-ops-qa/main/SKILL.md
```

### Cursor
Copy `SKILL.md` into your Cursor skills directory (project-level `.cursor/skills/` or global `~/.cursor/skills/`):
```bash
mkdir -p ~/.cursor/skills/media-ops-qa
curl -o ~/.cursor/skills/media-ops-qa/SKILL.md https://raw.githubusercontent.com/jkiss86/media-ops-qa/main/SKILL.md
```

### Grok Bot
Paste the raw `SKILL.md` contents (or the GitHub link) into a chat with your Grok Bot and say:
> Save this as a reusable skill called `media-ops-qa`.

## License

MIT — use, fork, and adapt freely.

Built by James Kiss · Free browser-based media calculators at [mediamathpro.com](https://mediamathpro.com).
