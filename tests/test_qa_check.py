"""Run with: python3 -m unittest discover tests"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import qa_check  # noqa: E402

try:
    import openpyxl
except ImportError:
    openpyxl = None


def run_file(path, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = qa_check.main([path, "--json", *args])
    return code, json.loads(out.getvalue())


def run(text, *args, suffix=".csv", encoding="utf-8"):
    with tempfile.NamedTemporaryFile("w", suffix=suffix, delete=False, encoding=encoding, newline="") as f:
        f.write(text)
    try:
        return run_file(f.name, *args)[1]["results"][0]
    finally:
        os.unlink(f.name)


def found(res, check=None, sev=None):
    return [f for f in res["findings"] if (check is None or check in f["check"]) and sev in (None, f["severity"])]


class SevenFixes(unittest.TestCase):
    """The v1.0 rules that flagged correct data or missed real errors."""

    def test_1_view_through_is_a_low_note(self):
        csv = "Campaign,Spend,Clicks,Conversions\nRetargeting,5000,1200,1450\n"
        self.assertEqual(found(run(csv), "Conversions above clicks")[0]["severity"], "Low")
        self.assertEqual(found(run(csv, "--click-only"), "Conversions above clicks")[0]["severity"], "High")

    def test_2_reach_total_is_not_a_sum(self):
        head = "Campaign,Spend,Impressions,Reach\nA,100,12000000,4000000\nB,100,6000000,2500000\n"
        self.assertEqual(run(head + "Total,200,18000000,5100000\n")["findings"], [])
        self.assertTrue(found(run(head + "Total,200,18000000,6500000\n"), "Reach total", "Medium"))
        self.assertTrue(found(run(head + "Total,200,18000000,7000000\n"), "Reach total", "High"))
        self.assertTrue(found(run(head + "Total,200,18000000,3000000\n"), "Reach total", "High"))

    def test_3_small_unit_costs(self):
        self.assertTrue(found(run("Campaign,Spend,Video Views,CPV\nA,29000,1000000,$0.020\n"), "CPV", "High"))
        self.assertTrue(found(run("Campaign,Spend,Video Views,CPV\nA,29000,1000000,$0.02\n"), "CPV", "High"))
        self.assertEqual(run("Campaign,Spend,Video Views,CPV\nA,29000,1000000,$0.03\n")["findings"], [])

    def test_4_cpcv_uses_completed_views(self):
        head = "Campaign,Spend,Video Views,Completed Views,CPCV\n"
        self.assertEqual(run(head + "A,50000,2500000,1000000,0.05\n")["findings"], [])
        self.assertTrue(found(run(head + "A,50000,2500000,1000000,0.02\n"), "CPCV"))

    def test_5_pacing_needs_an_as_of_date(self):
        csv = "Campaign,Start Date,End Date,Budget,Spend\nA,2026-04-01,2026-04-30,300000,100000\n"
        res = run(csv)
        self.assertEqual(res["pacing"], [])
        self.assertTrue(any("as-of" in s for s in res["not_checked"]))
        self.assertAlmostEqual(run(csv, "--as-of", "2026-04-10")["pacing"][0]["index"], 1.0)
        self.assertAlmostEqual(run(csv, "--as-of", "2026-04-09")["pacing"][0]["index"], 10 / 9)

    def test_6_weighted_flights_use_the_plan(self):
        csv = ("Campaign,Start Date,End Date,Budget,Jan,Feb,Spend\n"
               "A,2026-01-01,2026-02-28,100000,20000,80000,20000\n")
        res = run(csv, "--as-of", "2026-01-31")
        self.assertAlmostEqual(res["pacing"][0]["index"], 1.0)
        self.assertEqual(res["findings"], [])

    def test_6b_planned_to_date_column(self):
        csv = ("Campaign,Start Date,End Date,Budget,Planned to Date,Spend\n"
               "A,2026-01-01,2026-02-28,100000,20000,20000\n")
        self.assertAlmostEqual(run(csv, "--as-of", "2026-01-31")["pacing"][0]["index"], 1.0)

    def test_7_roi_counts_each_cost_once(self):
        head = "Campaign,Spend,COGS,Revenue,ROI\n"
        self.assertEqual(run(head + "A,100000,200000,500000,66.67%\n")["findings"], [])
        self.assertTrue(found(run(head + "A,100000,200000,500000,0%\n"), "ROI"))
        self.assertTrue(found(run(head + "A,100000,200000,500000,500%\n"), "ROAS labeled as ROI"))
        self.assertTrue(found(run(head + "A,100000,200000,500000,400%\n"), "ROI leaves out costs"))


class Math(unittest.TestCase):
    def test_blended_rate_must_be_weighted(self):
        head = "Campaign,Spend,Impressions,CPM\nA,100000,20000000,5\nB,20000,1000000,20\n"
        self.assertIn("averages", found(run(head + "Total,120000,21000000,12.50\n"), "Blended CPM")[0]["fix"])
        self.assertEqual(run(head + "Total,120000,21000000,5.71\n")["findings"], [])

    def test_subtotals_and_grand_total(self):
        csv = ("Campaign,Spend,Impressions,Clicks\nA,100,1000,10\nB,200,1000,10\nMeta Subtotal,300,2000,20\n"
               "C,50,1000,10\nD,50,1000,10\nTikTok Subtotal,100,2000,20\nGrand Total,400,4000,40\n")
        self.assertEqual(run(csv)["findings"], [])
        self.assertTrue(found(run(csv.replace("Grand Total,400", "Grand Total,300")), "Spend total", "High"))

    def test_a_line_can_start_with_total(self):
        csv = "Campaign,Spend,Impressions\nTotal Wine,100,1000\nCostco,200,1000\nTotal,300,2000\n"
        res = run(csv)
        self.assertEqual((res["rows"], res["findings"]), (2, []))
        for name in ("Total: Campaigns", "Grand Total", "Total Meta", "TOTALS", "Q1 Subtotal", "Total (net)"):
            self.assertTrue(qa_check.TOTAL_RE.search(name), name)

    def test_zero_rows_are_not_duplicates(self):
        csv = "Day,Campaign,Spend,Impressions\n1,A,0,0\n1,A,0,0\n1,B,5,10\n2,B,5,10\n"
        self.assertEqual(run(csv)["findings"], [])

    def test_commission_and_markup(self):
        head = "Placement,Net,Commission %,Gross\n"
        self.assertEqual(run(head + "A,100000,15%,117647.06\n")["findings"], [])
        self.assertAlmostEqual(found(run(head + "A,100000,15%,115000\n"), "Gross-up")[0]["impact"], 2647.06)
        self.assertEqual(run("Placement,Net,Markup %,Gross\nA,100000,15%,115000\n")["findings"], [])

    def test_ctr_scale(self):
        head = "Campaign,Impressions,Clicks,CTR\n"
        for ctr in ("1.20%", "1.20", "0.012"):
            self.assertEqual(run(head + f"A,100000,1200,{ctr}\n")["findings"], [], ctr)
        self.assertIn("100x", found(run(head + "A,1000000,200,2%\n"), "CTR")[0]["fix"])

    def test_flat_fee_and_added_value_skip_cost_rates(self):
        csv = ("Placement,Buy Type,Budget,Impressions,CPM\nTakeover,Flat Fee,15000,3000000,7\n"
               "Bonus,Added Value,0,500000,7\nCore,CPM,7000,1000000,7\n")
        res = run(csv)
        self.assertEqual(res["findings"], [])
        self.assertEqual(len([s for s in res["not_checked"] if "skipped because" in s]), 2)

    def test_gross_basis_is_a_note(self):
        csv = "Placement,Net,Gross,Impressions,CPM\nA,85000,100000,10000000,10\n"
        self.assertEqual(found(run(csv), "CPM")[0]["severity"], "Low")

    def test_number_formats(self):
        csv = 'Campaign,Spend,Impressions,CPM\nA,"$1,200.50",1.2M,$1.00\nB,"1.200,50 €","1,200,000",1.00\n'
        self.assertEqual([f["check"] for f in run(csv)["findings"]], ["Mixed currencies"])

    def test_zero_and_blank_do_not_crash(self):
        csv = "Campaign,Budget,Spend,Impressions,Clicks,Conversions,CPM,CTR,CPA\nA,0,0,0,0,0,,,\nB,,,,,,-,N/A,TBD\nC,10,5,,,,,,\n"
        self.assertEqual(run(csv)["findings"], [])

    def test_duplicates(self):
        csv = "Campaign,Spend,Impressions\nA,100,1000\nA,100,1000\n"
        self.assertTrue(found(run(csv), "Duplicate row"))


class Dates(unittest.TestCase):
    head = "Campaign,Start Date,End Date,Budget,Spend\n"

    def test_end_before_start(self):
        self.assertTrue(found(run(self.head + "A,2026-03-01,2026-02-01,100,1\n", "--as-of", "2026-02-10"), "End before"))

    def test_day_counts(self):
        head = "Campaign,Start Date,End Date,Flight Days,Budget\n"
        res = run(head + "A,1/1/2026,1/31/2026,30,100\nB,2/1/2026,2/28/2026,27,100\n")
        self.assertEqual([f["row"] for f in found(res, "Flight days")], ["All 2 rows"])

    def test_gap_and_overlap(self):
        res = run(self.head + "Prospecting W1,2026-01-01,2026-01-10,100,\nProspecting W2,2026-01-15,2026-01-20,100,\n"
                  "Prospecting W3,2026-01-18,2026-01-25,100,\n")
        self.assertEqual([f["check"] for f in res["findings"]], ["Gap between flights", "Overlapping flights"])

    def test_not_started_ended_and_overspent(self):
        res = run(self.head + "Early,2026-05-01,2026-05-31,100,10\nDone,2026-03-01,2026-03-31,1000,800\n"
                  "Blown,2026-04-01,2026-04-30,1000,1200\n", "--as-of", "2026-04-10")
        self.assertTrue(found(res, "Spend before launch"))
        fixes = " ".join(f["fix"] for f in res["findings"])
        self.assertIn("Flight is over. Finished $200.00 under", fixes)
        self.assertIn("already used up", fixes)

    def test_first_days_are_low(self):
        res = run(self.head + "A,2026-04-01,2026-04-30,3000,150\n", "--as-of", "2026-04-02")
        self.assertEqual(found(res, "Pacing")[0]["severity"], "Low")

    def test_day_first_dates(self):
        res = run(self.head + "A,01/04/2026,30/04/2026,300,100\n", "--as-of", "2026-04-10")
        self.assertAlmostEqual(res["pacing"][0]["index"], 1.0)


class Links(unittest.TestCase):
    good = "https://x.example/p?utm_source=facebook&utm_medium=paid_social&utm_campaign=q1"

    def check(self, url, channel="Meta"):
        csv = f'Placement,Platform,Budget,URL\nA,Meta,1,{self.good}\nB,{channel},1,"{url}"\n'
        return [f["check"] for f in run(csv)["findings"]]

    def test_macros_are_fine(self):
        for m in ("{{campaign.name}}", "__CAMPAIGN_NAME__", "{campaignid}", "%%CACHEBUSTER%%", "{{ad.name}}"):
            self.assertEqual(self.check(self.good + "&utm_content=" + m), [], m)

    def test_broken_urls(self):
        base = "https://x.example/p?utm_source=facebook&utm_medium=paid_social"
        self.assertIn("Two ? in URL", self.check(self.good.replace("&utm_medium", "?utm_medium")))
        self.assertIn("Missing UTMs", self.check(base))
        self.assertIn("Missing & between UTMs", self.check(base + "utm_campaign=q1"))
        self.assertIn("Space in URL", self.check(self.good + " sale"))
        self.assertIn("UTMs after #", self.check(self.good.replace("?", "#top?")))
        self.assertIn("UTMs without ?", self.check(self.good.replace("?", "&")))
        self.assertIn("Broken parameter", self.check(self.good + "&utm_content=buy&save"))
        self.assertIn("utm_campaign casing", self.check(self.good.replace("=q1", "=Q1")))

    def test_malformed_url_does_not_crash(self):
        self.assertIn("Malformed URL", self.check("https://[bad?utm_source=x"))

    def test_channel_mismatch(self):
        self.assertIn("UTM source mismatch", self.check(self.good, "TikTok"))
        self.assertIn("UTM source mismatch", self.check(self.good.replace("facebook", "google"), "Paid Social"))
        self.assertEqual(self.check(self.good.replace("facebook", "ig")), [])

    def test_naming(self):
        csv = "Campaign,Spend,Impressions\nHPC_Q1_Meta,1,1\nHPC_Q1_TikTok,1,1\nHPC_q1_Snap,1,1\nHPC-Q1-Reddit,1,1\n"
        self.assertEqual(sorted(f["check"] for f in run(csv)["findings"]), ["Naming", "Naming case"])


class RealExports(unittest.TestCase):
    def test_meta_export(self):
        csv = ('"Campaign name","Amount spent (USD)",Impressions,Reach,Frequency,"Link clicks","Clicks (all)",'
               '"CTR (link click-through rate)","CTR (all)","CPC (cost per link click)","CPC (all)",'
               '"CPM (cost per 1,000 impressions)",Results,"Cost per result","Reporting starts","Reporting ends"\n'
               'A,1000,200000,100000,2,2000,3000,1,1.5,0.5,0.33333333,5,50,20,2026-01-01,2026-01-31\n')
        res = run(csv, encoding="utf-8-sig")
        self.assertEqual(res["findings"], [])
        self.assertGreaterEqual(res["checks_by_type"]["math"], 7)

    def test_meta_unnamed_summary_row(self):
        head = "Campaign name,Amount spent (USD),Impressions,Reach,CPM\n"
        res = run(head + ",300,30000,15000,10\nA,100,10000,8000,10\nB,200,20000,12000,10\n")
        self.assertEqual((res["rows"], res["findings"]), (2, []))
        self.assertTrue(found(run(head + ",300,31000,15000,10\nA,100,10000,8000,10\nB,200,20000,12000,10\n"),
                              "Impressions total"))

    def test_google_export(self):
        csv = ("Campaign,Cost,Impr.,Clicks,CTR,Avg. CPC,Conversions,Cost / conv.,Conv. rate,Conv. value,Conv. value / cost\n"
               '"Brand",1000.00,"20,000",500,2.50%,2.00,25.00,40.00,5.00%,4000.00,4.00\n')
        res = run(csv)
        self.assertEqual(res["findings"], [])
        self.assertGreaterEqual(res["checks_by_type"]["math"], 5)

    def test_markdown_and_tsv(self):
        md = "Hi, see below\n\n| Campaign | Spend | Impressions | CPM |\n|---|---:|---|---|\n| A | $100 | 10,000 | $12.00 |\n"
        self.assertTrue(found(run(md, suffix=".md"), "CPM"))
        self.assertTrue(found(run("Campaign\tSpend\tImpressions\tCPM\nA\t$100\t10,000\t$12.00\n", suffix=".txt"), "CPM"))

    def test_title_rows_above_header(self):
        csv = "Q1 Plan,,,\n,,,\nCampaign,Spend,Impressions,CPM\nA,100,10000,10\n"
        self.assertEqual(run(csv)["rows"], 1)

    def test_map(self):
        csv = "Thing,Dollars,Impressions,CPM\nA,100,10000,12\n"
        self.assertTrue(found(run(csv, "--map", "Dollars=spend"), "CPM"))

    @unittest.skipUnless(openpyxl, "openpyxl not installed")
    def test_excel(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Plan"
        for row in (["Campaign", "Spend", "Impressions", "Clicks", "CTR", "CPM"],
                    ["A", 1000, 200000, 2000, 0.01, 5], ["B", 1000, 100000, 1000, 0.01, "#DIV/0!"],
                    ["Total", 1000, 300000, 3000, 0.01, 6.67]):
            ws.append(row)
        for r in (2, 3, 4):
            ws.cell(r, 5).number_format = "0.00%"
        ws.row_dimensions[3].hidden = True
        wb.create_sheet("Old").sheet_state = "hidden"
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "plan.xlsx")
            wb.save(p)
            _, res = run_file(p)
        checks = [f["check"] for f in res["results"][0]["findings"]]
        self.assertIn("Broken formula", checks)
        self.assertIn("Spend total", checks)
        self.assertNotIn("CTR", checks)
        self.assertTrue(any("Hidden tab" in n for n in res["notes"]))
        self.assertTrue(any("hidden rows" in n for n in res["notes"]))


class V11EdgeCases(unittest.TestCase):
    """Bugs and polish items from the v1.1 review."""

    def test_net_cost_pacing_fallback(self):
        csv = "Campaign,Start Date,End Date,Net Cost,Spend\nA,2026-04-01,2026-04-30,300000,100000\n"
        res = run(csv, "--as-of", "2026-04-10")
        self.assertEqual(len(res["pacing"]), 1)
        self.assertAlmostEqual(res["pacing"][0]["index"], 1.0)
        self.assertFalse(any("budget" in s.lower() and "pacing" in s.lower() for s in res["not_checked"]))

    def test_gross_cost_pacing_fallback_when_net_absent(self):
        csv = "Campaign,Start Date,End Date,Gross Cost,Spend\nA,2026-04-01,2026-04-30,300000,100000\n"
        res = run(csv, "--as-of", "2026-04-10")
        self.assertEqual(len(res["pacing"]), 1)
        self.assertAlmostEqual(res["pacing"][0]["index"], 1.0)

    def test_zero_budget_with_spend_is_flagged(self):
        csv = "Campaign,Start Date,End Date,Budget,Spend\nA,2026-04-01,2026-04-30,0,5000\n"
        res = run(csv, "--as-of", "2026-04-10")
        hits = found(res, "budget") + found(res, "Pacing")
        self.assertTrue(hits, res["findings"])
        self.assertTrue(any("0" in (f["reported"] + f["expected"] + f["fix"]) for f in hits))

    def test_skipped_pacing_missing_budget_listed(self):
        csv = "Campaign,Start Date,End Date,Spend,Impressions\nA,2026-04-01,2026-04-30,100,10000\n"
        res = run(csv, "--as-of", "2026-04-10")
        self.assertEqual(res["pacing"], [])
        self.assertTrue(any("pacing" in s.lower() and "budget" in s.lower() for s in res["not_checked"]),
                        res["not_checked"])

    def test_skipped_pacing_missing_dates_listed(self):
        csv = "Campaign,Budget,Spend,Impressions\nA,1000,100,10000\n"
        res = run(csv)
        self.assertTrue(any("pacing" in s.lower() and "date" in s.lower() for s in res["not_checked"]),
                        res["not_checked"])

    def test_skipped_pacing_missing_as_of_listed(self):
        csv = "Campaign,Start Date,End Date,Budget,Spend\nA,2026-04-01,2026-04-30,3000,1000\n"
        res = run(csv)
        self.assertEqual(res["pacing"], [])
        self.assertTrue(any("as-of" in s.lower() or "as of" in s.lower() for s in res["not_checked"]),
                        res["not_checked"])

    def test_tech_fee_pct_without_gross(self):
        bad = "Placement,Net,Tech Fee %,Tech Fees\nA,100000,10%,5000\n"
        good = "Placement,Net,Tech Fee %,Tech Fees\nA,100000,10%,10000\n"
        self.assertTrue(found(run(bad), "Fee") or found(run(bad), "fee"), run(bad)["findings"])
        self.assertEqual(run(good)["findings"], [])

    def test_stacked_fee_columns(self):
        head = "Placement,Net,Ad Serving Fee,Verification Fee,Tech Fee,DSP Fee,Data Fee,Total Cost\n"
        good = head + "A,100000,1000,500,2000,1500,1000,106000\n"
        bad = head + "A,100000,1000,500,2000,1500,1000,100000\n"
        self.assertEqual(run(good)["findings"], [])
        self.assertTrue(found(run(bad), "Media + fees"), run(bad)["findings"])

    def test_zero_denominator_reported_rate(self):
        csv = "Campaign,Spend,Impressions,CPM\nA,100,0,10\n"
        res = run(csv)
        hits = found(res, "CPM") + found(res, "zero") + found(res, "denominator")
        self.assertTrue(hits, res["findings"])

    def test_nan_and_inf_cells_are_flagged(self):
        for token in ("NaN", "nan", "inf", "-inf", "Infinity"):
            csv = f"Campaign,Spend,Impressions,CPM\nA,{token},10000,10\n"
            res = run(csv)
            blob = " ".join(f["check"] + f["reported"] + f["fix"] for f in res["findings"]).lower()
            notes = " ".join(res["not_checked"]).lower()
            self.assertTrue("nan" in blob or "inf" in blob or "unreadable" in blob or
                            "nan" in notes or "inf" in notes, (token, res["findings"], res["not_checked"]))

    @unittest.skipUnless(openpyxl, "openpyxl not installed")
    def test_excel_nan_and_inf_cells_are_flagged(self):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Campaign", "Spend", "Impressions", "CPM"])
        # openpyxl drops IEEE NaN/inf on save, so store the same tokens as text.
        ws.append(["A", "NaN", 10000, 10])
        ws.append(["B", "inf", 10000, 10])
        ws.append(["C", "-inf", 10000, 10])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "nan.xlsx")
            wb.save(p)
            _, payload = run_file(p)
        findings = payload["results"][0]["findings"]
        blob = " ".join(f["check"] + f["reported"] + f["fix"] for f in findings).lower()
        self.assertTrue("nan" in blob or "inf" in blob or "unreadable" in blob, findings)

    def test_exact_five_percent_pacing_is_not_medium(self):
        csv = "Campaign,Start Date,End Date,Budget,Spend\nA,2026-04-01,2026-04-30,3000,1050\n"
        res = run(csv, "--as-of", "2026-04-10")
        self.assertAlmostEqual(res["pacing"][0]["index"], 1.05)
        self.assertFalse(found(res, "Pacing"), res["findings"])

    def test_exact_ten_percent_pacing_is_medium_not_high(self):
        csv = "Campaign,Start Date,End Date,Budget,Spend\nA,2026-04-01,2026-04-30,3000,1100\n"
        res = run(csv, "--as-of", "2026-04-10")
        self.assertAlmostEqual(res["pacing"][0]["index"], 1.10)
        hits = found(res, "Pacing")
        self.assertTrue(hits, res["findings"])
        self.assertEqual(hits[0]["severity"], "Medium")

    def test_float_sensitive_five_percent_bound(self):
        # 10/31 of 10000, then 5% over: abs(index-1) is 0.050000000000000044 without epsilon.
        spend = 10000 * (10 / 31) * 1.05
        csv = f"Campaign,Start Date,End Date,Budget,Spend\nA,2026-01-01,2026-01-31,10000,{spend}\n"
        res = run(csv, "--as-of", "2026-01-10")
        self.assertFalse(found(res, "Pacing"), res["findings"])

    def test_malformed_xlsx_prints_clean_error(self):
        with tempfile.NamedTemporaryFile("wb", suffix=".xlsx", delete=False) as f:
            f.write(b"this is not a zip")
            path = f.name
        try:
            err = io.StringIO()
            out = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
                with self.assertRaises(SystemExit) as cm:
                    qa_check.main([path])
            self.assertNotEqual(cm.exception.code, 0)
            msg = str(cm.exception.code) + err.getvalue() + out.getvalue()
            # sys.exit("message") stores the message in code
            text = str(cm.exception)
            self.assertNotIn("Traceback", text)
            self.assertNotIn("BadZipFile", text)
            self.assertTrue(any(w in text.lower() for w in ("excel", "xlsx", "workbook", "damaged", "corrupt", "can't", "cannot")),
                            text)
        finally:
            os.unlink(path)

    def test_malformed_csv_unclosed_quote_is_warned(self):
        csv = 'Campaign,Spend,Impressions,CPM\nA,100,10000,10\nB,"200,20000,10\n'
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8", newline="") as f:
            f.write(csv)
            path = f.name
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = qa_check.main([path])
            report = out.getvalue()
            self.assertNotIn("**Clean**", report)
            self.assertTrue(any(w in report.lower() for w in ("malformed", "unclosed", "quote", "truncat", "csv")),
                            report)
            self.assertIn(code, (0, 1, 2))
        finally:
            os.unlink(path)

    def test_roi_eight_without_percent_uses_revenue_cost(self):
        # True ROI is 8%. Bare 8 must not be scaled to 800%.
        ok = "Campaign,Spend,Revenue,ROI\nA,100,108,8\n"
        self.assertEqual(found(run(ok), "ROI"), [], run(ok)["findings"])
        # True ROI is 800%. Bare 8 can still match 800% when the math says so.
        as_ratio = "Campaign,Spend,Revenue,ROI\nA,100,900,8\n"
        self.assertEqual(found(run(as_ratio), "ROI"), [], run(as_ratio)["findings"])
        # Wrong either way should still flag.
        bad = "Campaign,Spend,Revenue,ROI\nA,100,108,50\n"
        self.assertTrue(found(run(bad), "ROI"), run(bad)["findings"])

    def test_uppercase_utm_parameter_names(self):
        good = "https://x.example/p?utm_source=facebook&utm_medium=paid_social&utm_campaign=q1"
        bad = "https://x.example/p?UTM_SOURCE=facebook&utm_medium=paid_social&utm_campaign=q1"
        csv = f'Placement,Platform,Budget,URL\nA,Meta,1,{good}\nB,Meta,1,{bad}\n'
        checks = [f["check"] + " " + f["fix"] for f in run(csv)["findings"]]
        blob = " ".join(checks).lower()
        self.assertTrue("utm" in blob and ("upper" in blob or "casing" in blob or "case" in blob or "utm_source" in blob),
                        checks)

    def test_zero_cost_roi_and_zero_reach_frequency(self):
        roi = run("Campaign,Spend,Revenue,ROI\nA,0,100,50%\n")
        self.assertTrue(found(roi, "ROI") or found(roi, "zero"), roi["findings"])
        freq = run("Campaign,Impressions,Reach,Frequency\nA,1000,0,2\n")
        self.assertTrue(found(freq, "Frequency") or found(freq, "zero") or found(freq, "Reach"),
                        freq["findings"])

    def test_tech_fee_dollars_checked_when_gross_present(self):
        csv = "Placement,Net,Gross,Tech Fee %,Tech Fees\nA,100000,110000,10%,5000\n"
        res = run(csv)
        self.assertTrue(found(res, "Fee") or found(res, "fee"), res["findings"])

    def test_blank_date_cells_list_skipped_pacing(self):
        csv = "Campaign,Start Date,End Date,Budget,Spend\nA,,,3000,1000\n"
        res = run(csv, "--as-of", "2026-04-10")
        self.assertEqual(res["pacing"], [])
        self.assertTrue(any("pacing" in s.lower() for s in res["not_checked"]), res["not_checked"])

    def test_overflow_number_is_flagged(self):
        res = run("Campaign,Spend,Impressions,CPM\nA,1e309,10000,10\n")
        blob = " ".join(f["check"] + f["reported"] for f in res["findings"]).lower()
        self.assertTrue("unreadable" in blob or "inf" in blob, res["findings"])

    def test_non_http_url_warning(self):
        good = "https://x.example/p?utm_source=facebook&utm_medium=paid_social&utm_campaign=q1"
        csv = f'Placement,Platform,Budget,URL\nA,Meta,1,{good}\nB,Meta,1,javascript:alert(1)\n'
        findings = run(csv)["findings"]
        blob = " ".join(f["check"] + " " + f["fix"] for f in findings).lower()
        self.assertTrue("javascript" in blob or "non-http" in blob or "not an http" in blob or "http(s)" in blob,
                        findings)
        self.assertFalse(any("add https://" in f["fix"].lower() and "javascript" in f["reported"].lower()
                             for f in findings), findings)


class Samples(unittest.TestCase):
    """The examples folder is the demo, so the documented output must stay true."""

    def report(self, name, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            qa_check.main([os.path.join(ROOT, "examples", name), *args])
        return out.getvalue()

    def test_expected_output(self):
        for name, args in (("sample-plan", []), ("sample-tracker", ["--as-of", "2026-02-14"])):
            with open(os.path.join(ROOT, "examples", name + "-expected.md"), encoding="utf-8") as f:
                self.assertEqual(self.report(name + ".csv", *args), f.read(), name)

    def test_zip_matches_source(self):
        with zipfile.ZipFile(os.path.join(ROOT, "dist", "media-ops-qa.zip")) as z:
            self.assertIn("media-ops-qa/SKILL.md", z.namelist())
            for n in z.namelist():
                with open(os.path.join(ROOT, n.split("/", 1)[1]), "rb") as f:
                    self.assertEqual(z.read(n), f.read(), f"{n} is stale. Run python3 scripts/build_zip.py")


if __name__ == "__main__":
    unittest.main()
