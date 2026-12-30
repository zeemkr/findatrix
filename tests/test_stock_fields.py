import sys
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch

from findatrix import ExcelProvider, AsyncClient, DataError


class StockFieldsTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.book = MagicMock()
        self.book.flush = AsyncMock()
        self.client = AsyncClient(provider="excel", providers={"excel": ExcelProvider(self.book, stock_cells={"BA": ("Don's Quotes", "B1")})})

    async def test_discover_metadata_without_sheet_write(self):
        ctx = MagicMock()
        self.book.officejs.return_value.__aenter__.return_value = ctx
        ctx.sync = AsyncMock()
        cell = ctx.workbook.worksheets.getItem.return_value.getRange.return_value
        cell.valuesAsJsonLocal = [[{"properties": {"Price": {}, "Change (%)": {}}}]]
        with patch.dict(sys.modules, {"xlwings": MagicMock(OfficeJsError=RuntimeError)}):
            self.assertEqual(await self.client.field_names("BA"), ["Change (%)", "Price"])
        cell.load.assert_called_once_with("valuesAsJsonLocal")
        self.book.sheets.add.assert_not_called()

    async def test_dot_function_fallback(self):
        self.book.officejs = None
        sheet = self.book.sheets.add.return_value
        sheet.__getitem__.return_value.options.return_value.get_value = AsyncMock(
            return_value=[["Change"], ["Price"]])
        with patch("findatrix.providers.excel.evaluate", new_callable=AsyncMock,
                   side_effect=["Change", 2]) as evaluate:
            self.assertEqual(await self.client.field_names("BA"), ["Change", "Price"])
            self.assertEqual(evaluate.await_args_list[0].args[2],
                             "='Don''s Quotes'!B1.GetFieldNames()")
        sheet.delete.assert_called_once()

    async def test_selected_and_all(self):
        sheet = self.book.sheets.add.return_value
        cells = {name: MagicMock() for name in ("A1", "A2", "A1:A2")}
        sheet.__getitem__.side_effect = cells.__getitem__
        cells["A1:A2"].options.return_value.get_value = AsyncMock(
            side_effect=[[["#BUSY!"], ["#FIELD!"]], [[0], ["#FIELD!"]], [[0], ["#FIELD!"]]])
        names = ["Change", 'My "Field"']
        with patch("findatrix.providers.excel.asyncio.sleep", new_callable=AsyncMock):
            values = await self.client.fields("BA", names + ["Change"])
        self.assertEqual(list(values.items()), [("Change", 0), ('My "Field"', "#FIELD!")])
        self.assertEqual(cells["A2"].formula, '=FIELDVALUE(\'Don\'\'s Quotes\'!B1,"My ""Field""")')
        with patch.object(self.client.providers["excel"], "field_names", AsyncMock(return_value=names)):
            self.assertEqual(await self.client.fields("BA"), values)

    async def test_single_named_field_and_invalid_requests(self):
        sheet = self.book.sheets.add.return_value
        sheet.__getitem__.return_value.options.return_value.get_value = AsyncMock(return_value=[[2.5]])
        self.assertEqual(await self.client.fields("BA", "Change"), {"Change": 2.5})
        info = {"symbol": "BA", "regularMarketVolume": 0, "validRanges": ["1d"]}
        self.client.provider = "yahoo"
        with patch.object(self.client.providers["yahoo"], "get_info", AsyncMock(return_value=info)):
            self.assertEqual(await self.client.fields("BA"), info)
            self.assertEqual(await self.client.field_names("BA"), list(info))
            values = await self.client.fields("BA", ["missing", "regularMarketVolume"])
            self.assertEqual(list(values.items()), [("missing", None), ("regularMarketVolume", 0)])
        self.client.provider = "excel"
        with self.assertRaises(DataError):
            await self.client.fields("UNMAPPED", "Price")
        with self.assertRaises(ValueError):
            await self.client.fields("BA", [""])
