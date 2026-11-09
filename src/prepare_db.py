"""원본 리뷰 CSV를 정제해서 SQLite DB로 저장한다.
정제 규칙은 notebooks/01_data_exploration.ipynb의 결론 표를 따른다.
"""

from pathlib import Path 
import sqlite3 

import pandas as pd 

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = PROJECT_ROOT / "data/raw/Reviews Written in Korean.csv"
DB_PATH = PROJECT_ROOT / "data/processed/reviews.db"


def load_and_clean(csv_path:Path) -> pd.DataFrame:
    """csv를 읽고 탐색 표의 정제 규칙을 적용"""
    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    df = df.drop(columns=["Unnamed: 11", "Unnamed: 12"])
    df = df.drop_duplicates()

    no_record= df['Taste'] ==0

    df['Taste'] = df['Taste'].mask(no_record)
    df["Quantity"] = df["Quantity"].mask(no_record)

    df["Date"] = pd.to_datetime(df["Date"], format="mixed")

    df = df.rename(columns={
        "UserID": "user_id",
        "Menu": "menu",
        "Review": "review",
        "Total": "total",
        "Taste": "taste",
        "Quantity": "quantity",
        "Delivery": "delivery",
        "Date": "review_date",
        "HasPicture": "has_picture",
        "BiasFree": "bias_free",
        "RestaurantID": "restaurant_id",
    })
    df.insert(0,"review_id", range(1,len(df)+1))

    return df

def save_to_sqlite(df:pd.DataFrame, db_path:Path) -> None: 
    """정제된 표를 SQLite의 reviews 테이블로 저장한다 (있으면 새로 덮어씀)."""

    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(db_path)
    df.to_sql('reviews', conn, if_exists='replace', index=False)
    conn.close()

def main() -> None:
    df = load_and_clean(CSV_PATH)
    print(f"정제 완료: {len(df):,}개 리뷰, {df.shape[1]}개 열")
    save_to_sqlite(df,DB_PATH)
    print(f"저장 완료: {DB_PATH}")



if __name__ == "__main__":
    main()