#!/usr/bin/env python3
"""Recompute the math in a media plan, pacing tracker or campaign report.

Usage:
  python3 qa_check.py FILE [--as-of 2026-02-10] [--sheet NAME] [--click-only]
                      [--threshold 5] [--date-order mdy|dmy]
                      [--map "Header=field"] [--json]

Reads .csv, .tsv, .txt, .md (pipe tables) and .xlsx/.xlsm.
Standard library only, except openpyxl for Excel files.
Reads the file, prints a report, changes nothing, makes no network calls.

--as-of is the LAST DAY OF SPEND INCLUDED in the data, not the day you run this.
"""
import argparse
import calendar
import csv
import datetime as dt
import io
import json
import math
import re
import statistics
import sys
import zipfile
from collections import Counter, defaultdict
from urllib.parse import urlsplit

REL_TOL = 0.005  # 0.5%
PACE_EPS = 1e-9  # keep exact 5% / 10% pacing bounds from flipping on float noise
SEV_ORDER = {"High": 0, "Medium": 1, "Low": 2}
NONFINITE_RE = re.compile(r"^[+-]?(?:nan|inf(?:inity)?)$", re.I)
FEE_COL_RE = re.compile(
    r"^(?:(?:ad serving|verification|tech|dsp|data|agency|platform|total) )?fees?$"
    r"|^(?:ad serving|verification|tech|dsp|data) fees?$"
)

# ---------------------------------------------------------------- columns

ALIASES = {
    "name": "line item|placement|placement name|campaign|campaign name|ad set|ad set name|ad group|"
            "tactic|line|item|name|ad name|package|description",
    "channel": "channel|platform|publisher|vendor|partner|site|media type|network",
    "buy_type": "buy type|buying type|rate type|cost type|cost method|cost model|pricing|pricing model|unit type",
    "rate": "rate|unit cost|unit rate|net rate",
    "start": "start|start date|flight start|launch date|starts",
    "end": "end|end date|flight end|ends|finish date",
    "days": "flight days|days|total days|number of days|# days|flight length|flight length days",
    "as_of": "as of|as of date|data through|report date|reporting ends|through date",
    "budget": "budget|total budget|planned budget|planned spend|planned cost|media budget|investment|"
              "planned media cost|campaign budget|net budget",
    "planned_to_date": "planned to date|planned spend to date|budget to date|expected spend to date",
    "spend": "spend|spend to date|actual spend|amount spent|media spend|cost|actual cost|media cost|spent|"
             "delivered spend",
    "planned_impressions": "planned impressions|est impressions|estimated impressions|projected impressions|"
                           "contracted impressions|booked impressions|planned imps|est imps",
    "impressions": "impressions|imps|impr|impression|delivered impressions|actual impressions",
    "planned_cpm": "planned cpm|est cpm|contracted cpm|booked cpm",
    "clicks": "clicks|link clicks|outbound clicks|destination clicks",
    "clicks_all": "clicks all",
    "conversions": "conversions|conv|results|purchases|leads|orders|actions|acquisitions",
    "views": "views|video views|video plays|trueview views",
    "completed_views": "completed views|video completions|completions|complete views|views 100%|"
                       "video views 100%|completed video views",
    "revenue": "revenue|attributed revenue|conversion value|conv value|purchase value|sales|"
               "purchases conversion value|total revenue",
    "reach": "reach|unique reach|unique users|accounts center accounts reached",
    "frequency": "frequency|avg frequency|average frequency|freq",
    "cpm": "cpm|ecpm|net cpm|avg cpm|average cpm|cost per 1 000 impressions",
    "cpc": "cpc|avg cpc|average cpc|cost per click|cost per link click",
    "cpc_all": "cpc all",
    "cpa": "cpa|cpl|cost per acquisition|cost per conversion|cost per result|cost per lead|cost conv|"
           "cost per purchase|cost per action",
    "cpv": "cpv|avg cpv|cost per view",
    "cpcv": "cpcv|cost per completed view",
    "ctr": "ctr|link ctr|click through rate|ctr %|ctr link",
    "ctr_all": "ctr all",
    "cvr": "cvr|conversion rate|conv rate|cvr %",
    "vcr": "vcr|video completion rate|completion rate|vcr %",
    "roas": "roas|return on ad spend|purchase roas|conv value cost|actual roas",
    "roi": "roi|roi %|return on investment",
    "net": "net|net cost|net media|net media cost|net spend|net total",
    "gross": "gross|gross cost|gross budget|gross media|gross total|gross media cost",
    "commission": "commission|commission %|agency commission|agency commission %|commission rate",
    "markup": "markup|markup %|mark up|mark up %",
    "fee_pct": "fee %|agency fee %|tech fee %|fee rate",
    "fees": "fees|fee|agency fee|agency fees|tech fee|tech fees|total fees|total fee|"
            "ad serving fee|ad serving fees|verification fee|verification fees|dsp fee|dsp fees|"
            "data fee|data fees|fee $",
    "total_cost": "total cost|total investment|all in cost|total with fees|client cost|total billed",
    "cogs": "cogs|cost of goods|cost of goods sold",
    "gross_margin": "gross margin|gross margin %|margin %",
    "break_even_roas": "break even roas|breakeven roas",
    "url": "url|destination url|landing page|landing page url|click url|final url|website url|clickthrough url",
}
LOOKUP = {a: f for f, names in ALIASES.items() for a in names.split("|")}
PERCENT_FIELDS = {"ctr", "ctr_all", "cvr", "vcr", "roi", "commission", "markup", "fee_pct", "gross_margin"}
TEXT_FIELDS = {"name", "channel", "buy_type", "url"}
DATE_FIELDS = {"start", "end", "as_of"}
MONEY_FIELDS = {"budget", "spend", "planned_to_date", "revenue", "net", "gross", "fees", "total_cost", "cogs"}
ADDITIVE = ["budget", "planned_to_date", "spend", "net", "gross", "fees", "total_cost", "cogs", "revenue",
            "planned_impressions", "impressions", "clicks", "clicks_all", "conversions", "views",
            "completed_views"]
LABEL = {"cpm": "CPM", "cpc": "CPC", "cpc_all": "CPC (all)", "cpa": "CPA/CPL", "cpv": "CPV", "cpcv": "CPCV",
         "ctr": "CTR", "ctr_all": "CTR (all)", "cvr": "CVR", "vcr": "VCR", "roas": "ROAS", "roi": "ROI",
         "planned_cpm": "Planned CPM", "url": "URL", "cogs": "COGS"}
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_name) if m})
MONTHS["sept"] = 9
# "Total", "Meta Subtotal", "Total: Campaigns", "Total Q1", but not a line called "Total Wine".
TOTAL_RE = re.compile(
    r"(^|\W)(sub-?)?totals?\W*$|^\W*overall\W*$|^\W*(grand |sub-?)?totals?\s*"
    r"([:(\-\u2013]|(for|media|campaigns?|plan|budget|spend|investment|all|paid|net|gross|q[1-4]|"
    r"meta|facebook|instagram|tiktok|snap(chat)?|pinterest|reddit|linkedin|google|youtube|social|search|"
    r"display|video|ctv|programmatic)\b)", re.I)
BLANKS = {"", "-", "--", "\u2013", "\u2014", "n/a", "na", "tbd", "tbc", "null", "none"}
EXCEL_ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!")


def label(field):
    return LABEL.get(field, field.replace("_", " ").capitalize())


def norm_header(h):
    s = str(h or "").strip().lower().replace("\n", " ")
    if re.search(r"\(all\)", s):
        s = re.sub(r"\(.*?\)", " ", s) + " all"
    else:
        s = re.sub(r"\((?!%\)).*?\)", " ", s)
    s = re.sub(r"[^a-z0-9%#]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def month_header(h):
    """'Jan', 'January 2026', 'Jan-26' and the same with 'budget' -> (year or None, month)."""
    s = re.sub(r"\b(budget|spend|planned)\b", "", norm_header(h)).strip()
    m = re.fullmatch(r"([a-z]+)(?: (\d{4}|\d{2}))?", s)
    if not m or m.group(1) not in MONTHS:
        return None
    y = int(m.group(2)) if m.group(2) else None
    return (y + 2000 if y is not None and y < 100 else y, MONTHS[m.group(1)])


# ---------------------------------------------------------------- values

class Num(float):
    """A float that remembers how it was displayed."""
    pct = False
    decimals = 0
    symbol = ""


def nonfinite_token(raw):
    """Return a display label for NaN/inf cells, else None."""
    if isinstance(raw, float) and (math.isnan(raw) or math.isinf(raw)):
        if math.isnan(raw):
            return "NaN"
        return "inf" if raw > 0 else "-inf"
    if raw is None or isinstance(raw, bool):
        return None
    s = str(raw).strip()
    if NONFINITE_RE.fullmatch(s):
        low = s.lower().lstrip("+")
        if "nan" in low:
            return "NaN"
        return "-inf" if low.startswith("-") else "inf"
    t = re.sub(r"[$\u20ac\u00a3\u00a5%(),\s]|USD|EUR|GBP|CAD|AUD", "", s)
    if re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", t):
        try:
            v = float(t)
        except ValueError:
            return None
        if math.isinf(v):
            return "-inf" if v < 0 else "inf"
    return None


def parse_num(raw, excel_pct=False):
    if raw is None or isinstance(raw, bool):
        return None
    if nonfinite_token(raw):
        return None
    if isinstance(raw, (int, float)):
        n = Num(raw * 100 if excel_pct else raw)
        n.pct = excel_pct
        text = repr(round(float(n), 6))
        n.decimals = len(text.split(".")[1].rstrip("0")) if "." in text and "e" not in text else 0
        return n
    s = str(raw).strip()
    if s.lower() in BLANKS:
        return None
    sym = re.search(r"[$\u20ac\u00a3\u00a5]|\b(?:USD|EUR|GBP|CAD|AUD)\b", s)
    neg = s.startswith("(") and s.endswith(")")
    pct = "%" in s
    t = re.sub(r"[$\u20ac\u00a3\u00a5%()\s]|USD|EUR|GBP|CAD|AUD", "", s)
    mult = 1
    m = re.fullmatch(r"(.*\d)([kKmMbB]|[xX])", t)
    if m:
        t = m.group(1)
        mult = {"k": 1e3, "m": 1e6, "b": 1e9, "x": 1}[m.group(2).lower()]
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+,\d+", t):  # 1.234,56
        t = t.replace(".", "").replace(",", ".")
    t = t.replace(",", "")
    if not re.fullmatch(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?", t):
        return None
    v = float(t) * mult
    if not math.isfinite(v):
        return None
    n = Num(-v if neg else v)
    n.pct = pct
    n.decimals = len(t.split(".")[1]) if "." in t and "e" not in t.lower() else 0
    if mult > 1:
        n.decimals = n.decimals - len(str(int(mult))) + 1
    n.symbol = sym.group(0) if sym else ""
    return n


def parse_date(raw, order):
    if isinstance(raw, dt.datetime):
        return raw.date()
    if isinstance(raw, dt.date):
        return raw
    s = str(raw or "").strip()
    m = re.match(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    try:
        if m:
            return dt.date(*map(int, m.groups()))
        m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})", s)
        if m:
            a, b, y = map(int, m.groups())
            y += 2000 if y < 100 else 0
            return dt.date(y, b, a) if order == "dmy" else dt.date(y, a, b)
    except ValueError:
        return None
    for f in ("%d-%b-%y", "%d-%b-%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%b %d %Y"):
        try:
            return dt.datetime.strptime(s, f).date()
        except ValueError:
            pass
    return None


def money(v):
    if v is None:
        return ""
    a = abs(v)
    s = f"{a:,.0f}" if a >= 1000 and abs(a - round(a)) < 0.005 else (f"{a:,.2f}" if a >= 0.1 else f"{a:.4f}")
    return ("-" if v < 0 else "") + "$" + s


def show(field, v):
    if v is None:
        return ""
    if field in PERCENT_FIELDS:
        return f"{v:.2f}%"
    if field in ("roas", "break_even_roas"):
        return f"{v:.2f}x"
    if field == "frequency":
        return f"{v:.2f}"
    if field in MONEY_FIELDS or field in ("cpm", "cpc", "cpc_all", "cpa", "cpv", "cpcv", "rate", "planned_cpm"):
        return money(v)
    return f"{v:,.0f}"


# ---------------------------------------------------------------- readers

def read_text(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")
    warnings = []
    lines = [ln for ln in text.splitlines()]
    pipes = [(i + 1, ln) for i, ln in enumerate(lines) if ln.strip().startswith("|")]
    if len(pipes) >= 2:
        rows = []
        for i, ln in pipes:
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", ln.strip().strip("|"))]
            if not all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                rows.append((i, cells))
        return rows, warnings
    sample = "\n".join(lines[:20])
    delim = max(["\t", ",", ";"], key=sample.count)
    try:
        reader = csv.reader(io.StringIO(text), delimiter=delim, strict=True)
        rows = [(reader.line_num, r) for r in reader]
    except csv.Error as e:
        warnings.append(f"Malformed CSV ({e}). Check for an unclosed quote or a truncated row.")
        reader = csv.reader(io.StringIO(text), delimiter=delim, strict=False)
        rows = [(reader.line_num, r) for r in reader]
    return rows, warnings


def read_excel(path, sheet, notes):
    try:
        import openpyxl
    except ImportError:
        sys.exit("Reading Excel needs openpyxl (pip install openpyxl), or save the sheet as CSV.")
    values = openpyxl.load_workbook(path, data_only=True)
    formulas = openpyxl.load_workbook(path)
    out = []
    for ws in values.worksheets:
        if sheet and ws.title != sheet:
            continue
        if ws.sheet_state != "visible" and not sheet:
            notes.append(f"Hidden tab '{ws.title}' was not checked. Use --sheet to check it.")
            continue
        fs = formulas[ws.title]
        hidden = [r for r, d in ws.row_dimensions.items() if d.hidden]
        hidden_cols = [c for c, d in ws.column_dimensions.items() if d.hidden]
        if hidden:
            notes.append(f"'{ws.title}' has hidden rows ({', '.join(map(str, sorted(hidden)[:8]))}). "
                         "They are included in the checks.")
        if hidden_cols:
            notes.append(f"'{ws.title}' has hidden columns ({', '.join(hidden_cols[:8])}). They are included.")
        rows, meta, uncached = [], {}, 0
        for r in ws.iter_rows():
            cells = []
            for c in r:
                f = fs.cell(c.row, c.column).value
                is_formula = isinstance(f, str) and f.startswith("=")
                uncached += is_formula and c.value is None
                meta[(c.row, c.column - 1)] = ("%" in str(c.number_format or ""), is_formula)
                cells.append(c.value)
            rows.append((r[0].row, cells))
        if uncached:
            notes.append(f"'{ws.title}': {uncached} formula cells have no saved value, so they were skipped. "
                         "Open and save the file in Excel, then rerun.")
        out.append((ws.title, rows, meta))
    if sheet and not out:
        sys.exit(f"No tab named '{sheet}'. Tabs: {', '.join(w.title for w in values.worksheets)}")
    return out


# ---------------------------------------------------------------- audit

class Audit:
    def __init__(self, args, sheet="", file_warnings=None):
        self.a, self.sheet = args, sheet
        self.findings, self.pacing = [], []
        self.checks = Counter()
        self.skipped, self.assumptions = [], []
        self.rounded = 0
        self.file_warnings = file_warnings or []

    def add(self, sev, row, check, reported, expected, fix, impact=None):
        self.findings.append(dict(severity=sev, row=row, check=check, reported=str(reported),
                                  expected=str(expected), impact=round(abs(impact), 2) if impact else None,
                                  fix=fix))

    def skip(self, msg):
        if msg not in self.skipped:
            self.skipped.append(msg)

    # -------- load
    def load(self, raw, meta=None):
        meta = meta or {}
        overrides = {}
        for m in self.a.map or []:
            h, _, f = m.rpartition("=")
            if f not in ALIASES:
                sys.exit(f"--map: unknown field '{f}'. Fields: {', '.join(ALIASES)}")
            overrides[norm_header(h)] = f

        def field_of(h):
            n = norm_header(h)
            return overrides.get(n) or LOOKUP.get(n)

        best, score = None, 0
        for i, (_, cells) in enumerate(raw[:40]):
            s = len({field_of(c) for c in cells if isinstance(c, str)} - {None})
            if s > score:
                best, score = i, s
        if score < 3:
            return False
        headers = raw[best][1]
        self.cols, self.months, dupes, unknown = {}, {}, [], []
        self.fee_cols, total_fee_col = [], None
        for i, h in enumerate(headers):
            f = field_of(h)
            n = norm_header(h)
            is_fee_col = bool(FEE_COL_RE.fullmatch(n)) and not n.endswith("%") and "fee %" not in n
            if is_fee_col:
                self.fee_cols.append(i)
                if n in {"fee", "fees", "total fee", "total fees"}:
                    total_fee_col = i
            if f and f in self.cols:
                if not (f == "fees" and is_fee_col):
                    dupes.append(f"'{h}' (kept '{headers[self.cols[f]]}')")
            elif f:
                self.cols[f] = i
            elif month_header(h):
                self.months[i] = month_header(h)
            elif str(h or "").strip() and not is_fee_col:
                unknown.append(str(h))
        if total_fee_col is not None:
            self.cols["fees"] = total_fee_col
            self.fee_cols = [total_fee_col]
        elif self.fee_cols and "fees" not in self.cols:
            self.cols["fees"] = self.fee_cols[0]
        self.headers = {f: str(headers[i]).strip() for f, i in self.cols.items()}
        if len(self.fee_cols) > 1:
            names = [str(headers[i]).strip() for i in self.fee_cols]
            self.assumptions.append("Fee columns added together: " + ", ".join(names) + ".")
        if dupes:
            self.assumptions.append("Two columns mean the same thing, so one was ignored: " + ", ".join(dupes) + ".")
        if unknown:
            self.assumptions.append("Columns not used: " + ", ".join(unknown[:12]) + ".")

        body = []
        for n, c in raw[best + 1:]:
            if not any(str(x or "").strip() for x in c):
                continue
            if len(c) < len(headers):
                self.add("High", f"Row {n}", "Malformed CSV row", f"{len(c)} columns",
                         f"{len(headers)} columns",
                         "This row is shorter than the header. Check for a truncated line or an unclosed quote.")
            body.append((n, list(c) + [None] * (len(headers) - len(c))))
        order = self.a.date_order
        dates = [str(c[self.cols[f]] or "") for _, c in body for f in DATE_FIELDS & set(self.cols)]
        numeric = [re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-]\d{2,4}", d.strip()) for d in dates]
        numeric = [m for m in numeric if m]
        if not order:
            order = "dmy" if any(int(m.group(1)) > 12 for m in numeric) else "mdy"
            if numeric and order == "mdy" and not any(int(m.group(2)) > 12 for m in numeric):
                self.assumptions.append("Dates could be month-first or day-first. Read as month/day/year.")

        self.rows, last_label = [], None
        for n, c in body:
            r = {"_n": n, "_m": {}, "_raw": tuple(str(x or "").strip() for x in c)}
            for f, i in self.cols.items():
                v = c[i]
                pct, is_formula = meta.get((n, i), (False, False))
                if isinstance(v, str) and v.strip().upper() in EXCEL_ERRORS:
                    self.add("High", f"Row {n}", "Broken formula", v.strip(), "A number",
                             f"Fix the formula in '{headers[i]}'.")
                    v = None
                bad_num = nonfinite_token(v)
                if bad_num and f not in TEXT_FIELDS:
                    self.add("High", f"Row {n}", "Unreadable number", bad_num, "A finite number",
                             f"'{headers[i]}' is {bad_num}, which can't be checked. Replace it with a real value.")
                    v = None
                if f in TEXT_FIELDS:
                    r[f] = str(v).strip() if v is not None else ""
                elif f in DATE_FIELDS:
                    r[f] = parse_date(v, order)
                    if r[f] is None and str(v or "").strip().lower() not in BLANKS:
                        self.skip(f"Row {n}: could not read the date '{v}'.")
                else:
                    r[f] = parse_num(v, pct)
                    r["_f_" + f] = is_formula
            if self.fee_cols:
                fee_vals = []
                mapped_idx = set(self.cols.values())
                for i in self.fee_cols:
                    bad_num = nonfinite_token(c[i])
                    if bad_num:
                        if i not in mapped_idx:
                            self.add("High", f"Row {n}", "Unreadable number", bad_num, "A finite number",
                                     f"'{headers[i]}' is {bad_num}, which can't be checked. Replace it with a real value.")
                        continue
                    parsed = parse_num(c[i], False)
                    if parsed is not None:
                        fee_vals.append(parsed)
                if fee_vals:
                    total_fees = Num(sum(fee_vals))
                    total_fees.decimals = max(v.decimals for v in fee_vals)
                    r["fees"] = total_fees
            for i, ym in self.months.items():
                bad_num = nonfinite_token(c[i])
                if bad_num:
                    self.add("High", f"Row {n}", "Unreadable number", bad_num, "A finite number",
                             f"'{headers[i]}' is {bad_num}, which can't be checked. Replace it with a real value.")
                    r["_m"][ym] = None
                else:
                    r["_m"][ym] = parse_num(c[i], False)
            texts = [str(x).strip() for x in c if isinstance(x, str) and str(x).strip()]
            r["_total"] = bool(TOTAL_RE.search(r.get("name") or (texts[0] if texts else ""))) and not r.get("start")
            r["_label"] = (r.get("name") or r.get("channel") or (texts[0] if texts else "") or "").strip()
            r["_id"] = f"Row {n}" + (f": {r['_label']}" if r["_label"] else "")
            has_num = any(isinstance(v, Num) for v in list(r.values()) + list(r["_m"].values()))
            if has_num or r.get("url"):
                self.rows.append(r)
        self.find_unnamed_total()
        self.lines = [r for r in self.rows if not r["_total"]]
        self.fix_percent_scale()
        self.precision = {f: max([r[f].decimals for r in self.rows if isinstance(r.get(f), Num)] or [0])
                          for f in self.cols}
        return bool(self.lines)

    def find_unnamed_total(self):
        """Meta exports put the summary in a row with no name. Spot it by its cost equaling the rest."""
        if "name" not in self.cols or any(r["_total"] for r in self.rows):
            return
        for r in (self.rows[0], self.rows[-1]) if len(self.rows) > 2 else ():
            f, c = self.cost(r)
            rest = [x[f] for x in self.rows if x is not r and x.get(f) is not None] if f else []
            if not r["name"] and c and rest and abs(sum(rest) - c) <= max(1.0, 1e-6 * c):
                r["_total"], r["_label"] = True, "Summary row"
                r["_id"] = f"Row {r['_n']}: Summary row"
                return

    def fix_percent_scale(self):
        """CTR may be stored as 1.2, 1.2% or 0.012. Settle on one scale per column (percent points)."""
        truth = {"ctr": ("clicks", "impressions"), "ctr_all": ("clicks_all", "impressions"),
                 "cvr": ("conversions", "clicks"), "vcr": ("completed_views", "views")}
        for f in PERCENT_FIELDS & set(self.cols):
            vals = [r[f] for r in self.rows if r.get(f) is not None and not r[f].pct]
            if not vals:
                continue
            if f in truth:
                num, den = truth[f]
                votes = [0, 0]
                for r in self.rows:
                    if r.get(f) is None or r[f].pct or not r.get(num) or not r.get(den):
                        continue
                    t = r[num] / r[den] * 100
                    votes[abs(r[f] - t) > abs(r[f] * 100 - t)] += 1
                as_fraction = votes[1] > votes[0]
            elif f == "roi":
                votes = [0, 0]
                for r in self.rows:
                    if r.get(f) is None or r[f].pct:
                        continue
                    expected = self.roi_ratio(r)
                    if expected is None:
                        continue
                    votes[abs(r[f] - expected) > abs(r[f] * 100 - expected)] += 1
                if votes[0] or votes[1]:
                    as_fraction = votes[1] > votes[0]
                else:
                    # Bare 8 is ambiguous: 8% or 800%. Only scale obvious fractions.
                    as_fraction = max(abs(v) for v in vals) <= 1
            else:
                as_fraction = max(abs(v) for v in vals) <= 1
            if as_fraction:
                for r in self.rows:
                    v = r.get(f)
                    if v is not None and not v.pct:
                        n = Num(v * 100)
                        n.decimals = max(0, v.decimals - 2)
                        r[f] = n

    def roi_ratio(self, r):
        """ROI in percent points, or None if revenue/cost context is missing."""
        rev = r.get("revenue")
        f, c = self.cost(r)
        if rev is None or not c:
            return None
        media = r.get("spend") if r.get("spend") is not None else c
        extra = (r.get("fees") or 0) + (r.get("cogs") or 0)
        total = r["total_cost"] + (r.get("cogs") or 0) if r.get("total_cost") is not None else media + extra
        if not total:
            return None
        return (rev - total) / total * 100

    # -------- comparison
    def close(self, field, reported, expected):
        """Within 0.5%, or explained by the number of decimals shown in that column."""
        gap = abs(reported - expected)
        if gap <= REL_TOL * abs(expected) + 1e-9:
            return True
        if gap <= 0.5 * 10 ** -self.precision.get(field, 0) * (1 + 1e-6) + 1e-12:
            self.rounded += 1
            return True
        return False

    def compare(self, r, field, expected, why, alternates=()):
        rep = r.get(field)
        if rep is None or expected is None:
            return
        self.checks["math"] += 1
        if self.close(field, rep, expected):
            return
        for basis, alt in alternates:
            if alt is not None and self.close(field, rep, alt):
                self.add("Low", r["_id"], label(field), show(field, rep), show(field, expected),
                         f"This matches if you use {basis}. Label the basis or make it consistent.")
                return
        off = abs(rep - expected) / abs(expected) if expected else 1
        ratio = rep / expected if expected else 0
        fix = f"Should be {why}."
        for k in (10, 100, 1000):
            if ratio and (abs(ratio / k - 1) < 0.02 or abs(ratio * k - 1) < 0.02):
                fix = f"Off by {k}x. Looks like a decimal or percent slip. " + fix
        self.add("High" if off > 0.10 else "Medium", r["_id"], label(field), show(field, rep),
                 show(field, expected), fix)

    # -------- run
    def run(self):
        for w in self.file_warnings:
            self.add("High", "File", "Malformed CSV", w, "Well-formed rows",
                     "Fix the unclosed quote or truncated row, then rerun.")
        for r in self.lines:
            self.row_math(r)
            self.funnel(r)
            self.fees(r)
            self.returns(r)
            self.dates(r)
        self.note_missing()
        self.day_counts()
        self.totals()
        self.splits()
        self.sequences()
        self.outliers()
        self.duplicates()
        self.pace()
        self.urls()
        self.naming()
        self.currency()
        self.findings.sort(key=lambda f: (SEV_ORDER[f["severity"]], -(f["impact"] or 0)))

    @staticmethod
    def cost(r, planned=False):
        order = ("budget", "net", "total_cost", "gross") if planned else \
                ("spend", "budget", "net", "total_cost", "gross")
        for f in order:
            if r.get(f) is not None:
                return f, r[f]
        return None, None

    @staticmethod
    def kind(r):
        t = (r.get("buy_type") or "").lower()
        if re.search(r"added value|bonus|\bav\b|value add|no charge|make ?good", t):
            return "added value"
        if re.search(r"flat|fixed|sponsor|package|\bff\b", t):
            return "flat fee"
        for k in ("cpcv", "cpm", "cpc", "cpv", "cpa", "cpl"):
            if re.search(rf"\b[dve]?{k}\b", t):
                return "cpa" if k == "cpl" else k
        return ""

    def row_math(self, r):
        kind = self.kind(r)
        imps = r.get("impressions")
        planned_only = imps is None and r.get("planned_impressions") is not None
        cf, c = self.cost(r, planned=planned_only)
        if planned_only:
            imps = r["planned_impressions"]

        def div(a, b, k=1):
            return a / b * k if a is not None and b else None

        def zero_rate(field, denom, what):
            if r.get(field) is None or denom is None or denom != 0:
                return
            self.checks["math"] += 1
            self.add("High", r["_id"], f"{label(field)} with zero {what}", show(field, r[field]),
                     f"Can't divide by 0 {what}",
                     f"{what.capitalize()} is 0, so a reported {label(field)} of {show(field, r[field])} can't be right.")

        zero_rate("ctr", imps, "impressions")
        zero_rate("ctr_all", imps, "impressions")
        self.compare(r, "ctr", div(r.get("clicks"), imps, 100), "clicks / impressions")
        self.compare(r, "ctr_all", div(r.get("clicks_all"), imps, 100), "clicks (all) / impressions")
        zero_rate("cvr", r.get("clicks"), "clicks")
        self.compare(r, "cvr", div(r.get("conversions"), r.get("clicks"), 100), "conversions / clicks",
                     [("clicks (all)", div(r.get("conversions"), r.get("clicks_all"), 100)),
                      ("impressions", div(r.get("conversions"), imps, 100))])
        zero_rate("vcr", r.get("views"), "views")
        self.compare(r, "vcr", div(r.get("completed_views"), r.get("views"), 100), "completed views / views",
                     [("impressions", div(r.get("completed_views"), imps, 100))])
        if kind in ("added value", "flat fee"):
            if any(r.get(f) is not None for f in ("cpm", "cpc", "cpa", "cpv", "cpcv", "rate")):
                self.skip(f"{r['_id']}: cost rates skipped because this is {kind}.")
            return
        if c is None:
            return
        others = [(f, r[f]) for f in ("net", "gross", "total_cost", "budget") if r.get(f) is not None and f != cf]
        rates = {
            "cpm": (imps, 1000, f"{label(cf).lower()} / impressions x 1,000"),
            "cpc": (r.get("clicks"), 1, f"{label(cf).lower()} / clicks"),
            "cpc_all": (r.get("clicks_all"), 1, f"{label(cf).lower()} / clicks (all)"),
            "cpa": (r.get("conversions"), 1, f"{label(cf).lower()} / conversions"),
            "cpv": (r.get("views"), 1, f"{label(cf).lower()} / views"),
            "cpcv": (r.get("completed_views"), 1, f"{label(cf).lower()} / completed views, not all views"),
        }
        denom_name = {"cpm": "impressions", "cpc": "clicks", "cpc_all": "clicks (all)", "cpa": "conversions",
                      "cpv": "views", "cpcv": "completed views"}
        for f, (vol, k, why) in rates.items():
            zero_rate(f, vol, denom_name[f])
            alts = [(label(o).lower(), div(v, vol, k)) for o, v in others]
            if f == "cpc":
                alts.append(("clicks (all)", div(c, r.get("clicks_all"))))
            self.compare(r, f, div(c, vol, k), why, alts)
        if r.get("rate") is not None and kind in rates:
            vol, k, why = rates[kind]
            zero_rate("rate", vol, denom_name.get(kind, "volume"))
            self.compare(r, "rate", div(c, vol, k), f"{why} on a {kind.upper()} buy",
                         [(label(o).lower(), div(v, vol, k)) for o, v in others])
        if r.get("planned_cpm") is not None:
            b = r.get("budget") if r.get("budget") is not None else c
            zero_rate("planned_cpm", r.get("planned_impressions"), "planned impressions")
            self.compare(r, "planned_cpm", div(b, r.get("planned_impressions"), 1000),
                         "budget / planned impressions x 1,000")

    def funnel(self, r):
        g = r.get
        imps = g("impressions") if g("impressions") is not None else g("planned_impressions")

        def rule(a, b, bad, check, rep, exp, fix, sev="High"):
            if a is None or b is None:
                return
            self.checks["funnel"] += 1
            if bad(a, b):
                self.add(sev, r["_id"], check, rep(a), exp(b), fix)

        n = lambda v: f"{v:,.0f}"  # noqa: E731
        most = lambda v: f"{v:,.0f} or fewer"  # noqa: E731
        gt = lambda a, b: a > b  # noqa: E731
        rule(g("clicks"), imps, gt, "Clicks above impressions", n, most, "Check for swapped or shifted columns.")
        rule(g("completed_views"), g("views"), gt, "Completed views above views", n, most,
             "Check for swapped columns.")
        rule(g("reach"), imps, gt, "Reach above impressions", n, most, "Reach can't exceed impressions.")
        if self.a.click_only:
            rule(g("conversions"), g("clicks"), gt, "Conversions above clicks", n, most,
                 "Not possible on click-only, one-per-click counting. Check the source.")
        else:
            rule(g("conversions"), g("clicks"), gt, "Conversions above clicks", n,
                 lambda v: "Confirm attribution",
                 "Normal if view-through or multiple conversions per click are counted. "
                 "Wrong if this is click-only.", "Low")
        if g("frequency") is not None and g("reach") == 0:
            self.checks["funnel"] += 1
            self.add("High", r["_id"], "Frequency with zero reach", show("frequency", g("frequency")),
                     "Can't divide by 0 reach",
                     "Reach is 0, so a reported frequency can't be right.")
        elif g("frequency") is not None and g("reach"):
            self.checks["funnel"] += 1
            if g("frequency") < 1:
                self.add("High", r["_id"], "Frequency below 1", show("frequency", g("frequency")), "1.00 or higher",
                         "Anyone reached saw at least one ad.")
            elif imps is not None:
                self.compare(r, "frequency", imps / g("reach"), "impressions / reach")

    def fees(self, r):
        net, gross = r.get("net"), r.get("gross")
        if net is not None and gross is not None:
            c, m, p = r.get("commission"), r.get("markup"), r.get("fee_pct")
            if c is not None and c < 100:
                self.checks["fees"] += 1
                exp = net / (1 - c / 100)
                if not self.close("gross", gross, exp):
                    slip = abs(gross - net * (1 + c / 100)) <= REL_TOL * gross
                    self.add("High", r["_id"], "Gross-up", money(gross), money(exp),
                             (f"Used net x (1 + {c:g}%). " if slip else "") +
                             f"Commission is a share of gross, so use net / (1 - {c:g}%).", gross - exp)
            elif m is not None:
                self.checks["fees"] += 1
                exp = net * (1 + m / 100)
                if not self.close("gross", gross, exp):
                    self.add("High", r["_id"], "Markup", money(gross), money(exp),
                             f"Markup is a share of net, so use net x (1 + {m:g}%).", gross - exp)
            elif p is not None and p < 100:
                self.checks["fees"] += 1
                on_gross, on_net = net / (1 - p / 100), net * (1 + p / 100)
                if self.close("gross", gross, on_net) or self.close("gross", gross, on_gross):
                    basis = "net" if self.close("gross", gross, on_net) else "gross"
                    self.skip(f"Fee % works out as a share of {basis}. Confirm that matches the contract.")
                else:
                    self.add("High", r["_id"], "Fee math", money(gross),
                             f"{money(on_net)} (on net) or {money(on_gross)} (on gross)",
                             "The fee % doesn't get from net to gross either way.", gross - on_net)
        p, fees = r.get("fee_pct"), r.get("fees")
        fee_base = net if net is not None else r.get("spend") if r.get("spend") is not None else r.get("budget")
        if p is not None and fees is not None and fee_base is not None and p < 100:
            self.checks["fees"] += 1
            exp = fee_base * (p / 100)
            if not self.close("fees", fees, exp):
                self.add("High", r["_id"], "Fee math", money(fees), money(exp),
                         f"Fees should be {label('net') if net is not None else 'cost'} x {p:g}%.",
                         fees - exp)
        if r.get("total_cost") is not None and r.get("fees") is not None:
            f, media = self.cost({k: r.get(k) for k in ("net", "spend", "budget", "gross")})
            if media is not None:
                self.checks["fees"] += 1
                exp = media + r["fees"]
                if not self.close("total_cost", r["total_cost"], exp):
                    self.add("High", r["_id"], "Media + fees", money(r["total_cost"]), money(exp),
                             f"{label(f)} plus fees doesn't equal the total.", r["total_cost"] - exp)

    def returns(self, r):
        rev = r.get("revenue")
        f, c = self.cost(r)
        if rev is not None and c == 0 and r.get("roas") is not None:
            self.checks["math"] += 1
            self.add("High", r["_id"], "ROAS with zero cost", show("roas", r["roas"]),
                     "Can't divide by $0.00",
                     f"{label(f)} is $0.00, so a reported ROAS of {show('roas', r['roas'])} can't be right.")
        if r.get("roi") is not None:
            media = r.get("spend") if r.get("spend") is not None else c
            extra = (r.get("fees") or 0) + (r.get("cogs") or 0)
            total = (r["total_cost"] + (r.get("cogs") or 0) if r.get("total_cost") is not None
                     else (media or 0) + extra)
            if total == 0:
                self.checks["math"] += 1
                self.add("High", r["_id"], "ROI with zero cost", show("roi", r["roi"]),
                         "Can't divide by $0.00",
                         "Total cost is $0.00, so a reported ROI can't be right.")
        if rev is not None and c:
            self.compare(r, "roas", rev / c, f"revenue / {label(f).lower()}")
            roi = r.get("roi")
            if roi is not None:
                media = r.get("spend") if r.get("spend") is not None else c
                extra = (r.get("fees") or 0) + (r.get("cogs") or 0)
                total = r["total_cost"] + (r.get("cogs") or 0) if r.get("total_cost") is not None else media + extra
                exp = (rev - total) / total * 100
                self.checks["math"] += 1
                if not self.close("roi", roi, exp):
                    roas = rev / media
                    media_only = (rev - media) / media * 100
                    if self.close("roi", roi, roas * 100) or self.close("roi", roi, roas):
                        self.add("High", r["_id"], "ROAS labeled as ROI", show("roi", roi), show("roi", exp),
                                 "This is revenue / spend. ROI is (revenue - total cost) / total cost.")
                    elif total != media and self.close("roi", roi, media_only):
                        self.add("Medium", r["_id"], "ROI leaves out costs", show("roi", roi), show("roi", exp),
                                 "Only media was counted. Fees or COGS are in the sheet.")
                    else:
                        self.compare(r, "roi", exp, "(revenue - total cost) / total cost, counting each cost once")
        if r.get("gross_margin"):
            self.compare(r, "break_even_roas", 1 / (r["gross_margin"] / 100), "1 / gross margin")

    # -------- dates
    def dates(self, r):
        s, e = r.get("start"), r.get("end")
        if s and e:
            self.checks["dates"] += 1
            if e < s:
                self.add("High", r["_id"], "End before start", f"{s} to {e}", "End on or after start",
                         "Fix the dates. Pacing was skipped for this row.")

    def day_counts(self):
        off = [r for r in self.lines if r.get("days") is not None and r.get("start") and r.get("end")
               and r["end"] >= r["start"]]
        self.checks["dates"] += len(off)
        true = lambda r: (r["end"] - r["start"]).days + 1  # noqa: E731
        wrong = [r for r in off if int(r["days"]) != true(r)]
        if len(wrong) > 1 and len(wrong) == len(off) and all(int(r["days"]) == true(r) - 1 for r in wrong):
            self.add("Medium", f"All {len(wrong)} rows", "Flight days", "End - start", "End - start + 1",
                     "The count leaves out the last day. Every daily budget built on it is too high.")
            return
        for r in wrong:
            self.add("Medium", r["_id"], "Flight days", f"{int(r['days'])}", f"{true(r)}",
                     "Count both the first and last day.")

    def sequences(self):
        groups = defaultdict(list)
        for r in self.lines:
            if r.get("name") and r.get("start") and r.get("end") and r["end"] >= r["start"]:
                key = re.sub(r"[\s_\-|(]*\b(?:wave|flight|phase|burst|w|f)[\s_\-]*\d+\)?", "", r["name"], flags=re.I)
                groups[(key.lower().strip(), (r.get("channel") or "").lower())].append(r)
        for rows in groups.values():
            rows.sort(key=lambda r: (r["start"], r["end"]))
            for a, b in zip(rows, rows[1:]):
                if (a["start"], a["end"]) == (b["start"], b["end"]):
                    continue
                self.checks["dates"] += 1
                gap = (b["start"] - a["end"]).days - 1
                if gap:
                    what = "Gap between flights" if gap > 0 else "Overlapping flights"
                    self.add("Medium", b["_id"], what, f"{abs(gap)} days", f"Starts {a['end'] + dt.timedelta(1)}",
                             f"Previous flight (row {a['_n']}) ends {a['end']}. Confirm this is planned.")

    # -------- totals
    def totals(self):
        block, last = [], None
        totals = [r for r in self.rows if r["_total"]]
        has_subs = len(totals) > 1
        for r in self.rows:
            if not r["_total"]:
                block.append(r)
                continue
            if r is totals[-1] and has_subs:
                scopes = [self.lines, block] if block else [self.lines]
            else:
                scopes = [block or (self.lines if not has_subs else [])]
            self.check_total(r, scopes)
            block = []
        if not totals:
            self.skip("No total row found, so totals were not checked.")

    def check_total(self, t, scopes):
        scopes = [s for s in scopes if s]
        if not scopes:
            return
        rows = scopes[0]
        for f in ADDITIVE:
            vals = [r[f] for r in rows if r.get(f) is not None]
            if t.get(f) is None or not vals:
                continue
            self.checks["totals"] += 1
            sums = [sum(r[f] for r in s if r.get(f) is not None) for s in scopes]
            if any(abs(t[f] - s) <= max(1.0, 1e-6 * abs(s)) for s in sums):
                continue
            exp, is_money = sums[0], f in MONEY_FIELDS
            fmt = money if is_money else (lambda v: f"{v:,.0f}")
            gap = t[f] - exp
            missing = [r for r in rows if r.get(f) and abs(abs(gap) - r[f]) <= 1]
            fix = f"Rows add up to {fmt(exp)}."
            if missing and gap < 0:
                fix += f" The gap equals row {missing[0]['_n']}, so the sum range may skip it."
            self.add("High", t["_id"], f"{label(f)} total", fmt(t[f]), fmt(exp), fix, gap if is_money else None)

        def s(f, rs=rows):
            v = [r[f] for r in rs if r.get(f) is not None]
            return sum(v) if v else None

        planned = s("impressions") is None and s("planned_impressions") is not None
        cf = next((f for f in (("budget", "net", "total_cost", "gross") if planned else
                               ("spend", "budget", "net", "total_cost", "gross")) if s(f) is not None), None)
        imp = "planned_impressions" if planned else "impressions"
        defs = {"cpm": (cf, imp, 1000), "cpc": (cf, "clicks", 1), "cpc_all": (cf, "clicks_all", 1),
                "cpa": (cf, "conversions", 1), "cpv": (cf, "views", 1), "cpcv": (cf, "completed_views", 1),
                "ctr": ("clicks", imp, 100), "ctr_all": ("clicks_all", imp, 100),
                "cvr": ("conversions", "clicks", 100), "vcr": ("completed_views", "views", 100),
                "roas": ("revenue", cf, 1), "planned_cpm": ("budget", "planned_impressions", 1000)}
        paid = [r for r in rows if self.kind(r) not in ("added value", "flat fee")]
        for f, (a, b, k) in defs.items():
            if t.get(f) is None or a is None or not s(b) or s(a) is None:
                continue
            self.checks["totals"] += 1
            # Only rows that have both sides count toward the blend.
            both = [r for r in rows if r.get(a) is not None and r.get(b)]
            options = [s(a) / s(b) * k]
            for subset in (both, [r for r in both if r in paid]):
                if subset and s(b, subset):
                    options.append(s(a, subset) / s(b, subset) * k)
            if any(self.close(f, t[f], o) for o in options):
                continue
            row_rates = [r[f] for r in rows if r.get(f) is not None]
            avg = sum(row_rates) / len(row_rates) if row_rates else None
            averaged = avg is not None and self.close(f, t[f], avg)
            self.add("High", t["_id"], f"Blended {label(f)}", show(f, t[f]), show(f, options[0]),
                     ("This averages the row rates. " if averaged else "") +
                     "Divide the totals instead, so big rows count more.")
        reach = [r["reach"] for r in rows if r.get("reach")]
        if t.get("reach") and reach:
            self.checks["totals"] += 1
            if len(reach) > 1 and abs(t["reach"] - sum(reach)) <= max(1, 1e-6 * sum(reach)):
                self.add("Medium", t["_id"], "Reach total", f"{t['reach']:,.0f}", "Deduplicated reach",
                         "This is a straight sum, so people reached twice are counted twice. "
                         "Pull deduplicated reach or leave it blank.")
            elif t["reach"] > sum(reach) + 1 or t["reach"] < max(reach) - 1:
                self.add("High", t["_id"], "Reach total", f"{t['reach']:,.0f}",
                         f"{max(reach):,.0f} to {sum(reach):,.0f}",
                         "Total reach can't be below the largest row or above the sum.")
            imps = t.get("impressions") or s(imp)
            if imps and t.get("frequency") is not None:
                self.compare(t, "frequency", imps / t["reach"], "total impressions / total reach")

    def splits(self):
        if not self.months:
            return
        line_gap = 0
        for r in self.rows:
            vals = [v for v in r["_m"].values() if v is not None]
            f = next((k for k in ("budget", "net", "gross", "total_cost") if r.get(k) is not None), None)
            if vals and f:
                self.checks["totals"] += 1
                gap = sum(vals) - r[f]
                if r["_total"] and line_gap and abs(gap - line_gap) <= 1:
                    continue  # already reported on the lines that cause it
                if abs(gap) > max(1.0, 1e-6 * abs(r[f])):
                    line_gap += gap
                    self.add("High", r["_id"], "Monthly split", money(sum(vals)), money(r[f]),
                             f"The months don't add up to the {label(f).lower()}.", sum(vals) - r[f])
            if vals and r["_total"]:
                for ym in r["_m"]:
                    col = [x["_m"][ym] for x in self.lines if x["_m"].get(ym) is not None]
                    if r is [x for x in self.rows if x["_total"]][-1] and r["_m"][ym] is not None and col:
                        self.checks["totals"] += 1
                        if abs(sum(col) - r["_m"][ym]) > 1:
                            self.add("High", r["_id"], f"{calendar.month_abbr[ym[1]]} total", money(r["_m"][ym]),
                                     money(sum(col)), "The month column doesn't add up.", r["_m"][ym] - sum(col))

    def outliers(self):
        for f in ("cpm", "cpc"):
            by = defaultdict(list)
            for r in self.lines:
                if r.get(f) and self.kind(r) not in ("added value", "flat fee"):
                    by[(r.get("channel") or "").lower()].append(r)
            for ch, rows in by.items():
                if len(rows) < 3:
                    continue
                self.checks["outliers"] += len(rows)
                for r in rows:
                    med = statistics.median(x[f] for x in rows if x is not r)
                    if med and (r[f] / med >= 8 or r[f] / med <= 1 / 8):
                        self.add("Medium", r["_id"], f"{label(f)} outlier", show(f, r[f]),
                                 f"About {show(f, med)}", f"Far from the other {ch or 'similar'} rows. "
                                 "Check for a decimal slip.")

    def duplicates(self):
        seen = {}
        for r in self.lines:
            if not self.cost(r)[1]:
                continue
            key = r["_raw"]
            self.checks["duplicates"] += 1
            if key in seen:
                self.add("High", r["_id"], "Duplicate row", f"Same as row {seen[key]}", "One row",
                         "Delete it or confirm it's a separate buy.", self.cost(r)[1])
            seen.setdefault(key, r["_n"])

    # -------- pacing
    def pacing_budget_field(self):
        for f in ("budget", "net", "gross"):
            if f in self.cols:
                return f
        return None

    def expected_share(self, r, as_of, budget=None):
        """Share of budget that should be spent by as_of, and how that was worked out."""
        s, e, b = r["start"], r["end"], r["budget"] if budget is None else budget
        total = (e - s).days + 1
        elapsed = max(0, min((as_of - s).days + 1, total))
        if r.get("planned_to_date") is not None:
            return r["planned_to_date"] / b, elapsed, total, "planned to date"
        months = {}
        for (y, m), v in r["_m"].items():
            if v is None:
                continue
            years = [y] if y else [yy for yy in range(s.year, e.year + 1)
                                   if dt.date(yy, m, 1) <= e and
                                   dt.date(yy, m, calendar.monthrange(yy, m)[1]) >= s]
            if len(years) == 1:
                months[(years[0], m)] = v
        if months and abs(sum(months.values()) - b) <= max(1, 0.001 * b):
            due = 0
            for (y, m), v in months.items():
                a = max(s, dt.date(y, m, 1))
                z = min(e, dt.date(y, m, calendar.monthrange(y, m)[1]))
                n = (z - a).days + 1
                if n > 0:
                    due += v * max(0, min((as_of - a).days + 1, n)) / n
            return due / b, elapsed, total, "monthly plan"
        return elapsed / total, elapsed, total, "even daily"

    def pace(self):
        budget_field = self.pacing_budget_field()
        if "spend" not in self.cols:
            return
        if not budget_field or not {"start", "end"} <= set(self.cols):
            if budget_field and "spend" in self.cols and not {"start", "end"} <= set(self.cols):
                self.skip("Pacing: needs flight start and end dates.")
            elif not budget_field and {"start", "end"} <= set(self.cols):
                self.skip("Pacing: needs a Budget column, or Net Cost / Gross Cost if Budget is absent.")
            elif not budget_field:
                self.skip("Pacing: needs a budget and flight start and end dates.")
            return
        if budget_field != "budget":
            self.assumptions.append(
                f"Pacing used {self.headers[budget_field]} as the budget because there is no Budget column.")
        th = self.a.threshold / 100
        missing = False
        for r in self.lines:
            as_of = self.a.as_of or r.get("as_of")
            budget = r.get(budget_field)
            if r.get("spend") is None or budget is None or not r.get("start") or not r.get("end") \
                    or r["end"] < r["start"]:
                continue
            if budget == 0:
                if r["spend"] > 0:
                    self.checks["pacing"] += 1
                    self.add("High", r["_id"], "Pacing", money(r["spend"]), "$0.00 budget",
                             "Spend is above a $0 budget. Set the budget or stop the spend.", r["spend"])
                continue
            if not as_of:
                missing = True
                continue
            share, elapsed, total, basis = self.expected_share(r, as_of, budget)
            spend = r["spend"]
            self.checks["pacing"] += 1
            if elapsed == 0:
                if spend > 0:
                    self.add("High", r["_id"], "Spend before launch", money(spend), "$0.00",
                             f"Flight starts {r['start']}. Check the dates or the live status.", spend)
                continue
            if not share:
                if spend > 0:
                    self.add("Medium", r["_id"], "Pacing", money(spend), "$0.00",
                             "Nothing was planned by this date.", spend)
                continue
            left = total - elapsed
            index = spend / budget / share
            projected = budget * index if left else spend
            need = (budget - spend) / left if left else None
            self.pacing.append(dict(row=r["_id"], budget=budget, spend=spend, expected=share * budget,
                                    index=index, projected=projected, days_left=left, needed=need, basis=basis))
            if abs(index - 1) <= th + PACE_EPS:
                continue
            sev = "High" if abs(index - 1) > 2 * th + PACE_EPS else "Medium"
            over = index > 1
            if not left:
                fix = f"Flight is over. Finished {money(abs(budget - spend))} {'over' if over else 'under'} budget."
            elif spend >= budget:
                fix = f"Budget is already used up with {left} days left. Pause it or add budget."
            else:
                now = spend / elapsed
                fix = (f"{'Cut' if need < now else 'Raise'} daily spend from {money(now)} to {money(need)} "
                       f"for the last {left} days.")
            if elapsed <= 3 and left:
                sev, fix = "Low", "Only a few days in, so this may settle. " + fix
            self.add(sev, r["_id"], f"Pacing ({basis})", f"{index:.0%}", "100%", fix, projected - budget)
        if missing:
            self.skip("Pacing: no as-of date. Give the last day of spend in the data (--as-of).")
        elif not self.pacing and not any(f["check"].startswith("Pacing") or f["check"] == "Spend before launch"
                                         for f in self.findings):
            self.skip("Pacing: needs spend, a budget, and flight start and end dates on each row.")
        elif self.pacing:
            bases = {p["basis"] for p in self.pacing}
            when = self.a.as_of or "the date in each row"
            self.assumptions.append(f"Pacing counts spend through {when}, that day included.")
            if "even daily" in bases:
                self.assumptions.append("Rows marked 'even daily' have no monthly plan, so an even daily budget "
                                        "was assumed. If the flight is weighted, share the plan by month.")

    # -------- links and names
    PLATFORMS = {
        "Meta": r"\b(meta|facebook|instagram|fb|ig)\b", "TikTok": r"\b(tiktok|tik tok)\b",
        "Snapchat": r"\b(snap|snapchat)\b", "Pinterest": r"\b(pinterest|pin)\b", "Reddit": r"\breddit\b",
        "LinkedIn": r"\blinkedin\b", "X": r"\b(twitter|x)\b", "Google": r"\b(google|youtube|yt|adwords)\b",
        "Microsoft": r"\b(bing|microsoft)\b",
    }
    SOCIAL = {"Meta", "TikTok", "Snapchat", "Pinterest", "Reddit", "LinkedIn", "X"}
    MACRO = re.compile(r"\{\{.*?\}\}|\$\{.*?\}|%%.*?%%|\{[\w:.\-]+\}|__[A-Z0-9_]+__|\[[\w%]+\]")

    def platform(self, text):
        t = re.sub(r"[_\-/+.]", " ", (text or "").lower())
        hits = [p for p, rx in self.PLATFORMS.items() if re.search(rx, t)]
        return hits[0] if len(hits) == 1 else None

    def urls(self):
        rows = [r for r in self.lines if r.get("url") and r["url"].lower() not in BLANKS]
        if not rows:
            return
        tagged = any("utm_" in r["url"].lower() for r in rows)
        values = defaultdict(lambda: defaultdict(list))
        for r in rows:
            self.checks["links"] += 1
            raw = r["url"]
            u = self.MACRO.sub("MACRO", raw)
            bad = lambda check, fix, sev="High": self.add(sev, r["_id"], check, raw if len(raw) <= 90 else  # noqa: E731
                                                          raw[:87] + "...", "Working, tagged URL", fix)
            if re.search(r"\s", u):
                bad("Space in URL", "Replace spaces with %20 or a hyphen.")
                u = re.sub(r"\s", "%20", u)
            scheme = ""
            try:
                scheme = (urlsplit(raw).scheme or "").lower()
            except ValueError:
                scheme = ""
            if scheme and scheme not in ("http", "https"):
                bad("Non-http URL",
                    f"'{scheme}:' is not a web address. Use an https:// landing page, not {scheme}:.")
                continue
            if not re.match(r"https?://", u, re.I):
                bad("URL has no https://", "Add https:// to the front.", "Medium")
                u = "https://" + u
            if "&amp;" in u:
                bad("&amp; in URL", "Replace &amp; with &.")
                u = u.replace("&amp;", "&")
            if u.count("?") > 1:
                bad("Two ? in URL", "Use ? once, then & between parameters.")
                head, _, tail = u.partition("?")
                u = head + "?" + tail.replace("?", "&")
            try:
                parts = urlsplit(u)
            except ValueError:
                bad("Malformed URL", "The web address can't be read. Copy it again from the source.")
                continue
            if "utm_" in parts.fragment.lower():
                bad("UTMs after #", "Analytics won't read them there. Move the # part to the end, "
                    "or write # as %23 inside a value.")
            if "utm_" in parts.path.lower():
                bad("UTMs without ?", "Put a ? before the first parameter.")
            q, seen = {}, Counter()
            for piece in [p for p in (parts.query + "&" + parts.fragment).split("&") if p]:
                k, eq, v = piece.partition("=")
                if not eq:
                    if piece in parts.query.split("&"):
                        bad("Broken parameter", f"'{piece}' has no value. Write & as %26 inside a value.", "Medium")
                    continue
                if re.search(r"utm_(source|medium|campaign|content|term)=", v, re.I):
                    bad("Missing & between UTMs", f"Add & inside '{piece}'.")
                    glued = re.split(r"(?=utm_)", v, flags=re.I)
                    v = glued[0]
                    for g in glued[1:]:
                        gk, _, gv = g.partition("=")
                        q[gk.lower()] = gv
                if k != k.lower() and k.lower().startswith("utm_"):
                    bad("UTM parameter casing",
                        f"GA4 treats '{k}' and '{k.lower()}' as different parameters. Use lowercase names.",
                        "Medium")
                seen[k.lower()] += 1
                q[k.lower()] = v
            for k, n in seen.items():
                if n > 1 and k.startswith("utm_"):
                    bad(f"{k} used twice", "Keep one.")
            if tagged:
                core = [k for k in ("utm_source", "utm_medium", "utm_campaign") if not q.get(k)]
                if core:
                    bad("Missing UTMs", f"Add {', '.join(core)}. Other rows have them.")
            for k in ("utm_source", "utm_medium", "utm_campaign"):
                if q.get(k) and "MACRO" not in q[k]:
                    values[k][q[k].lower()].append((q[k], r))
            ch = self.platform(r.get("channel") or "") or self.platform(r.get("name") or "")
            src = self.platform(q.get("utm_source", ""))
            social = ch in self.SOCIAL or (not ch and "social" in (r.get("channel") or "").lower())
            if src and ((ch and src != ch) or (not ch and social and src not in self.SOCIAL)):
                bad("UTM source mismatch", f"utm_source={q['utm_source']} on a {ch or 'paid social'} row.")
            if social and re.search(r"search|sem", q.get("utm_medium", ""), re.I):
                bad("UTM medium mismatch", f"utm_medium={q['utm_medium']} on a paid social row.")
        for k, groups in values.items():
            for variants in groups.values():
                forms = Counter(v for v, _ in variants)
                if len(forms) > 1:
                    main = forms.most_common(1)[0][0]
                    for v, r in variants:
                        if v != main:
                            self.add("Medium", r["_id"], f"{k} casing", v, main,
                                     "GA4 is case-sensitive and will split these into two lines.")

    def naming(self):
        rows = [r for r in self.lines if len(r.get("name") or "") > 3]
        if len(rows) < 3:
            return
        delim = Counter()
        for r in rows:
            counts = {d: r["name"].count(d) for d in "_|"}
            d = max(counts, key=counts.get)
            if counts[d] >= 2:
                delim[(d, counts[d] + 1)] += 1
        if not delim:
            return
        (d, n), hits = delim.most_common(1)[0]
        if hits < 0.6 * len(rows):
            return
        std = [r for r in rows if r["name"].count(d) + 1 == n]
        spellings = defaultdict(Counter)
        for r in std:
            for i, tok in enumerate(r["name"].split(d)):
                spellings[(i, tok.lower())][tok] += 1
        for r in rows:
            self.checks["naming"] += 1
            if r not in std:
                self.add("Medium", r["_id"], "Naming", r["name"], f"{n} parts split by '{d}'",
                         "Match the other rows so reports group correctly.")
                continue
            for i, tok in enumerate(r["name"].split(d)):
                main = spellings[(i, tok.lower())].most_common(1)[0][0]
                if tok != main:
                    self.add("Low", r["_id"], "Naming case", tok, main, "Match the casing on other rows.")

    def currency(self):
        syms = {str(r[f].symbol) for r in self.rows for f in MONEY_FIELDS if r.get(f) is not None and r[f].symbol}
        syms = {{"USD": "$", "EUR": "\u20ac", "GBP": "\u00a3"}.get(x, x) for x in syms}
        if len(syms) > 1:
            self.add("High", "Whole sheet", "Mixed currencies", ", ".join(sorted(syms)), "One currency",
                     "Convert before adding anything up. Totals above mix them.")

    def note_missing(self):
        c = set(self.cols)
        has = lambda *f: any(x in c for x in f)  # noqa: E731
        cost = has("spend", "budget", "net", "gross", "total_cost")
        need = [
            ("cpm", cost and has("impressions", "planned_impressions"), "cost and impressions"),
            ("cpc", cost and has("clicks"), "cost and clicks"),
            ("cpc_all", cost and has("clicks_all"), "cost and clicks (all)"),
            ("cpa", cost and has("conversions"), "cost and conversions"),
            ("cpv", cost and has("views"), "cost and views"),
            ("cpcv", cost and has("completed_views"), "cost and completed views"),
            ("ctr", has("clicks") and has("impressions", "planned_impressions"), "clicks and impressions"),
            ("ctr_all", has("clicks_all") and has("impressions"), "clicks (all) and impressions"),
            ("cvr", has("conversions") and has("clicks"), "conversions and clicks"),
            ("vcr", has("completed_views") and has("views"), "completed views and views"),
            ("roas", has("revenue") and cost, "revenue and cost"),
            ("roi", has("revenue") and cost, "revenue and all costs"),
        ]
        for f, ok, what in need:
            if f in c and not ok:
                self.skip(f"{label(f)}: needs {what}.")
        if has("gross") and has("net") and not has("commission", "markup", "fee_pct"):
            self.skip("Gross to net: no commission, markup or fee % column.")
        if has("spend") and has("budget", "net", "gross") and not (has("start") and has("end")):
            self.skip("Pacing: needs flight start and end dates.")
        if has("spend") and has("start") and has("end") and not has("budget", "net", "gross"):
            self.skip("Pacing: needs a Budget column, or Net Cost / Gross Cost if Budget is absent.")
        if has("roi") and not has("fees", "total_cost", "cogs"):
            self.skip("ROI was checked on media cost only. No fee, total cost or COGS column.")

    # -------- output
    def result(self):
        n = Counter(f["severity"] for f in self.findings)
        return dict(sheet=self.sheet, rows=len(self.lines), checks=sum(self.checks.values()),
                    checks_by_type=dict(self.checks), rounding_only=self.rounded,
                    high=n["High"], medium=n["Medium"], low=n["Low"], columns=self.headers,
                    findings=self.findings, pacing=self.pacing, not_checked=self.skipped,
                    assumptions=self.assumptions)


def esc(s):
    return str(s).replace("|", "\\|").replace("\n", " ")


def markdown(res):
    out = []
    if res["sheet"]:
        out.append(f"## Tab: {res['sheet']}\n")
    total = res["high"] + res["medium"] + res["low"]
    cov = f"{res['rows']} rows, {res['checks']} checks"
    if total:
        out.append(f"**{total} issue{'s' if total != 1 else ''}: {res['high']} High, {res['medium']} Medium, "
                   f"{res['low']} Low** ({cov})")
        big = max((f for f in res["findings"] if f["impact"]), key=lambda f: f["impact"], default=None)
        if big:
            out.append(f"\nBiggest dollar item: {money(big['impact'])}, {esc(big['check'])}, {esc(big['row'])}")
        out += ["", "| Severity | Row | Check | Reported | Expected | $ impact | Fix |",
                "| --- | --- | --- | --- | --- | --- | --- |"]
        for f in res["findings"]:
            out.append("| " + " | ".join(esc(x) for x in (f["severity"], f["row"], f["check"], f["reported"],
                       f["expected"], money(f["impact"]) if f["impact"] else "", f["fix"])) + " |")
    else:
        out.append(f"**{'Rounding only' if res['rounding_only'] else 'Clean'}** ({cov})")
    if res["pacing"]:
        out += ["", "### Pacing", "| Row | Budget | Spent | Should be | Index | Projected | Days left | "
                "Needed per day | Basis |", "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
        for p in res["pacing"]:
            need = "Over budget" if p["needed"] is not None and p["needed"] < 0 else money(p["needed"])
            out.append("| " + " | ".join([esc(p["row"]), money(p["budget"]), money(p["spend"]), money(p["expected"]),
                       f"{p['index']:.0%}", money(p["projected"]), str(p["days_left"]), need, p["basis"]]) + " |")
    for title, items in (("Assumptions", res["assumptions"]), ("Not checked", res["not_checked"])):
        if items:
            out += ["", f"### {title}"] + [f"- {esc(i)}" for i in items]
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description="QA the math in a media plan, pacing tracker or campaign report.")
    p.add_argument("file")
    p.add_argument("--as-of", type=dt.date.fromisoformat, metavar="YYYY-MM-DD",
                   help="last day of spend included in the data")
    p.add_argument("--sheet", help="Excel tab to check (default: every visible tab)")
    p.add_argument("--threshold", type=float, default=5, help="pacing tolerance in percent (default 5)")
    p.add_argument("--click-only", action="store_true", help="conversions are click-through only")
    p.add_argument("--date-order", choices=["mdy", "dmy"])
    p.add_argument("--map", action="append", metavar="HEADER=FIELD", help="tell it what a column is")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    notes = []
    file_warnings = []
    try:
        if a.file.lower().endswith((".xlsx", ".xlsm")):
            tabs = read_excel(a.file, a.sheet, notes)
        else:
            rows, file_warnings = read_text(a.file)
            tabs = [("", rows, {})]
    except OSError as e:
        sys.exit(f"Can't open {a.file}: {e.strerror or e}")
    except (zipfile.BadZipFile, csv.Error) as e:
        sys.exit(f"Can't read {a.file}: the file is damaged or not a valid spreadsheet ({e}).")
    except Exception as e:
        if a.file.lower().endswith((".xlsx", ".xlsm")):
            sys.exit(f"Can't read {a.file}: the Excel file is damaged or not a real workbook.")
        raise
    results = []
    for title, rows, meta in tabs:
        audit = Audit(a, title, file_warnings)
        if not audit.load(rows, meta):
            notes.append(f"{'Tab ' + repr(title) if title else 'File'}: no table with at least three known "
                         "columns. Use --map to name them.")
            continue
        audit.run()
        results.append(audit.result())
    if a.json:
        print(json.dumps(dict(results=results, notes=notes), indent=2, default=str))
    else:
        print("\n\n".join(markdown(r) for r in results))
        if notes:
            print("\n### File notes\n" + "\n".join(f"- {n}" for n in notes))
    return 0 if results else 2


if __name__ == "__main__":
    sys.exit(main())
