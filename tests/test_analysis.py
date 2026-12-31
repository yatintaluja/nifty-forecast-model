"""The market note is generated, so these tests are the only thing between a code change and a
page a person reads. They check the note's contract with the page, the honesty rules it claims
(sources listed, gaps named, judgment labelled), and that it quotes the model rather than
recomputing it. No network: the inputs are built here.
"""
import datetime as dt
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import analysis  # noqa: E402
import run_analysis  # noqa: E402

IST = analysis.IST
PAGE = ROOT / "web" / "analysis" / "index.html"


def sessions(values, end=dt.date(2026, 12, 24)):
    """A series of closes on consecutive trading days, ending on `end`."""
    days, day = [], end
    while len(days) < len(values):
        if day.weekday() < 5:
            days.append(day)
        day -= dt.timedelta(days=1)
    return list(zip(reversed(days), values, strict=False))


def inputs():
    """A plausible Monday: Nifty down a little on Friday, oil and yields up overnight."""
    ind = {
        "nifty": sessions([24800, 24950, 25100, 25240, 25330, 25280.40]),
        "vix": sessions([13.2, 13.0, 12.9, 12.8, 12.7, 12.65]),
        "bank": sessions([56000, 56300, 56500, 56650, 56700, 56620]),
        "it": sessions([38000, 38200, 38100, 38300, 38500, 38640]),
        "auto": sessions([24000, 24100, 24050, 23900, 23800, 23760]),
        "fmcg": sessions([55000, 55100, 55200, 55300, 55400, 55440]),
        "metal": sessions([9000, 9100, 9200, 9250, 9300, 9340]),
        "pharma": sessions([21000, 21050, 21100, 21080, 21120, 21150]),
        "energy": sessions([35000, 35200, 35100, 35050, 34900, 34820]),
        "realty": sessions([950, 955, 960, 958, 952, 949]),
        "psubank": sessions([6000, 6050, 6100, 6080, 6060, 6050]),
    }
    world = {
        "spx": sessions([6800, 6820, 6850, 6830, 6810, 6790]),
        "ndq": sessions([23000, 23100, 23200, 23150, 23050, 22980]),
        "tnx": sessions([4.10, 4.12, 4.15, 4.18, 4.20, 4.27]),
        "dxy": sessions([99.1, 99.2, 99.0, 99.3, 99.4, 99.6]),
        "usdinr": sessions([88.10, 88.15, 88.20, 88.25, 88.30, 88.38]),
        "brent": sessions([62.0, 62.4, 62.9, 63.2, 63.5, 64.6]),
        "gold": sessions([4200, 4210, 4225, 4215, 4230, 4240]),
    }
    news = [
        {"title": "RBI holds repo rate, flags food inflation risk", "url": "https://example.com/a",
         "source": "Mint - Markets", "at": "2026-12-27T08:10+05:30", "theme": "Rates and policy"},
        {"title": "Brent climbs as OPEC+ keeps cuts in place", "url": "https://example.com/b",
         "source": "Business Standard - Markets", "at": "2026-12-27T07:55+05:30", "theme": "Oil and energy"},
    ]
    model = {"run": "evening 2026-12-24", "p_fall1": 0.096, "p_up": 0.534,
             "levels": {"5": 24994, "25": 25185, "50": 25291, "75": 25398, "95": 25555},
             "alert": False, "asof": "2026-12-24", "mode": "evening",
             "normal_p_fall1": 0.14, "normal_p_up": 0.53}
    return ind, world, news, model


class Compose(unittest.TestCase):
    def setUp(self):
        ind, world, news, model = inputs()
        self.now = dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST)
        self.record = analysis.compose(self.now, "pre-open", model, ind, world, news, [], [])

    def test_every_section_is_numbered_labelled_and_filled(self):
        sections = self.record["sections"]
        self.assertGreaterEqual(len(sections), 6)
        self.assertEqual([s["n"] for s in sections], list(range(1, len(sections) + 1)))
        for section in sections:
            self.assertTrue(section["title"].strip())
            self.assertTrue(section["label"].strip(), f"section {section['n']} does not say fact or judgment")
            self.assertTrue(section["paragraphs"] or section["news"], f"section {section['n']} is empty")

    def test_the_note_is_written_for_the_next_session(self):
        self.assertEqual(self.record["for_session"], "2026-12-28")
        self.assertEqual(self.record["asof_close_date"], "2026-12-24")

    def test_it_quotes_the_model_it_was_given(self):
        self.assertEqual(self.record["model"]["p_fall1"], 0.096)
        first = " ".join(self.record["sections"][0]["paragraphs"])
        self.assertIn("10%", first)
        self.assertIn("evening 2026-12-24", first)

    def test_scenarios_are_the_model_quantiles(self):
        scenarios = self.record["scenarios"]
        self.assertEqual([s["chance"] for s in scenarios], ["25%", "50%", "25%"])
        self.assertIn("25,185", scenarios[0]["range"])
        self.assertIn("25,398", scenarios[2]["range"])

    def test_every_signal_names_its_channel_and_its_effect(self):
        self.assertGreaterEqual(len(self.record["signals"]), 5)
        for s in self.record["signals"]:
            self.assertIn(s["direction"], (-1, 0, 1))
            self.assertTrue(s["channel"].strip())
            self.assertTrue(s["impact"].strip())
            self.assertEqual(s["basis"], "measured reading, inferred effect")

    def test_oil_up_and_yields_up_weigh_on_the_index(self):
        by_key = {s["key"]: s for s in self.record["signals"]}
        self.assertEqual(by_key["brent"]["direction"], -1)
        self.assertEqual(by_key["tnx"]["direction"], -1)
        self.assertLess(self.record["stance"]["score"], 0)
        self.assertIn(self.record["stance"]["direction"], ("down", "two-way"))

    def test_the_stance_has_a_short_form_for_the_top_of_the_page(self):
        short = self.record["stance"]["short"]
        self.assertIn("not the model", short)
        self.assertIn(self.record["stance"]["confidence"], short)
        self.assertLess(len(short), 160)

    def test_the_stance_says_it_is_a_rule_and_names_the_scored_number(self):
        text = self.record["stance"]["text"]
        self.assertIn("not the model", text)
        self.assertIn("10%", text)
        self.assertIn(self.record["stance"]["confidence"], ("low", "moderate"))

    def test_headlines_carry_their_source_and_link(self):
        for item in self.record["news"]:
            self.assertTrue(item["url"].startswith("http"))
            self.assertTrue(item["source"])
            self.assertTrue(item["why"])

    def test_the_note_names_what_it_does_not_know(self):
        joined = " ".join(" ".join(s["paragraphs"]) for s in self.record["sections"])
        self.assertIn("FII", joined)
        self.assertIn("proxy", joined)

    def test_sources_are_listed_with_urls(self):
        self.assertGreaterEqual(len(self.record["sources"]), 3)
        for source in self.record["sources"]:
            self.assertTrue(source["url"].startswith("http"))
            self.assertTrue(source["name"])


class LateData(unittest.TestCase):
    """A day when the close has not arrived still publishes, and says so at the top."""

    def test_a_missing_bar_is_named_rather_than_hidden(self):
        ind, world, news, model = inputs()
        ind["nifty"] = sessions([24800, 24950, 25100, 25240, 25330], end=dt.date(2026, 12, 23))
        record = analysis.compose(dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST), "pre-open",
                                  model, ind, world, news, [], [])
        self.assertEqual(record["data_health"]["status"], "late")
        self.assertIn("2026-12-24", record["data_health"]["note"])
        self.assertEqual(record["asof_close_date"], "2026-12-23")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nifty.json"
            path.write_text(json.dumps({
                "generated_at": "2026-12-24T16:17:33+05:30", "mode": "evening",
                "asof_close_date": "2026-12-24", "spot": 25280.4, "vix": 12.65,
                "p_fall1": 0.096, "p_up": 0.534, "levels": {"5": 24994, "25": 25185, "50": 25291,
                                                            "75": 25398, "95": 25555},
                "alert": False,
            }))
            self.assertEqual(run_analysis.check_analysis(record, path), [])

    def test_a_dead_feed_is_reported(self):
        ind, world, news, model = inputs()
        record = analysis.compose(dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST), "pre-open",
                                  model, ind, world, news,
                                  [{"source": "NDTV Profit", "error": "timed out"}], [])
        self.assertEqual(record["data_health"]["status"], "partial")
        self.assertIn("NDTV Profit", record["data_health"]["note"])

    def test_a_missing_symbol_is_named(self):
        ind, world, news, model = inputs()
        del ind["realty"]
        record = analysis.compose(dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST), "pre-open",
                                  model, ind, world, news, [], [])
        self.assertIn("Nifty Realty", record["data_health"]["missing"])


class PreviousCall(unittest.TestCase):
    def record_for(self, said, move_values):
        ind, world, news, model = inputs()
        ind["nifty"] = sessions(move_values, end=dt.date(2026, 12, 28))
        history = [{"run_id": "2026-12-28-pre-open", "generated_at": "2026-12-28T08:35:00+05:30",
                    "for_session": "2026-12-28", "slot": "pre-open",
                    "headline": "Nifty into the 28 Dec session",
                    "stance": {"direction": said}}]
        return analysis.compose(dt.datetime(2026, 12, 28, 16, 20, tzinfo=IST), "post-close",
                                model, ind, world, news, [], history)

    def test_a_wrong_call_is_corrected_in_the_note(self):
        record = self.record_for("up", [25100, 25240, 25330, 25280.40, 25050])
        self.assertIsNotNone(record["previous_call"])
        self.assertEqual(record["previous_call"]["verdict"], "missed")
        self.assertIn("was wrong", " ".join(record["sections"][-2]["paragraphs"]))

    def test_a_right_call_is_recorded_as_held(self):
        record = self.record_for("down", [25100, 25240, 25330, 25280.40, 25050])
        self.assertEqual(record["previous_call"]["verdict"], "held")
        self.assertIn("held", " ".join(record["sections"][-2]["paragraphs"]))

    def test_with_no_previous_call_there_is_no_correction_section(self):
        ind, world, news, model = inputs()
        empty = analysis.compose(dt.datetime(2026, 12, 28, 16, 20, tzinfo=IST), "post-close",
                                 model, ind, world, news, [], [])
        self.assertIsNone(empty["previous_call"])
        self.assertNotIn("The previous call, checked", [s["title"] for s in empty["sections"]])


class Flows(unittest.TestCase):
    """Foreign flow is the one input he has asked for by name. The note carries the exchange's
    print when it can get it, otherwise what a named publication reported, and never invents it."""

    def reported(self):
        return {"title": "FIIs net sellers of Rs 2,431 crore, DIIs buy equities worth 1,905 crore",
                "url": "https://example.com/flow", "source": "Business Standard - Markets",
                "at": "2026-12-24T18:05+05:30", "theme": "Foreign flows"}

    def test_a_reported_figure_is_parsed_with_its_source(self):
        flow = analysis.flows_from_headlines([self.reported()])
        self.assertIsNotNone(flow)
        self.assertEqual(flow["who"], "FII")
        self.assertEqual(flow["direction"], "sold")
        self.assertEqual(flow["crore"], 2431.0)
        self.assertEqual(flow["url"], "https://example.com/flow")
        self.assertIn("not an exchange print", flow["basis"])

    def test_a_headline_without_a_figure_is_not_a_flow(self):
        self.assertIsNone(analysis.flows_from_headlines(
            [{"title": "Sensex ends higher, FIIs stay cautious", "url": "https://example.com/a",
              "source": "Mint - Markets", "at": None}]))

    def test_the_note_carries_the_flow_it_is_given(self):
        ind, world, news, model = inputs()
        flow = analysis.flows_from_headlines([self.reported()])
        record = analysis.compose(dt.datetime(2026, 12, 28, 16, 20, tzinfo=IST), "post-close",
                                  model, ind, world, [self.reported(), *news], [], [], flow)
        paragraphs = record["sections"][2]["paragraphs"]
        self.assertTrue(any(p.startswith("Flows") for p in paragraphs))
        self.assertIn("2,431 crore", " ".join(paragraphs))
        rows = [r[0] for r in record["sections"][2]["table"]["rows"]]
        self.assertIn("Foreign flows", rows)
        limits = record["sections"][-1]["paragraphs"]
        self.assertTrue(any("exchange" in g for g in limits))
        self.assertFalse(any("no cash-market FII" in g for g in limits))

    def test_without_a_flow_the_gap_is_stated(self):
        ind, world, news, model = inputs()
        record = analysis.compose(dt.datetime(2026, 12, 28, 16, 20, tzinfo=IST), "post-close",
                                  model, ind, world, news, [], [], None)
        limits = record["sections"][-1]["paragraphs"]
        self.assertTrue(any("no cash-market FII" in g for g in limits))

    def test_an_exchange_print_is_labelled_provisional(self):
        ind, world, news, model = inputs()
        flow = {"date": "24-Dec-2026", "fii_cr": -2431.0, "dii_cr": 1905.0,
                "basis": "NSE provisional cash print"}
        record = analysis.compose(dt.datetime(2026, 12, 28, 16, 20, tzinfo=IST), "post-close",
                                  model, ind, world, news, [], [], flow)
        paragraph = next(p for p in record["sections"][2]["paragraphs"] if p.startswith("Flows"))
        self.assertIn("provisional", paragraph.lower())
        self.assertIn("FIIs sold 2,431 crore", paragraph)
        self.assertIn("DIIs bought 1,905 crore", paragraph)


class PageContract(unittest.TestCase):
    """The page reads `record.<field>`. If it starts reading a new one, this fails until the
    note carries it, which is the same guard the outlook page has."""

    def test_every_field_the_page_reads_is_in_the_record(self):
        html = PAGE.read_text()
        script = "\n".join(re.findall(r"<script>(.*?)</script>", html, re.S))
        fields = set(re.findall(r"\brecord\.([A-Za-z_][A-Za-z0-9_]*)", script))
        self.assertTrue(fields)
        ind, world, news, model = inputs()
        record = analysis.compose(dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST), "pre-open",
                                  model, ind, world, news, [], [])
        missing = sorted(f for f in fields if f not in record)
        self.assertEqual(missing, [], f"the page reads fields the note does not carry: {missing}")

    def test_the_page_fetches_the_two_files_a_run_writes(self):
        html = PAGE.read_text()
        self.assertIn("data/analysis.json", html)
        self.assertIn("data/analysis_history.json", html)


class Checks(unittest.TestCase):
    """The checks compare the note with the published model file. The tests point them at a
    temporary copy, because a container run rewrites the real one before the tests start."""

    def setUp(self):
        ind, world, news, model = inputs()
        self.record = analysis.compose(dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST), "pre-open",
                                       model, ind, world, news, [], [])
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.model_path = Path(self.tmp.name) / "nifty.json"
        self.model_path.write_text(json.dumps({
            "generated_at": "2026-12-24T16:17:33+05:30", "mode": "evening",
            "asof_close_date": "2026-12-24", "spot": 25280.4, "vix": 12.65,
            "p_fall1": 0.096, "p_up": 0.534, "normal_p_fall1": 0.14, "normal_p_up": 0.53,
            "alert": False, "levels": {"5": 24994, "25": 25185, "50": 25291, "75": 25398, "95": 25555},
            "stale_after": "2026-12-28T17:00:00+05:30", "source": "daily.py evening",
        }))

    def test_a_good_record_passes(self):
        self.assertEqual(run_analysis.check_analysis(self.record, self.model_path), [])

    def test_a_missing_field_is_caught(self):
        broken = dict(self.record)
        del broken["headline"]
        self.assertTrue(run_analysis.check_analysis(broken, self.model_path))

    def test_an_unnumbered_section_is_caught(self):
        broken = json.loads(json.dumps(self.record))
        broken["sections"][1]["n"] = 9
        self.assertTrue(any("numbered" in p for p in run_analysis.check_analysis(broken, self.model_path)))

    def test_a_section_that_does_not_say_fact_or_judgment_is_caught(self):
        broken = json.loads(json.dumps(self.record))
        broken["sections"][2]["label"] = ""
        self.assertTrue(any("fact or judgment" in p
                            for p in run_analysis.check_analysis(broken, self.model_path)))

    def test_a_headline_without_a_link_is_caught(self):
        broken = json.loads(json.dumps(self.record))
        broken["news"][0]["url"] = ""
        self.assertTrue(any("without a link" in p
                            for p in run_analysis.check_analysis(broken, self.model_path)))

    def test_a_note_that_drifts_from_the_published_model_is_caught(self):
        broken = json.loads(json.dumps(self.record))
        broken["model"]["p_fall1"] = 0.99
        problems = run_analysis.check_analysis(broken, self.model_path)
        self.assertTrue(any("quotes P(fall)" in p for p in problems), problems)


class Formatting(unittest.TestCase):
    def test_indian_digit_grouping(self):
        self.assertEqual(analysis.fmt_inr(25280.4), "25,280.40")
        self.assertEqual(analysis.fmt_inr(1234567.5), "12,34,567.50")
        self.assertEqual(analysis.fmt_inr(999), "999.00")

    def test_a_small_move_is_not_read_as_a_signal(self):
        self.assertEqual(analysis.signed(0.2, 0.5), 0)
        self.assertEqual(analysis.signed(0.9, 0.5), 1)
        self.assertEqual(analysis.signed(-0.9, 0.5), -1)

    def test_the_next_session_skips_a_holiday_and_a_weekend(self):
        self.assertEqual(analysis.next_session_after(dt.date(2026, 12, 24)), dt.date(2026, 12, 28))
        self.assertEqual(analysis.last_session_on_or_before(dt.date(2026, 12, 27)), dt.date(2026, 12, 24))

class StaleNews(unittest.TestCase):
    """A headline older than the close the note is written on must not read as this morning's.

    Feeds do go stale: the note published on 27 Dec 2026 carried three Moneycontrol items from
    23 Apr 2024 among its 2026 headlines, and nothing on the page said they were old.
    """

    def item(self, at, url="https://example.com/a", title="Nifty gains for a third day"):
        return {"title": title, "url": url, "source": "Moneycontrol - Markets",
                "at": at, "theme": "Markets"}

    def test_a_headline_older_than_the_close_is_dropped(self):
        fresh, stale = analysis.fresh_news(
            [self.item("2024-04-23T09:45+05:30"), self.item("2026-12-26T08:10+05:30")],
            dt.date(2026, 12, 24))
        self.assertEqual([i["at"][:10] for i in fresh], ["2026-12-26"])
        self.assertEqual([i["at"][:10] for i in stale], ["2024-04-23"])

    def test_a_headline_from_the_close_itself_is_kept(self):
        fresh, stale = analysis.fresh_news([self.item("2026-12-24T15:46+05:30")], dt.date(2026, 12, 24))
        self.assertEqual(len(fresh), 1)
        self.assertEqual(stale, [])

    def test_a_headline_that_cannot_be_dated_is_not_shown(self):
        fresh, stale = analysis.fresh_news([self.item(None)], dt.date(2026, 12, 24))
        self.assertEqual(fresh, [])
        self.assertEqual(len(stale), 1)

    def test_the_note_says_how_many_it_dropped(self):
        ind, world, news, model = inputs()
        now = dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST)
        stale = [self.item("2024-04-23T09:45+05:30")]
        record = analysis.compose(now, "pre-open", model, ind, world, news, [], [], None, stale)
        limits = " ".join(record["sections"][-1]["paragraphs"])
        self.assertIn("1 headline", limits)
        self.assertIn("2026-12-24 close", limits)

    def test_dropped_headlines_do_not_come_back_as_padding(self):
        ind, world, news, model = inputs()
        now = dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST)
        stale = [self.item("2024-04-23T09:45+05:30", url="https://example.com/old")]
        record = analysis.compose(now, "pre-open", model, ind, world, news, [], [], None, stale)
        self.assertEqual([i["url"] for i in record["news"]], [i["url"] for i in news])

    def test_a_note_with_no_fresh_headline_says_so(self):
        ind, world, news, model = inputs()
        now = dt.datetime(2026, 12, 28, 8, 35, tzinfo=IST)
        record = analysis.compose(now, "pre-open", model, ind, world, [], [], [], None, news)
        section5 = next(s for s in record["sections"] if s["n"] == 5)
        self.assertIn("No headline published since the 2026-12-24 close",
                      " ".join(section5["paragraphs"]))
        self.assertEqual(record["news"], [])


class PreviousCallSelection(unittest.TestCase):
    """The accountability block must judge the call that was made for the session.

    A session has two records: the pre-open note written for it, which is the call, and the
    post-close note written after it, whose stance is a call for the *next* session. Reading the
    newest record for the session therefore reads a call that was never made for it. On 28 Dec 2026
    that printed "missed" against a call that had held, in the section that exists to check calls.
    """

    def note(self, for_session, slot, said, generated_at):
        return {"run_id": f"{for_session}-{slot}", "for_session": for_session, "slot": slot,
                "generated_at": generated_at, "stance": {"direction": said},
                "headline": "Nifty 25,280.40 into the 28 Dec session", "judgement": None}

    def test_a_post_close_note_is_not_read_as_the_call_for_its_own_session(self):
        history = [self.note("2026-12-24", "pre-open", "up", "2026-12-24T08:35:00+05:30"),
                   self.note("2026-12-24", "post-close", "two-way", "2026-12-24T16:20:00+05:30")]
        got = analysis.check_previous(history, dt.date(2026, 12, 24), 0.44)
        self.assertIsNotNone(got)
        self.assertEqual(got["said"], "up", "the pre-open note made the call; the close did not")
        self.assertEqual(got["verdict"], "held")

    def test_it_falls_back_to_the_previous_sessions_close_when_no_pre_open_note_exists(self):
        # The call for 28 Dec was also made by Friday 24 Dec's close, the last note before it.
        history = [self.note("2026-12-24", "post-close", "up", "2026-12-24T16:20:00+05:30")]
        got = analysis.check_previous(history, dt.date(2026, 12, 28), 0.44)
        self.assertIsNotNone(got)
        self.assertEqual(got["said"], "up")
        self.assertEqual(got["verdict"], "held")

    def test_a_session_with_no_record_at_all_has_no_verdict(self):
        history = [self.note("2026-12-23", "pre-open", "up", "2026-12-23T08:35:00+05:30")]
        self.assertIsNone(analysis.check_previous(history, dt.date(2026, 12, 28), 0.44))


class LateBarFill(unittest.TestCase):
    """Yahoo leaves the latest daily bar blank sometimes; the note must not fall a session behind.

    On 29 December the feed answered with bars through the 24th while its own meta block carried
    the 28th's close. The model already stands in that price, so the note has to as well, or it is
    written on one close and quotes the numbers of another.
    """

    def payload(self, last_bar, price=25390.65, stamp="2026-12-28T15:41:03+05:30"):
        when = dt.datetime.fromisoformat(stamp)
        return {"meta": {"regularMarketPrice": price, "regularMarketTime": int(when.timestamp())}}

    def bars(self):
        return {dt.date(2026, 12, 23): 25526.0, dt.date(2026, 12, 24): 25280.4}

    def test_a_blank_latest_bar_is_filled_from_the_feeds_last_price(self):
        got = analysis.with_late_bar(
            self.payload(None), self.bars(), dt.datetime(2026, 12, 29, 6, 45, tzinfo=IST)
        )
        self.assertEqual(got[dt.date(2026, 12, 28)], 25390.65)
        self.assertEqual(max(got), dt.date(2026, 12, 28))

    def test_nothing_is_added_while_the_market_is_open(self):
        got = analysis.with_late_bar(
            self.payload(None), self.bars(), dt.datetime(2026, 12, 28, 12, 0, tzinfo=IST)
        )
        self.assertEqual(max(got), dt.date(2026, 12, 24))

    def test_a_bar_the_feed_already_has_is_left_alone(self):
        bars = dict(self.bars())
        bars[dt.date(2026, 12, 28)] = 25300.0
        got = analysis.with_late_bar(
            self.payload(None), bars, dt.datetime(2026, 12, 29, 6, 45, tzinfo=IST)
        )
        self.assertEqual(got[dt.date(2026, 12, 28)], 25300.0)

    def test_a_payload_without_meta_changes_nothing(self):
        got = analysis.with_late_bar({}, self.bars(), dt.datetime(2026, 12, 29, 6, 45, tzinfo=IST))
        self.assertEqual(got, self.bars())


class PercentRounding(unittest.TestCase):
    """The card and the prose show the same probability, so they have to round it the same way.

    The card uses JavaScript's Math.round, which rounds a half up. Python's :.0% rounds a half to
    even, so on 30 December 2026 a 12.5% chance read "13%" on the card and "12%" in the note's own
    sentence, from the same number.
    """

    def test_a_half_rounds_up_as_the_page_does(self):
        self.assertEqual(analysis.pct0(0.125), "13%")

    def test_below_a_half_rounds_down(self):
        self.assertEqual(analysis.pct0(0.124), "12%")

    def test_a_whole_percent_is_left_alone(self):
        self.assertEqual(analysis.pct0(0.45), "45%")

    def test_a_value_that_only_looks_like_a_half_rounds_down_on_both_sides(self):
        # 0.145 * 100 is 14.499999999999998 as a float, so the card's Math.round also gives 14.
        self.assertEqual(analysis.pct0(0.145), "14%")


class SessionCalendar(unittest.TestCase):
    """A note for a closed market is worse than a late one: it carries a call for a session that
    never happened, and the record of previous calls would score it.

    2027 came from NSE circular NSE/CMTR/78111 (22 Dec 2026), ten weekday holidays. The commodity
    segment's circular for the same year also names 1 January, but that segment closes while
    equity trades, so 1 January 2027 is a session here.
    """

    def test_republic_day_2027_is_not_a_session(self):
        self.assertFalse(analysis.is_session(dt.date(2027, 1, 26)))

    def test_one_january_2027_is_a_session(self):
        self.assertTrue(analysis.is_session(dt.date(2027, 1, 1)))

    def test_the_session_after_one_january_2027_is_the_fourth(self):
        # 2 and 3 January are the weekend, so the next session is Monday the 4th.
        self.assertEqual(analysis.next_session_after(dt.date(2027, 1, 1)), dt.date(2027, 1, 4))

    def test_every_2027_holiday_is_skipped(self):
        for day in ("2027-01-26", "2027-03-10", "2027-03-22", "2027-03-26", "2027-04-14",
                    "2027-04-15", "2027-04-19", "2027-05-17", "2027-06-16", "2027-10-29"):
            with self.subTest(day=day):
                self.assertFalse(analysis.is_session(dt.date.fromisoformat(day)))

    def test_the_publisher_carries_the_same_list(self):
        # make_publish.py is a script, so its list is read rather than imported.
        import ast
        source = (ROOT / "make_publish.py").read_text()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Assign) and any(
                getattr(target, "id", None) == "NSE_HOLIDAYS" for target in node.targets
            ):
                published = ast.literal_eval(node.value)
                break
        else:
            self.fail("make_publish.py has no NSE_HOLIDAYS")
        self.assertEqual(published, analysis.NSE_HOLIDAYS)



if __name__ == "__main__":
    unittest.main()
