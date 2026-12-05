"""Download all FOMC press-conference transcripts (federalreserve.gov, public domain)
and extract plain text. Output: data/raw/07_info_altdata/fed_transcripts.parquet
(date, text, n_words). Chair's speech + reporters' questions are both included
(Kalshi Fed mention rules count only the Chair -- see 04 script for speaker split)."""
import sys, re, io
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_text
from pm.http_bytes import get_bytes
import pdfplumber

RAW = ROOT / "data/raw/07_info_altdata"
FED = "https://www.federalreserve.gov"


def presser_dates():
    dates = set()
    pages = [f"{FED}/monetarypolicy/fomccalendars.htm"] + \
            [f"{FED}/monetarypolicy/fomchistorical{y}.htm" for y in range(2011, 2021)]
    for p in pages:
        try:
            t = get_text(p)
        except Exception as e:
            print("skip", p, e); continue
        dates |= set(re.findall(r"fomcpresconf(\d{8})\.htm", t))
        dates |= set(re.findall(r"FOMCpresconf(\d{8})\.pdf", t))
    # dates of Kalshi KXFEDMENTION events (some pages omit links, e.g. 2026-01-28)
    mp = RAW / "markets_mentions.parquet"
    if mp.exists():
        m = pd.read_parquet(mp)
        m = m[m.series == "KXFEDMENTION"]
        ct = pd.to_datetime(m.close_time, format="ISO8601", utc=True).dt.tz_convert("America/New_York")
        dates |= set(ct.dt.strftime("%Y%m%d"))
    return sorted(dates)


def main():
    out = []
    for d in presser_dates():
        url = f"{FED}/mediacenter/files/FOMCpresconf{d}.pdf"
        try:
            b = get_bytes(url)
        except Exception as e:
            print("miss", d, e); continue
        if not b.startswith(b"%PDF"):
            print("not pdf", d); continue
        with pdfplumber.open(io.BytesIO(b)) as pdf:
            txt = "\n".join((pg.extract_text() or "") for pg in pdf.pages)
        out.append({"date": d, "text": txt, "n_words": len(txt.split())})
        print(d, len(txt.split()), flush=True)
    pd.DataFrame(out).to_parquet(RAW / "fed_transcripts.parquet")


if __name__ == "__main__":
    main()
