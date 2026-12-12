import csv
import json

import pytest

from korean_review_agent.evaluate_delivery import (
    Review,
    compare_baselines,
    compare_reviewed_findings,
    load_reference,
    load_reviewed_reference,
    load_sample,
    write_review_sheet,
)
from korean_review_agent.evaluate_unicode import INSTRUCTIONS, make_prompt


def test_unicode_comparison_changes_only_hangul_in_the_prompt() -> None:
    review = '배달 ☆\n"늦어요"'
    original = make_prompt(review, escape_hangul=False).removeprefix(INSTRUCTIONS)
    escaped = make_prompt(review, escape_hangul=True).removeprefix(INSTRUCTIONS)

    assert json.loads(original) == json.loads(escaped) == review
    assert original == r'"배달 ☆\n\"늦어요\""'
    assert escaped == r'"\ubc30\ub2ec ☆\n\"\ub2a6\uc5b4\uc694\""'


def test_high_score_complaint_and_positive_keyword_mention() -> None:
    sample = [
        Review(1, "맛은 좋았지만 배달이 늦었어요.", 5),
        Review(2, "배달이 늦을까 걱정했는데 제시간에 왔어요.", 5),
        Review(3, "맛이 제 취향은 아니었어요.", 2),
    ]

    report = compare_baselines(sample, {1: True, 2: False, 3: False})

    assert report["reference_positive_ids_at_4_or_5_stars"] == [1]
    assert report["delivery_score_le_3"]["missing_positive_ids"] == [1]
    assert report["delivery_score_le_3"]["extra_positive_ids"] == [3]
    assert report["delivery_complaint_keywords"]["missing_positive_ids"] == []
    assert report["delivery_complaint_keywords"]["extra_positive_ids"] == [2]


def test_unclear_complaint_is_reported_separately_and_counts_as_missed_if_positive() -> None:
    sample = [
        Review(1, "배달은 빨리 왔는데 국이 식었어요.", 4),
        Review(2, "배달이 여러 번 늦었어요.", 5),
    ]

    report = compare_reviewed_findings(sample, {1: True, 2: True})

    assert report["pending_review_ids"] == [1]
    assert report["missing_positive_ids"] == [1]
    assert report["flagged_count"] == 1


def test_review_sheet_is_blind_and_preserves_existing_file(tmp_path) -> None:
    sample = [Review(1, "본문", 5)]
    path = tmp_path / "검수표.csv"
    write_review_sheet(path, sample)

    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        assert reader.fieldnames == ["review_id", "review", "delivery_complaint", "evidence"]
        assert next(reader)["delivery_complaint"] == ""
    with pytest.raises(FileExistsError):
        write_review_sheet(path, sample)
    with pytest.raises(ValueError, match="0 또는 1"):
        load_reference(sample, path, human=True)


def test_fixed_sample_is_balanced_by_delivery_score() -> None:
    sample = load_sample()
    assert len({review.review_id for review in sample}) == 50
    assert sum(review.delivery_score <= 3 for review in sample) == 25


def test_human_positive_requires_a_quote_from_the_review(tmp_path) -> None:
    sample = [Review(1, "배달이 늦었어요.", 4), Review(2, "빨리 왔어요.", 5)]
    path = tmp_path / "검수표.csv"

    def save(evidence: str) -> None:
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(("review_id", "review", "delivery_complaint", "evidence"))
            writer.writerow((1, sample[0].text, 1, evidence))
            writer.writerow((2, sample[1].text, 0, ""))

    save("배달 지연")
    with pytest.raises(ValueError, match="원문에서 그대로"):
        load_reference(sample, path, human=True)

    save("배달이 늦었어요.")
    assert load_reference(sample, path, human=True) == {1: True, 2: False}


def test_reviewed_labels_count_ai_and_user_decisions_separately(tmp_path) -> None:
    sample = [Review(1, "배달이 늦었어요.", 4), Review(2, "빨리 왔지만 식었어요.", 5)]
    path = tmp_path / "검수결과.csv"
    path.write_text(
        "review_id,delivery_complaint,decision_source,evidence\n"
        "1,1,ai_source_review,배달이 늦었어요.\n"
        "2,0,user_decision,식었어요.\n",
        encoding="utf-8",
    )

    labels, counts = load_reviewed_reference(sample, path)

    assert labels == {1: True, 2: False}
    assert counts == {"ai_source_review": 1, "user_decision": 1}


def test_length_control_only_adds_lines_before_the_original_prompt() -> None:
    from korean_review_agent.evaluate_length import PAD_LINE, padded_prompt

    review = '배달이 "늦어요"'
    original = make_prompt(review, escape_hangul=False)

    assert padded_prompt(review, 0) == original
    padded = padded_prompt(review, 3)
    assert padded.endswith(original)
    assert padded.removesuffix(original) == "\n".join([PAD_LINE] * 3) + "\n\n"
