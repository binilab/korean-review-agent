import sqlite3

import pytest

from korean_review_agent.delivery_complaints import Finding, find_complaints, main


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


def test_cli_limits_store_and_includes_both_dates(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "reviews.db"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE reviews (review_id INTEGER, restaurant_id INTEGER, review_date TEXT, delivery REAL, review TEXT)")
        db.executemany(
            "INSERT INTO reviews VALUES (?, ?, ?, ?, ?)",
            [
                (1, 35, "2023-05-01 00:00:00", 5, "배달이 늦었어요"),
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
    assert '리뷰 1 | 배달 5점 | 후보 · 배달 지연 | "배달이 늦었어요"' in output
    assert "리뷰 2 | 배달 기록 없음 | 보류" in output
    assert "리뷰 3" not in output
    assert "리뷰 4" not in output
