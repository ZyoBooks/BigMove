"""ดึงราคาปิดรายสัปดาห์ของหุ้นไทยและดัชนี SET จาก Yahoo Finance แล้วเขียน data.json ให้แอปอ่าน

ใช้งาน:  pip install yfinance pandas
         python scripts/build_data.py            # เขียน data.json ที่โฟลเดอร์หลัก
แอปจะคำนวณ Stage, New High, RS ต่อเองจากไฟล์นี้
"""
import csv, json, sys, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX_SYMBOL = "^SET.BK"
WEEKS = 104          # ย้อนหลังราว 2 ปี (ต้องมีอย่างน้อย 60 สัปดาห์ แอปจึงคำนวณได้)


def load_tickers(path):
    with open(path, encoding="utf-8") as f:
        return [(r["code"].strip().upper(), r.get("sector", "").strip()) for r in csv.DictReader(f) if r.get("code")]


def weekly(df):
    """รับ DataFrame รายวัน (Close, Volume) คืน list ราคาปิดและวอลุ่มรายสัปดาห์ (สัปดาห์จบวันศุกร์)"""
    df = df.dropna(subset=["Close"])
    w = df.resample("W-FRI").agg({"Close": "last", "Volume": "sum"}).dropna(subset=["Close"])
    w = w.tail(WEEKS)
    return [round(float(x), 2) for x in w["Close"]], [int(x) for x in w["Volume"].fillna(0)], w.index


def main():
    import yfinance as yf
    tickers = load_tickers(ROOT / "scripts" / "tickers.csv")
    symbols = [c + ".BK" for c, _ in tickers]
    start = (dt.date.today() - dt.timedelta(weeks=WEEKS + 4)).isoformat()

    raw = yf.download(symbols + [INDEX_SYMBOL], start=start, interval="1d",
                      group_by="ticker", auto_adjust=True, progress=False, threads=True)

    idx_daily = raw[INDEX_SYMBOL].dropna(subset=["Close"])
    ip, _, idx_dates = weekly(idx_daily)
    if len(ip) < 60:
        sys.exit("ดึงข้อมูลดัชนี SET ไม่สำเร็จ หยุดโดยไม่เขียนไฟล์")

    stocks, skipped = [], []
    for code, sector in tickers:
        try:
            p, v, d = weekly(raw[code + ".BK"])
        except Exception:
            p = []
        if len(p) < 60 or d[-1] != idx_dates[-1]:
            skipped.append(code)
            continue
        stocks.append({"code": code, "sect": sector, "p": p, "v": v})

    out = {
        "asof": idx_daily.index[-1].strftime("%d/%m/%Y"),   # วันซื้อขายล่าสุดจริง
        "source": "Yahoo Finance (ราคาปิดรายสัปดาห์ ปรับเงินปันผล/แตกพาร์)",
        "index": {"name": "SET", "p": ip},
        "stocks": stocks,
    }
    (ROOT / "data.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"เขียน data.json: {len(stocks)} ตัว ณ {out['asof']}; ข้าม {len(skipped)} ตัว: {' '.join(skipped)}")


if __name__ == "__main__":
    main()
