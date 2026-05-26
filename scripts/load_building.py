import pandas as pd
import sqlite3

CSV_PATH = "data/building.csv"
DB_PATH = "database/gen_city.db"

def load():
    print("CSV 읽는 중...")
    df = pd.read_csv(CSV_PATH, encoding="euc-kr", encoding_errors="ignore")
    df.columns = df.columns.str.strip()

    # 사용승인일자에서 연도 추출 (형식: 1989-06-30)
    df["건축연도"] = pd.to_datetime(df["사용승인일자"], errors="coerce").dt.year

    # 동 이름 추출
    df["dong_name"] = df["법정동코드명"].str.strip()
    df["gu_name"] = df["시군구코드명"].str.strip()

    # 결측치 제거
    df = df.dropna(subset=["건축연도", "dong_name"])

    # 동별 평균 건축연도 집계
    agg = df.groupby(["dong_name", "gu_name"]).agg(
        avg_build_year=("건축연도", "mean"),
        count=("건축연도", "count")
    ).reset_index()

    agg["avg_build_year"] = agg["avg_build_year"].round(1)

    print(f"동 집계 결과: {len(agg)}개 동")
    print(agg.sort_values("count", ascending=False).head(10).to_string(index=False))

    conn = sqlite3.connect(DB_PATH)
    agg.to_sql("building_by_dong", conn, if_exists="replace", index=False)
    print("building_by_dong 테이블 저장 완료")
    conn.close()

if __name__ == "__main__":
    load()
