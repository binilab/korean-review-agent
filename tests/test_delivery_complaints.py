import sqlite3

import pytest

from korean_review_agent.delivery_complaints import Finding, find_complaints, main
from korean_review_agent.delivery_time import DeliveryTimeComparison, ReportedDelay


@pytest.mark.parametrize(
    ("review", "finding"),
    [
        ("배달이 안왔는데 배달완료로 뜹니다. 환불해주세요", Finding("미수령", "배달이 안왔는데 배달완료로 뜹니다")),
        ("맛은 좋지만 배달은 느렸다", Finding("배달 지연", "배달은 느렸다")),
        ("사장님, 음식이 식어서 왔어요.", Finding("도착 시 음식 상태", "식어서 왔어요")),
        ("배달원이 집을 못 찾았어요", Finding("전달 방식", "배달원이 집을 못 찾았어요")),
        ("배달은 빨리 왔는데 감튀가 식었어요", Finding("도착 시 음식 상태", "배달은 빨리 왔는데 감튀가 식었어요", True)),
    ],
)
def test_finding_quotes_the_original_text(review, finding):
    assert find_complaints(review) == [finding]
    assert finding.evidence in review


@pytest.mark.parametrize(
    "review",
    [
        "배달이 늦을까 걱정했는데 제시간에 도착했어요.",
        "이번에는 배달이 늦지 않았어요.",
        "배달 안 늦었어요. 감자튀김이 식었어요.",
        "배달도 빨랐습니다. 감자튀김은 종이를 너무 꽉 조여서 눅눅해졌어요.",
    ],
)
def test_complaint_does_not_cross_sentence_boundaries_or_count_negation(review):
    assert find_complaints(review) == []


@pytest.mark.parametrize(
    ("review", "evidence"),
    [
        ("배달은 2시간 걸렸지만 너무 맛있었어요.", "배달은 2시간 걸렸지만"),
        ("배달이 2시간이나 걸렸어요.", "배달이 2시간이나 걸렸어요"),
        ("맛있는데 배달이 1시간 반정도 걸렸고 벨도 울렸어요.", "배달이 1시간 반정도 걸렸고"),
        ("배달에 한 시간 반 걸렸어요.", "배달에 한 시간 반 걸렸어요"),
        ("배달 두시간 걸렸네요.", "배달 두시간 걸렸네요"),
        ("배송이 1시간 30분 걸렸어요.", "배송이 1시간 30분 걸렸어요"),
        ("배달 오는 데 90분 걸렸습니다.", "배달 오는 데 90분 걸렸습니다"),
        ("배달이 25분 걸렸어요. 다음 주문은 배달에 95분 걸렸어요.", "배달에 95분 걸렸어요"),
    ],
)
def test_long_delivery_duration_keeps_the_original_phrase(review, evidence):
    assert find_complaints(review) == [Finding("배달 지연", evidence)]
    assert find_complaints(review, include_duration=False) == []


@pytest.mark.parametrize(
    "review",
    [
        "배달은 1시간 29분 걸렸어요.",
        "배달은 2시간 안 걸렸어요.",
        "배달이 2시간 걸렸으면 식었겠지만 제시간에 왔어요.",
        "배달이 빠른데 먹는 데 2시간 걸렸어요.",
        "배달을 받았어요. 손질하는 데 2시간 걸렸어요.",
        "배달에 2시간 걸릴 줄 알았는데 20분 만에 왔어요.",
        "배달비 2천 원이고 먹는 데 90분 걸렸어요.",
    ],
)
def test_duration_requires_a_long_completed_delivery(review):
    assert find_complaints(review) == find_complaints(review, include_duration=False)


def test_long_duration_does_not_duplicate_an_explicit_delay():
    findings = find_complaints("배달이 너무 늦었어요. 배달에 두 시간이나 걸렸어요.")
    assert findings == [Finding("배달 지연", "배달이 너무 늦었어요")]


@pytest.mark.parametrize(
    ("evidence", "expected", "actual"),
    [
        ("30분을 누르시고 배달시간은 항상 한시간이 걸립니다", 30, 60),
        ("예상 소요시간이 90분이었는데 딱 2시간 걸렸네요", 90, 120),
        ("배달 예상 시간은 1시간이었는데 실제 배달은 90분 걸렸어요", 60, 90),
        ("안내 시간은 한 시간 반이었는데 결국 2시간 10분 걸렸어요", 90, 130),
        ("배달 30분이라고 했는데 45분 만에 도착했어요", 30, 45),
        ("배달 30분이라고 했는데 40분 걸렸어요", 30, 40),
    ],
)
def test_delay_compares_reported_times_and_quotes_both(evidence, expected, actual):
    review = f"맛있었지만 {evidence}."
    findings = find_complaints(review)
    assert findings == [Finding("배달 지연", evidence, timing=DeliveryTimeComparison(expected, actual))]
    assert findings[0].timing.late_minutes == actual - expected


@pytest.mark.parametrize(
    "review",
    [
        "배달 예상 90분이었는데 실제 배달은 90분 걸렸어요.",
        "배달 안내 시간은 2시간이었는데 실제 배달은 90분 걸렸어요.",
        "예상 시간이 30분이었는데 1시간 걸렸으면 환불했을 거예요.",
        "안내 시간은 30~40분이었는데 1시간 걸렸어요.",
        "배달은 빨랐고 식사 예상 시간은 30분이었는데 1시간 걸렸어요.",
        "조리 예상 소요시간이 30분이었는데 1시간 걸렸어요.",
        "조리 시간은 30분이었는데 배달은 45분 걸렸어요.",
        "배달비 2천 원이고 30분이었는데 음식 먹는 데 1시간 걸렸어요.",
    ],
)
def test_comparison_skips_on_time_and_unrelated_durations(review):
    assert find_complaints(review) == []


def test_explicit_delay_and_calculated_delay_use_one_finding():
    review = "배달이 늦었어요. 예상 시간은 40분이었는데 1시간 걸렸어요."
    assert find_complaints(review) == [
        Finding("배달 지연", "예상 시간은 40분이었는데 1시간 걸렸어요", timing=DeliveryTimeComparison(40, 60))
    ]


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("요기요로 나온 시간보다 30분 더 걸려서 총 90분 정도 걸렸네요", ReportedDelay(30, "", actual_minutes=90, actual_approximate=True)),
        ("배달이 예정됐던 90분보다 30분 넘게 더 걸렸네요", ReportedDelay(30, "넘게", expected_minutes=90)),
        ("도착예정시간보다 40분 늦어서", ReportedDelay(40, "")),
    ],
)
def test_explicit_overrun_keeps_numbers_and_their_qualifiers(phrase, expected):
    assert find_complaints(phrase) == [Finding("배달 지연", phrase, reported=expected)]


@pytest.mark.parametrize(
    "phrase",
    [
        "예상시간보다 10분 일찍 왔어요.",
        "도착예정시간보다 40분 늦었으면 환불했을 거예요.",
        "조리 예정시간보다 30분 더 걸렸어요.",
        "조리 과정 예상시간보다 30분 더 걸렸고 배달은 빨랐어요.",
        "배달 시간보다 간식 준비가 20분 더 걸렸어요.",
    ],
)
def test_explicit_overrun_ignores_early_hypothetical_and_non_delivery(phrase):
    assert find_complaints(phrase) == find_complaints(phrase, include_reported=False)


def test_cli_limits_store_and_includes_both_dates(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "reviews.db"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE reviews (review_id INTEGER, restaurant_id INTEGER, review_date TEXT, delivery REAL, review TEXT)")
        db.executemany(
            "INSERT INTO reviews VALUES (?, ?, ?, ?, ?)",
            [
                (1, 35, "2023-05-01 00:00:00", 5, "안내 시간은 30분이었는데 배달은 한 시간 걸렸어요"),
                (2, 35, "2023-05-02 23:59:59", None, "배달은 빨리 왔는데 감튀가 식었어요"),
                (3, 35, "2023-05-03 00:00:00", 1, "배달이 너무 늦었어요"),
                (4, 36, "2023-05-02 15:00:00", 1, "배달은 느렸다"),
            ],
        )

    monkeypatch.setattr(
        "sys.argv",
        ["delivery_complaints", "--db", str(db_path), "--restaurant", "35",
         "--start", "2023-05-01", "--end", "2023-05-02"],
    )
    main()

    output = capsys.readouterr().out
    assert "리뷰 2건" in output
    assert "배달 불만 후보 1건 | 판단 보류 1건" in output
    assert '리뷰 1 | 배달 5점 | 후보 · 배달 지연 | 안내 30분 · 실제 60분 · 30분 초과 | "안내 시간은 30분이었는데 배달은 한 시간 걸렸어요"' in output
    assert "리뷰 2 | 배달 기록 없음 | 보류" in output
    assert "리뷰 3" not in output
    assert "리뷰 4" not in output
