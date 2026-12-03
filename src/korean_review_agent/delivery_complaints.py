"""가게와 기간으로 배달 불만을 찾아 원문을 함께 보여준다."""

import argparse
from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
import json
from pathlib import Path
import re
import sqlite3

from korean_review_agent.prepare_db import DB_PATH


# 문장 전체에 단어가 흩어져 있어도 잡는 기존 방식과 달리, 관련 표현이 가까이 있어야 한다.
NEAR = r"[^.!?。]{0,28}?"
DELIVERY = r"(?:배달|배송|기사님|라이더|예상\s*시간보다)"
DELAY = (
    r"(?<!안\s)(?<!안)(?:늦(?:었(?!으면)|어서|어요|음|고|은\s*듯|게\s*(?:왔|오[네는]|도착))"
    r"|느(?:렸(?!으면)|리네|려요)|오래\s*걸(?:렸(?!으면)|려서|려요|려(?=\s|$)|리긴))\w*"
)
LONG_DELIVERY_MINUTES = 90
HOUR_WORDS = {
    word: hours
    for hours, word in enumerate(("한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉", "열"), start=1)
}
HOURS = "|".join(HOUR_WORDS)
DELIVERY_DURATION = re.compile(
    r"(?:배달|배송)(?:이|은|는|도|에|까지)?\s*(?:오(?:는\s*데|기까지)\s*)?"
    r"(?:(?:무려|거의|약|총|대략|예상\s*보다|한(?=\s*[0-9]))\s*)?"
    rf"(?:(?P<hours>[0-9]{{1,2}}|{HOURS})\s*시간"
    r"(?:\s*(?:(?P<half>반)|(?P<minutes>[0-9]{1,2})\s*분))?|(?P<minutes_only>[0-9]{1,3})\s*분)"
    r"\s*(?:(?:이나|정도|넘게|이상|가량)\s*)?걸렸(?!을|으면|다면|는지)\w*"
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


def long_delivery_evidence(review: str) -> str | None:
    for match in DELIVERY_DURATION.finditer(review):
        hours = match["hours"] or "0"
        hour_count = int(hours) if hours.isdecimal() else HOUR_WORDS[hours]
        minutes = int(match["minutes"] or match["minutes_only"] or "0")
        if match["half"]:
            minutes += 30
        if hour_count * 60 + minutes >= LONG_DELIVERY_MINUTES:
            return match.group()
    return None


def find_complaints(review: str, *, include_duration: bool = True) -> list[Finding]:
    findings = [
        Finding(issue, match.group())
        for issue, pattern in RULES
        if (match := pattern.search(review))
    ]
    if include_duration and all(finding.issue != "배달 지연" for finding in findings):
        if evidence := long_delivery_evidence(review):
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
            print(f"{day} | 리뷰 {row['review_id']} | 배달 {score} | {status} · {finding.issue} | {evidence}")


if __name__ == "__main__":
    main()
