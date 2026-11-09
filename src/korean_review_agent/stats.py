"""리뷰 통계 도구: 가게·기간·항목별 점수 통계를 sql로 계산한다."""

from pathlib import Path 
import sqlite3
from korean_review_agent.prepare_db import DB_PATH 

ASPECTS = {"total", "taste", "quantity", "delivery"}

def get_review_stats(
        restaurant_id:int ,
        aspect:str = "delivery",
        start_date: str |None = None, 
        end_date: str | None = None, 
        exclude_event: bool = False,  # True면 이벤트 추정 리뷰(bias_free = 0) 제외
        low_threshold: int =3 ,     # 이 점수 이하를 '낮은 점수'로 셈
        db_path: Path =DB_PATH
) -> dict: 
    """가게 하나의 리뷰 수, 평균 점수, 낮은 점수 비율을 계산한다."""
    if aspect not in ASPECTS:
        raise ValueError(f"aspects는 {sorted(ASPECTS)} 중 하나여야 합니다: {aspect!r}")
    conditions = ['restaurant_id = :restaurant_id']
    if start_date is not None:
        conditions.append("review_date >= :start_date")
    if end_date is not None:
        conditions.append("review_date < :end_date")
    if exclude_event:
        conditions.append("bias_free != 0")

    sql =f"""
        select count(*), count({aspect}), avg({aspect}),
        sum({aspect} <= :low_threshold)
        from reviews 
        where {" AND ".join(conditions)} 
        """
    params= {
        "restaurant_id": restaurant_id,
        "start_date": start_date,
        "end_date": end_date,
        "low_threshold": low_threshold,
    }

    conn = sqlite3.connect(db_path)
    review_count, rated_count, avg_score, low_count = conn.execute(sql, params).fetchone()
    conn.close()

    low_count = low_count or 0 
    low_rate = round(low_count / rated_count * 100, 2) if rated_count else None

    return {
        "restaurant_id": restaurant_id,
        "aspect": aspect,
        "start_date": start_date,
        "end_date": end_date,
        "exclude_event": exclude_event,
        "low_threshold": low_threshold,
        "review_count": review_count,
        "rated_count": rated_count,
        "avg_score": round(avg_score, 2) if avg_score is not None else None,
        "low_count": low_count,
        "low_rate": low_rate,
    }

