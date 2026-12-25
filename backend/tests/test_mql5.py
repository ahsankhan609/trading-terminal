"""The helper that runs inside MetaTrader 5 may read the calendar and write files, nothing else."""

import re
from pathlib import Path

SOURCE = Path(__file__).parents[1] / "macro_terminal" / "mql5" / "MacroTerminalCalendar.mq5"
# Everything it calls that is not its own. Trading, internet and other programs are not in here.
ALLOWED = {
    "ArraySize",
    "CalendarCountries",
    "CalendarEventByCountry",
    "CalendarValueHistory",
    "CalendarValueLast",
    "EnumToString",
    "FileClose",
    "FileIsExist",
    "FileMove",
    "FileOpen",
    "FileWriteString",
    "GetLastError",
    "IntegerToString",
    "IsStopped",
    "ResetLastError",
    "Sleep",
    "StringFormat",
    "StringReplace",
    "StringToTime",
    "TerminalInfoInteger",
    "TimeGMT",
    "TimeLocal",
    "TimeToStruct",
    "TimeTradeServer",
}


def test_helper_only_reads_the_calendar_and_writes_files():
    code = re.sub(r"//[^\n]*", "", re.sub(r'"(?:\\.|[^"\\])*"', '""', SOURCE.read_text("utf-8")))
    own = set(re.findall(r"^(?:void|int|bool|string)\s+(\w+)\(", code, re.M))
    called = set(re.findall(r"\b(\w+)\s*\(", code)) - {"if", "while", "for", "return"}

    assert called - own == ALLOWED
    assert not re.search(r"#\s*(import|include|resource)\b", code)
