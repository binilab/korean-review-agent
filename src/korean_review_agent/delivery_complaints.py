"""가게와 기간으로 배달 불만을 찾아 원문을 함께 보여준다."""

import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sqlite3

from korean_review_agent.delivery_time import (
    DeliveryTimeComparison,
    ReportedDelay,
    delivery_time_comparisons,
    long_delivery_evidence,
    reported_delay,
)
from korean_review_agent.prepare_db import DB_PATH


# 문장 전체에 단어가 흩어져 있어도 잡는 기존 방식과 달리, 관련 표현이 가까이 있어야 한다.
NEAR = r"[^.!?。]{0,28}?"
DELIVERY = r"(?:배달|배송|기사님|라이더|예상\s*시간보다)"
DELAY = (
    r"(?<!안\s)(?<!안)(?:늦(?:었(?!으면)|어서|어요|음|고|은\s*듯|게\s*(?:왔|오[네는]|도착))"
    r"|느(?:렸(?!으면)|리네|려요)|오래\s*걸(?:렸(?!으면)|려서|려요|려(?=\s|$)|리긴))\w*"
)
NOT_RECEIVED = r"(?:안\s*(?:왔|와|옴)|못\s*받)\w*"
ARRIVAL = r"(?:[왔왓]|옴|도착)\w*"
FOOD_STATE = r"(?:식(?:어(?:서)?|었)|불(?:어(?:서)?|었)|녹(?:아(?:서)?|았)|쏟(?:아(?:져(?:서)?)?|았)|샜)\w*"

RULES = (
    ("미수령", re.compile(
        rf"(?:배달[이는]?\s*)?{NOT_RECEIVED}{NEAR}배달\s*완료\w*(?:\s*뜹니다)?"
        rf"|배달\s*완료{NEAR}{NOT_RECEIVED}"
    )),
    ("배달 지연", re.compile(
        rf"{DELIVERY}{NEAR}{DELAY}|배달\s*(?:하도|한참)\s*안\s*와서"
    )),
    ("전달 방식", re.compile(
        rf"{DELIVERY}{NEAR}(?:요청을?\s*무시|집(?:을|도)?\s*(?:너무\s*)?못\s*찾)\w*"
        r"|말(?:도)?\s*없이\s*(?:그냥\s*)?(?:집\s*)?문?\s*앞에\s*두고\s*가\w*"
        r"|문\s*앞에\s*두(?:시라고|고\s*가라고)[^.!?。]{0,55}?벨\s*(?:누르|눌)\w*"
    )),
    ("도착 시 음식 상태", re.compile(
        rf"(?:식어(?:서)?|불어(?:서)?|녹아(?:서)?|쏟아져(?:서)?)\s*{ARRIVAL}"
        rf"|(?:도착했을\s*때|받았을\s*때){NEAR}{FOOD_STATE}"
    )),
)
STATE_WITH_UNCLEAR_CAUSE = re.compile(rf"{DELIVERY}{NEAR}{FOOD_STATE}")


@dataclass(frozen=True)
class Finding:
    issue: str
    evidence: str
    needs_review: bool = False
    timing: DeliveryTimeComparison | None = None
    reported: ReportedDelay | None = None


def find_complaints(
    review: str, *, include_duration: bool = True, include_eta: bool = True, include_reported: bool = True,
) -> list[Finding]:
    findings = [
        Finding(issue, match.group())
        for issue, pattern in RULES
        if (match := pattern.search(review))
    ]
    comparisons = list(delivery_time_comparisons(review)) if include_eta else []
    late = next(((match, timing) for match, timing in comparisons if timing.late_minutes > 0), None)
    if late:
        match, timing = late
        findings = [finding for finding in findings if finding.issue != "배달 지연"]
        findings.append(Finding("배달 지연", match.group().lstrip(), timing=timing))
    elif include_reported and (delay := reported_delay(review)):
        evidence, reported = delay
        findings = [finding for finding in findings if finding.issue != "배달 지연"]
        findings.append(Finding("배달 지연", evidence, reported=reported))
    elif include_duration and all(finding.issue != "배달 지연" for finding in findings):
        if evidence := long_delivery_evidence(review, compared=[match for match, _ in comparisons]):
            findings.append(Finding("배달 지연", evidence))
    if findings:
        return findings

    if match := STATE_WITH_UNCLEAR_CAUSE.search(review):
        return [Finding("도착 시 음식 상태", match.group(), needs_review=True)]
    return []


def load_reviews(
    db_path: Path, restaurant_id: int, start: date, end: date,
) -> list[sqlite3.Row]:
    if start > end:
        raise ValueError("시작일은 종료일보다 늦을 수 없습니다.")
    next_day = end + timedelta(days=1)

    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return db.execute(
            """
            SELECT review_id, review_date, delivery, review
            FROM reviews
            WHERE restaurant_id = ? AND review_date >= ? AND review_date < ?
            ORDER BY review_date DESC, review_id DESC
            """,
            (restaurant_id, start.isoformat(), next_day.isoformat()),
        ).fetchall()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--restaurant", type=int, required=True, help="데이터의 가게 ID")
    parser.add_argument("--start", type=date.fromisoformat, required=True, help="시작일(YYYY-MM-DD)")
    parser.add_argument("--end", type=date.fromisoformat, required=True, help="종료일(YYYY-MM-DD, 포함)")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="정제한 SQLite 파일")
    args = parser.parse_args()

    if not args.db.is_file():
        parser.exit(1, "리뷰 DB가 없습니다. 먼저 prepare_db를 실행하거나 --db로 파일을 지정하세요.\n")
    try:
        reviews = load_reviews(args.db, args.restaurant, args.start, args.end)
    except (ValueError, OverflowError, sqlite3.Error) as error:
        parser.exit(1, f"배달 리뷰를 조회할 수 없습니다. {error}\n")

    results = [(row, findings) for row in reviews if (findings := find_complaints(row["review"] or ""))]
    pending = sum(any(finding.needs_review for finding in findings) for _, findings in results)
    print(f"가게 {args.restaurant} | {args.start} ~ {args.end} | 리뷰 {len(reviews)}건")
    print(f"배달 불만 후보 {len(results) - pending}건 | 판단 보류 {pending}건")
    for row, findings in results:
        day = row["review_date"][:10]
        score = f"{row['delivery']:g}점" if row["delivery"] is not None else "기록 없음"
        for finding in findings:
            status = "보류" if finding.needs_review else "후보"
            evidence = json.dumps(finding.evidence, ensure_ascii=False)
            details = ""
            if timing := finding.timing:
                details = f"안내 {timing.expected_minutes}분 · 실제 {timing.actual_minutes}분 · {timing.late_minutes}분 초과 | "
            if reported := finding.reported:
                values = []
                if reported.expected_minutes is not None:
                    values.append(f"안내 {reported.expected_minutes}분")
                if reported.actual_minutes is not None:
                    amount = "약 " if reported.actual_approximate else ""
                    values.append(f"실제 {amount}{reported.actual_minutes}분")
                late = f"{reported.late_minutes}분 {reported.qualifier}".rstrip()
                values.append(f"{late} 초과")
                details = " · ".join(values) + " | "
            print(f"{day} | 리뷰 {row['review_id']} | 배달 {score} | {status} · {finding.issue} | {details}{evidence}")


if __name__ == "__main__":
    main()
