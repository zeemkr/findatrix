import json
import inspect
import os
import asyncio
import runpy
from pathlib import Path
from typing import get_args
from datetime import datetime, timezone
from math import log
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import xlwings as xw

from findatrix import AsyncClient, DataError, Client, udfs
from findatrix.providers import alpaca, alpha_vantage, fred, sec_edgar, yahoo_transport
from findatrix.udfs import returns


class TextOptionTests(TestCase):
    def test_provider_selection_and_reset(self):
        for cls in (AsyncClient, Client):
            client = cls(provider="  YaHoO ")
            self.assertEqual(client.provider, "yahoo")
            client.provider = " AlPhA_Vantage "
            self.assertEqual(client.provider, "alpha_vantage")
            with self.assertRaises(ValueError):
                client.provider = "unknown"
            self.assertEqual(client.provider, "alpha_vantage")
            for blank in (None, "", "  ", "\t "):
                with self.subTest(client=cls.__name__, blank=blank):
                    self.assertIsNone(cls(provider=blank).provider)
                    client.provider = "yahoo"
                    client.provider = blank
                    self.assertIsNone(client.provider)

    def test_financial_options_preserve_raw_fields(self):
        source = AsyncMock()
        client = Client(providers={"edgar": source})
        for value, expected in [(" ALL ", "all"), (" Default ", None), ("NetIncome", "NetIncome")]:
            client.financials("AAPL", statement=" InCome ", frequency=" Q ", fields=value)
            source.financials.assert_awaited_with(
                "AAPL", statement="income", frequency="q", fields=expected, start=None, end=None,
            )

    def test_column_lookup_preserves_headers_and_labels(self):
        frame = pd.DataFrame({"AdjClose": [1, 2], "My Series": [2, 3]})
        self.assertEqual(AsyncClient._plot_columns(frame, " MY series "), ["My Series"])
        result = Client().returns(frame, " adjCLOSE ", " My Label ", " ARITH ")
        self.assertEqual(result.columns.tolist(), [" My Label "])
        self.assertEqual(result.iloc[1, 0], 1)
        self.assertEqual(frame.columns.tolist(), ["AdjClose", "My Series"])


class DropdownTests(TestCase):
    def test_dropdowns_default_on_and_respect_setting_across_hosts(self):
        source = Path(__file__).resolve().parents[1] / "examples" / "source_udfs.py"
        # The source distribution omits the workbook examples.
        modules = ["findatrix.udfs"]
        if source.is_file():
            modules.append("source_udfs")
        cases = [(platform, value, enabled)
                 for platform in ("PC", "Mac", "OfficeOnline", None)
                 for value, enabled in ((None, True), ("true", True), ("false", False))]
        cases += [("PC", value, False) for value in ("", "0", "off", "no", "typo")]
        cases += [("Mac", value, True) for value in ("1", " YeS ", "ON")]
        # Desktop xlwings can use no-op decorators outside Windows.
        original_arg = xw.arg
        descriptions = {}

        def capture_arg(name, **options):
            decorate = original_arg(name, **options)

            def apply(fn):
                descriptions[fn.__name__, name] = options.get("doc", "")
                return decorate(fn)

            return apply

        for platform, setting, enabled in cases:
            js = MagicMock()
            js.Office.context.platform = platform
            with (
                patch.dict(os.environ),
                patch.dict("sys.modules", {"js": js if platform else None}),
                patch.object(xw, "arg", capture_arg),
            ):
                if setting is None:
                    os.environ.pop("FD_ENABLE_DROPDOWNS", None)
                else:
                    os.environ["FD_ENABLE_DROPDOWNS"] = setting
                for module in modules:
                    with self.subTest(platform=platform, module=module, setting=setting):
                        descriptions.clear()
                        if module == "source_udfs":
                            functions = runpy.run_path(str(source))
                        else:
                            functions = runpy.run_path(udfs.__file__, run_name="findatrix._test_udfs")
                        for name in ("price", "snapshot", "info", "history"):
                            self.assertIsNone(inspect.signature(functions[name]).parameters["provider"].default)
                        args = functions["history"].__annotations__
                        for func, arg, choice in (
                            ("price", "provider", "alpha_vantage"), ("snapshot", "provider", "yahoo"),
                            ("info", "provider", "edgar"), ("history", "frequency", "Daily"),
                            ("fred", "frequency", "bwem"), ("filings", "form", "ownership"),
                            ("financials", "statement", "balance_sheet"), ("financials", "fields", "all"),
                            ("financials", "frequency", "Trailing twelve months"), ("returns", "column", "AdjClose"),
                            ("returns", "type", "log"),
                        ):
                            fn = functions[func]
                            self.assertIn(choice, descriptions[func, arg])
                            self.assertEqual(fn.__annotations__[arg] is not str, enabled)
                        if enabled:
                            self.assertEqual(get_args(args["provider"]), ("alpaca", "alpha_vantage", "yahoo"))
                            codes, metadata = get_args(args["frequency"])
                            self.assertEqual(get_args(codes), ("d", "w", "m"))
                            self.assertEqual(metadata["tooltips"]["d"], "Daily")
                            codes, metadata = get_args(functions["financials"].__annotations__["frequency"])
                            self.assertEqual(get_args(codes), ("a", "q", "ttm"))
                            self.assertIn("Trailing twelve months", metadata["tooltips"]["ttm"])
                        else:
                            self.assertIs(args["provider"], str)
                            self.assertIs(args["frequency"], str)
                            self.assertIs(functions["financials"].__annotations__["frequency"], str)
                        self.assertIs(functions["filings"].__annotations__["hyperlink"], bool)


class FredTests(TestCase):
    def test_fred_search_returns_the_public_url(self):
        caller = MagicMock(sheet_name="Economics", address="A1")
        with patch.object(udfs.xw, "WithScript", create=True) as with_script:
            self.assertEqual(asyncio.run(udfs.fredsearch(False, caller)),
                             [["URL"], ["https://fred.stlouisfed.org/"]])
            with_script.assert_not_called()
            asyncio.run(udfs.fredsearch(caller=caller))
        with_script.assert_called_once_with(
            [["URL"], ["https://fred.stlouisfed.org/"]], "write_fred_search_link", args=["Economics", "A1"],
        )

    def test_fred_search_sheet_event_writes_a_link_beside_the_url(self):
        book = MagicMock(flush=AsyncMock())
        event = MagicMock(sheet="Economics", address="A1")
        anchor = book.sheets["Economics"]["A1"]
        anchor.shape = (1, 1)
        anchor.get_formula = AsyncMock(return_value="=FD.FRED_SEARCH()")
        anchor.get_address.return_value = "A1"
        link = anchor.offset.return_value.options.return_value
        link.get_formula = AsyncMock(side_effect=[[[""]], [["Existing data"]]])
        asyncio.run(udfs._write_fred_search_links(book, event))
        self.assertEqual(link.formula, [['=HYPERLINK(A1,"FRED SEARCH")']])
        self.assertEqual(link.api.format.font.color, "#0563C1")
        self.assertEqual(link.api.format.font.underline, "Single")
        with self.assertRaisesRegex(ValueError, "Leave the cell"):
            asyncio.run(udfs._write_fred_search_links(book, event))
        book.flush.assert_awaited_once()

    def test_fred_empty_history_checks_series_start(self):
        csv = "observation_date,DGS10\n"
        page = """<table aria-label="Metadata - DGS10">
        <tr><th>Title</th><td>10-Year Treasury</td></tr>
        <tr><th>Series ID</th><td>DGS10</td></tr>
        <tr><th>Date Range</th><td>1962-01-02 to 2026-12-22</td></tr></table>"""
        client = Client()
        for end in ("1951-01-01", "1962-01-02"):
            with self.subTest(end=end), patch.object(fred, "get_text", side_effect=[csv, page]):
                with self.assertRaisesRegex(DataError, "FRED history for DGS10 starts on 1962-01-02"):
                    client.fred("DGS10", start="1950-01-01", end=end)
        for metadata in (page, page.replace("Date Range", "Other"),
                         page.replace("1962-01-02", "unknown"), DataError("unavailable")):
            with patch.object(fred, "get_text", side_effect=[csv, metadata]):
                result = client.fred("DGS10", start="2025-01-04", end="2025-01-06")
                self.assertTrue(result.empty)

    def test_fred_bounded_404_retries_and_filters(self):
        missing = DataError("FRED returned HTTP 404")
        csv = "observation_date,DGS10\n2025-01-03,4.5\n2025-01-06,4.6\n"
        with patch.object(fred, "get_text", side_effect=[missing, csv, missing]) as fetch:
            frame = Client().fred("DGS10", start="2025-01-04", end="2025-01-06")
            self.assertTrue(frame.empty)
            self.assertEqual(fetch.await_args_list[1].args[1], "/graph/fredgraph.csv?id=DGS10")
        with patch.object(fred, "get_text", side_effect=missing), self.assertRaisesRegex(DataError, "404"):
            Client().fred("INVALID", end="2025-01-06")

    def test_fred_skips_metadata_without_end_or_with_observation_rows(self):
        for csv, end in (("observation_date,DGS10\n", None),
                         ("observation_date,DGS10\n2025-01-01,.\n", "2025-01-02")):
            with patch.object(fred, "get_text", AsyncMock(return_value=csv)) as fetch:
                frame = Client().fred("DGS10", start="2025-01-01", end=end)
                fetch.assert_awaited_once()
                self.assertEqual(len(frame), int(end is not None))

    def test_fred_info_uses_public_metadata_table_in_both_clients(self):
        page = """<table aria-label="metadata - 10-Year Treasury Constant Maturity Rate">
        <tr><th>Title</th><td>10-Year Treasury Constant Maturity Rate</td></tr>
        <tr><th>Series ID</th><td>DGS10</td></tr>
        <tr><th>Notes</th><td>Read <a href="/">source</a> &amp; definitions.<br>More details.</td></tr>
        </table>
        <table id="data-table-observations"><tr><th>2025-01-01</th><td>4.0</td></tr></table>"""
        with patch.object(fred, "get_text", AsyncMock(return_value=page)) as fetch:
            frame = Client(provider="fred").fred_info(" dgs10 ")
            self.assertEqual(fetch.call_args.args[:2], (fred.HOST, "/data/DGS10"))
        with (patch.dict("os.environ", {"FD_FRED_PROXY": "https://custom.example/proxy/"}, clear=True),
              patch.object(fred, "sys", MagicMock(platform="emscripten")),
              patch.object(fred, "get_text", AsyncMock(return_value=page)) as fetch):
            rows = asyncio.run(udfs.fredinfo("DGS10"))
            self.assertEqual(fetch.call_args.args[:2], (
                "custom.example", "/proxy/https://fred.stlouisfed.org/data/DGS10",
            ))
        self.assertEqual(rows, [["Field", "Value"], ["Title", "10-Year Treasury Constant Maturity Rate"],
                                ["Series ID", "DGS10"], ["Notes", "Read source & definitions. More details."]])
        self.assertEqual(frame.values.tolist(), rows[1:])

    def test_excel_native_frequency_proxy_and_missing_values(self):
        csv = "observation_date,DGS10\n2025-01-02,4.57\n2025-01-03,.\n"
        with (patch.object(fred, "sys", MagicMock(platform="emscripten")),
              patch.dict("os.environ", {"FD_CORS_PROXY": "https://shared.example/cors/"}, clear=True),
              patch.object(fred, "get_text", AsyncMock(return_value=csv)) as fetch):
            rows = asyncio.run(udfs.fred("DGS10"))
        host, url, _ = fetch.call_args.args
        self.assertEqual(host, "shared.example")
        self.assertEqual(url, "/cors/https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10")
        self.assertEqual(rows, [["Date", "DGS10"], [datetime(2025, 1, 2), 4.57],
                                [datetime(2025, 1, 3), ""]])

    def test_multiple_series_align_by_date_in_request_order(self):
        csv_files = [
            "observation_date,DGS10\n2025-01-02,4.57\n2025-01-06,4.62\n",
            "observation_date,DGS2\n2025-01-03,4.1\n2025-01-06,4.2\n",
        ]
        for series_range in ([[0, "DGS2"], ["dgs10", "DGS10"]], [["dgs10, DGS2"], ["DGS10"]]):
            with self.subTest(series_range=series_range):
                self._assert_aligned_series(csv_files, series_range)

    def _assert_aligned_series(self, csv_files, series_range):
        with patch.object(fred, "get_text", AsyncMock(side_effect=csv_files)) as fetch:
            rows = asyncio.run(udfs.fred(series_ids=series_range))
        self.assertEqual(rows, [
            ["Date", "DGS10", "DGS2"],
            [datetime(2025, 1, 2), 4.57, ""],
            [datetime(2025, 1, 3), "", 4.1],
            [datetime(2025, 1, 6), 4.62, 4.2],
        ])
        self.assertEqual(fetch.await_count, 2)
        with patch.object(fred, "get_text", AsyncMock(side_effect=csv_files)):
            result = Client(provider="fred").fred(series_ids=["DGS10", "DGS2"])
        self.assertEqual(result.columns.tolist(), ["DGS10", "DGS2"])
        self.assertTrue(pd.isna(result.iloc[0, 1]))
        self.assertTrue(pd.isna(result.iloc[1, 0]))

    def test_sync_client_requests_fred_aggregation_and_exclusive_end(self):
        csv = "observation_date,DGS10\n2025-01-01,4.63\n2025-02-01,4.45\n"
        with patch.object(fred, "get_text", AsyncMock(return_value=csv)) as fetch:
            frame = Client(provider="fred").fred("dgs10", "2025-01-01", "2025-02-01", " M ")
        host, url, _ = fetch.call_args.args
        self.assertEqual(host, fred.HOST)
        self.assertEqual(parse_qs(urlsplit(url).query), {
            "id": ["DGS10"], "cosd": ["2025-01-01"], "coed": ["2025-01-31"],
            "fq": ["Monthly"], "fam": ["avg"],
        })
        self.assertEqual(frame["DGS10"].tolist(), [4.63])


class PlotPictureTests(IsolatedAsyncioTestCase):
    async def test_fred_plot_draws_one_line_per_series(self):
        chart = MagicMock()
        axes = chart.subplots.return_value
        line = MagicMock()
        line.get_markersize.return_value = 10
        line.get_linewidth.return_value = 2.5
        axes.plot.return_value = [line]
        fd = [["Date", "DGS10", "DGS2"], [46360, 4.57, ""], [46361, "", 4.1],
              [46364, 4.62, 4.2]]
        with patch.dict("sys.modules", {"matplotlib.figure": MagicMock(Figure=MagicMock(return_value=chart))}):
            await udfs.plot(fd)
        lines = axes.plot.call_args_list
        self.assertEqual([call.kwargs["label"] for call in lines], ["DGS10", "DGS2"])
        self.assertEqual([call.args[1].tolist() for call in lines], [[4.57, 4.62], [4.1, 4.2]])
        self.assertEqual(line.set_markersize.call_count, 2)
        for call in line.set_markersize.call_args_list:
            self.assertAlmostEqual(call.args[0], 3.6)
        self.assertEqual([call.args for call in line.set_linewidth.call_args_list], [(1.5,), (1.5,)])
        axes.legend.assert_called_once()

    @patch.dict(os.environ, {"FD_ERROR_MODE": "excel"})
    async def test_plot_default_selects_the_column_after_date(self):
        history = [["Symbol", "Date", "Close", "AdjClose", "Open"], ["AAPL", 46360, 100, 90, 95]]
        fred_data = [["Date", "DGS10"], [46360, 4.2]]
        with patch.object(AsyncClient, "_plot_figure") as render:
            await udfs.plot(history)
            self.assertEqual(render.call_args.args[1], "Close")
            await udfs.plot(fred_data)
            self.assertEqual(render.call_args.args[1], "DGS10")
            await udfs.plot(history, "AdjClose")
            self.assertEqual(render.call_args.args[1], "AdjClose")
        with self.assertRaisesRegex(ValueError, "Specify the column"):
            await udfs.plot([["A", "B", "Date"], [1, 2, 46360]])

    async def test_formula_updates_its_named_picture_and_skips_stale_requests(self):
        caller = MagicMock(book_name="PlotPictureTests.xlsx", sheet_name="Prices", address="$L$2")
        history = [["Symbol", "Date", "Close"], ["AAPL", 46360, 100], ["AAPL", 46361, 110]]
        with (patch.object(udfs.xw, "WithScript", create=True) as with_script,
              patch.object(AsyncClient, "plot", new_callable=AsyncMock) as fallback):
            await udfs.plot(history, "Close", caller=caller)
            first = with_script.call_args.kwargs["args"]
            history[-1][-1] = 120
            await udfs.plot(history, "Close", caller=caller)
            latest = with_script.call_args.kwargs["args"]
        self.assertEqual(with_script.call_args.args, (fallback.return_value, "update_plot_picture"))
        self.assertNotEqual(first[2], latest[2])

        book = MagicMock(flush=AsyncMock())
        book.name = caller.book_name
        sheet = book.sheets["Prices"]
        cell = sheet["$L$2"]
        with patch.object(AsyncClient, "_plot_figure") as render:
            udfs.update_plot_picture(book, *first)
            render.assert_not_called()
            udfs.update_plot_picture(book, *latest)
            self.assertEqual(render.call_args.args[0]["Close"].tolist(), [100, 120])
            udfs.update_plot_picture(book, *latest)

        self.assertEqual(sheet.pictures.add.call_count, 2)
        picture = sheet.pictures.add.return_value
        self.assertEqual((picture.width, picture.height), (360, 202.5))
        for call in sheet.pictures.add.call_args_list:
            self.assertEqual(call.kwargs["name"], "Findatrix Plot L2")
            self.assertIs(call.kwargs["anchor"], cell)
            self.assertTrue(call.kwargs["update"])
            self.assertEqual((call.kwargs["width"], call.kwargs["height"]), (360, 202.5))


class SnapshotTests(IsolatedAsyncioTestCase):
    async def test_alpaca_keeps_valid_rows_and_uses_close_before_quote_day(self):
        with (
            patch.dict(os.environ, {"FD_ALPACA_API_KEY": "key", "FD_ALPACA_API_SECRET": "secret"}),
            patch.object(alpaca.AlpacaProvider, "price_and_time", AsyncMock(side_effect=[
                (110, "2026-12-07T20:00:00Z"), DataError("No quote"), (75, None),
            ])),
            patch.object(alpaca.AlpacaProvider, "_bars", AsyncMock(return_value=[
                {"c": 98}, {"c": 100},
            ])) as bars,
        ):
            rows = await udfs.snapshot([["AAPL"], ["INVALID"], [""], ["MSFT"], ["AAPL"]])
        self.assertEqual(rows[0], ["Symbol", "Price", "Time", "Previous Close", "Daily Change", "Status"])
        self.assertEqual(rows[1][:4], ["AAPL", 110, "2026-12-07 20:00:00 UTC", 100])
        self.assertAlmostEqual(rows[1][4], 0.1)
        self.assertEqual(rows[1][5], "OK")
        self.assertEqual(rows[2], ["INVALID", None, None, None, None, "Error: No quote"])
        self.assertEqual(rows[3], ["MSFT", 75, None, None, None,
                                   "Unavailable: quote time, previous close"])
        self.assertEqual(len(rows), 4)
        bars.assert_awaited_once()
        self.assertEqual(bars.call_args.args[2].isoformat(), "2026-12-06T23:59:59-05:00")

    @patch.dict(os.environ, {"FD_ALPHA_VANTAGE_API_KEY": "test-key"})
    async def test_alpha_vantage_uses_one_end_of_day_quote(self):
        with patch.object(alpha_vantage.AlphaVantageProvider, "_quote", AsyncMock(return_value={
            "05. price": "90", "07. latest trading day": "2026-12-07", "08. previous close": "100",
        })) as quote:
            rows = await udfs.snapshot("IBM", "alpha_vantage")
        quote.assert_awaited_once_with("IBM", minimum_interval=1.1)
        self.assertEqual(rows[1][:4], ["IBM", 90, "2026-12-07", 100])
        self.assertAlmostEqual(rows[1][4], -0.1)

    async def test_alpha_vantage_snapshot_respects_minimum_and_slower_limits(self):
        quote = {"Global Quote": {"05. price": "90", "07. latest trading day": "2026-12-07",
                                  "08. previous close": "100"}}
        for limit, interval in (("", 1.1), ("120", 1.1), ("30", 2.0)):
            with (
                self.subTest(limit=limit),
                patch.dict("os.environ", {"FD_ALPHA_VANTAGE_API_KEY": "test-key",
                                          "FD_ALPHA_VANTAGE_REQUESTS_PER_MINUTE": limit}),
                patch.object(alpha_vantage, "_wait_for_request_slot", AsyncMock()) as pace,
                patch.object(alpha_vantage, "get_json", AsyncMock(return_value=quote)),
            ):
                rows = await udfs.snapshot("IBM,AAPL", "alpha_vantage")
                self.assertEqual([row[-1] for row in rows[1:]], ["OK", "OK"])
                self.assertEqual([call.args for call in pace.await_args_list],
                                 [(interval,), (interval,)])

    async def test_yahoo_uses_chart_previous_close(self):
        with patch("findatrix.providers.yahoo.YahooProvider.get_info", AsyncMock(return_value={
            "regularMarketPrice": 100, "regularMarketTime": 1704153600, "chartPreviousClose": 100,
        })) as info:
            rows = await udfs.snapshot("AAPL", "yahoo")
        info.assert_awaited_once_with("AAPL")
        self.assertEqual(rows[1], ["AAPL", 100, "2024-01-02 00:00:00 UTC", 100, 0, "OK"])


class ClientReturnTests(TestCase):
    def test_clients_calculate_returns_for_each_symbol(self):
        dates = pd.date_range("2026-12-01", periods=3, name="Date")
        columns = pd.MultiIndex.from_product([["Close"], ["AAPL", "MSFT"]],
                                             names=["Field", "Symbol"])
        history = pd.DataFrame([[100, 50], [110, 100], [99, None]], index=dates, columns=columns)
        sync = Client(provider="alpaca").returns(history, "Close", "Return close")
        async_result = asyncio.run(AsyncClient(provider="alpaca").returns(
            history, "Close", "Return close",
        ))
        pd.testing.assert_frame_equal(sync, async_result)
        self.assertEqual(sync.columns.tolist(), [("Return close", "AAPL"), ("Return close", "MSFT")])
        self.assertTrue(sync.iloc[0].isna().all())
        self.assertAlmostEqual(sync.iloc[1, 0], 0.1)
        self.assertEqual(sync.iloc[1, 1], 1.0)
        self.assertTrue(pd.isna(sync.iloc[2, 1]))
        single = history.xs("AAPL", axis=1, level="Symbol")
        self.assertAlmostEqual(Client(provider="alpaca").returns(
            single, "Close", "Log return", "log",
        ).iloc[1, 0], log(1.1))
        long = pd.DataFrame({"Symbol": ["AAPL", "AAPL", "MSFT"], "Close": [100, 110, 50]})
        long_result = Client(provider="alpaca").returns(long, "Close", "Return close")
        self.assertAlmostEqual(long_result.iloc[1, 0], 0.1)
        self.assertTrue(pd.isna(long_result.iloc[2, 0]))


class ReturnTests(IsolatedAsyncioTestCase):
    async def test_arithmetic_returns_align_and_reset_per_symbol(self):
        history = [["Symbol", "Close", "AdjClose"], ["AAPL", 100, 80],
                   ["AAPL", 110, 96], ["MSFT", 200, 150], ["MSFT", 180, 135]]
        with patch.object(AsyncClient, "returns", wraps=AsyncClient.returns) as client_returns:
            result = await returns(history, "Close", "Return close")
        client_returns.assert_awaited_once()
        self.assertEqual(result[0], ["Return close"])
        self.assertEqual(result[1], [""])
        self.assertAlmostEqual(result[2][0], 0.1)
        self.assertEqual(result[3], [""])
        self.assertAlmostEqual(result[4][0], -0.1)
        self.assertEqual(await returns(history[:1], "Close", "Returns"), [["Returns"]])

    async def test_log_returns_use_selected_adjusted_close(self):
        history = [["Symbol", "Close", "AdjClose"], ["AAPL", 100, 80],
                   ["AAPL", 110, 96], ["AAPL", 99, 86.4]]
        result = await returns(history, " adjClose ", "Adjusted return", " LOG ")
        self.assertEqual(result[:2], [["Adjusted return"], [""]])
        self.assertAlmostEqual(result[2][0], log(1.2))
        self.assertAlmostEqual(result[3][0], log(0.9))

    async def test_invalid_observations_keep_row_alignment(self):
        history = [["Symbol", "Close"], *[["AAPL", value] for value in
                   (10, "", 0, 5, -5, 10, "missing")]]
        self.assertEqual(
            await returns(history, "Close", "Returns", "log"),
            [["Returns"], [""], [""], [""], ["#DIV/0!"], ["#NUM!"], ["#NUM!"], ["#VALUE!"]],
        )

    @patch.dict(os.environ, {"FD_ERROR_MODE": "excel"})
    async def test_rejects_anchor_value_and_unknown_options(self):
        with self.assertRaisesRegex(ValueError, "spill"):
            await returns([["Symbol"]], "Close", "Returns")
        with self.assertRaisesRegex(ValueError, "column must"):
            await returns([["Symbol", "Close"]], "Open", "Returns")
        for invalid in (0, 1, "other"):
            with self.subTest(type=invalid), self.assertRaisesRegex(ValueError, "type must be arith or log"):
                await returns([["Symbol", "Close"]], "Close", "Returns", invalid)


class YahooWorksheetTests(IsolatedAsyncioTestCase):
    @patch.dict(os.environ, {"FD_ERROR_MODE": "excel"})
    async def test_price_and_info_use_proxy_without_excel(self):
        raw = json.dumps({"chart": {"result": [{"meta": {
            "regularMarketPrice": 123.5, "regularMarketTime": 1704205800, "details": ["Nasdaq"],
        }}]}})
        with patch.dict("os.environ", {"FD_YAHOO_PROXY": "https://example.com/"}), patch.object(
            yahoo_transport, "sys", MagicMock(platform="emscripten")
        ), patch.object(
            yahoo_transport, "_proxy_fetch", AsyncMock(return_value=raw)
        ) as fetch:
            quotes = await udfs.price([[0, "MSFT"], ["AAPL", "AAPL"]],
                                      provider="yahoo")
            with patch.dict("os.environ", {"FD_YAHOO_PROXY": ""}):
                info = await udfs.info([["AAPL"]], "yahoo")
            with self.assertRaisesRegex(ValueError, 'Choose provider'):
                await udfs.price([["AAPL"]], "excel")
        self.assertEqual(quotes, [
            ["Symbol", "Time", "Price"],
            ["AAPL", "2024-01-02 14:30:00 UTC", 123.5],
            ["MSFT", "2024-01-02 14:30:00 UTC", 123.5],
        ])
        self.assertEqual(info, [["Field", "Value"], ["regularMarketPrice", 123.5],
                                ["regularMarketTime", 1704205800], ["details", '["Nasdaq"]']])
        urls = [call.args[0] for call in fetch.await_args_list]
        self.assertIn("https://example.com/https://query1.finance.yahoo.com/", urls[0])
        self.assertIn("/MSFT?", urls[1])
        self.assertTrue(urls[2].startswith(yahoo_transport.DEFAULT_YAHOO_PROXY))

    async def test_history_and_financials_spill_with_blanks(self):
        async def fetch(url, timeout, cors_dev_key=None):
            if "/chart/" in url:
                return json.dumps({"chart": {"result": [{
                    "meta": {"exchangeTimezoneName": "UTC"},
                    "timestamp": [1704153600],
                    "indicators": {"quote": [{
                        "open": [10], "high": [12], "low": [9], "close": [11], "volume": [50],
                    }]},
                }]}})
            key = parse_qs(urlsplit(url).query)["type"][0]
            rows = [{"asOfDate": "2024-01-02", "reportedValue": {"raw": 42}}]
            return json.dumps({"timeseries": {"result": [
                {key: rows if key == "annualOperatingCashFlow" else []},
            ]}})

        with (patch.object(yahoo_transport, "sys", MagicMock(platform="emscripten")),
              patch.object(yahoo_transport, "_proxy_fetch", side_effect=fetch)):
            history = await udfs.history("AAPL, MSFT", "2024-01-01", "2024-02-01", provider="yahoo")
            statement = await udfs.financials("AAPL", "cash_flow", start="2024-01-01",
                                              end="2024-02-01", provider="yahoo")
            serial_history = await udfs.history("AAPL, MSFT", 45292, 45323.0, " D ", provider=" YaHoo ")
            serial_statement = await udfs.financials("AAPL", "cash_flow", start=45292,
                                                     end=45323.0, provider="yahoo")
        self.assertEqual(history[0], ["Symbol", "Date", "Close", "AdjClose", "Open", "High", "Low", "Volume"])
        self.assertEqual(history[1], ["AAPL", pd.Timestamp("2024-01-02"), 11, None, 10, 12, 9, 50])
        self.assertEqual(history[2][0], "MSFT")
        self.assertEqual(statement[:3], [
            ["Measure", pd.Timestamp("2024-01-02")],
            ["OperatingCashFlow", 42],
            ["InvestingCashFlow", None],
        ])
        self.assertEqual(serial_history, history)
        self.assertEqual(serial_statement, statement)


class SecEdgarWorksheetTests(IsolatedAsyncioTestCase):
    async def test_removing_filings_clears_only_its_generated_link_cells(self):
        book = MagicMock()
        book.name = "Book.xlsx"
        book.flush = AsyncMock()
        sheet = book.sheets["Sheet1"]
        anchor = sheet["A1"]
        edited = sheet["A1:B2"]
        anchor.row = anchor.column = edited.row = edited.column = 1
        edited.shape = (2, 2)
        anchor.get_formula = AsyncMock(side_effect=['=FD.FILINGS("AAPL")', ""])
        first_link = MagicMock()
        url1, url2 = MagicMock(), MagicMock()
        url1.get_address.return_value = "E2"
        url2.get_address.return_value = "E3"
        anchor.offset.side_effect = lambda row, col: {
            (0, 5): first_link, (1, 4): url1, (2, 4): url2,
        }[row, col]
        links = first_link.resize.return_value.options.return_value
        links.get_formula = AsyncMock(return_value=[
            ["Link (delete manually)"], ['=HYPERLINK(E2,"View Filing")'], ["User data"],
        ])
        event = MagicMock(sheet="Sheet1", address="A1:B2")
        tracked = {("Book.xlsx", "Sheet1", "A1"): 2}
        with patch.object(udfs, "_filing_link_ranges", tracked):
            await udfs.clear_removed_filing_links(book, event)
            first_link.offset.assert_not_called()
            await udfs.clear_removed_filing_links(book, event)
        self.assertEqual([call.args for call in first_link.offset.call_args_list], [(0, 0), (1, 0)])
        self.assertEqual(first_link.offset.return_value.resize.return_value.clear_contents.call_count, 2)
        self.assertEqual(tracked, {})

    async def test_filing_link_script_references_the_adjacent_url_column(self):
        book = MagicMock()
        book.flush = AsyncMock()
        anchor = book.sheets["Sheet1"]["A1"]
        anchor.get_value = AsyncMock(return_value="Form type")
        anchor.offset.side_effect = lambda row, col: {
            (0, 5): adjacent, (1, 4): url,
        }[row, col]
        adjacent, url = MagicMock(), MagicMock()
        url.get_address.return_value = "E2"
        links = adjacent.resize.return_value.options.return_value
        links.get_formula = AsyncMock(return_value=[[""], [""]])
        await udfs.write_filing_links(book, "Sheet1", "A1", 1)
        self.assertEqual(links.formula, [["Link (delete manually)"], ['=HYPERLINK(E2,"View Filing")']])
        font = links.offset.return_value.resize.return_value.api.format.font
        self.assertEqual(font.color, "#0563C1")
        self.assertEqual(font.underline, "Single")
        links.get_formula.return_value = [["Link (delete manually)"], ["User data"]]
        with self.assertRaisesRegex(ValueError, "Leave the column"):
            await udfs.write_filing_links(book, "Sheet1", "A1", 1)
        book.flush.assert_awaited_once()

    async def test_python_filings_share_filters_and_use_direct_https(self):
        entity = {"name": "Apple Inc.", "filings": {"recent": {
            "form": ["10-K", "4"],
            "filingDate": ["2024-11-01", "2024-12-02"],
            "reportDate": ["2024-09-28", ""],
            "accessionNumber": ["0000320193-24-000001", "0001140361-24-000002"],
            "primaryDocument": ["aapl.htm", "form4.xml"],
        }}}
        options = {"start": "2024-01-01", "end": "2025-01-01"}
        with patch.dict("os.environ", {"FD_EDGAR_USER_AGENT": "Example Research analyst@example.com",
                                       "FD_EDGAR_PROXY": "invalid proxy URL"}), patch.object(
            sec_edgar, "_cache", sec_edgar.OrderedDict()
        ), patch.object(sec_edgar, "get_json", AsyncMock(return_value=entity)) as fetch:
            client = AsyncClient(provider="edgar")
            result = await client.filings(320193, forms=[" OWNERSHIP ", " 10-k "], **options)
            sync = Client(provider="edgar")
            annual = await asyncio.to_thread(sync.filings, "CIK0000320193", forms="10-K", **options)
        self.assertEqual(result["Form type"].tolist(), ["4", "10-K"])
        self.assertTrue(pd.isna(result.at[0, "Reporting date"]))
        self.assertEqual(annual["Filing date"].tolist(), [pd.Timestamp("2024-11-01")])
        self.assertTrue(annual.at[0, "Filing URL"].endswith("/aapl.htm"))
        fetch.assert_awaited_once()
        self.assertEqual(fetch.await_args.args[:2], ("data.sec.gov", "/submissions/CIK0000320193.json"))
        self.assertEqual(fetch.await_args.kwargs["headers"],
                         {"User-Agent": "Example Research analyst@example.com"})

    @patch.dict(os.environ, {"FD_ERROR_MODE": "excel"})
    async def test_filings_verifies_company_and_filters_sec_records(self):
        recent = {
            "form": ["10-K/A", "4", "DEF 14C", "8-K"],
            "filingDate": ["2024-12-30", "2024-12-31", "2024-12-29", "2025-01-01"],
            "reportDate": ["2024-09-28", "", "", ""],
            "accessionNumber": ["0000320193-24-000001", "0001140361-24-000002",
                                "0000320193-24-000003", "0000320193-25-000004"],
            "primaryDocument": ["", "xslF345X05/form4.xml", "proxy.htm", ""],
        }
        issuer = {"name": "Apple Inc.", "filings": {"recent": recent, "files": [
            {"name": "CIK0000320193-submissions-001.json", "filingTo": "2022-01-01"},
        ]}}
        tickers = {"0": {"ticker": "AAPL", "cik_str": 320193}}
        with patch.object(sec_edgar, "_cache", sec_edgar.OrderedDict()), patch.object(
            sec_edgar, "get_json", AsyncMock(side_effect=[tickers, issuer, {}])
        ) as fetch:
            reports = await udfs.filings("aapl", "10-K", "2024-01-01", "2025-01-01")
            proxies = await udfs.filings("aapl", form="pRoXy", start="2024-01-01", end="2025-01-01")
            all_rows = await udfs.filings([[320193]], start=45292, end=45658)
            ownership = await udfs.filings("AAPL", "ownership", 45292, 45658)
            with self.assertRaisesRegex(DataError, "no verified company record"):
                await udfs.filings("CIK9999999999")
        self.assertEqual([row[0] for row in reports[1:]], ["10-K/A"])
        self.assertEqual([row[0] for row in proxies[1:]], ["DEF 14C"])
        self.assertEqual([row[0] for row in all_rows[1:]], ["4", "10-K/A", "DEF 14C"])
        self.assertEqual(ownership, [all_rows[0], all_rows[1]])
        self.assertIsNone(all_rows[1][3])
        self.assertTrue(all_rows[1][4].endswith("/320193/000114036124000002/xslF345X05/form4.xml"))
        self.assertTrue(reports[1][4].endswith("/0000320193-24-000001-index.htm"))
        self.assertEqual(fetch.await_count, 3)

    async def test_all_mode_reads_actual_lines_for_excel_and_python(self):
        submissions = {"name": "Apple Inc.", "tickers": ["AAPL"], "filings": {"recent": {
            "form": ["10-Q", "10-Q/A", "8-K"],
            "reportDate": ["2024-06-30"] * 3,
            "filingDate": ["2024-08-01", "2024-08-02", "2024-08-03"],
            "accessionNumber": ["0000320193-24-000001", "0000320193-24-000002",
                                "0000320193-24-000003"],
        }}}
        summary = """<FilingSummary><MyReports>
            <Report><MenuCategory>Notes</MenuCategory><ShortName>Cash flows</ShortName>
                <HtmlFileName>R1.htm</HtmlFileName></Report>
            <Report><MenuCategory>Statements</MenuCategory><ShortName>Statements of Cash Flows</ShortName>
                <HtmlFileName>R2.htm</HtmlFileName></Report>
            <Report><MenuCategory>Statements</MenuCategory><ShortName>Statements of Operations</ShortName>
                <HtmlFileName>R3.htm</HtmlFileName></Report>
            </MyReports></FilingSummary>"""
        report = """<table class="report">
            <tr><th class="tl">Statement - USD ($)<br>$ in Millions</th>
                <th class="th">3 Months Ended</th><th class="th">6 Months Ended</th></tr>
            <tr><th class="th">Jun. 30, 2024</th><th class="th">Jun. 30, 2024</th></tr>
            <tr><td class="pl"><a onclick="code('defref_aapl_CustomMeasure')">Custom line</a></td>
                <td class="num">$ (12.5)<sup>1</sup></td><td class="nump">34.5</td></tr>
            <tr><td class="pl">Section heading</td><td class="text"></td><td class="text"></td></tr>
            </table>"""
        async def fetch_report(host, path, timeout, **kwargs):
            self.assertIn("/000032019324000001/", path)
            if path.endswith("/FilingSummary.xml"):
                return summary
            self.assertTrue(path.endswith(("/R2.htm", "/R3.htm")), path)
            return report

        options = {"start": "2024-01-01", "end": "2025-01-01",
                   "frequency": "q", "fields": "all"}
        env = {"FD_EDGAR_USER_AGENT": "Test Organization test@example.com",
               "FD_EDGAR_PROXY": "https://proxy.example/"}
        with patch.dict("os.environ", env), patch.object(
            sec_edgar, "_cache", sec_edgar.OrderedDict()
        ), patch.object(sec_edgar, "get_json", AsyncMock(return_value=submissions)) as fetch_submissions, patch.object(
            sec_edgar, "get_text", AsyncMock(side_effect=fetch_report)
        ) as fetch:
            rows = await udfs.financials("CIK320193", statement="cash_flow", **options)
            info = dict((await udfs.info([["CIK320193"]], " EdGar "))[1:])
            client = AsyncClient(provider="edgar")
            result = await client.financials("CIK320193", **options)
            selected = await client.fields("CIK320193", ["name", "cik"])
            sync = Client(provider="edgar")
            sync_result = await asyncio.to_thread(sync.financials, "CIK320193", **options)
            names = await asyncio.to_thread(sync.field_names, "CIK320193")
        day = pd.Timestamp("2024-06-30")
        self.assertEqual(rows, [["Measure", day], ["Reported units and period",
                          "USD ($); $ in Millions; 6 months ended"], ["Custom line", 34.5]])
        self.assertEqual(result.at[day, "Custom line"], -12.5)
        self.assertEqual(result.attrs["sec_edgar_display_units"][day],
                         "USD ($); $ in Millions; 3 months ended")
        pd.testing.assert_frame_equal(sync_result, result)
        self.assertEqual(fetch.await_count, 4)
        self.assertEqual(fetch_submissions.await_count, 2)  # One request per transport.
        self.assertEqual(selected, {"name": "Apple Inc.", "cik": "0000320193"})
        self.assertEqual(info["tickers"], '["AAPL"]')
        self.assertEqual(json.loads(info["latestFiling"])["form"], "10-Q")
        self.assertIn("latestFiling", names)

    async def test_desktop_clients_use_direct_sec_https_and_share_cache(self):
        facts = {"facts": {"us-gaap": {"NetIncomeLoss": {"units": {"USD": [
            {"start": "2024-01-01", "end": "2024-12-31", "filed": "2025-02-28",
             "form": "10-K", "val": 123},
        ]}}}}}
        env = {"FD_EDGAR_USER_AGENT": "Test Organization test@example.com",
               "FD_EDGAR_PROXY": "invalid proxy URL"}
        with patch.dict("os.environ", env), patch.object(
            sec_edgar, "_cache", sec_edgar.OrderedDict()
        ), patch.object(sec_edgar, "get_json", AsyncMock(side_effect=[
            {"0": {"ticker": "AAPL", "cik_str": 320193}}, facts,
        ])) as fetch:
            options = {"start": "2024-01-01", "end": "2025-01-01"}
            result = await AsyncClient(provider="edgar").financials("AAPL", **options)
            sync = Client(provider="edgar")
            sync_result = await asyncio.to_thread(sync.financials, "CIK0000320193", **options)
        self.assertEqual(result.loc[pd.Timestamp("2024-12-31"), "NetIncome"], 123)
        pd.testing.assert_frame_equal(sync_result, result)
        self.assertEqual([call.args[:2] for call in fetch.await_args_list], [
            ("www.sec.gov", "/files/company_tickers.json"),
            ("data.sec.gov", "/api/xbrl/companyfacts/CIK0000320193.json"),
        ])
        for call in fetch.await_args_list:
            self.assertEqual(call.kwargs["headers"], {"User-Agent": env["FD_EDGAR_USER_AGENT"]})

    async def test_statements_share_company_facts_and_filter_fiscal_periods(self):
        annual = {"start": "2023-10-01", "end": "2024-09-28",
                  "form": "10-K", "filed": "2024-11-01"}
        quarter = {"start": "2024-03-31", "end": "2024-06-29",
                   "form": "10-Q", "filed": "2024-08-01"}
        facts = {"facts": {"us-gaap": {
            "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
                dict(annual, val=100), dict(annual, val=105, form="10-K/A", filed="2024-12-01"),
                dict(quarter, val=30),
            ]}},
            "Assets": {"units": {"USD": [
                {"end": "2024-09-28", "form": "10-K", "filed": "2024-11-01", "val": 200},
            ]}},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
                dict(annual, val=50), dict(quarter, start="2023-10-01", val=40),
            ]}},
        }}}
        calls = []

        async def fetch(host, path, timeout, *, provider):
            calls.append((host, path))
            await asyncio.sleep(0)
            return {"0": {"ticker": "AAPL", "cik_str": 320193}} if path.endswith(
                "company_tickers.json"
            ) else facts

        with patch.dict("os.environ", {"FD_EDGAR_PROXY": "https://proxy.example/sec/"}), patch.object(
            sec_edgar, "_cache", sec_edgar.OrderedDict()
        ), patch.object(sec_edgar, "get_json", side_effect=fetch):
            income, balance, cash = await asyncio.gather(*(
                udfs.financials(symbol, statement, start="2024-01-01", end="2025-01-01",
                                provider="edgar")
                for symbol, statement in [
                    ("AAPL", "income"), ("CIK0000320193", "balance_sheet"), ("AAPL", "cash_flow"),
                ]
            ))
            quarterly = await udfs.financials("AAPL", " IncOme ", " Q ",
                                             "2024-01-01", "2025-01-01", " EdGar ", " Default ")
            quarterly_cash = await udfs.financials("AAPL", "cash_flow", "q",
                                                  "2024-01-01", "2025-01-01", "edgar")
        self.assertEqual(len(calls), 2)
        self.assertIn(("proxy.example", "/sec/" + sec_edgar.FACTS_URL + "0000320193.json"), calls)
        self.assertEqual(income[0], ["Measure", pd.Timestamp("2024-09-28")])
        self.assertIn(["TotalRevenue", 105], income)
        self.assertIn(["TotalAssets", 200], balance)
        self.assertIn(["OperatingCashFlow", 50], cash)
        self.assertEqual(quarterly[0], ["Measure", pd.Timestamp("2024-06-29")])
        self.assertIn(["TotalRevenue", 30], quarterly)
        self.assertEqual(quarterly_cash[0], ["Measure"])


class AlphaVantageWorksheetTests(IsolatedAsyncioTestCase):
    async def test_history_before_available_dates(self):
        payload = {"Time Series (Daily)": {
            "2026-01-05": {"4. close": "12"},
            "2026-01-02": {"4. close": "10"},
        }}
        with patch.object(alpha_vantage.AlphaVantageProvider, "_query", return_value=payload):
            for premium in (False, True):
                client = AsyncClient(provider="alpha_vantage", alpha_vantage_api_key="key",
                                alpha_vantage_premium_data=premium)
                for end in ("2025-12-31", "2026-01-02"):
                    with self.subTest(premium=premium, end=end), self.assertRaisesRegex(
                        DataError, "Alpha Vantage history for AAPL starts on 2026-01-02"
                    ) as error:
                        await client.history("AAPL", start="2025-12-01", end=end)
                    self.assertEqual("100 trading days" in str(error.exception), not premium)
                overlap = await client.history("AAPL", start="2025-12-01", end="2026-01-03")
                self.assertEqual(overlap["Close"].tolist(), [10])
                weekend = await client.history("AAPL", start="2026-01-03", end="2026-01-05")
                self.assertTrue(weekend.empty)

    async def test_premium_excel_settings_and_client_overrides(self):
        adjusted = {"Time Series (Daily)": {
            "2020-01-02": {"1. open": "10", "2. high": "14", "3. low": "9",
                           "4. close": "12.50", "5. adjusted close": "8", "6. volume": "100"},
        }}
        overview = {"Symbol": "IBM", "Name": "International Business Machines"}
        quote = {"Global Quote": {"01. symbol": "IBM", "05. price": "12.50"}}
        env = {"FD_ALPHA_VANTAGE_API_KEY": "test-key", "FD_ALPHA_VANTAGE_PREMIUM_DATA": "true",
               "FD_ALPHA_VANTAGE_REQUESTS_PER_MINUTE": "120"}
        with patch.dict("os.environ", env), patch.object(
            alpha_vantage, "get_json", AsyncMock(side_effect=[adjusted, overview, quote])
        ) as fetch, patch.object(alpha_vantage, "_wait_for_request_slot", AsyncMock()) as pace:
            history = await udfs.history("IBM", "2020-01-01", "2020-01-03", provider="alpha_vantage")
            info = await udfs.info("IBM", "alpha_vantage")
            client = AsyncClient(provider="alpha_vantage", alpha_vantage_premium_data=False,
                            alpha_vantage_requests_per_minute=60)
            self.assertEqual(await client.fields("IBM", "Price"), {"Price": 12.5})
        self.assertEqual(history[1], ["IBM", pd.Timestamp("2020-01-02"), 12.5, 8, 10, 14, 9, 100])
        self.assertIn(["Name", "International Business Machines"], info)
        requests = [parse_qs(urlsplit(call.args[1]).query) for call in fetch.await_args_list]
        self.assertEqual([params["function"][0] for params in requests],
                         ["TIME_SERIES_DAILY_ADJUSTED", "OVERVIEW", "GLOBAL_QUOTE"])
        self.assertEqual(requests[0]["outputsize"], ["full"])
        self.assertEqual([call.args[0] for call in pace.await_args_list], [0.5, 0.5, 1.0])

    async def test_free_price_info_and_history(self):
        quote = {"Global Quote": {"01. symbol": "IBM", "05. price": "12.50",
                                  "06. volume": "100", "07. latest trading day": "2024-01-02"}}
        daily = {"Time Series (Daily)": {
            "2024-01-02": {"1. open": "10", "2. high": "14", "3. low": "9",
                           "4. close": "12.50", "5. volume": "100"},
        }}
        with patch.dict("os.environ", {"FD_ALPHA_VANTAGE_API_KEY": "test-key"}), patch.object(
            alpha_vantage, "get_json", AsyncMock(side_effect=[quote, quote, daily])
        ) as fetch:
            prices = await udfs.price("IBM", "alpha_vantage")
            info = await udfs.info("IBM", "alpha_vantage")
            history = await udfs.history("IBM", "2024-01-02", "2024-01-03", provider="alpha_vantage")
        self.assertEqual(prices[1], ["IBM", "2024-01-02", 12.5])
        self.assertIn(["Volume", 100], info)
        self.assertEqual(history[1], ["IBM", pd.Timestamp("2024-01-02"), 12.5, None, 10, 14, 9, 100])
        requests = [parse_qs(urlsplit(call.args[1]).query) for call in fetch.await_args_list]
        self.assertEqual([params["function"][0] for params in requests],
                         ["GLOBAL_QUOTE", "GLOBAL_QUOTE", "TIME_SERIES_DAILY"])
        self.assertNotIn("outputsize", requests[-1])

    async def test_financials_filter_dates_and_spill_native_fields(self):
        reports = {"quarterlyReports": [
            {"fiscalDateEnding": "2024-03-31", "reportedCurrency": "USD",
             "totalRevenue": "42", "netIncome": "None"},
            {"fiscalDateEnding": "2024-06-30", "reportedCurrency": "USD",
             "totalRevenue": "55", "netIncome": "8"},
        ]}
        with patch.dict("os.environ", {"FD_ALPHA_VANTAGE_API_KEY": "test-key"}), patch.object(
            alpha_vantage, "get_json", AsyncMock(return_value=reports)
        ) as fetch:
            result = await udfs.financials("ibm", "income", "q", 45292, "2024-06-30",
                                           provider="alpha_vantage")
            with self.assertRaisesRegex(ValueError, "a or q"):
                await AsyncClient(provider="alpha_vantage").financials("IBM", frequency="ttm")
        host, path, _ = fetch.await_args.args
        self.assertEqual(host, "www.alphavantage.co")
        self.assertEqual(parse_qs(urlsplit(path).query), {
            "function": ["INCOME_STATEMENT"], "symbol": ["IBM"], "apikey": ["test-key"],
        })
        fetch.assert_awaited_once()
        self.assertEqual(result, [["Measure", pd.Timestamp("2024-03-31")],
                                  ["totalRevenue", 42], ["netIncome", None]])

    async def test_quota_response_redacts_key(self):
        with patch.dict("os.environ", {"FD_ALPHA_VANTAGE_API_KEY": "test-key"}), patch.object(
            alpha_vantage, "get_json", AsyncMock(return_value={"Information": "Quota for test-key"})
        ), self.assertRaisesRegex(DataError, r"Quota for \[redacted\]"):
            await AsyncClient(provider="alpha_vantage").financials("IBM")


class MarketFallbackWorksheetTests(IsolatedAsyncioTestCase):
    async def test_blank_provider_with_credentials_and_financials_default(self):
        with (patch.dict(os.environ, {"FD_ALPACA_API_KEY": "key", "FD_ALPACA_API_SECRET": "secret"}),
              patch.object(alpaca.AlpacaProvider, "price_and_time", return_value=(42, None)),
              patch.object(sec_edgar.SecEdgarProvider, "financials",
                           return_value=pd.DataFrame({"Revenue": [10]}))):
            for blank in (None, "", " \t "):
                with self.subTest(blank=blank):
                    self.assertEqual((await udfs.price("IBM", blank))[1][-1], 42)
                    self.assertEqual((await udfs.financials("IBM", provider=blank))[1], ["Revenue", 10])

    @patch.dict(os.environ, {"FD_ERROR_MODE": "excel"})
    async def test_omitted_provider_uses_yahoo_without_credentials(self):
        quote = {"regularMarketPrice": 100, "regularMarketTime": 1704153600, "chartPreviousClose": 99}
        frame = pd.DataFrame([[100, 98, 90, 105, 89, 1000]],
                             columns=["Close", "AdjClose", "Open", "High", "Low", "Volume"],
                             index=pd.DatetimeIndex(["2024-01-02"], name="Date"))
        with (patch.dict(os.environ, {"FD_ALPACA_API_KEY": "", "FD_ALPACA_API_SECRET": ""}),
              patch("findatrix.providers.yahoo.YahooProvider.get_info", AsyncMock(return_value=quote)),
              patch("findatrix.providers.yahoo.YahooProvider.history", AsyncMock(return_value=frame))):
            for kwargs in ({}, {"provider": None}, {"provider": ""}, {"provider": "  "}):
                with self.subTest(kwargs=kwargs):
                    self.assertEqual((await udfs.price("IBM", **kwargs))[1][-1], 100)
                    self.assertEqual((await udfs.snapshot("IBM", **kwargs))[1][-1], "OK")
                    self.assertIn(["regularMarketPrice", 100], await udfs.info("IBM", **kwargs))
                    rows = await udfs.history("IBM", "2024-01-01", "2024-01-03", **kwargs)
                    self.assertEqual(rows[1][2], 100)
            for fn, args in [(udfs.price, ()), (udfs.snapshot, ()), (udfs.info, ()),
                             (udfs.history, ("2024-01-01", "2024-01-03"))]:
                with self.subTest(fn=fn.__name__), self.assertRaisesRegex(DataError, "FD_ALPACA_API_KEY"):
                    await fn("IBM", *args, provider="alpaca")


class AlpacaWorksheetTests(IsolatedAsyncioTestCase):
    def setUp(self):
        credentials = patch.dict(os.environ, {"FD_ALPACA_API_KEY": "key", "FD_ALPACA_API_SECRET": "secret"})
        credentials.start()
        self.addCleanup(credentials.stop)

    async def test_paid_sip_settings_and_client_overrides(self):
        now = datetime(2024, 1, 2, 16, tzinfo=timezone.utc)
        trade = {"trades": {"AAPL": {"p": 123.5, "t": "2024-01-02T15:59:00Z"}}}
        env = {"FD_ALPACA_REALTIME_SIP": "true", "FD_ALPACA_REQUESTS_PER_MINUTE": "120"}
        with patch.dict("os.environ", env), patch.object(alpaca, "datetime", wraps=datetime) as clock, patch.object(
            alpaca, "_get_json", AsyncMock(side_effect=[trade, {"bars": []}, trade, {"bars": []}])
        ) as fetch, patch.object(alpaca._pacer, "wait", AsyncMock()) as pace:
            clock.now.return_value = now
            quotes = await udfs.price("AAPL", "alpaca")
            await udfs.history("AAPL", "2024-01-02", "2024-01-03", provider="alpaca")
            client = AsyncClient(provider="alpaca", alpaca_realtime_sip=False,
                            alpaca_requests_per_minute=60)
            await client.price("AAPL")
            await client.history("AAPL", start="2024-01-02", end="2024-01-03")
        self.assertEqual(quotes[1], ["AAPL", "2024-01-02 15:59:00 UTC", 123.5])
        requests = [parse_qs(urlsplit(call.args[0]).query) for call in fetch.await_args_list]
        self.assertEqual([params["feed"][0] for params in requests], ["sip", "sip", "iex", "sip"])
        self.assertEqual(requests[1]["end"], ["2024-01-02T16:00:00+00:00"])
        self.assertEqual(requests[3]["end"], ["2024-01-02T15:44:00+00:00"])
        self.assertEqual([call.args[0] for call in pace.await_args_list], [0.5, 0.5, 1.0, 1.0])

    async def test_info_combines_paper_asset_and_price_fallback(self):
        responses = [
            {"symbol": "AAPL", "name": "Apple Inc.", "tradable": True},
            {"trades": {}},
            {"bars": [{"c": 123.5, "t": "2024-01-02T14:30:00Z"}]},
        ]
        with patch.dict("os.environ", {
            "FD_ALPACA_API_KEY": "test-key", "FD_ALPACA_API_SECRET": "test-secret",
        }), patch.object(alpaca, "get_json", AsyncMock(side_effect=responses)) as fetch:
            rows = await udfs.info([["aapl"]])
        self.assertEqual(rows, [
            ["Field", "Value"], ["symbol", "AAPL"], ["name", "Apple Inc."],
            ["tradable", True], ["Price", 123.5], ["Time", "2024-01-02 14:30:00 UTC"],
        ])
        asset, latest, fallback = fetch.await_args_list
        self.assertEqual(asset.args[:2], ("paper-api.alpaca.markets", "/v2/assets/AAPL"))
        self.assertEqual(latest.args[0], "data.alpaca.markets")
        self.assertEqual(fallback.args[0], "data.alpaca.markets")

    async def test_price_falls_back_to_delayed_sip_when_iex_is_empty(self):
        with patch.object(alpaca, "_get_json", AsyncMock(side_effect=[
            {"trades": {"AAPL": None}}, {"bars": [{"c": 123.5, "t": "2024-01-02T14:30:00Z"}]},
        ])) as request:
            prices = await udfs.price("AAPL", "alpaca")
        path = request.await_args.args[0]
        params = parse_qs(urlsplit(path).query)
        self.assertEqual(urlsplit(path).path, "/v2/stocks/AAPL/bars")
        self.assertEqual(params["feed"], ["sip"])
        self.assertEqual(params["timeframe"], ["1Min"])
        self.assertEqual(params["sort"], ["desc"])
        self.assertEqual(params["limit"], ["1"])
        self.assertEqual(prices[1], ["AAPL", "2024-01-02 14:30:00 UTC", 123.5])

    async def test_basic_feeds_and_adjusted_history(self):
        async def get_json(path, timeout, **options):
            params = parse_qs(urlsplit(path).query)
            if "/trades/latest" in path:
                self.assertEqual(params, {"symbols": ["AAPL"], "feed": ["iex"]})
                return {"trades": {"AAPL": {"p": 123.5, "t": "2024-01-02T14:30:00.123456789Z"}}}
            self.assertEqual(params["feed"], ["sip"])
            self.assertEqual(params["end"], ["2024-01-03T23:59:59-05:00"])
            if params["adjustment"] == ["split,dividend"]:
                return {"bars": [{"t": "2024-01-02T05:00:00Z", "c": 9}]}
            self.assertEqual(params["adjustment"], ["raw"])
            bar = {"o": 10, "h": 12, "l": 9, "c": 11, "v": 50}
            if params.get("page_token") == ["next"]:
                return {"bars": [dict(bar, t="2024-01-03T05:00:00Z")]}
            return {"bars": [dict(bar, t="2024-01-02T05:00:00Z")],
                    "next_page_token": "next"}

        with patch.dict("os.environ", {"FD_YAHOO_PROXY": "invalid proxy URL"}), patch.object(
            alpaca, "_get_json", side_effect=get_json
        ) as request:
            prices = await udfs.price([["AAPL"]])
            history = await udfs.history("AAPL", 45293, 45295)
        self.assertEqual(request.await_count, 4)
        self.assertEqual(prices[1], ["AAPL", "2024-01-02 14:30:00 UTC", 123.5])
        self.assertEqual(history[1:], [
            ["AAPL", pd.Timestamp("2024-01-02"), 11, 9, 10, 12, 9, 50],
            ["AAPL", pd.Timestamp("2024-01-03"), 11, None, 10, 12, 9, 50],
        ])
