// Writes MetaTrader's economic calendar into text files, for Macro Terminal.
//
// It only reads the calendar and only writes below MQL5\Files\MacroTerminal. It has no trading
// function, no import of other programs and no internet request (tests/test_mql5.py checks this).
// Leave "Allow Algo Trading" off when adding it: it is not needed.
//
// All times are the broker's server time. Each file is written under another name first and then
// renamed, so that a reader never sees half of one.
#property service
#property copyright "Macro Terminal"
#property link      "https://github.com/ahsankhan609/trading-terminal"
#property version   "1.00"
#property description "Writes the economic calendar into files for Macro Terminal. It has no trading function."

const string FOLDER = "MacroTerminal\\";
const string CURRENCIES[] = {"USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD", "CNY"};
const int FIRST_YEAR = 2005;      // earlier than any calendar entry is expected
const int DAY = 86400;
const int BACK = 10 * DAY;        // results are corrected for some days
const int AHEAD = 60 * DAY;
const int REFRESH = 600;          // seconds: also without a change, new events are added
const int HEARTBEAT = 10;

string last_error = "";

void OnStart()
  {
   ulong change = 0;
   datetime refreshed = 0, beat = 0;
   bool history = false;
   while(!IsStopped())
     {
      if(!TerminalInfoInteger(TERMINAL_CONNECTED))
        {
         Sleep(1000);
         continue;
        }
      MqlCalendarValue changed[];
      ResetLastError();
      const bool first = change == 0;
      const int count = CalendarValueLast(change, changed);
      if(GetLastError() != 0)
         Problem("changes");
      const datetime now = TimeLocal();
      if(first || count > 0 || now - refreshed >= REFRESH)
        {
         if(WriteEvents() && WriteValues("recent.tsv", TimeTradeServer() - BACK, TimeTradeServer() + AHEAD))
            refreshed = now;
        }
      if(!history && refreshed > 0)
         history = WriteHistory();
      if(now - beat >= HEARTBEAT)
        {
         WriteStatus(change, history);
         beat = now;
        }
      Sleep(1000);
     }
  }

void Problem(const string where)
  {
   last_error = where + " " + IntegerToString(GetLastError());
   ResetLastError();
  }

int Create(const string name)
  {
   const int file = FileOpen(FOLDER + name + ".part", FILE_WRITE | FILE_TXT | FILE_UNICODE);
   if(file == INVALID_HANDLE)
      Problem("write " + name);
   return file;
  }

bool Finish(const int file, const string name)
  {
   FileClose(file);
   if(FileMove(FOLDER + name + ".part", 0, FOLDER + name, FILE_REWRITE))
      return true;
   Problem("rename " + name);        // it is being read at this moment, so try again later
   return false;
  }

string Clean(string text)
  {
   StringReplace(text, "\t", " ");
   StringReplace(text, "\r", " ");
   StringReplace(text, "\n", " ");
   return text;
  }

// Millionths, as MetaTrader keeps them. Empty: there is no value.
string Number(const long value)
  {
   return value == LONG_MIN ? "" : IntegerToString(value);
  }

// What each kind of event is.
bool WriteEvents()
  {
   MqlCalendarCountry countries[];
   if(CalendarCountries(countries) <= 0)
     {
      Problem("countries");
      return false;
     }
   const int file = Create("events.tsv");
   if(file == INVALID_HANDLE)
      return false;
   FileWriteString(file, "id\tcountry\tcurrency\tname\tcode\ttype\tsector\tfrequency\ttime_mode"
                         "\tunit\tmultiplier\tdigits\timportance\tsource_url\n");
   int written = 0;
   for(int c = 0; c < ArraySize(countries); c++)
     {
      bool wanted = false;
      for(int i = 0; i < ArraySize(CURRENCIES); i++)
         wanted = wanted || countries[c].currency == CURRENCIES[i];
      if(!wanted)
         continue;
      MqlCalendarEvent events[];
      const int count = CalendarEventByCountry(countries[c].code, events);
      for(int e = 0; e < count; e++)
        {
         FileWriteString(file, StringFormat("%I64u\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%u\t%s\t%s\n",
                                            events[e].id, countries[c].code, countries[c].currency,
                                            Clean(events[e].name), Clean(events[e].event_code),
                                            EnumToString(events[e].type), EnumToString(events[e].sector),
                                            EnumToString(events[e].frequency), EnumToString(events[e].time_mode),
                                            EnumToString(events[e].unit), EnumToString(events[e].multiplier),
                                            events[e].digits, EnumToString(events[e].importance),
                                            Clean(events[e].source_url)));
         written++;
        }
     }
   ResetLastError();
   return Finish(file, "events.tsv") && written > 0;
  }

// The values of all events between two times.
bool WriteValues(const string name, const datetime from, const datetime to)
  {
   const int file = Create(name);
   if(file == INVALID_HANDLE)
      return false;
   FileWriteString(file, "id\tevent_id\ttime\tperiod\trevision\tactual\tprevious\trevised_previous"
                         "\tforecast\timpact\n");
   bool complete = true;
   for(int i = 0; i < ArraySize(CURRENCIES) && !IsStopped(); i++)
     {
      MqlCalendarValue values[];
      ResetLastError();
      const int count = CalendarValueHistory(values, from, to, NULL, CURRENCIES[i]);
      const int error = GetLastError();
      if(error != 0 && error != ERR_CALENDAR_NO_DATA)
        {
         Problem(name + " " + CURRENCIES[i]);
         complete = false;
        }
      for(int v = 0; v < count; v++)
         FileWriteString(file, StringFormat("%I64u\t%I64u\t%I64d\t%I64d\t%d\t%s\t%s\t%s\t%s\t%s\n",
                                            values[v].id, values[v].event_id, (long)values[v].time,
                                            (long)values[v].period, values[v].revision,
                                            Number(values[v].actual_value), Number(values[v].prev_value),
                                            Number(values[v].revised_prev_value),
                                            Number(values[v].forecast_value),
                                            EnumToString(values[v].impact_type)));
     }
   if(!complete || IsStopped())
     {
      FileClose(file);
      return false;
     }
   return Finish(file, name);
  }

// One file for each year. Those that exist already are kept, except the last two.
bool WriteHistory()
  {
   MqlDateTime today;
   TimeToStruct(TimeTradeServer(), today);
   for(int year = today.year; year >= FIRST_YEAR && !IsStopped(); year--)
     {
      const string name = StringFormat("history-%d.tsv", year);
      if(year < today.year - 1 && FileIsExist(FOLDER + name))
         continue;
      const datetime from = StringToTime(StringFormat("%d.01.01", year));
      const datetime to = StringToTime(StringFormat("%d.01.01", year + 1)) - 1;
      if(!WriteValues(name, from, to))
         return false;
      Sleep(200);
     }
   return !IsStopped();
  }

void WriteStatus(const ulong change, const bool history)
  {
   const int file = Create("status.tsv");
   if(file == INVALID_HANDLE)
      return;
   FileWriteString(file, "version\tutc\tserver\tchange\thistory\tproblem\n");
   FileWriteString(file, StringFormat("1\t%I64d\t%I64d\t%I64u\t%d\t%s\n", (long)TimeGMT(),
                                      (long)TimeTradeServer(), change, history, last_error));
   Finish(file, "status.tsv");
  }
