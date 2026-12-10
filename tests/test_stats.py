"""get_review_stats 검산: 같은 DB를 pandas로 따로 계산해서 결과가 같은지 비교한다."""

import sqlite3 

import pandas as pd 
import pytest 

from korean_review_agent.prepare_db import DB_PATH
from korean_review_agent.stats import get_review_stats

requires_source_db = pytest.mark.skipif(
    not DB_PATH.is_file(), reason="실제 리뷰 검산에는 prepare_db로 만든 원본 DB가 필요합니다.",
)

def load_reviews() -> pd.DataFrame:
    """검산용: DB의 reviews 표를 pandas로 불러오기."""

    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("SELECT * FROM reviews", conn, parse_dates=["review_date"])
    conn.close()
    return df 

@requires_source_db
def test_matches_pandas_calculation():
    """노트북 셀 35~36과 같은 조건(297729, 2022년, 배달)을 pandas로 계산해서 비교."""
    df = load_reviews()

    store = df[
        (df['restaurant_id'] == 297729)
        & (df['review_date']>= "2022-01-01")
        & (df["review_date"] < "2023-01-01")
    ]
    expected_low = (store["delivery"] <= 3).sum()
    expected_rated = store["delivery"].count()

    result = get_review_stats(297729, aspect="delivery", start_date="2022-01-01", end_date="2023-01-01")
    assert result["review_count"] == len(store)
    assert result["rated_count"] == expected_rated
    assert result["low_count"] == expected_low
    assert result["low_rate"] == round(expected_low / expected_rated * 100, 2)



@requires_source_db
def test_exclude_event_removes_bias_free_zero():
    """이벤트 제외를 켜면 bias_free = 0인 리뷰가 빠져야 한다."""

    df = load_reviews()
    expected = ((df['restaurant_id'] == 297729) & (df['bias_free'] != 0)).sum()

    result = get_review_stats(297729, exclude_event=True)

    assert result["review_count"] == expected

def test_invalid_aspect_raises():
    """메뉴판에 없는 항목(price)은 거절해야 한다."""
    with pytest.raises(ValueError):
        get_review_stats(297729, aspect="price")
