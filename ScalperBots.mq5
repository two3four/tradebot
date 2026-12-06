//+------------------------------------------------------------------+
//| ScalperBots.mq5 - draws what the Python scalper bots see          |
//|                                                                  |
//|  1-min range bot (use on a BTCUSDm M1 chart):                     |
//|    bands calculated exactly like the bot (20 bars, 2 std, sample)  |
//|    green arrow = BUY signal, red arrow = SELL signal (the bot      |
//|    trades at the NEXT candle's open, if its risk checks and the    |
//|    Binance heavy-order filter allow it)                            |
//|    top-left: setup forming now + the bot's own live status         |
//|  Entry EMAs 9 / 21, trend EMAs 50 / 200 (trend timeframe),        |
//|  breakout channel, and the trend the trend bots see.              |
//|                                                                  |
//| Display only - it never trades. Bot trades appear on the chart    |
//| through MT5 itself (Show trade history).                          |
//+------------------------------------------------------------------+
#property copyright "Scalper bots"
#property version   "2.00"
#property indicator_chart_window
#property indicator_buffers 11
#property indicator_plots   11

#property indicator_label1  "Entry EMA fast"
#property indicator_type1   DRAW_LINE
#property indicator_color1  clrGold
#property indicator_label2  "Entry EMA slow"
#property indicator_type2   DRAW_LINE
#property indicator_color2  clrDarkOrange
#property indicator_label3  "Trend EMA fast (HTF)"
#property indicator_type3   DRAW_LINE
#property indicator_color3  clrDodgerBlue
#property indicator_width3  2
#property indicator_label4  "Trend EMA slow (HTF)"
#property indicator_type4   DRAW_LINE
#property indicator_color4  clrMagenta
#property indicator_width4  2
#property indicator_label5  "Range top (bot band)"
#property indicator_type5   DRAW_LINE
#property indicator_color5  clrSilver
#property indicator_style5  STYLE_DOT
#property indicator_label6  "Range middle"
#property indicator_type6   DRAW_LINE
#property indicator_color6  clrDimGray
#property indicator_style6  STYLE_DOT
#property indicator_label7  "Range bottom (bot band)"
#property indicator_type7   DRAW_LINE
#property indicator_color7  clrSilver
#property indicator_style7  STYLE_DOT
#property indicator_label8  "Breakout high"
#property indicator_type8   DRAW_LINE
#property indicator_color8  clrLimeGreen
#property indicator_style8  STYLE_DASH
#property indicator_label9  "Breakout low"
#property indicator_type9   DRAW_LINE
#property indicator_color9  clrTomato
#property indicator_style9  STYLE_DASH
#property indicator_label10 "1-min range bot BUY signal"
#property indicator_type10  DRAW_ARROW
#property indicator_color10 clrLime
#property indicator_width10 3
#property indicator_label11 "1-min range bot SELL signal"
#property indicator_type11  DRAW_ARROW
#property indicator_color11 clrRed
#property indicator_width11 3

input group "1-min range bot signals"
input bool            ShowRangeSignals = true;
input int             BandsPeriod    = 20;
input double          BandsDev       = 2.0;
input int             RsiPeriod      = 14;
input double          RsiBuyBelow    = 45;
input double          RsiSellAbove   = 55;
input long            BotMagic       = 20261211;     // which bot's live status to show
input group "Trend pullback bots"
input bool            ShowEntryEMAs  = true;
input int             EntryEmaFast   = 9;
input int             EntryEmaSlow   = 21;
input bool            ShowTrendEMAs  = true;
input ENUM_TIMEFRAMES TrendTF        = PERIOD_H1;
input int             TrendEmaFast   = 50;
input int             TrendEmaSlow   = 200;
input group "Other"
input bool            ShowBands      = true;
input bool            ShowBreakout   = true;
input int             BreakoutBars   = 12;
input int             MaxBars        = 3000;        // bars to draw (keeps it fast)

double bEF[], bES[], bTF[], bTS[], bBU[], bBM[], bBL[], bHH[], bLL[], bBuy[], bSell[];
int hEF, hES, hTF, hTS;

int OnInit()
{
   SetIndexBuffer(0, bEF); SetIndexBuffer(1, bES); SetIndexBuffer(2, bTF); SetIndexBuffer(3, bTS);
   SetIndexBuffer(4, bBU); SetIndexBuffer(5, bBM); SetIndexBuffer(6, bBL);
   SetIndexBuffer(7, bHH); SetIndexBuffer(8, bLL); SetIndexBuffer(9, bBuy); SetIndexBuffer(10, bSell);
   for(int i = 0; i < 11; i++) PlotIndexSetDouble(i, PLOT_EMPTY_VALUE, EMPTY_VALUE);
   PlotIndexSetInteger(9, PLOT_ARROW, 233);    // up arrow
   PlotIndexSetInteger(10, PLOT_ARROW, 234);   // down arrow
   PlotIndexSetInteger(9, PLOT_ARROW_SHIFT, 15);
   PlotIndexSetInteger(10, PLOT_ARROW_SHIFT, -15);
   bool show[11] = {ShowEntryEMAs, ShowEntryEMAs, ShowTrendEMAs, ShowTrendEMAs, ShowBands, ShowBands, ShowBands,
                    ShowBreakout, ShowBreakout, ShowRangeSignals, ShowRangeSignals};
   for(int i = 0; i < 11; i++) if(!show[i]) PlotIndexSetInteger(i, PLOT_DRAW_TYPE, DRAW_NONE);

   hEF = iMA(_Symbol, _Period, EntryEmaFast, 0, MODE_EMA, PRICE_CLOSE);
   hES = iMA(_Symbol, _Period, EntryEmaSlow, 0, MODE_EMA, PRICE_CLOSE);
   hTF = iMA(_Symbol, TrendTF, TrendEmaFast, 0, MODE_EMA, PRICE_CLOSE);
   hTS = iMA(_Symbol, TrendTF, TrendEmaSlow, 0, MODE_EMA, PRICE_CLOSE);
   if(hEF == INVALID_HANDLE || hES == INVALID_HANDLE || hTF == INVALID_HANDLE || hTS == INVALID_HANDLE)
      return INIT_FAILED;
   IndicatorSetString(INDICATOR_SHORTNAME, "ScalperBots");
   EventSetTimer(2);                               // refresh the bot status even without new ticks
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason) { EventKillTimer(); Comment(""); }

string g_label = "";
void OnTimer() { Comment(g_label + "\n" + BotStatus()); }

string BotStatus()
{
   string name = "ScalperBots_" + IntegerToString(BotMagic) + ".txt";
   int h = FileOpen(name, FILE_READ | FILE_TXT | FILE_ANSI | FILE_COMMON | FILE_SHARE_READ | FILE_SHARE_WRITE);
   if(h == INVALID_HANDLE) return "1-min range bot: no status yet (is the bot running on this PC?)";
   string s = FileReadString(h);
   FileClose(h);
   return "1-min range bot: " + s;
}

bool Fill(int handle, double &dst[], int from, int count)
{
   double tmp[];
   if(CopyBuffer(handle, 0, 0, count, tmp) != count) return false;
   for(int i = 0; i < count; i++) dst[from + i] = tmp[i];
   return true;
}

int OnCalculate(const int rates_total, const int prev_calculated, const datetime &time[],
                const double &open[], const double &high[], const double &low[], const double &close[],
                const long &tick_volume[], const long &volume[], const int &spread[])
{
   if(rates_total < BandsPeriod + 50) return 0;
   if(BarsCalculated(hEF) < rates_total || BarsCalculated(hES) < rates_total) return prev_calculated;
   int first = MathMax(1, rates_total - MaxBars);
   for(int i = 0; i < first; i++)
   { bEF[i]=bES[i]=bTF[i]=bTS[i]=bBU[i]=bBM[i]=bBL[i]=bHH[i]=bLL[i]=bBuy[i]=bSell[i]=EMPTY_VALUE; }
   int count = rates_total - first;
   if(!Fill(hEF, bEF, first, count) || !Fill(hES, bES, first, count)) return prev_calculated;

   // ---- bands exactly like the bot: rolling mean and SAMPLE std (n-1) of closes ----
   for(int i = first; i < rates_total; i++)
   {
      bBU[i] = bBM[i] = bBL[i] = EMPTY_VALUE;
      if(i < BandsPeriod - 1) continue;
      double s = 0, s2 = 0;
      for(int k = i - BandsPeriod + 1; k <= i; k++) { s += close[k]; s2 += close[k] * close[k]; }
      double m = s / BandsPeriod;
      double var = (s2 - BandsPeriod * m * m) / (BandsPeriod - 1);
      double sd = var > 0 ? MathSqrt(var) : 0;
      bBM[i] = m; bBU[i] = m + BandsDev * sd; bBL[i] = m - BandsDev * sd;
   }
   // ---- RSI like the bot (pandas ewm, alpha = 1/n) ----
   double rsi[]; ArrayResize(rsi, rates_total); ArrayInitialize(rsi, 50);
   double up = 0, dn = 0;
   for(int i = first; i < rates_total; i++)
   {
      double d = close[i] - close[i - 1], a = 1.0 / RsiPeriod;
      double u = d > 0 ? d : 0, w = d < 0 ? -d : 0;
      if(i == first) { up = u; dn = w; } else { up = a * u + (1 - a) * up; dn = a * w + (1 - a) * dn; }
      rsi[i] = dn > 0 ? 100 - 100 / (1 + up / dn) : 50;
   }
   // ---- signals on CLOSED bars (the forming bar, rates_total-1, never gets an arrow) ----
   int warm = first + MathMax(BandsPeriod, RsiPeriod) * 3;
   for(int i = first; i < rates_total; i++)
   {
      bBuy[i] = bSell[i] = EMPTY_VALUE;
      if(i < warm || i >= rates_total - 1 || bBL[i - 1] == EMPTY_VALUE) continue;
      if(low[i - 1] < bBL[i - 1] && close[i] > bBL[i] && close[i] > open[i] && rsi[i] < RsiBuyBelow) bBuy[i] = low[i];
      if(high[i - 1] > bBU[i - 1] && close[i] < bBU[i] && close[i] < open[i] && rsi[i] > RsiSellAbove) bSell[i] = high[i];
   }
   // ---- breakout channel ----
   for(int i = first; i < rates_total; i++)
   {
      bHH[i] = bLL[i] = EMPTY_VALUE;
      if(i >= BreakoutBars)
      { bHH[i] = high[ArrayMaximum(high, i - BreakoutBars, BreakoutBars)];
        bLL[i] = low[ArrayMinimum(low, i - BreakoutBars, BreakoutBars)]; }
   }
   // ---- trend-timeframe EMAs (last CLOSED trend bar, like the bots) ----
   int nT = BarsCalculated(hTF), nS = BarsCalculated(hTS);
   double tf[], ts[], tc[];
   ArraySetAsSeries(tf, true); ArraySetAsSeries(ts, true);
   bool haveTrend = nT > 2 && nS > 2 && CopyBuffer(hTF, 0, 0, nT, tf) == nT && CopyBuffer(hTS, 0, 0, nS, ts) == nS
                    && CopyClose(_Symbol, TrendTF, 1, 1, tc) == 1 && tc[0] > 0;
   for(int i = first; i < rates_total; i++)
   {
      bTF[i] = bTS[i] = EMPTY_VALUE;
      if(!haveTrend) continue;
      int sh = iBarShift(_Symbol, TrendTF, time[i], false) + 1;
      if(sh > 0 && sh < nT && sh < nS) { bTF[i] = tf[sh]; bTS[i] = ts[sh]; }
   }

   // ---- what is forming right now (current candle = rates_total-1) ----
   int c = rates_total - 1, p = c - 1;
   int secs_left = (int)(time[c] + PeriodSeconds() - TimeCurrent());
   string setup = "range bot: price inside the bands - no setup";
   if(p >= warm)
   {
      bool prevBelow = low[p] < bBL[p], prevAbove = high[p] > bBU[p];
      if(prevBelow && close[c] > bBL[c] && close[c] > open[c] && rsi[c] < RsiBuyBelow)
         setup = StringFormat(">>> BUY LIKELY when this candle closes (in %ds) - last candle dipped below the band, this one is back inside and green", secs_left);
      else if(prevAbove && close[c] < bBU[c] && close[c] < open[c] && rsi[c] > RsiSellAbove)
         setup = StringFormat(">>> SELL LIKELY when this candle closes (in %ds) - last candle spiked above the band, this one is back inside and red", secs_left);
      else if(low[c] < bBL[c])
         setup = "WATCH BUY: price is BELOW the lower band - bot buys if the NEXT candle closes back inside, green, RSI < " + DoubleToString(RsiBuyBelow, 0);
      else if(high[c] > bBU[c])
         setup = "WATCH SELL: price is ABOVE the upper band - bot sells if the NEXT candle closes back inside, red, RSI > " + DoubleToString(RsiSellAbove, 0);
      else if(prevBelow)
         setup = "range bot: last candle dipped below the band - needs this candle to close back inside, GREEN, RSI < " + DoubleToString(RsiBuyBelow, 0) + " (RSI now " + DoubleToString(rsi[c], 0) + ")";
      else if(prevAbove)
         setup = "range bot: last candle spiked above the band - needs this candle to close back inside, RED, RSI > " + DoubleToString(RsiSellAbove, 0) + " (RSI now " + DoubleToString(rsi[c], 0) + ")";
   }
   string trend = "loading trend history...";
   if(haveTrend)
   {
      double cl = tc[0], f = tf[1], s = ts[1];
      trend = StringFormat("%s trend: %s", StringSubstr(EnumToString(TrendTF), 7),
                           (cl > f && f > s) ? "UP" : (cl < f && f < s) ? "DOWN" : "SIDEWAYS");
   }
   g_label = "ScalperBots | " + setup + "\n" + trend + "   |   arrows: green = bot BUY signal, red = bot SELL signal (trade at next candle open)";
   Comment(g_label + "\n" + BotStatus());
   return haveTrend ? rates_total : 0;
}
