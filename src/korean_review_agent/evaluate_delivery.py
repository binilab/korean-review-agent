"""고정한 리뷰 표본에서 별점과 본문 탐지 결과를 비교한다."""

import argparse
from contextlib import closing
import csv
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from korean_review_agent.delivery_complaints import find_complaints
from korean_review_agent.prepare_db import DB_PATH

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval"
HOLDOUT_IDS = EVAL_DIR / "delivery_holdout_ids.csv"
DELIVERY_WORDS = re.compile(r"배달|배송|기사님")
COMPLAINT_WORDS = re.compile(r"늦|지연|오래\s*걸|느리|느려|한참|식었|식어|불었|쏟|샜|녹았")


@dataclass(frozen=True)
class Review:
    review_id: int
    text: str
    delivery_score: int


def read_rows(path: Path) -> dict[int, dict[str, str]]:
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            review_id = int(row["review_id"])
            if review_id in rows:
                raise ValueError(f"{path.name}에 중복 리뷰 ID가 있습니다: {review_id}")
            rows[review_id] = row
    return rows


def load_sample() -> list[Review]:
    texts = read_rows(EVAL_DIR / "review_labels.csv")
    rows = read_rows(EVAL_DIR / "delivery_sample.csv")
    sample = [
        Review(review_id, texts[review_id]["review"], int(row["delivery_score"]))
        for review_id, row in rows.items()
    ]
    lower_scores = sum(1 <= review.delivery_score <= 3 for review in sample)
    higher_scores = sum(4 <= review.delivery_score <= 5 for review in sample)
    if len(sample) != 50 or lower_scores != 25 or higher_scores != 25:
        raise ValueError("비교 표본은 배달 별점 1~3점 25건과 4~5점 25건이어야 합니다.")
    return sample


def load_holdout_sample(db_path: Path, ids_path: Path = HOLDOUT_IDS) -> list[Review]:
    ids = read_rows(ids_path).keys()
    placeholders = ", ".join("?" for _ in ids)
    with closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute(
            f"SELECT review_id, review, delivery FROM reviews WHERE review_id IN ({placeholders})",
            tuple(ids),
        )
        reviews = {review_id: (review, score) for review_id, review, score in rows}
    if len(ids) != 24 or reviews.keys() != ids:
        raise ValueError("DB에서 검수 표본 24건을 모두 찾을 수 있어야 합니다.")
    scores = [score for _, score in reviews.values()]
    if any(score not in (1, 2, 3, 4, 5) for score in scores) or sum(score <= 3 for score in scores) != 12:
        raise ValueError("검수 표본은 별점 1~3점과 4~5점에서 각각 12건이어야 합니다.")
    return [Review(review_id, reviews[review_id][0], int(reviews[review_id][1])) for review_id in ids]


def load_reference(sample: list[Review], path: Path, *, human: bool) -> dict[int, bool]:
    rows = read_rows(path)
    column = "delivery_complaint" if human else "delivery"
    reference = {}
    for review in sample:
        row = rows.get(review.review_id, {})
        label = (row.get(column) or "").strip()
        if label not in {"0", "1"}:
            raise ValueError(f"리뷰 {review.review_id}의 배달 불만 라벨에 0 또는 1을 입력해야 합니다.")
        if row.get("review") != review.text:
            raise ValueError(f"리뷰 {review.review_id}의 본문이 고정 표본과 다릅니다.")
        if human and label == "1":
            evidence = (row.get("evidence") or "").strip()
            if not evidence or evidence not in review.text:
                raise ValueError(f"리뷰 {review.review_id}의 불만 근거를 원문에서 그대로 옮겨야 합니다.")
        reference[review.review_id] = label == "1"
    return reference


def load_reviewed_reference(sample: list[Review], path: Path) -> tuple[dict[int, bool], dict[str, int]]:
    rows = read_rows(path)
    if rows.keys() != {review.review_id for review in sample}:
        raise ValueError("검수 결과의 리뷰 ID는 고정 표본과 일치해야 합니다.")

    source_counts = {"ai_source_review": 0, "user_decision": 0}
    reference = {}
    for review in sample:
        row = rows[review.review_id]
        source = row["decision_source"]
        label = row["delivery_complaint"]
        evidence = row["evidence"]
        if source not in source_counts or label not in {"0", "1"}:
            raise ValueError(f"리뷰 {review.review_id}의 판정 출처와 0·1 라벨을 확인하세요.")
        if (label == "1" and not evidence) or (evidence and evidence not in review.text):
            raise ValueError(f"리뷰 {review.review_id}의 근거를 원문에서 그대로 옮겨야 합니다.")
        source_counts[source] += 1
        reference[review.review_id] = label == "1"
    return reference, source_counts


def write_review_sheet(path: Path, sample: list[Review]) -> None:
    """별점과 기존 AI 라벨을 가린 빈 검수표를 만든다. 기존 파일은 보존한다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(("review_id", "review", "delivery_complaint", "evidence"))
        writer.writerows((review.review_id, review.text, "", "") for review in sample)


def keyword_match(text: str) -> bool:
    return bool(DELIVERY_WORDS.search(text) and COMPLAINT_WORDS.search(text))


def compare_flags(flagged: set[int], reference: dict[int, bool]) -> dict[str, object]:
    positives = {review_id for review_id, label in reference.items() if label}
    missed = positives - flagged
    extra = flagged - positives
    return {
        "flagged_count": len(flagged),
        "agreement_count": len(reference) - len(missed) - len(extra),
        "missing_positive_ids": sorted(missed),
        "extra_positive_ids": sorted(extra),
    }


def compare_baselines(sample: list[Review], reference: dict[int, bool]) -> dict[str, object]:
    rating_flags = {review.review_id for review in sample if review.delivery_score <= 3}
    keyword_flags = {review.review_id for review in sample if keyword_match(review.text)}
    return {
        "sample_count": len(sample),
        "reference_positive_count": sum(reference.values()),
        "reference_positive_ids_at_4_or_5_stars": sorted(
            review.review_id
            for review in sample
            if review.delivery_score >= 4 and reference[review.review_id]
        ),
        "delivery_score_le_3": compare_flags(rating_flags, reference),
        "delivery_complaint_keywords": compare_flags(keyword_flags, reference),
    }


def compare_reviewed_findings(
    sample: list[Review], reference: dict[int, bool], *,
    include_duration: bool = True, include_eta: bool = True, include_reported: bool = True,
) -> dict[str, object]:
    confirmed = set()
    pending = set()
    for review in sample:
        findings = find_complaints(
            review.text, include_duration=include_duration, include_eta=include_eta,
            include_reported=include_reported,
        )
        if any(not finding.needs_review for finding in findings):
            confirmed.add(review.review_id)
        elif findings:
            pending.add(review.review_id)
    return {**compare_flags(confirmed, reference), "pending_review_ids": sorted(pending)}


def main() -> None:
    parser = argparse.ArgumentParser(description="별점과 키워드로 배달 불만 후보를 비교합니다.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--review-sheet", type=Path, help="별점과 AI 라벨을 가린 검수표를 새로 만듭니다.")
    mode.add_argument("--human-labels", type=Path, help="검수가 끝난 표의 0·1 라벨로 비교합니다.")
    mode.add_argument("--reviewed-labels", type=Path, help="AI 원문 검수와 사용자 판정을 기록한 라벨로 비교합니다.")
    holdout_mode = parser.add_mutually_exclusive_group()
    holdout_mode.add_argument("--holdout", action="store_true", help="첫 사람 검수 표본 24건을 사용합니다.")
    holdout_mode.add_argument("--holdout-ids", type=Path, help="새 검수 표본 24건의 ID 파일을 사용합니다.")
    previous_rules = parser.add_mutually_exclusive_group()
    previous_rules.add_argument("--without-duration-rule", action="store_true", help="두 시간 규칙을 빼고 첫 조회 결과를 재현합니다.")
    previous_rules.add_argument("--without-eta-rule", action="store_true", help="안내 시간 비교를 빼고 직전 결과를 재현합니다.")
    previous_rules.add_argument("--without-reported-delay", action="store_true", help="초과 시간을 직접 찾는 규칙을 빼고 비교합니다.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="24건 검수에 사용할 SQLite 파일")
    args = parser.parse_args()
    use_holdout = args.holdout or args.holdout_ids is not None
    if use_holdout and not (args.review_sheet or args.human_labels):
        parser.error("검수 표본에는 --review-sheet 또는 --human-labels가 필요합니다.")
    if args.without_duration_rule and not (use_holdout and args.human_labels):
        parser.error("--without-duration-rule에는 검수 표본과 --human-labels가 필요합니다.")
    if args.without_eta_rule and not (use_holdout and args.human_labels):
        parser.error("--without-eta-rule에는 검수 표본과 --human-labels가 필요합니다.")
    if args.without_reported_delay and not (use_holdout and args.human_labels):
        parser.error("--without-reported-delay에는 검수 표본과 --human-labels가 필요합니다.")
    try:
        sample = load_holdout_sample(args.db, args.holdout_ids or HOLDOUT_IDS) if use_holdout else load_sample()
        if args.review_sheet:
            write_review_sheet(args.review_sheet, sample)
            print(f"검수표 {len(sample)}건을 저장했습니다: {args.review_sheet}")
            return
        if args.reviewed_labels:
            reference, source_counts = load_reviewed_reference(sample, args.reviewed_labels)
            metadata = {
                "reference": "ai_review_with_user_decisions",
                "decision_source_counts": source_counts,
            }
        else:
            human = args.human_labels is not None
            path = args.human_labels or EVAL_DIR / "labels_ai.csv"
            reference = load_reference(sample, path, human=human)
            metadata = {"reference": "human_review" if human else "existing_ai_draft"}
    except (OSError, KeyError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"비교를 시작할 수 없습니다. {error}\n")

    report = {**metadata, **compare_baselines(sample, reference)}
    if use_holdout:
        report["delivery_complaint_evidence_rules"] = compare_reviewed_findings(
            sample, reference, include_duration=not args.without_duration_rule,
            include_eta=not (args.without_eta_rule or args.without_duration_rule),
            include_reported=not (args.without_reported_delay or args.without_eta_rule or args.without_duration_rule),
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
