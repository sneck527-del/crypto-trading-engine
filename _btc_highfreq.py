"""BTC: try to increase trade count while keeping Smooth>=20."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import numpy as np
import pandas as pd
from backtest.data_loader import load_historical_parquet
from config.settings import TradingSettings
from strategy.indicators import ema, sma, atr

settings = TradingSettings()

def resample(df, period="15min"):
    df = df.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        df["ts"] = pd.to_datetime(df["timestamp"], utc=True)
        df = df.set_index("ts")
    return df.resample(period).agg({"open":"first","high":"max","low":"min","close":"last","volume":"sum"}).dropna()

def dd_from_curve(eq_vals):
    pk = eq_vals[0]; mdd = 0
    for e in eq_vals:
        if e > pk: pk = e
        dd = (pk - e) / pk * 100
        if dd > mdd: mdd = dd
    return mdd

def run(r, p):
    h=r["high"].values; l=r["low"].values; c=r["close"].values; v=r["volume"].values
    n=len(c)
    ema_p=p["ema_p"]; sl_a=p["sl_a"]; risk=p["risk"]
    t_act=p["t_act"]; t_dist=p["t_dist"]; lo=p.get("lo",False)
    vol_mul=p.get("vol_mul",0.8); mb=p.get("max_bars",120); lb=p.get("lookback",300)
    f_entry=0.0002; f_stop=0.0013; f_tp=0.0002
    ema_v=ema(r["close"],ema_p).values
    atr_v=atr(r["high"],r["low"],r["close"],14).values
    vol_sma=sma(r["volume"],20).values
    eq=10000.0; eq_v=[10000.0]; pos=None; trade_pnls=[]
    for i in range(lb, n):
        if pos is not None:
            is_l=pos["side"]=="LONG"; ca=atr_v[i]
            if ca>0:
                if is_l:
                    pk=max(pos.get("pk",pos["entry"]),h[i]); pos["pk"]=pk
                    if (pk-pos["entry"])/ca>=t_act: pos["sl"]=max(pos["sl"], pk-t_dist*ca)
                else:
                    vl=min(pos.get("vl",pos["entry"]),l[i]); pos["vl"]=vl
                    if (pos["entry"]-vl)/ca>=t_act: pos["sl"]=min(pos["sl"], vl+t_dist*ca)
            if is_l:
                if l[i]<=pos["sl"]:
                    pnl=(pos["sl"]*(1-f_stop)-pos["entry"])*pos["sz"]; eq+=pnl; trade_pnls.append(pnl); pos=None
                elif h[i]>=pos["tp"]:
                    pnl=(pos["tp"]*(1-f_tp)-pos["entry"])*pos["sz"]; eq+=pnl; trade_pnls.append(pnl); pos=None
            else:
                if h[i]>=pos["sl"]:
                    pnl=(pos["entry"]-pos["sl"]*(1+f_stop))*pos["sz"]; eq+=pnl; trade_pnls.append(pnl); pos=None
                elif l[i]<=pos["tp"]:
                    pnl=(pos["entry"]-pos["tp"]*(1-f_tp))*pos["sz"]; eq+=pnl; trade_pnls.append(pnl); pos=None
            if pos and i-pos["bar"]>=mb:
                is_l=pos["side"]=="LONG"
                pnl=(c[i]*(1-f_stop)-pos["entry"])*pos["sz"] if is_l else (pos["entry"]-c[i]*(1+f_stop))*pos["sz"]
                eq+=pnl; trade_pnls.append(pnl); pos=None
        if pos is None and eq>0:
            if np.isnan(ema_v[i]) or np.isnan(atr_v[i]) or atr_v[i]<=0: continue
            slope=np.polyfit(np.arange(5),ema_v[i-4:i+1],1)[0] if i>=4 and ema_v[i-4]!=0 else 0
            long_cond=c[i]>ema_v[i] and v[i]>vol_sma[i]*vol_mul
            short_cond=(not lo) and slope<0 and c[i]<ema_v[i] and v[i]>vol_sma[i]*vol_mul
            if long_cond:
                ep=c[i]*(1+f_entry); sl=ep-sl_a*atr_v[i]; tp=ep+sl_a*atr_v[i]*3
                rd=ep-sl
                if rd>0:
                    sz=(eq*risk/100)/rd
                    if sz*ep<=eq*20: pos={"entry":ep,"sl":sl,"tp":tp,"side":"LONG","sz":sz,"bar":i}
        eq_v.append(eq)
    ret=(eq_v[-1]-10000)/10000*100
    mdd=dd_from_curve(eq_v)
    smooth=ret/max(mdd,0.01)
    wins=sum(1 for pnl in trade_pnls if pnl>0)
    wr=wins/max(len(trade_pnls),1)*100
    return ret,mdd,smooth,len(trade_pnls),wr

btc_df = load_historical_parquet("BTC/USDT:USDT", settings.timeframe)

# Try different combos to maximize trade count while Smooth>=20
print("="*80)
print("BTC — 寻找高交易笔数 + Smooth>=20 的配置")
print("="*80)

# 1) BTC 30min, faster parameters
print("\n--- 30min, 快速参数 (EMA20-30, SL4-6, A0.8-1.5, R1.0-2.0) ---")
for tf, bars in [("30min", 17000), ("15min", 25000)]:
    r = resample(btc_df, tf).iloc[-bars:]
    best_nt = 0; best = None
    for ema_p in [20, 30, 50]:
        for sl_a in [4.0, 5.0, 6.0]:
            for t_act in [0.8, 1.0, 1.5]:
                for t_dist in [0.2, 0.3]:
                    if t_dist >= t_act*0.85: continue
                    for risk in [1.0, 1.5, 2.0]:
                        p = {"ema_p":ema_p,"sl_a":sl_a,"risk":risk,"t_act":t_act,"t_dist":t_dist,"lo":False,"vol_mul":0.8,"max_bars":96,"lookback":200}
                        ret,mdd,smooth,nt,wr = run(r, p)
                        if smooth>=20 and ret>=50 and nt>best_nt:
                            best_nt = nt; best = (p,ret,mdd,smooth,nt,wr)
    if best:
        p,ret,mdd,smooth,nt,wr = best
        print(f"  {tf}: EMA{p['ema_p']} SL{p['sl_a']} A{p['t_act']} D{p['t_dist']} R{p['risk']}% -> {nt:4d}笔 WR={wr:.0f}% DD={mdd:.2f}% Ret={ret:+7.1f}% Smooth={smooth:.1f}")
    else:
        # Show closest to target
        print(f"  {tf}: 没有完全符合的。按Smooth排序显示:")
        hits = []
        for ema_p in [20, 30, 50]:
            for sl_a in [4.0, 5.0, 6.0]:
                for t_act in [0.8, 1.0, 1.5]:
                    for t_dist in [0.2, 0.3]:
                        if t_dist >= t_act*0.85: continue
                        for risk in [1.0, 1.5, 2.0]:
                            p = {"ema_p":ema_p,"sl_a":sl_a,"risk":risk,"t_act":t_act,"t_dist":t_dist,"lo":False,"vol_mul":0.8,"max_bars":96,"lookback":200}
                            ret,mdd,smooth,nt,wr = run(r, p)
                            if ret>=50 and nt>=300:
                                hits.append((p,ret,mdd,smooth,nt,wr))
        hits.sort(key=lambda x: x[3], reverse=True)
        for p,ret,mdd,smooth,nt,wr in hits[:5]:
            print(f"    EMA{p['ema_p']} SL{p['sl_a']} A{p['t_act']} D{p['t_dist']} R{p['risk']}%: {nt:4d}笔 WR={wr:.0f}% DD={mdd:.2f}% Ret={ret:+7.1f}% Smooth={smooth:.1f}")

# 2) BTC 30min high-frequency approach: tight stop, low risk, many trades
print("\n--- 30min, 窄止损+低风险 高频尝试 ---")
r30 = resample(btc_df, "30min").iloc[-17000:]
hits = []
for ema_p in [30, 50]:
    for sl_a in [2.0, 2.5, 3.0]:
        for t_act in [0.5, 0.8]:
            for t_dist in [0.2, 0.3]:
                if t_dist >= t_act*0.85: continue
                for risk in [0.3, 0.5, 0.75, 1.0]:
                    p = {"ema_p":ema_p,"sl_a":sl_a,"risk":risk,"t_act":t_act,"t_dist":t_dist,"lo":False,"vol_mul":0.8,"max_bars":96,"lookback":200}
                    ret,mdd,smooth,nt,wr = run(r30, p)
                    if ret>=50 and smooth>=15 and nt>=800:
                        hits.append((p,ret,mdd,smooth,nt,wr))
hits.sort(key=lambda x: x[4], reverse=True)  # sort by trade count
print(f"找到 {len(hits)} 个 Ret>=50% Smooth>=15 笔数>=800 的配置")
for p,ret,mdd,smooth,nt,wr in hits[:10]:
    print(f"  EMA{p['ema_p']} SL{p['sl_a']} A{p['t_act']} D{p['t_dist']} R{p['risk']}%: {nt:4d}笔 WR={wr:.0f}% DD={mdd:.2f}% Ret={ret:+7.1f}% Smooth={smooth:.1f}")

# 3) Also try BTC at various risk levels with current config to show the tradeoff
print("\n--- 当前最佳配置(EMA50 SL8.0 A2.0 D0.3) 在不同风险下 ---")
r30 = resample(btc_df, "30min").iloc[-17000:]
for risk in [0.5, 0.75, 1.0, 1.5, 2.0]:
    p = {"ema_p":50,"sl_a":8.0,"risk":risk,"t_act":2.0,"t_dist":0.3,"lo":False,"vol_mul":0.8,"max_bars":120,"lookback":300}
    ret,mdd,smooth,nt,wr = run(r30, p)
    print(f"  R={risk:3}%: {nt:4d}笔 WR={wr:.0f}% DD={mdd:.2f}% Ret={ret:+7.1f}% Smooth={smooth:.1f}")
