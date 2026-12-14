"""ดึงราคาปิดรายสัปดาห์ของหุ้นไทยและดัชนี SET จาก Yahoo Finance แล้วเขียน data.json ให้แอปอ่าน

ใช้งาน:  pip install yfinance pandas
         python scripts/build_data.py            # หุ้นไทย  → data.json
         python scripts/build_data.py --market us  # หุ้นอเมริกา → data_us.json
แอปจะคำนวณ Stage, New High, RS ต่อเองจากไฟล์นี้
"""
import csv, json, sys, time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
# ตั้งค่าแต่ละตลาด · ดัชนีลองตามลำดับ ถ้าไม่มีสักตัว จะใช้ค่าเฉลี่ยของหุ้นทุกตัวในแอปแทน
MARKETS = {
    "th": {"tickers": "tickers.csv", "suffix": ".BK", "out": "data.json",
           "index": [("^SET.BK", "SET"), ("^SET", "SET"), ("^SET50.BK", "SET50"), ("TDEX.BK", "SET50 (TDEX)")]},
    "us": {"tickers": "tickers_us.csv", "suffix": "", "out": "data_us.json",
           "index": [("^GSPC", "S&P 500"), ("SPY", "S&P 500 (SPY)")]},
}
MKT = MARKETS[sys.argv[sys.argv.index("--market") + 1] if "--market" in sys.argv else "th"]
INDEX_CANDIDATES = MKT["index"]
WEEKS = 104          # ย้อนหลังราว 2 ปี (ต้องมีอย่างน้อย 60 สัปดาห์ แอปจึงคำนวณได้)
MIN_WEEKS = 60


def load_tickers(path):
    with open(path, encoding="utf-8") as f:
        return [(r["code"].strip().upper(), r.get("sector", "").strip()) for r in csv.DictReader(f) if r.get("code")]


def fetch(symbol, tries=3):
    """ดึงราคารายวันย้อนหลัง 3 ปีของหุ้นหนึ่งตัว คืน DataFrame (Close, Volume) หรือ None"""
    import yfinance as yf
    for i in range(tries):
        try:
            df = yf.Ticker(symbol).history(period="3y", interval="1d", auto_adjust=True)
            if df is not None and len(df.dropna(subset=["Close"])) > 0:
                df.index = pd.DatetimeIndex(df.index).tz_localize(None)
                return df[["Close", "Volume"]]
        except Exception as e:
            print(f"  {symbol}: ครั้งที่ {i + 1} ผิดพลาด {e}")
        time.sleep(2 * (i + 1))
    return None


def weekly(df):
    """แปลงราคารายวันเป็นรายสัปดาห์ (สัปดาห์จบวันศุกร์) คืน (ราคาปิด, วอลุ่ม) เป็น Series"""
    df = df.dropna(subset=["Close"])
    w = df.resample("W-FRI").agg({"Close": "last", "Volume": "sum"}).dropna(subset=["Close"])
    return w["Close"], w["Volume"].fillna(0)


def main():
    tickers = load_tickers(ROOT / "scripts" / MKT["tickers"])

    closes, vols, sectors, skipped, last_day = {}, {}, {}, [], None
    for code, sector in tickers:
        df = fetch(code.replace(".", "-") + MKT["suffix"])
        if df is None:
            skipped.append(code)
            continue
        c, v = weekly(df)
        if len(c) < MIN_WEEKS:
            skipped.append(code)
            continue
        closes[code], vols[code], sectors[code] = c, v, sector
        last_day = max(last_day, df.index[-1]) if last_day is not None else df.index[-1]
        time.sleep(0.3)
    print(f"ดึงหุ้นสำเร็จ {len(closes)} จาก {len(tickers)} ตัว")
    if len(closes) < 10:
        sys.exit("ดึงราคาหุ้นได้น้อยเกินไป (Yahoo อาจจำกัดการเข้าถึงชั่วคราว) หยุดโดยไม่เขียนไฟล์ ลองกด Run workflow ใหม่ภายหลัง")

    # ปฏิทินสัปดาห์กลาง = สัปดาห์ที่หุ้นส่วนใหญ่มีข้อมูล
    panel = pd.DataFrame(closes).sort_index()
    panel = panel[panel.notna().sum(axis=1) >= len(closes) * 0.5].tail(WEEKS)
    weeks = panel.index

    idx, idx_name = None, None
    for sym, name in INDEX_CANDIDATES:
        df = fetch(sym)
        if df is None:
            print(f"ดัชนี {sym}: ไม่มีข้อมูล")
            continue
        raw = weekly(df)[0].reindex(weeks)
        have = int(raw.notna().sum())
        # ต้องมีข้อมูลจริงอย่างน้อย 90% ของสัปดาห์ ไม่ใช่แค่ราคาล่าสุดจุดเดียวแล้วเติมซ้ำ
        if have < len(weeks) * 0.9 or raw.nunique() < 10:
            print(f"ดัชนี {sym}: มีข้อมูลแค่ {have}/{len(weeks)} สัปดาห์ ไม่ใช้")
            continue
        idx, idx_name = raw.ffill().bfill(), name
        print(f"ใช้ดัชนี {sym} ({have}/{len(weeks)} สัปดาห์)")
        break
    if idx is None:
        # สำรอง: ดัชนีเฉลี่ยเท่ากันของหุ้นทุกตัวในแอป เริ่มที่ 100
        rets = panel.pct_change().mean(axis=1).fillna(0)
        idx, idx_name = 100 * (1 + rets).cumprod(), "เฉลี่ยหุ้นในแอป"
        print("ไม่พบข้อมูลดัชนีจาก Yahoo ใช้ดัชนีเฉลี่ยเท่ากันของหุ้นในแอปแทน")

    stocks = []
    for code in closes:
        c = panel[code].ffill()
        v = vols[code].reindex(weeks).fillna(0)
        ok = c.notna()
        if ok.sum() < MIN_WEEKS or not ok.iloc[-1]:
            skipped.append(code)
            continue
        # ข้ามหุ้นที่ข้อมูลหยุดอัปเดต (วอลุ่ม 0 ทั้ง 4 สัปดาห์ล่าสุด เช่น ถูกพักการซื้อขาย หรือ Yahoo ไม่อัปเดต)
        if v[ok].tail(4).sum() == 0:
            print(f"  {code}: ข้อมูลหยุดอัปเดต (วอลุ่ม 0 สี่สัปดาห์ล่าสุด) ข้าม")
            skipped.append(code)
            continue
        c, v = c[ok], v[ok]
        stocks.append({"code": code, "sect": sectors[code],
                       "p": [round(float(x), 2) for x in c], "v": [int(x) for x in v]})
    # ให้ความยาวดัชนีเท่ากับหุ้นที่ยาวที่สุด แอปจะจับคู่จากท้ายสุด
    out = {
        "asof": last_day.strftime("%d/%m/%Y"),
        "source": "Yahoo Finance (ราคาปิดรายสัปดาห์ ปรับเงินปันผล/แตกพาร์)",
        "index": {"name": idx_name, "p": [round(float(x), 2) for x in idx]},
        "stocks": stocks,
    }
    (ROOT / MKT["out"]).write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"เขียน {MKT['out']}: {len(stocks)} ตัว ณ {out['asof']} ดัชนี {idx_name}; ข้าม {len(skipped)} ตัว: {' '.join(skipped)}")


if __name__ == "__main__":
    main()
