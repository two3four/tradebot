//+------------------------------------------------------------------+
//| ScalperBots.mq5 v3 - draws what gold bots #7 and #8 see           |
//|                                                                  |
//|  Put it on an XAUUSDc (or XAUUSDm) chart, best on M1 or M5.       |
//|                                                                  |
//|  #7 GOLD FADE BIG CANDLE (1-minute candles, 12:00-18:00 UTC)      |
//|     a 1-min candle body >= 2 x ATR -> bot trades AGAINST it       |
//|     green arrow = #7 BUY, red arrow = #7 SELL                      |
//|  #8 GOLD INSIDE-BAR BREAK (5-minute candles, all day Mon-Fri)     |
//|     5-min candle inside the one before -> trade the break of the  |
//|     mother candle's high / low                                    |
//|     blue arrow = #8 BUY, orange arrow = #8 SELL                   |
//|     dashed lines = #8 break levels while an inside bar is ready   |
//|  Top-left: what each bot is waiting for now + its live status.    |
//|  Number above the current candle = ATR (yellow = #7-size spike).  |
//|  Top-right: ATR + the exact close each bot needs on this candle;  |
//|     dotted red/green lines (M1) = #7 SELL above / BUY below.     |
//|  #8 live box = previous 5-min candle's range over the forming one: |
//|     blue = still inside (inside bar forming), red = broke out.     |
//|  #11 FIB PULLBACK (1-minute candles, all day)                     |
//|  #10 MICRO-PULLBACK (1-second ticks, 12-16 UTC) - live state      |
//|     last swing >= 5 x ATR -> waits for a pullback into the       |
//|     50-61.8% zone, then a candle closing back with the trend     |
//|     purple zone = where it is looking, red line = stop,          |
//|     green line = target (-27.2%), purple/pink arrow = BUY/SELL   |
//|  Bottom-left: DAILY PROFIT table per bot (Pakistan days) + today. |
//|  Dotted green/red lines = closed trades, "#7 +$1.10" at the exit. |
//|  StreamSafe = true hides balance/equity (for live streams).       |
//|  All times shown are Pakistan time (LogTzHours = 5). The chart    |
//|  time axis itself is MT5 server time (UTC) - MT5 cannot change it.|
//|                                                                  |
//| Display only - it never trades. The bots trade at the NEXT        |
//| candle after an arrow, if their risk checks allow it.             |
//+------------------------------------------------------------------+
#property copyright "Scalper bots"
#property version   "3.80"
#property indicator_chart_window
#property indicator_buffers 8
#property indicator_plots   8

#property indicator_label1  "#7 fade BUY"
#property indicator_type1   DRAW_ARROW
#property indicator_color1  C'0,230,118'
#property indicator_width1  3
#property indicator_label2  "#7 fade SELL"
#property indicator_type2   DRAW_ARROW
#property indicator_color2  C'255,82,82'
#property indicator_width2  3
#property indicator_label3  "#8 inside-bar BUY"
#property indicator_type3   DRAW_ARROW
#property indicator_color3  C'41,182,246'
#property indicator_width3  3
#property indicator_label4  "#8 inside-bar SELL"
#property indicator_type4   DRAW_ARROW
#property indicator_color4  C'255,167,38'
#property indicator_width4  3
#property indicator_label5  "#8 BUY above (mother high)"
#property indicator_type5   DRAW_LINE
#property indicator_color5  C'41,182,246'
#property indicator_style5  STYLE_DASH
#property indicator_label6  "#8 SELL below (mother low)"
#property indicator_type6   DRAW_LINE
#property indicator_color6  C'255,167,38'
#property indicator_style6  STYLE_DASH
#property indicator_label7  "#11 fib BUY"
#property indicator_type7   DRAW_ARROW
#property indicator_color7  C'186,104,200'
#property indicator_width7  3
#property indicator_label8  "#11 fib SELL"
#property indicator_type8   DRAW_ARROW
#property indicator_color8  C'255,64,129'
#property indicator_width8  3

input group "#7 Gold fade big candle (M1)"
input bool   Show7        = true;
input double BigCandleAtr = 2.0;      // body must be >= this x previous ATR
input double Sl7Atr       = 3.0;      // stop = 3 x ATR
input double Rr7          = 2.0;      // target = 2 x stop
input int    Start7Hour   = 12;       // trading hours (server time = UTC)
input int    End7Hour     = 18;
input long   Magic7       = 20261212;
input group "#8 Gold inside-bar break (M5)"
input bool   Show8        = true;
input double Sl8Atr       = 2.0;      // stop = 2 x ATR (then breakeven at +1R, trail 2.5 x ATR)
input bool   Show8Live    = true;     // live box: is THIS 5-min candle still inside the previous one?
input long   Magic8       = 20261213;
input group "#11 Gold Fibonacci pullback (M1) - live bot, 0.5% risk"
input bool   Show11       = true;
input int    Fib11Pivot   = 5;        // a swing high/low needs this many 1-min candles on each side
input double Fib11LegAtr  = 5.0;      // swing must be >= this x ATR
input double Fib11Deep    = 0.618;    // pullback must reach this retracement ...
input double Fib11Close   = 0.5;      // ... and the candle must close back beyond this one, in the trend direction
input double Fib11Stop    = 1.0;      // stop at this retracement (the swing start) + 0.1 x ATR
input double Fib11Target  = -0.272;   // target extension beyond the swing
input long   Magic11      = 20261215;
input group "#10 Gold micro-pullback (1-second ticks) - live bot, 12-16 UTC"
input bool   Show10       = true;
input double Imb10        = 0.2;      // last 10 s of ticks must lean this much toward the trade
input double Reg10Min     = 0.7;      // 1-min ATR must be between 0.7x ...
input double Reg10Max     = 1.5;      // ... and 1.5x its 4-hour average
input double Sl10Atr      = 2.0;      // stop = target = 2 x 1-min ATR
input int    Start10Hour  = 12;       // trading hours (server time = UTC)
input int    End10Hour    = 16;
input long   Magic10      = 20261218; // 20261218 = #10 REAL, 20261214 = #10 demo
input group "Other"
input int    AtrPeriod    = 14;
input int    MaxBars      = 3000;     // chart bars to draw (keeps it fast)
input bool   TradingViewLook = true;  // dark TradingView-style colours for this chart
input bool   ShowAtrLabels = true;    // ATR value above each candle (chart timeframe: M1 = #7's ATR, M5 = #8's)
input int    AtrLabelBars  = 1;       // 1 = only the current candle (raise it to label older candles too)
input int    AtrLabelSize  = 7;       // font size
input bool   ShowTargets   = true;    // top-right panel: ATR + exact prices each bot needs, and #7 trigger lines on M1
input bool   KeepCandlesClear = true; // move the newest candle left so the right panel never covers candles
input bool   TopLeftDetails = false;  // false = top-left text shows only the title, ">>>" signals and bot status lines
input group "Daily profit log (bottom-left) and trade marks"
input bool   ShowDailyLog  = true;    // table: profit per bot per day, today on top
input int    LogDays       = 7;       // how many days the table shows
input int    LogTzHours    = 5;       // day boundary: 5 = Pakistan time (server = UTC)
input int    LogFontSize   = 10;      // table font size (raise it for a live stream)
input bool   ShowTradeMarks = true;   // closed trades on the chart: dotted entry->exit line + "#7 +$1.10"
input bool   StreamSafe    = false;   // for YouTube/live: hide balance and equity (profit is still shown)

double b7B[], b7S[], b8B[], b8S[], b8H[], b8L[], b11B[], b11S[];

// TradingView dark theme: background #131722, candles #26A69A / #EF5350, faint grid, grey text
void ApplyTradingViewLook()
{
   long id = ChartID();
   color bg = C'19,23,34', fg = C'178,181,190', grid = C'36,40,52', up = C'38,166,154', dn = C'239,83,80';
   ChartSetInteger(id, CHART_MODE, CHART_CANDLES);
   ChartSetInteger(id, CHART_COLOR_BACKGROUND, bg);
   ChartSetInteger(id, CHART_COLOR_FOREGROUND, fg);
   ChartSetInteger(id, CHART_COLOR_GRID, grid);
   ChartSetInteger(id, CHART_COLOR_CHART_UP, up);
   ChartSetInteger(id, CHART_COLOR_CHART_DOWN, dn);
   ChartSetInteger(id, CHART_COLOR_CANDLE_BULL, up);
   ChartSetInteger(id, CHART_COLOR_CANDLE_BEAR, dn);
   ChartSetInteger(id, CHART_COLOR_CHART_LINE, fg);
   ChartSetInteger(id, CHART_COLOR_VOLUME, C'60,66,82');
   ChartSetInteger(id, CHART_COLOR_BID, C'120,123,134');
   ChartSetInteger(id, CHART_COLOR_ASK, C'120,123,134');
   ChartSetInteger(id, CHART_COLOR_LAST, C'120,123,134');
   ChartSetInteger(id, CHART_COLOR_STOP_LEVEL, dn);
   ChartSetInteger(id, CHART_SHOW_GRID, true);
   ChartSetInteger(id, CHART_SHOW_VOLUMES, CHART_VOLUME_HIDE);
   ChartSetInteger(id, CHART_SHOW_PERIOD_SEP, false);
   ChartSetInteger(id, CHART_SHOW_ASK_LINE, false);
   ChartSetInteger(id, CHART_SHOW_BID_LINE, true);
   ChartSetInteger(id, CHART_SHOW_OHLC, true);
   ChartSetInteger(id, CHART_SHIFT, true);
   ChartSetInteger(id, CHART_AUTOSCROLL, true);
   ChartSetInteger(id, CHART_SCALE, 3);
   ChartRedraw(id);
}

int OnInit()
{
   if(TradingViewLook) ApplyTradingViewLook();
   SetIndexBuffer(0, b7B); SetIndexBuffer(1, b7S); SetIndexBuffer(2, b8B);
   SetIndexBuffer(3, b8S); SetIndexBuffer(4, b8H); SetIndexBuffer(5, b8L);
   SetIndexBuffer(6, b11B); SetIndexBuffer(7, b11S);
   PlotIndexSetInteger(6, PLOT_ARROW, 225); PlotIndexSetInteger(7, PLOT_ARROW, 226);
   PlotIndexSetInteger(6, PLOT_ARROW_SHIFT, 45); PlotIndexSetInteger(7, PLOT_ARROW_SHIFT, -45);
   if(!Show11) { PlotIndexSetInteger(6, PLOT_DRAW_TYPE, DRAW_NONE); PlotIndexSetInteger(7, PLOT_DRAW_TYPE, DRAW_NONE); }
   for(int i = 0; i < 8; i++) PlotIndexSetDouble(i, PLOT_EMPTY_VALUE, EMPTY_VALUE);
   PlotIndexSetInteger(0, PLOT_ARROW, 233); PlotIndexSetInteger(1, PLOT_ARROW, 234);
   PlotIndexSetInteger(2, PLOT_ARROW, 241); PlotIndexSetInteger(3, PLOT_ARROW, 242);
   PlotIndexSetInteger(0, PLOT_ARROW_SHIFT, 15);  PlotIndexSetInteger(1, PLOT_ARROW_SHIFT, -15);
   PlotIndexSetInteger(2, PLOT_ARROW_SHIFT, 30);  PlotIndexSetInteger(3, PLOT_ARROW_SHIFT, -30);
   if(!Show7) { PlotIndexSetInteger(0, PLOT_DRAW_TYPE, DRAW_NONE); PlotIndexSetInteger(1, PLOT_DRAW_TYPE, DRAW_NONE); }
   if(!Show8) for(int i = 2; i < 6; i++) PlotIndexSetInteger(i, PLOT_DRAW_TYPE, DRAW_NONE);
   IndicatorSetString(INDICATOR_SHORTNAME, "ScalperBots #7 #8 #10 #11");
   EventSetTimer(2);                               // refresh the panel even without new ticks
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason) { EventKillTimer(); Comment(""); ObjectsDeleteAll(0, "SBlog_"); ObjectsDeleteAll(0, ATR_PFX); ObjectsDeleteAll(0, "SB8live"); ObjectsDeleteAll(0, "SBpanel_"); ObjectsDeleteAll(0, "SB7line_"); ObjectsDeleteAll(0, "SB11_"); ObjectsDeleteAll(0, "SB10_"); }

// ---- #8 live: box = previous 5-min candle's high-low, drawn over the forming 5-min candle ----
// blue box = still inside (could become an inside bar), red box = already broke out (not an inside bar this time)
string Live8(const MqlRates &prv, const MqlRates &cur, datetime now)
{
   double ph = prv.high, pl = prv.low, rng = ph - pl;
   bool inside = cur.high <= ph && cur.low >= pl;
   int left = (int)(cur.time + 300 - now);
   color fill = inside ? C'24,52,84' : C'84,30,34', edge = inside ? C'41,182,246' : C'255,82,82';
   string b = "SB8live_box", t = "SB8live_txt";
   if(ObjectFind(0, b) < 0)
   {
      ObjectCreate(0, b, OBJ_RECTANGLE, 0, 0, 0, 0, 0);
      ObjectSetInteger(0, b, OBJPROP_FILL, true); ObjectSetInteger(0, b, OBJPROP_BACK, true);
      ObjectSetInteger(0, b, OBJPROP_SELECTABLE, false); ObjectSetInteger(0, b, OBJPROP_HIDDEN, true);
      ObjectCreate(0, t, OBJ_TEXT, 0, 0, 0);
      ObjectSetInteger(0, t, OBJPROP_ANCHOR, ANCHOR_LEFT_LOWER); ObjectSetInteger(0, t, OBJPROP_FONTSIZE, 8);
      ObjectSetString(0, t, OBJPROP_FONT, "Arial");
      ObjectSetInteger(0, t, OBJPROP_SELECTABLE, false); ObjectSetInteger(0, t, OBJPROP_HIDDEN, true);
   }
   ObjectMove(0, b, 0, prv.time, ph); ObjectMove(0, b, 1, cur.time + 300, pl);
   ObjectSetInteger(0, b, OBJPROP_COLOR, fill);
   double used = rng > 0 ? (cur.high - cur.low) / rng * 100 : 0;
   string txt = inside ? StringFormat("#8 inside %.0f%%  |  room up %.2f  down %.2f  |  %ds", used, ph - cur.high, cur.low - pl, left)
                       : StringFormat("#8 broke %s  |  not an inside bar  |  %ds", cur.high > ph ? "ABOVE" : "BELOW", left);
   ObjectMove(0, t, 0, prv.time, ph); ObjectSetString(0, t, OBJPROP_TEXT, txt); ObjectSetInteger(0, t, OBJPROP_COLOR, edge);
   if(!inside)
      return StringFormat("#8 LIVE: this 5-min candle broke %s the previous one (%.2f-%.2f) - it will NOT be an inside bar; new check in %ds",
                          cur.high > ph ? "ABOVE" : "BELOW", pl, ph, left);
   return StringFormat("#8 LIVE: this 5-min candle is INSIDE the previous one (%.2f-%.2f), using %.0f%% of it - room %.2f up / %.2f down. "
                       "If it closes still inside (in %ds) -> INSIDE BAR READY", pl, ph, used, ph - cur.high, cur.low - pl, left);
}

// ---- ATR number above each recent candle (same ATR formula as the bots, on the chart timeframe) ----
// grey = normal; yellow = on an M1 chart this candle's body is >= 2x the previous ATR (a #7-size spike)
const string ATR_PFX = "SBatr_";
void DrawAtrLabels(int rates_total, const datetime &time[], const double &open[], const double &high[],
                   const double &low[], const double &close[])
{
   int start = MathMax(0, rates_total - 1500), from = MathMax(start + 3 * AtrPeriod, rates_total - AtrLabelBars);
   double a = 1.0 / AtrPeriod, at = 0, prev = 0;
   for(int i = start; i < rates_total; i++)
   {
      double tr = high[i] - low[i];
      if(i > start) tr = MathMax(tr, MathMax(MathAbs(high[i] - close[i - 1]), MathAbs(low[i] - close[i - 1])));
      prev = at;
      at = i == start ? tr : a * tr + (1 - a) * at;
      if(i < from) continue;
      string n = ATR_PFX + IntegerToString((long)time[i]);
      if(ObjectFind(0, n) < 0)
      {
         ObjectCreate(0, n, OBJ_TEXT, 0, time[i], high[i]);
         ObjectSetInteger(0, n, OBJPROP_ANCHOR, ANCHOR_LOWER);
         ObjectSetInteger(0, n, OBJPROP_FONTSIZE, AtrLabelSize);
         ObjectSetString(0, n, OBJPROP_FONT, "Arial");
         ObjectSetInteger(0, n, OBJPROP_SELECTABLE, false);
         ObjectSetInteger(0, n, OBJPROP_HIDDEN, true);
      }
      bool spike = _Period == PERIOD_M1 && prev > 0 && MathAbs(close[i] - open[i]) >= BigCandleAtr * prev;
      ObjectSetDouble(0, n, OBJPROP_PRICE, high[i]);
      ObjectSetString(0, n, OBJPROP_TEXT, DoubleToString(at, 2));
      ObjectSetInteger(0, n, OBJPROP_COLOR, spike ? C'255,214,0' : C'120,123,134');
   }
   // remove labels that scrolled out of the last AtrLabelBars candles
   for(int k = ObjectsTotal(0, 0, OBJ_TEXT) - 1; k >= 0; k--)
   {
      string n = ObjectName(0, k, 0, OBJ_TEXT);
      if(StringFind(n, ATR_PFX) == 0 && (datetime)StringToInteger(StringSubstr(n, StringLen(ATR_PFX))) < time[from])
         ObjectDelete(0, n);
   }
}

string g_panel = "";
// top-left text: full details, or only the title line and the ">>>" signal lines (the panel on the right has the rest)
string TopText(string full)
{
   if(TopLeftDetails) return full;
   string parts[]; int n = StringSplit(full, '\n', parts);
   string out = n > 0 ? parts[0] : "";
   for(int i = 1; i < n; i++) if(StringFind(parts[i], ">>>") == 0) out += "\n" + parts[i];
   return out;
}

// push the newest candle left so the panel (plus a few bars of future lines) sits in empty space
void FitShift(int panelPx)
{
   if(!KeepCandlesClear) return;
   long w = ChartGetInteger(0, CHART_WIDTH_IN_PIXELS);
   if(w <= 0) return;
   int bar = 1 << (int)ChartGetInteger(0, CHART_SCALE);          // pixels per bar at this zoom
   double pct = MathCeil((panelPx + 30 + 6 * bar) * 100.0 / w);
   pct = MathMax(10, MathMin(50, pct));
   ChartSetInteger(0, CHART_SHIFT, true);
   if(MathAbs(ChartGetDouble(0, CHART_SHIFT_SIZE) - pct) >= 1) ChartSetDouble(0, CHART_SHIFT_SIZE, pct);
}
void OnTimer() { DailyLog(); Comment(TopText(g_panel) + BotStatus("#7", Magic7) + BotStatus("#8", Magic8) + (Show10 ? BotStatus("#10", Magic10) : "") + (Show11 ? BotStatus("#11", Magic11) : "")); }
string g_s11 = ""; string g_p11[]; color g_c11[];

string BotStatus(string name, long magic)
{
   string f = "ScalperBots_" + IntegerToString(magic) + ".txt";
   int h = FileOpen(f, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return "\n" + name + " bot: no status yet (is it running on this PC?)";
   string s = FileReadString(h);
   FileClose(h);
   return "\n" + name + " bot live: " + PkTimes(s);
}

// ---- everything shown in Pakistan time (server = UTC, PKT = UTC + LogTzHours) ----
bool IsClock(string s, int at) { return StringLen(s) >= at + 5 && StringGetCharacter(s, at + 2) == ':'
                                        && StringGetCharacter(s, at) >= '0' && StringGetCharacter(s, at) <= '9'
                                        && StringGetCharacter(s, at + 4) >= '0' && StringGetCharacter(s, at + 4) <= '9'; }
string Clock(int sec, bool withSec)
{
   sec = ((sec % 86400) + 86400) % 86400;
   return withSec ? StringFormat("%02d:%02d:%02d", sec / 3600, (sec / 60) % 60, sec % 60) : StringFormat("%02d:%02d", sec / 3600, (sec / 60) % 60);
}
// the bots write "HH:MM:SS | ..." in this PC's clock and "checked HH:MM" in server time (UTC): turn both into PKT
string PkTimes(string s)
{
   if(IsClock(s, 0) && StringLen(s) >= 8 && StringGetCharacter(s, 5) == ':')
   {
      int t = (int)StringToInteger(StringSubstr(s, 0, 2)) * 3600 + (int)StringToInteger(StringSubstr(s, 3, 2)) * 60 + (int)StringToInteger(StringSubstr(s, 6, 2));
      s = Clock(t + TimeGMTOffset() + LogTzHours * 3600, true) + StringSubstr(s, 8);   // PC local -> UTC -> PKT
   }
   int p = StringFind(s, "checked ");
   if(p >= 0 && IsClock(s, p + 8))
   {
      int t = (int)StringToInteger(StringSubstr(s, p + 8, 2)) * 3600 + (int)StringToInteger(StringSubstr(s, p + 11, 2)) * 60;
      s = StringSubstr(s, 0, p + 8) + Clock(t + LogTzHours * 3600, false) + StringSubstr(s, p + 13);
   }
   return s;
}
string PkHour(int utcHour)
{
   int h = ((utcHour + LogTzHours) % 24 + 24) % 24, h12 = h % 12 == 0 ? 12 : h % 12;
   return IntegerToString(h12) + (h < 12 ? " AM" : " PM");
}
string PkRange(int a, int b) { return PkHour(a) + " - " + PkHour(b) + " PKT"; }

// ======================= #10 micro-pullback, live (same rules as micro_scalp.py) =======================
string g_p10[]; color g_c10[];
void P10(string t, color c) { int n = ArraySize(g_p10); ArrayResize(g_p10, n + 1); ArrayResize(g_c10, n + 1); g_p10[n] = t; g_c10[n] = c; }
// From the last hour of ticks: per-second bid -> 15/60/300-second EMAs; up/down ticks in the last 10 s;
// 1-min ATR (14-bar average of closed bars) vs its 4-hour average. Gold line = 15s EMA (the dip/pop line).
void Obj10(string nm, ENUM_OBJECT type, datetime t1, double p1, datetime t2, double p2, color c, string txt)
{
   string o = "SB10_" + nm;
   if(ObjectFind(0, o) < 0)
   {
      ObjectCreate(0, o, type, 0, t1, p1, t2, p2);
      ObjectSetInteger(0, o, OBJPROP_SELECTABLE, false); ObjectSetInteger(0, o, OBJPROP_HIDDEN, true);
      if(type == OBJ_TREND) { ObjectSetInteger(0, o, OBJPROP_RAY_RIGHT, false); ObjectSetInteger(0, o, OBJPROP_WIDTH, 2); }
      if(type == OBJ_TEXT) { ObjectSetInteger(0, o, OBJPROP_FONTSIZE, 8); ObjectSetString(0, o, OBJPROP_FONT, "Arial");
                             ObjectSetInteger(0, o, OBJPROP_ANCHOR, ANCHOR_LEFT_LOWER); }
   }
   ObjectMove(0, o, 0, t1, p1); if(type == OBJ_TREND) ObjectMove(0, o, 1, t2, p2);
   ObjectSetInteger(0, o, OBJPROP_COLOR, c);
   if(txt != "") ObjectSetString(0, o, OBJPROP_TEXT, txt);
}

void Trades10(datetime now)
{
   static datetime last = 0;
   if(now - last < 10) return;
   last = now;
   if(!HistorySelect(now - 3 * 86400, now + 3600)) return;
   for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
   {
      ulong tk = HistoryDealGetTicket(i);
      if(HistoryDealGetInteger(tk, DEAL_MAGIC) != Magic10 || HistoryDealGetInteger(tk, DEAL_ENTRY) != DEAL_ENTRY_IN) continue;
      string o = "SB10_d" + IntegerToString((long)tk);
      if(ObjectFind(0, o) >= 0) continue;
      bool buy = HistoryDealGetInteger(tk, DEAL_TYPE) == DEAL_TYPE_BUY;
      ObjectCreate(0, o, buy ? OBJ_ARROW_BUY : OBJ_ARROW_SELL, 0, (datetime)HistoryDealGetInteger(tk, DEAL_TIME),
                   HistoryDealGetDouble(tk, DEAL_PRICE));
      ObjectSetInteger(0, o, OBJPROP_COLOR, C'255,193,7'); ObjectSetInteger(0, o, OBJPROP_WIDTH, 2);
      ObjectSetInteger(0, o, OBJPROP_SELECTABLE, false);
      ObjectSetString(0, o, OBJPROP_TOOLTIP, StringFormat("#10 %s %.2f", buy ? "BUY" : "SELL", HistoryDealGetDouble(tk, DEAL_VOLUME)));
   }
}

string Live10(datetime now)
{
   Trades10(now);
   ArrayResize(g_p10, 0); ArrayResize(g_c10, 0);
   color ph = C'209,212,220', pt = C'150,154,166', pg = C'0,230,118', pr = C'255,82,82', py = C'255,214,0', pgold = C'255,193,7';
   P10("#10 MICRO-PULLBACK  (1-sec ticks, " + PkRange(Start10Hour, End10Hour) + ")", ph);
   string hd = "#10 MICRO (" + PkRange(Start10Hour, End10Hour) + "): ";
   if(!Weekday(now)) { ObjectsDeleteAll(0, "SB10_l"); P10("weekend - off", pt); return hd + "weekend - off"; }
   MqlDateTime d; TimeToStruct(now, d);
   bool hours = d.hour >= Start10Hour && d.hour < End10Hour;
   // ---- per-second bid, EMAs, last-10-second tick direction ----
   MqlTick tk[];
   int n = CopyTicksRange(_Symbol, tk, COPY_TICKS_ALL, (ulong)(now - 3600) * 1000, 0);
   if(n < 100) { P10("loading ticks...", pt); return hd + "loading ticks..."; }
   long s0 = tk[0].time_msc / 1000, s1 = tk[n - 1].time_msc / 1000;
   double e15 = 0, e60 = 0, e300 = 0, bid = 0, prevb = 0;
   int k = 0, up = 0, dn = 0;
   bool init = false;
   for(long sc = s0; sc <= s1; sc++)
   {
      while(k < n && tk[k].time_msc / 1000 <= sc)
      {
         if(tk[k].ask > tk[k].bid)
         {
            if(prevb > 0 && sc > s1 - 10) { if(tk[k].bid > prevb) up++; else if(tk[k].bid < prevb) dn++; }
            prevb = tk[k].bid; bid = tk[k].bid;
         }
         k++;
      }
      if(bid <= 0) continue;
      if(!init) { e15 = e60 = e300 = bid; init = true; }
      else { e15 += 2.0 / 16 * (bid - e15); e60 += 2.0 / 61 * (bid - e60); e300 += 2.0 / 301 * (bid - e300); }
   }
   double imb = (double)(up - dn) / MathMax(up + dn, 1);
   // ---- 1-minute ATR and its regime (closed bars) ----
   MqlRates r[];
   int m = CopyRates(_Symbol, PERIOD_M1, 1, 300, r);
   if(m < 260) { P10("loading 1-min bars...", pt); return hd + "loading 1-min bars..."; }
   double tr[], at[]; ArrayResize(tr, m); ArrayResize(at, m);
   for(int i = 0; i < m; i++)
   {
      tr[i] = r[i].high - r[i].low;
      if(i > 0) tr[i] = MathMax(tr[i], MathMax(MathAbs(r[i].high - r[i - 1].close), MathAbs(r[i].low - r[i - 1].close)));
      at[i] = 0;
      if(i >= 13) { for(int j = i - 13; j <= i; j++) at[i] += tr[j]; at[i] /= 14; }
   }
   double avg = 0; for(int i = m - 240; i < m; i++) avg += at[i]; avg /= 240;
   double atr = at[m - 1], reg = avg > 0 ? atr / avg : 0, sl = Sl10Atr * atr;
   // ---- dip line on the chart (only in trading hours) ----
   if(hours)
   {
      color c = C'255,193,7';
      Obj10("l_ema", OBJ_TREND, now - 600, e15, now + 60, e15, c, "");
      Obj10("l_txt", OBJ_TEXT, now - 600, e15, 0, 0, c, StringFormat("#10 15s EMA %.2f", e15));
   }
   else ObjectsDeleteAll(0, "SB10_l");
   string trend = e60 > e300 ? "UP" : "DOWN";
   string state = StringFormat("micro trend %s, price %.2f vs 15s EMA %.2f, ticks %+.2f (needs %s%.2f), volatility %.2fx",
                               trend, bid, e15, imb, e60 > e300 ? "+" : "-", Imb10, reg);
   bool upT = e60 > e300, regOk = reg > Reg10Min && reg < Reg10Max;
   bool dip = upT ? bid < e15 : bid > e15, tick = upT ? imb > Imb10 : imb < -Imb10;
   if(!hours)
   {
      int mm = (d.hour < Start10Hour ? (Start10Hour - d.hour) * 60 : (24 - d.hour + Start10Hour) * 60) - d.min;
      P10("closed - trades " + PkRange(Start10Hour, End10Hour), pt);
      P10(StringFormat("starts in %dh %02dm", mm / 60, mm % 60), pt);
   }
   else
   {
      P10(StringFormat("micro trend (60s vs 300s)   %s", upT ? "UP" : "DOWN"), upT ? pg : pr);
      P10(StringFormat("15s EMA (gold line)  %s", DoubleToString(e15, _Digits)), pgold);
      P10(StringFormat("price %s  %s line by %.2f", DoubleToString(bid, _Digits), bid < e15 ? "under" : "over", MathAbs(bid - e15)), dip ? py : pt);
      P10(StringFormat("ticks last 10s  %+.2f  (needs %s%.2f)", imb, upT ? "+" : "-", Imb10), tick ? py : pt);
      P10(StringFormat("volatility  %.2fx  (needs %.1f-%.1f)", reg, Reg10Min, Reg10Max), regOk ? pt : pr);
      if(!regOk) P10(StringFormat("PAUSED - market too %s", reg <= Reg10Min ? "quiet" : "wild"), pr);
      else if(dip && tick) P10(StringFormat(">>> %s SIGNAL NOW", upT ? "BUY" : "SELL"), py);
      else if(upT) P10(StringFormat("BUY when price < %s + ticks up", DoubleToString(e15, _Digits)), pg);
      else P10(StringFormat("SELL when price > %s + ticks down", DoubleToString(e15, _Digits)), pr);
      P10(StringFormat("stop %.2f  target %.2f  (2x ATR %.2f)", sl, sl, atr), pt);
   }
   if(!hours)
   {
      int mins = (d.hour < Start10Hour ? (Start10Hour - d.hour) * 60 : (24 - d.hour + Start10Hour) * 60) - d.min;
      return hd + StringFormat("off now - starts in %dh %02dm  |  %s", mins / 60, mins % 60, state);
   }
   if(reg <= Reg10Min || reg >= Reg10Max)
      return hd + StringFormat("PAUSED - market %s (volatility %.2fx normal, needs %.2f-%.2f)", reg <= Reg10Min ? "too quiet" : "too wild", reg, Reg10Min, Reg10Max);
   if(e60 > e300)
   {
      if(bid < e15 && imb > Imb10) return ">>> " + hd + StringFormat("BUY SIGNAL NOW: up-trend, dip under the 15s EMA, ticks turning up (%+.2f) - stop/target about %.2f each", imb, sl);
      if(bid < e15) return hd + StringFormat("up-trend, price DIPPED under the 15s EMA (%.2f) - waiting for ticks to turn up (%+.2f, needs +%.2f)", e15, imb, Imb10);
      return hd + StringFormat("up-trend - waiting for a dip under the gold line %.2f (price %.2f above it)  |  stop/target would be %.2f", e15, bid - e15, sl);
   }
   if(bid > e15 && imb < -Imb10) return ">>> " + hd + StringFormat("SELL SIGNAL NOW: down-trend, pop over the 15s EMA, ticks turning down (%+.2f) - stop/target about %.2f each", imb, sl);
   if(bid > e15) return hd + StringFormat("down-trend, price POPPED over the 15s EMA (%.2f) - waiting for ticks to turn down (%+.2f, needs -%.2f)", e15, imb, Imb10);
   return hd + StringFormat("down-trend - waiting for a pop over the gold line %.2f (price %.2f below it)  |  stop/target would be %.2f", e15, e15 - bid, sl);
}

// ATR exactly like the bots: true range smoothed with alpha = 1/n (pandas ewm, adjust=False)
void Atr(const MqlRates &r[], int n, double &atr[])
{
   ArrayResize(atr, n);
   double a = 1.0 / AtrPeriod;
   for(int k = 0; k < n; k++)
   {
      double tr = r[k].high - r[k].low;
      if(k > 0) tr = MathMax(tr, MathMax(MathAbs(r[k].high - r[k - 1].close), MathAbs(r[k].low - r[k - 1].close)));
      atr[k] = k == 0 ? tr : a * tr + (1 - a) * atr[k - 1];
   }
}

bool Weekday(datetime t) { MqlDateTime d; TimeToStruct(t, d); return d.day_of_week >= 1 && d.day_of_week <= 5; }
bool In7Hours(datetime t)
{
   MqlDateTime d; TimeToStruct(t, d);
   return Weekday(t) && d.hour >= Start7Hour && d.hour < End7Hour;
}

// chart bar index (oldest = 0) that contains time t, or -1
int ChartIndex(datetime t, int rates_total)
{
   int sh = iBarShift(_Symbol, _Period, t, false);
   return sh < 0 ? -1 : rates_total - 1 - sh;
}

int Load(ENUM_TIMEFRAMES tf, int chart_bars, MqlRates &r[])
{
   int want = (int)MathMin(30000, (double)chart_bars * PeriodSeconds() / PeriodSeconds(tf) + 200);
   ArraySetAsSeries(r, false);
   return CopyRates(_Symbol, tf, 0, want, r);
}

datetime g_last = 0;
int OnCalculate(const int rates_total, const int prev_calculated, const datetime &time[],
                const double &open[], const double &high[], const double &low[], const double &close[],
                const long &tick_volume[], const long &volume[], const int &spread[])
{
   if(rates_total < 50) return 0;
   int first = MathMax(0, rates_total - MaxBars);
   MqlRates m1[], m5[];
   int n1 = Load(PERIOD_M1, rates_total - first, m1), n5 = Load(PERIOD_M5, rates_total - first, m5);
   if(n1 < 60 || n5 < 60) return 0;                // history still loading
   double a1[], a5[];
   Atr(m1, n1, a1); Atr(m5, n5, a5);

   // ---- arrows: recalculated when a new 1-minute candle starts ----
   if(prev_calculated == 0 || m1[n1 - 1].time != g_last)
   {
      g_last = m1[n1 - 1].time;
      for(int i = 0; i < rates_total; i++) b7B[i] = b7S[i] = b8B[i] = b8S[i] = b8H[i] = b8L[i] = b11B[i] = b11S[i] = EMPTY_VALUE;
      // #7: closed M1 candle with a big body, decided when it closes (bot trades the next candle)
      for(int k = 3 * AtrPeriod; k < n1 - 1; k++)
      {
         double body = m1[k].close - m1[k].open;
         if(MathAbs(body) < BigCandleAtr * a1[k - 1] || !In7Hours(m1[k].time + 60)) continue;
         int i = ChartIndex(m1[k].time, rates_total);
         if(i < first) continue;
         if(body < 0) b7B[i] = m1[k].low; else b7S[i] = m1[k].high;
      }
      // #8: closed M5 candle that breaks the mother candle after an inside bar
      for(int k = 3 * AtrPeriod; k < n5 - 1; k++)
      {
         bool inside = m5[k - 1].high <= m5[k - 2].high && m5[k - 1].low >= m5[k - 2].low;
         if(!inside || !Weekday(m5[k].time)) continue;
         int i = ChartIndex(m5[k].time, rates_total);
         if(i < first) continue;
         if(m5[k].close > m5[k - 2].high) b8B[i] = m5[k].low;
         else if(m5[k].close < m5[k - 2].low) b8S[i] = m5[k].high;
      }
   }

   datetime now = TimeCurrent();
   if(Show11) Fib11(m1, n1, a1, rates_total, first, now); else { ObjectsDeleteAll(0, "SB11_"); g_s11 = ""; ArrayResize(g_p11, 0); }

   // ---- #7 right now ----
   int c1 = n1 - 1;
   double atr1 = a1[c1 - 1], body1 = m1[c1].close - m1[c1].open;
   int left1 = (int)(m1[c1].time + 60 - now);
   string s7;
   if(!In7Hours(m1[c1].time + 60))
   {
      MqlDateTime d; TimeToStruct(now, d);
      int mins = ((Start7Hour - d.hour + 24) % 24) * 60 - d.min;
      s7 = Weekday(now) && d.hour < Start7Hour
           ? StringFormat("#7 FADE: closed - opens %s PKT (in %dh %02dm)", PkHour(Start7Hour), mins / 60, mins % 60)
           : "#7 FADE: closed - trades " + PkRange(Start7Hour, End7Hour) + " Mon-Fri";
   }
   else
   {
      double x = atr1 > 0 ? MathAbs(body1) / atr1 : 0;
      double sl = Sl7Atr * atr1;
      if(x >= BigCandleAtr)
         s7 = StringFormat(">>> #7 %s LIKELY when this candle closes (in %ds): body %.1fx ATR (big %s candle) - stop %.2f, target %.2f",
                           body1 < 0 ? "BUY" : "SELL", left1, x, body1 < 0 ? "red" : "green", sl, sl * Rr7);
      else
         s7 = StringFormat("#7 FADE: active - this 1-min candle body %.1fx ATR, needs %.1fx (ATR %.2f) - fades the spike",
                           x, BigCandleAtr, atr1);
   }

   // ---- #8 right now: is the last closed M5 candle an inside bar? ----
   int c5 = n5 - 1;
   bool ready = m5[c5 - 1].high <= m5[c5 - 2].high && m5[c5 - 1].low >= m5[c5 - 2].low;
   double mh = m5[c5 - 2].high, ml = m5[c5 - 2].low, atr5 = a5[c5 - 1];
   int left5 = (int)(m5[c5].time + 300 - now);
   string s8;
   if(!Weekday(now)) s8 = "#8 INSIDE-BAR: weekend - off";
   else if(ready)
   {
      int from = ChartIndex(m5[c5 - 2].time, rates_total);
      for(int i = MathMax(from, first); i < rates_total; i++) { b8H[i] = mh; b8L[i] = ml; }
      double px = m5[c5].close;
      string now8 = px > mh ? " - price is ABOVE now: BUY if it closes there"
                  : px < ml ? " - price is BELOW now: SELL if it closes there" : " - price inside the range";
      s8 = StringFormat(">>> #8 INSIDE BAR READY: BUY if this 5-min candle closes above %.2f, SELL below %.2f (closes in %ds)%s - stop %.2f",
                        mh, ml, left5, now8, Sl8Atr * atr5);
   }
   else s8 = StringFormat("#8 INSIDE-BAR: active - waiting for a 5-min candle inside the one before (next check in %ds)", left5);

   string s8live = "";
   if(Show8 && Show8Live && Weekday(now)) s8live = "\n" + Live8(m5[c5 - 1], m5[c5], now);
   else ObjectsDeleteAll(0, "SB8live");
   g_panel = "ScalperBots | gold bots #7 #8 #10 #11   (Pakistan time " + TimeToString(now + LogTzHours * 3600, TIME_MINUTES) + ")\n" + s7 + "\n" + s8 + s8live + (Show10 ? "\n" + Live10(now) : "") + (Show11 ? "\n" + g_s11 : "")
           + "\narrows: green/red = #7 BUY/SELL,  blue/orange = #8 BUY/SELL,  purple/pink = #11 BUY/SELL (bot trades the next candle),  gold arrows = #10 trades, gold line = #10 dip line (15s EMA)";
   Comment(TopText(g_panel) + BotStatus("#7", Magic7) + BotStatus("#8", Magic8) + (Show10 ? BotStatus("#10", Magic10) : "") + (Show11 ? BotStatus("#11", Magic11) : ""));
   if(ShowAtrLabels) DrawAtrLabels(rates_total, time, open, high, low, close);

   // ---- top-right panel: per candle, what each bot needs to trade ----
   if(ShowTargets)
   {
      bool on7 = In7Hours(m1[c1].time + 60);
      double need = BigCandleAtr * atr1, op = m1[c1].open;
      double sellAbove = op + need, buyBelow = op - need, pct = need > 0 ? MathAbs(body1) / need * 100 : 0;
      string L[]; color C[]; ArrayResize(L, 0); ArrayResize(C, 0);
      color hd = C'209,212,220', tx = C'150,154,166', gr = C'0,230,118', rd = C'255,82,82', bl = C'41,182,246', yl = C'255,214,0';
      // ---- account in USDT (cent account: 100 USC = 1 USD = about 1 USDT) ----
      string cur = AccountInfoString(ACCOUNT_CURRENCY);
      double k = (cur == "USD") ? 1.0 : (StringFind(cur, "US") == 0 ? 0.01 : 1.0);
      double bal = AccountInfoDouble(ACCOUNT_BALANCE) * k, eq = AccountInfoDouble(ACCOUNT_EQUITY) * k;
      double closedToday = TodayClosed() * k, today = closedToday + (eq - bal);
      AddLine(L, C, "ACCOUNT  (USDT)", hd);
      if(!StreamSafe)
      {
         AddLine(L, C, StringFormat("balance   %10.2f", bal), tx);
         AddLine(L, C, StringFormat("equity    %10.2f", eq), tx);
      }
      AddLine(L, C, StringFormat("today%s %+10.2f", LogTzHours == 5 ? " PKT" : "    ", today), today > 0 ? gr : (today < 0 ? rd : tx));
      if(MathAbs(eq - bal) > 0.004) AddLine(L, C, StringFormat("  open trades %+8.2f", eq - bal), eq > bal ? gr : rd);
      AddLine(L, C, " ", tx);
      AddLine(L, C, "#7 FADE  (1-min candle)", hd);
      if(!on7) AddLine(L, C, "closed - trades " + PkRange(Start7Hour, End7Hour), tx);
      else
      {
         AddLine(L, C, StringFormat("ATR (last candle)    %8.2f", atr1), tx);
         AddLine(L, C, StringFormat("body needed (%.1fx)   %8.2f", BigCandleAtr, need), tx);
         AddLine(L, C, StringFormat("body now        %+8.2f  %3.0f%%", body1, pct), pct >= 100 ? yl : tx);
         AddLine(L, C, StringFormat("SELL if closes above %s", DoubleToString(sellAbove, _Digits)), rd);
         AddLine(L, C, StringFormat("BUY  if closes below %s", DoubleToString(buyBelow, _Digits)), gr);
         AddLine(L, C, StringFormat("stop %.2f  target %.2f", Sl7Atr * atr1, Sl7Atr * atr1 * Rr7), tx);
         AddLine(L, C, StringFormat("candle closes in %ds", left1), tx);
      }
      AddLine(L, C, " ", tx);
      AddLine(L, C, "#8 INSIDE-BAR  (5-min candle)", hd);
      if(!Weekday(now)) AddLine(L, C, "weekend - off", tx);
      else
      {
         AddLine(L, C, StringFormat("ATR (last candle)    %8.2f", atr5), tx);
         if(ready)
         {
            AddLine(L, C, "INSIDE BAR READY", yl);
            AddLine(L, C, StringFormat("BUY  if closes above %s", DoubleToString(mh, _Digits)), bl);
            AddLine(L, C, StringFormat("SELL if closes below %s", DoubleToString(ml, _Digits)), C'255,167,38');
            AddLine(L, C, StringFormat("stop %.2f, then breakeven + trail", Sl8Atr * atr5), tx);
         }
         else
         {
            double ph = m5[c5 - 1].high, pl = m5[c5 - 1].low;
            bool ins = m5[c5].high <= ph && m5[c5].low >= pl;
            AddLine(L, C, "step 1: this candle must stay inside", tx);
            AddLine(L, C, StringFormat("previous  %s - %s", DoubleToString(pl, _Digits), DoubleToString(ph, _Digits)), tx);
            if(ins) AddLine(L, C, StringFormat("INSIDE  room up %.2f  down %.2f", ph - m5[c5].high, m5[c5].low - pl), bl);
            else    AddLine(L, C, StringFormat("BROKE %s - no setup this candle", m5[c5].high > ph ? "ABOVE" : "BELOW"), rd);
         }
         AddLine(L, C, StringFormat("candle closes in %ds", left5), tx);
      }
      if(Show10)
      {
         AddLine(L, C, " ", tx);
         for(int q = 0; q < ArraySize(g_p10); q++) AddLine(L, C, g_p10[q], g_c10[q]);
      }
      if(Show11)
      {
         AddLine(L, C, " ", tx);
         for(int q = 0; q < ArraySize(g_p11); q++) AddLine(L, C, g_p11[q], g_c11[q]);
      }
      DrawPanel(L, C);
      Draw7Lines(on7 && _Period == PERIOD_M1, m1[c1].time, sellAbove, buyBelow);
   }
   else { ObjectsDeleteAll(0, "SBpanel_"); ObjectsDeleteAll(0, "SB7line_"); }
   return rates_total;
}

// closed P/L of the whole account since 00:00 server time (profit + commission + swap), in account currency
double TodayClosed()
{
   // same day as the bottom-left table: starts at 00:00 Pakistan time (LogTzHours), not 00:00 UTC
   int tz = LogTzHours * 3600;
   datetime now = TimeCurrent(), day = (datetime)((((long)now + tz) / 86400) * 86400 - tz);
   if(!HistorySelect(day, now + 60)) return 0;
   double sum = 0;
   for(int i = HistoryDealsTotal() - 1; i >= 0; i--)
   {
      ulong t = HistoryDealGetTicket(i);
      long e = HistoryDealGetInteger(t, DEAL_ENTRY);
      if(e != DEAL_ENTRY_OUT && e != DEAL_ENTRY_OUT_BY && e != DEAL_ENTRY_INOUT) continue;
      sum += HistoryDealGetDouble(t, DEAL_PROFIT) + HistoryDealGetDouble(t, DEAL_COMMISSION) + HistoryDealGetDouble(t, DEAL_SWAP);
   }
   return sum;
}

void AddLine(string &L[], color &C[], string text, color col)
{
   int n = ArraySize(L); ArrayResize(L, n + 1); ArrayResize(C, n + 1); L[n] = text; C[n] = col;
}

// one label per line in the top-right corner (Consolas so the numbers line up)
void DrawPanel(const string &L[], const color &C[])
{
   int n = ArraySize(L), widest = 0;
   TextSetFont("Consolas", -90);
   for(int i = 0; i < n; i++) { uint tw, th; TextGetSize(L[i], tw, th); widest = MathMax(widest, (int)tw); }
   FitShift(widest);
   for(int i = 0; i < n; i++)
   {
      string o = "SBpanel_" + IntegerToString(i);
      if(ObjectFind(0, o) < 0)
      {
         ObjectCreate(0, o, OBJ_LABEL, 0, 0, 0);
         ObjectSetInteger(0, o, OBJPROP_CORNER, CORNER_RIGHT_UPPER);
         ObjectSetInteger(0, o, OBJPROP_ANCHOR, ANCHOR_RIGHT_UPPER);
         ObjectSetInteger(0, o, OBJPROP_XDISTANCE, 12);
         ObjectSetInteger(0, o, OBJPROP_YDISTANCE, 22 + i * 15);
         ObjectSetString(0, o, OBJPROP_FONT, "Consolas");
         ObjectSetInteger(0, o, OBJPROP_FONTSIZE, 9);
         ObjectSetInteger(0, o, OBJPROP_SELECTABLE, false);
         ObjectSetInteger(0, o, OBJPROP_HIDDEN, true);
      }
      ObjectSetString(0, o, OBJPROP_TEXT, L[i]);
      ObjectSetInteger(0, o, OBJPROP_COLOR, C[i]);
   }
   for(int i = n; ObjectFind(0, "SBpanel_" + IntegerToString(i)) >= 0; i++) ObjectDelete(0, "SBpanel_" + IntegerToString(i));
}

// #7 trigger levels on the current 1-min candle: close above the red line -> SELL, below the green line -> BUY
void Draw7Lines(bool show, datetime t, double sellAbove, double buyBelow)
{
   if(!show) { ObjectsDeleteAll(0, "SB7line_"); return; }
   string nm[2] = {"SB7line_sell", "SB7line_buy"};
   double pr[2]; pr[0] = sellAbove; pr[1] = buyBelow;
   color cl[2] = {C'255,82,82', C'0,230,118'};
   for(int k = 0; k < 2; k++)
   {
      if(ObjectFind(0, nm[k]) < 0)
      {
         ObjectCreate(0, nm[k], OBJ_TREND, 0, 0, 0, 0, 0);
         ObjectSetInteger(0, nm[k], OBJPROP_STYLE, STYLE_DOT);
         ObjectSetInteger(0, nm[k], OBJPROP_WIDTH, 1);
         ObjectSetInteger(0, nm[k], OBJPROP_RAY_RIGHT, false);
         ObjectSetInteger(0, nm[k], OBJPROP_SELECTABLE, false);
         ObjectSetInteger(0, nm[k], OBJPROP_HIDDEN, true);
      }
      ObjectMove(0, nm[k], 0, t - 120, pr[k]);
      ObjectMove(0, nm[k], 1, t + 180, pr[k]);
      ObjectSetInteger(0, nm[k], OBJPROP_COLOR, cl[k]);
   }
}

// ======================= #11 Fibonacci pullback (same rules as the research test fibtl.py) =======================
bool PivotHigh(const MqlRates &r[], int k, int n) { for(int j = k - n; j <= k + n; j++) if(r[j].high > r[k].high) return false; return true; }
bool PivotLow (const MqlRates &r[], int k, int n) { for(int j = k - n; j <= k + n; j++) if(r[j].low  < r[k].low)  return false; return true; }

void P11(string t, color c) { int n = ArraySize(g_p11); ArrayResize(g_p11, n + 1); ArrayResize(g_c11, n + 1); g_p11[n] = t; g_c11[n] = c; }

void Obj11Line(string nm, datetime t1, double p1, datetime t2, double p2, color c, int style, string txt)
{
   string o = "SB11_" + nm;
   if(ObjectFind(0, o) < 0)
   {
      ObjectCreate(0, o, OBJ_TREND, 0, t1, p1, t2, p2);
      ObjectSetInteger(0, o, OBJPROP_RAY_RIGHT, false);
      ObjectSetInteger(0, o, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, o, OBJPROP_HIDDEN, true);
   }
   ObjectMove(0, o, 0, t1, p1); ObjectMove(0, o, 1, t2, p2);
   ObjectSetInteger(0, o, OBJPROP_COLOR, c); ObjectSetInteger(0, o, OBJPROP_STYLE, style);
   if(txt == "") return;
   string lb = o + "_t";
   if(ObjectFind(0, lb) < 0)
   {
      ObjectCreate(0, lb, OBJ_TEXT, 0, t2, p2);
      ObjectSetInteger(0, lb, OBJPROP_ANCHOR, ANCHOR_LEFT);
      ObjectSetInteger(0, lb, OBJPROP_FONTSIZE, 8);
      ObjectSetInteger(0, lb, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, lb, OBJPROP_HIDDEN, true);
   }
   ObjectMove(0, lb, 0, t2, p2);
   ObjectSetString(0, lb, OBJPROP_TEXT, " " + txt);
   ObjectSetInteger(0, lb, OBJPROP_COLOR, c);
}

void Obj11Box(datetime t1, double p1, datetime t2, double p2, color c)
{
   string o = "SB11_zone";
   if(ObjectFind(0, o) < 0)
   {
      ObjectCreate(0, o, OBJ_RECTANGLE, 0, t1, p1, t2, p2);
      ObjectSetInteger(0, o, OBJPROP_FILL, true);
      ObjectSetInteger(0, o, OBJPROP_BACK, true);
      ObjectSetInteger(0, o, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, o, OBJPROP_HIDDEN, true);
   }
   ObjectMove(0, o, 0, t1, p1); ObjectMove(0, o, 1, t2, p2);
   ObjectSetInteger(0, o, OBJPROP_COLOR, c);
}

void Fib11(const MqlRates &r[], int n, const double &a[], int rates_total, int first, datetime now)
{
   ArrayResize(g_p11, 0); ArrayResize(g_c11, 0);
   int P = Fib11Pivot, last = n - 1;                 // r[last] = the forming candle
   int hI = -1, lI = -1, usedL = -1, usedH = -1, tradeD = 0;
   double tSL = 0, tTP = 0;
   // replay closed candles like the bot: a pivot is known P candles later, one trade at a time, each swing once
   for(int t = 2 * P + 3 * AtrPeriod; t < last; t++)
   {
      int k = t - P;
      if(PivotHigh(r, k, P)) hI = k;
      if(PivotLow(r, k, P))  lI = k;
      if(tradeD != 0)                                 // follow the simulated trade to its stop / target
      {
         if((tradeD == 1 && (r[t].low <= tSL || r[t].high >= tTP)) || (tradeD == -1 && (r[t].high >= tSL || r[t].low <= tTP))) tradeD = 0;
         continue;
      }
      if(hI < 0 || lI < 0 || (lI == usedL && hI == usedH)) continue;
      int d = lI < hI ? 1 : -1;
      double s0 = d == 1 ? r[lI].low : r[hI].high, s1 = d == 1 ? r[hI].high : r[lI].low, leg = MathAbs(s1 - s0);
      if(leg < Fib11LegAtr * a[t]) continue;
      double stopLvl = s1 - d * Fib11Stop * leg;
      if((r[t].close - stopLvl) * d <= 0) { usedL = lI; usedH = hI; continue; }   // swing broken
      bool touched = d == 1 ? r[t].low <= s1 - Fib11Deep * leg : r[t].high >= s1 + Fib11Deep * leg;
      bool inside = (r[t].close - (s1 - d * Fib11Close * leg)) * d > 0;
      bool turn = (r[t].close - r[t].open) * d > 0;
      if(!(touched && inside && turn)) continue;
      double e = r[t + 1].open, sl = stopLvl - d * 0.1 * a[t], tp = s1 - d * Fib11Target * leg;
      if((tp - e) * d <= 0.3 * a[t] || (e - sl) * d <= 0.3 * a[t]) continue;
      int i = ChartIndex(r[t].time, rates_total);
      if(i >= first) { if(d == 1) b11B[i] = r[t].low; else b11S[i] = r[t].high; }
      usedL = lI; usedH = hI; tradeD = d; tSL = sl; tTP = tp;
   }

   color hd = C'209,212,220', tx = C'150,154,166', pu = C'186,104,200', pk = C'255,64,129', yl = C'255,214,0', rd = C'255,82,82', gr = C'0,230,118';
   P11("#11 FIB PULLBACK  (1-min candle)", hd);
   if(!Weekday(now)) { g_s11 = "#11 FIB: weekend - off"; P11("weekend - off", tx); ObjectsDeleteAll(0, "SB11_"); return; }
   if(hI < 0 || lI < 0) { g_s11 = "#11 FIB: loading swings..."; P11("loading swings...", tx); ObjectsDeleteAll(0, "SB11_"); return; }
   int d = lI < hI ? 1 : -1;
   double s0 = d == 1 ? r[lI].low : r[hI].high, s1 = d == 1 ? r[hI].high : r[lI].low, leg = MathAbs(s1 - s0);
   double at = a[last - 1], need = Fib11LegAtr * at;
   double zDeep = s1 - d * Fib11Deep * leg, zClose = s1 - d * Fib11Close * leg;
   double sl = s1 - d * Fib11Stop * leg - d * 0.1 * at, tp = s1 - d * Fib11Target * leg;
   datetime tStart = r[d == 1 ? lI : hI].time, tEnd = r[d == 1 ? hI : lI].time, tRight = r[last].time + 5 * 60;
   string dir = d == 1 ? "UP" : "DOWN", act = d == 1 ? "BUY" : "SELL";
   int left = (int)(r[last].time + 60 - now);
   P11(StringFormat("last swing %s %s -> %s", dir, DoubleToString(s0, _Digits), DoubleToString(s1, _Digits)), tx);
   P11(StringFormat("swing %.2f = %.1fx ATR (needs %.1fx)", leg, at > 0 ? leg / at : 0, Fib11LegAtr), tx);
   if(leg < need)
   {
      g_s11 = StringFormat("#11 FIB: waiting for a bigger swing - last %s swing %.2f is %.1fx ATR, needs %.1fx (%.2f)", dir, leg, at > 0 ? leg / at : 0, Fib11LegAtr, need);
      P11(StringFormat("waiting for a swing >= %.2f", need), tx);
      ObjectsDeleteAll(0, "SB11_");
      return;
   }
   // chart: swing line, 50-61.8% zone, stop and target
   Obj11Line("swing", tStart, s0, tEnd, s1, pu, STYLE_SOLID, "");
   Obj11Box(tEnd, zDeep, tRight, zClose, d == 1 ? C'60,30,70' : C'70,25,45');
   Obj11Line("deep",  tEnd, zDeep,  tRight, zDeep,  pu, STYLE_DOT, StringFormat("%.1f%% %s", Fib11Deep * 100, DoubleToString(zDeep, _Digits)));
   Obj11Line("close", tEnd, zClose, tRight, zClose, pu, STYLE_DOT, StringFormat("%.0f%% %s", Fib11Close * 100, DoubleToString(zClose, _Digits)));
   Obj11Line("stop",  tEnd, sl, tRight, sl, rd, STYLE_DASH, "#11 stop " + DoubleToString(sl, _Digits));
   Obj11Line("tp",    tEnd, tp, tRight, tp, gr, STYLE_DASH, "#11 target " + DoubleToString(tp, _Digits));
   double px = r[last].close;
   if(tradeD != 0)
   {
      g_s11 = "#11 FIB: this swing already gave its signal - following it to its stop/target";
      P11("signal given - trade running (sim)", yl);
   }
   else if(lI == usedL && hI == usedH)
   {
      g_s11 = "#11 FIB: this swing is used up or broken - waiting for the next swing";
      P11("swing used/broken - waiting for next", tx);
   }
   else
   {
      bool touchedNow = d == 1 ? r[last].low <= zDeep : r[last].high >= zDeep;
      bool closeOk = (px - zClose) * d > 0 && (px - r[last].open) * d > 0;
      if(touchedNow && closeOk)
      {
         g_s11 = StringFormat(">>> #11 %s LIKELY if this candle closes like now (in %ds): dipped into the zone and turned back - stop %s, target %s",
                              act, left, DoubleToString(sl, _Digits), DoubleToString(tp, _Digits));
         P11(StringFormat(">>> %s LIKELY at candle close (%ds)", act, left), yl);
      }
      else if(touchedNow)
      {
         g_s11 = StringFormat(">>> #11 IN THE ZONE: %s if this candle closes %s %s and %s", act, d == 1 ? "above" : "below",
                              DoubleToString(zClose, _Digits), d == 1 ? "green" : "red");
         P11("IN THE ZONE now", yl);
         P11(StringFormat("%s if closes %s %s (%s)", act, d == 1 ? "above" : "below", DoubleToString(zClose, _Digits), d == 1 ? "green" : "red"), d == 1 ? pu : pk);
      }
      else
      {
         g_s11 = StringFormat("#11 FIB: %s swing ready - waiting for a pullback to %s (%.1f%%), then a %s candle closing %s %s",
                              dir, DoubleToString(zDeep, _Digits), Fib11Deep * 100, d == 1 ? "green" : "red", d == 1 ? "above" : "below", DoubleToString(zClose, _Digits));
         P11(StringFormat("%s on pullback to %s", act, DoubleToString(zDeep, _Digits)), d == 1 ? pu : pk);
         P11(StringFormat("price %.2f away from the zone", MathAbs(px - zDeep)), tx);
      }
      P11(StringFormat("stop %s  target %s", DoubleToString(sl, _Digits), DoubleToString(tp, _Digits)), tx);
   }
}

// ======================= daily profit log + trade marks (from the account's deal history) =======================
// Reads only closed deals of the last LogDays days (HistorySelect) - never tick history.
// A trade counts for the bot that OPENED it (a trade closed by hand keeps its bot), on the day it CLOSED.
struct PosRec { ulong id; long magic; double net, pin, pout, vol; datetime t0, t1; bool buy, hasIn, hasOut; string sym; };
PosRec g_pos[];

int FindPos(ulong id)
{
   for(int i = ArraySize(g_pos) - 1; i >= 0; i--) if(g_pos[i].id == id) return i;
   int n = ArraySize(g_pos); ArrayResize(g_pos, n + 1);
   g_pos[n].id = id; g_pos[n].magic = 0; g_pos[n].net = 0; g_pos[n].pin = 0; g_pos[n].pout = 0; g_pos[n].vol = 0;
   g_pos[n].t0 = 0; g_pos[n].t1 = 0; g_pos[n].buy = true; g_pos[n].hasIn = false; g_pos[n].hasOut = false; g_pos[n].sym = "";
   return n;
}

string BotName(long mg)
{
   if(mg == Magic7) return "#7";
   if(mg == Magic8) return "#8";
   if(mg == Magic10) return "#10";
   if(mg == Magic11) return "#11";
   return mg == 0 ? "hand" : "other";
}
int BotCol(long mg) { return mg == Magic7 ? 0 : mg == Magic8 ? 1 : mg == Magic10 ? 2 : mg == Magic11 ? 3 : 4; }
string Money(double v) { return StringFormat("%s$%.2f", v < 0 ? "-" : "+", MathAbs(v)); }
string PadL(string s, int w) { while(StringLen(s) < w) s = " " + s; return s; }
color PnlColor(double v) { return v > 0 ? C'0,230,118' : v < 0 ? C'255,82,82' : C'150,154,166'; }

// one text cell; y = pixels up from the bottom of the chart
void LogCell(int row, int col, int x, int y, string txt, color c, int size)
{
   string o = "SBlog_c" + IntegerToString(row) + "_" + IntegerToString(col);
   if(ObjectFind(0, o) < 0)
   {
      ObjectCreate(0, o, OBJ_LABEL, 0, 0, 0);
      ObjectSetInteger(0, o, OBJPROP_CORNER, CORNER_LEFT_LOWER);
      ObjectSetInteger(0, o, OBJPROP_ANCHOR, ANCHOR_LEFT_LOWER);
      ObjectSetString(0, o, OBJPROP_FONT, "Consolas");
      ObjectSetInteger(0, o, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, o, OBJPROP_HIDDEN, true);
   }
   ObjectSetInteger(0, o, OBJPROP_XDISTANCE, x);
   ObjectSetInteger(0, o, OBJPROP_YDISTANCE, y);
   ObjectSetInteger(0, o, OBJPROP_FONTSIZE, size);
   ObjectSetString(0, o, OBJPROP_TEXT, txt == "" ? " " : txt);
   ObjectSetInteger(0, o, OBJPROP_COLOR, c);
}
// a full-width line of text in column 0; clears the other columns of that row
void LogLine(int row, int x, int y, string txt, color c, int size)
{
   LogCell(row, 0, x, y, txt, c, size);
   for(int k = 1; k < 7; k++) ObjectDelete(0, "SBlog_c" + IntegerToString(row) + "_" + IntegerToString(k));
}

void DailyLog()
{
   if(!ShowDailyLog) ObjectsDeleteAll(0, "SBlog_c");
   if(!ShowTradeMarks) ObjectsDeleteAll(0, "SBlog_m");
   if(!ShowDailyLog && !ShowTradeMarks) return;
   static uint lastMs = 0;
   if(lastMs != 0 && GetTickCount() - lastMs < 10000) return;      // every 10 s is plenty
   lastMs = GetTickCount();

   datetime now = TimeCurrent();
   int tz = LogTzHours * 3600, days = MathMax(1, MathMin(31, LogDays));
   datetime today0 = (datetime)((((long)now + tz) / 86400) * 86400 - tz);   // start of today (local day) in server time
   datetime from = today0 - (days - 1) * 86400;
   if(!HistorySelect(from - 3 * 86400, now + 3600)) return;

   ArrayResize(g_pos, 0);
   int total = HistoryDealsTotal();
   for(int i = 0; i < total; i++)
   {
      ulong t = HistoryDealGetTicket(i);
      long type = HistoryDealGetInteger(t, DEAL_TYPE);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL) continue;       // skip deposits, cashback
      int k = FindPos((ulong)HistoryDealGetInteger(t, DEAL_POSITION_ID));
      long e = HistoryDealGetInteger(t, DEAL_ENTRY);
      g_pos[k].net += HistoryDealGetDouble(t, DEAL_PROFIT) + HistoryDealGetDouble(t, DEAL_COMMISSION)
                    + HistoryDealGetDouble(t, DEAL_SWAP) + HistoryDealGetDouble(t, DEAL_FEE);
      if(e == DEAL_ENTRY_IN)
      {
         g_pos[k].hasIn = true; g_pos[k].magic = HistoryDealGetInteger(t, DEAL_MAGIC);
         g_pos[k].t0 = (datetime)HistoryDealGetInteger(t, DEAL_TIME); g_pos[k].pin = HistoryDealGetDouble(t, DEAL_PRICE);
         g_pos[k].vol = HistoryDealGetDouble(t, DEAL_VOLUME); g_pos[k].buy = type == DEAL_TYPE_BUY;
         g_pos[k].sym = HistoryDealGetString(t, DEAL_SYMBOL);
      }
      else if(e == DEAL_ENTRY_OUT || e == DEAL_ENTRY_OUT_BY)
      {
         g_pos[k].hasOut = true; g_pos[k].t1 = (datetime)HistoryDealGetInteger(t, DEAL_TIME);
         g_pos[k].pout = HistoryDealGetDouble(t, DEAL_PRICE);
      }
   }

   string cur = AccountInfoString(ACCOUNT_CURRENCY);
   double kx = (cur == "USD") ? 1.0 : (StringFind(cur, "US") == 0 ? 0.01 : 1.0);   // USC cents -> $
   double net[31][5], tnet[5];
   int cnt[31][5], won[31][5], tcnt[5], twon[5];
   ArrayInitialize(net, 0); ArrayInitialize(tnet, 0); ArrayInitialize(cnt, 0); ArrayInitialize(won, 0);
   ArrayInitialize(tcnt, 0); ArrayInitialize(twon, 0);
   color tx = C'150,154,166', hd = C'209,212,220', yl = C'255,214,0';

   for(int i = 0; i < ArraySize(g_pos); i++)
   {
      if(!g_pos[i].hasIn || !g_pos[i].hasOut || g_pos[i].t1 < from) continue;
      int d = (int)((g_pos[i].t1 - from) / 86400), c = BotCol(g_pos[i].magic);
      if(d < 0 || d >= days) continue;
      double v = g_pos[i].net * kx;
      net[d][c] += v; cnt[d][c]++; if(v > 0) won[d][c]++;
      tnet[c] += v; tcnt[c]++; if(v > 0) twon[c]++;
      // ---- trade mark on the chart: dotted entry -> exit line, "#7 +$1.10" at the exit ----
      if(ShowTradeMarks && g_pos[i].sym == _Symbol)
      {
         string o = "SBlog_m" + IntegerToString((long)g_pos[i].id);
         color mc = v >= 0 ? C'0,230,118' : C'255,82,82';
         if(ObjectFind(0, o) < 0)
         {
            ObjectCreate(0, o, OBJ_TREND, 0, g_pos[i].t0, g_pos[i].pin, g_pos[i].t1, g_pos[i].pout);
            ObjectSetInteger(0, o, OBJPROP_STYLE, STYLE_DOT); ObjectSetInteger(0, o, OBJPROP_RAY_RIGHT, false);
            ObjectSetInteger(0, o, OBJPROP_SELECTABLE, false); ObjectSetInteger(0, o, OBJPROP_HIDDEN, true);
            ObjectSetInteger(0, o, OBJPROP_COLOR, mc);
            ObjectSetString(0, o, OBJPROP_TOOLTIP, StringFormat("%s %s %.2f lots  %s -> %s  %s", BotName(g_pos[i].magic),
                            g_pos[i].buy ? "BUY" : "SELL", g_pos[i].vol, DoubleToString(g_pos[i].pin, _Digits),
                            DoubleToString(g_pos[i].pout, _Digits), Money(v)));
            string lb = o + "t";
            ObjectCreate(0, lb, OBJ_TEXT, 0, g_pos[i].t1, g_pos[i].pout);
            ObjectSetInteger(0, lb, OBJPROP_ANCHOR, v >= 0 ? ANCHOR_LEFT_LOWER : ANCHOR_LEFT_UPPER);
            ObjectSetInteger(0, lb, OBJPROP_FONTSIZE, 8); ObjectSetString(0, lb, OBJPROP_FONT, "Arial");
            ObjectSetInteger(0, lb, OBJPROP_SELECTABLE, false); ObjectSetInteger(0, lb, OBJPROP_HIDDEN, true);
            ObjectSetInteger(0, lb, OBJPROP_COLOR, mc);
            ObjectSetString(0, lb, OBJPROP_TEXT, " " + BotName(g_pos[i].magic) + " " + Money(v));
         }
      }
   }
   if(!ShowDailyLog) { ChartRedraw(); return; }

   // ---- the table (bottom-left), built from the bottom row up ----
   int fs = LogFontSize, big = LogFontSize + 3;
   TextSetFont("Consolas", -fs * 10);
   uint cw, ch; TextGetSize("0000000000", cw, ch);
   double charW = cw / 10.0;
   int lineH = (int)(ch * 1.35) + 2, x0 = 14;
   int widths[7] = {11, 10, 10, 10, 10, 11, 8};   // day | #7 | #8 | #10 | #11 | all bots | won
   int colX[8]; colX[0] = x0;
   for(int c = 1; c < 8; c++) colX[c] = colX[c - 1] + (int)(widths[c - 1] * charW);
   string tzName = LogTzHours == 5 ? "Pakistan time" : (LogTzHours == 0 ? "UTC" : StringFormat("UTC%+d", LogTzHours));
   string dn[7] = {"Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"};
   string mn[12] = {"Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"};

   int y = 12, row = 0;
   double allNet = 0; int allCnt = 0, allWon = 0;
   for(int c = 0; c < 5; c++) { allNet += tnet[c]; allCnt += tcnt[c]; allWon += twon[c]; }
   if(tcnt[4] > 0)
   {
      LogLine(row, x0, y, StringFormat("all bots incl. %d trade(s) from other magic numbers: %s", tcnt[4], Money(tnet[4])), tx, fs - 1);
      y += lineH; row++;
   }
   // win % per bot over the period
   LogCell(row, 0, colX[0], y, "win %", tx, fs);
   for(int c = 0; c < 4; c++)
      LogCell(row, c + 1, colX[c + 1], y, PadL(tcnt[c] ? StringFormat("%d%%", (int)MathRound(100.0 * twon[c] / tcnt[c])) : "-", widths[c + 1] - 1), tx, fs);
   LogCell(row, 5, colX[5], y, PadL(allCnt ? StringFormat("%d%%", (int)MathRound(100.0 * allWon / allCnt)) : "-", widths[5] - 1), tx, fs);
   LogCell(row, 6, colX[6], y, "", tx, fs);
   y += lineH; row++;
   // period totals
   LogCell(row, 0, colX[0], y, StringFormat("%d days", days), hd, fs);
   for(int c = 0; c < 4; c++)
      LogCell(row, c + 1, colX[c + 1], y, PadL(tcnt[c] ? Money(tnet[c]) : "-", widths[c + 1] - 1), PnlColor(tnet[c]), fs);
   LogCell(row, 5, colX[5], y, PadL(Money(allNet), widths[5] - 1), PnlColor(allNet), fs);
   LogCell(row, 6, colX[6], y, PadL(StringFormat("%d/%d", allWon, allCnt), widths[6] - 1), tx, fs);
   y += lineH + 4; row++;
   // one row per day: oldest at the bottom, today on top
   int greenDays = 0, tradedDays = 0;
   for(int d = 0; d < days; d++)
   {
      double dayNet = 0; int dayCnt = 0, dayWon = 0;
      for(int c = 0; c < 5; c++) { dayNet += net[d][c]; dayCnt += cnt[d][c]; dayWon += won[d][c]; }
      if(dayCnt) { tradedDays++; if(dayNet > 0) greenDays++; }
      MqlDateTime md; TimeToStruct(from + d * 86400 + tz, md);
      LogCell(row, 0, colX[0], y, StringFormat("%s %02d %s", dn[md.day_of_week], md.day, mn[md.mon - 1]), d == days - 1 ? yl : tx, fs);
      for(int c = 0; c < 4; c++)
         LogCell(row, c + 1, colX[c + 1], y, PadL(cnt[d][c] ? Money(net[d][c]) : "-", widths[c + 1] - 1), PnlColor(net[d][c]), fs);
      LogCell(row, 5, colX[5], y, PadL(dayCnt ? Money(dayNet) : "-", widths[5] - 1), PnlColor(dayNet), fs);
      LogCell(row, 6, colX[6], y, PadL(dayCnt ? StringFormat("%d/%d", dayWon, dayCnt) : "-", widths[6] - 1), tx, fs);
      y += lineH; row++;
   }
   // column headings
   string heads[7] = {"day", "#7 fade", "#8 burst", "#10 micro", "#11 fib", "all bots", "won"};
   for(int c = 0; c < 7; c++) LogCell(row, c, colX[c], y, c == 0 ? heads[c] : PadL(heads[c], widths[c] - 1), hd, fs);
   y += lineH + 6; row++;
   // big TODAY line
   double tNet = 0; int tCnt = 0, tWon = 0;
   for(int c = 0; c < 5; c++) { tNet += net[days - 1][c]; tCnt += cnt[days - 1][c]; tWon += won[days - 1][c]; }
   double open = (AccountInfoDouble(ACCOUNT_EQUITY) - AccountInfoDouble(ACCOUNT_BALANCE)) * kx;
   string todayTxt = StringFormat("TODAY %s  (%d trades, %d won)", Money(tNet), tCnt, tWon)
                     + (MathAbs(open) > 0.004 ? "  open " + Money(open) : "");
   LogLine(row, x0, y, todayTxt, tNet > 0 ? C'0,230,118' : tNet < 0 ? C'255,82,82' : hd, big);
   y += (int)(lineH * 1.4); row++;
   LogLine(row, x0, y, StringFormat("DAILY PROFIT - gold bots (%s)   green days %d of %d", tzName, greenDays, tradedDays), hd, fs);
   y += lineH; row++;
   // remove rows left over from a longer table
   for(int r = row; ObjectFind(0, "SBlog_c" + IntegerToString(r) + "_0") >= 0; r++) ObjectsDeleteAll(0, "SBlog_c" + IntegerToString(r) + "_");

   // dark box behind the table so it reads well on video (created once, before the text, so it sits underneath)
   string bx = "SBlog_box";
   if(ObjectFind(0, bx) < 0)
   {
      ObjectCreate(0, bx, OBJ_RECTANGLE_LABEL, 0, 0, 0);
      ObjectSetInteger(0, bx, OBJPROP_CORNER, CORNER_LEFT_LOWER);
      ObjectSetInteger(0, bx, OBJPROP_BGCOLOR, C'13,16,24');
      ObjectSetInteger(0, bx, OBJPROP_BORDER_TYPE, BORDER_FLAT);
      ObjectSetInteger(0, bx, OBJPROP_COLOR, C'42,46,57');
      ObjectSetInteger(0, bx, OBJPROP_BACK, false);
      ObjectSetInteger(0, bx, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, bx, OBJPROP_HIDDEN, true);
      ObjectsDeleteAll(0, "SBlog_c");            // re-create the text after the box so it is drawn on top
      lastMs = 0;
   }
   TextSetFont("Consolas", -big * 10);
   uint tw, th; TextGetSize(todayTxt, tw, th);
   ObjectSetInteger(0, bx, OBJPROP_XDISTANCE, 4);
   ObjectSetInteger(0, bx, OBJPROP_YDISTANCE, y + 2);
   ObjectSetInteger(0, bx, OBJPROP_XSIZE, (int)MathMax(colX[7] - x0 + 20, tw + 30));
   ObjectSetInteger(0, bx, OBJPROP_YSIZE, y - 2);
   ChartRedraw();
}
