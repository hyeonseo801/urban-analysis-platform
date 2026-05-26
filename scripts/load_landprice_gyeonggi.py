"""
경기부동산포털 개별공시지가 CSV → SQLite (land_prices 테이블)
GTX-A 라인 커버 지역만 필터링하여 기존 서울 데이터에 추가

사용법:
  cd gen-city
  python scripts/load_landprice_gyeonggi.py [경로]
  (기본: ~/Downloads/경기부동산포털_개별공시지가_2025.csv)
"""

import sys
import os
import sqlite3
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import DB_PATH

DEFAULT_CSV = os.path.expanduser(
    "~/Downloads/경기부동산포털_개별공시지가_2025.csv"
)
CSV_PATH = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CSV

# GTX-A 커버 시군구 단위 필터
GTX_A_CITIES = ["화성시", "평택시", "용인시", "수원시", "성남시"]


def load(csv_path: str):
    print(f"CSV 읽는 중: {csv_path}")
    df = pd.read_csv(csv_path, encoding="cp949")

    df.columns = df.columns.str.strip()

    pattern = "|".join(GTX_A_CITIES)
    df = df[df["토지소재지"].str.contains(pattern, na=False)].copy()
    print(f"GTX-A 필터 후: {len(df)}행")

    df["land_price"] = pd.to_numeric(df["개별공시지가"], errors="coerce")
    df = df.dropna(subset=["land_price"])

    # 토지고유번호 앞 10자리 = 법정동코드 (PNU prefix)
    df["pnu"] = df["토지고유번호"].astype(str).str[:10]
    # 주소 저장 (API의 LIKE 검색에 사용)
    df["address"] = df["토지소재지"].astype(str)

    result = df[["pnu", "land_price", "address"]].copy()

    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS land_prices (
            pnu TEXT NOT NULL,
            land_price REAL NOT NULL,
            address TEXT
        )
    """)
    # address 컬럼이 없는 기존 테이블에 컬럼 추가 (이미 있으면 무시)
    try:
        conn.execute("ALTER TABLE land_prices ADD COLUMN address TEXT")
    except Exception:
        pass
    conn.execute("DELETE FROM land_prices WHERE pnu LIKE '41%'")  # 경기도 코드 41
    result.to_sql("land_prices", conn, if_exists="append", index=False)
    conn.commit()
    conn.close()

    print(f"경기도 GTX-A 공시지가 {len(result)}건 삽입 완료")
    print(result.groupby("pnu").agg(count=("land_price", "count")).head(10))


if __name__ == "__main__":
    load(CSV_PATH)
