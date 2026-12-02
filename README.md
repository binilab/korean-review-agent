# 배달 리뷰 분석

배달 별점은 좋은데 본문에는 배달이 늦었다고 적힌 리뷰가 있습니다. 가게와 기간을 지정하면 배달 불만 후보와 판단에 쓴 원문을 확인할 수 있습니다.

## 가게별 배달 불만 보기

아래는 원본 데이터를 정제한 DB에서 가게 `301021`의 하루를 조회한 결과입니다. 해당일 리뷰 4건 중 배달 별점이 4점인 리뷰에서 지연 표현을 찾았습니다.

```bash
uv run --locked python -m korean_review_agent.delivery_complaints \
  --restaurant 301021 --start 2020-12-13 --end 2020-12-13
```

```text
가게 301021 | 2020-12-13 ~ 2020-12-13 | 리뷰 4건
배달 불만 후보 1건 | 판단 보류 0건
2020-12-13 | 리뷰 54388 | 배달 4점 | 후보 · 배달 지연 | "배달도 조금 오래걸리긴했어요"
```

시작일과 종료일을 모두 포함합니다. 리뷰 본문에서 지연, 미수령, 전달 방식, 도착 시 음식 상태를 나타내는 표현을 찾습니다. 별점은 결과에 함께 표시하고 판정에는 본문만 씁니다. 예를 들어 “배달은 빨리 왔는데 … 식어서”처럼 음식이 언제 식었는지 애매하면 판단 보류로 표시합니다. 규칙으로 검사하므로 API 키 없이 실행할 수 있고, 등록된 표현과 다른 문장이나 복잡한 부정 표현은 놓칠 수 있습니다.

## 별점과 본문 비교

배달 별점 1~3점과 4~5점에서 25건씩 뽑았습니다. AI가 리뷰 원문을 라벨링 가이드와 대조해 48건을 판정했고, 음식 상태가 배달 중 나빠졌는지 애매한 2건은 저장소 작성자가 판정했습니다. 50건 중 배달 불만은 17건이었습니다.

| 기준 | 고른 리뷰 | 배달 불만을 잡은 건 | 놓친 배달 불만 | 배달 불만으로 잘못 잡은 건 |
|---|---:|---:|---:|---:|
| 배달 별점 3점 이하 | 25 | 16 | 1 | 9 |
| 본문 키워드 | 8 | 7 | 10 | 1 |

- **별점이 놓친 사례** · 배달 별점 4점인 리뷰에서 “배달도 조금 오래걸리긴했어요”라고 적었습니다. 배달 별점 3점 이하만 세면 이런 가벼운 지연은 집계에서 빠집니다. (`54388`)
- **키워드가 놓친 사례** · “배달이 안왔는데 배달완료로 뜹니다”에는 규칙에 등록된 불만 표현이 없었습니다. “배달은 느렸다”도 규칙에 있는 형태인 `느리`, `느려`와 달라 빠졌습니다. (`29874`, `107034`)
- **키워드가 잘못 잡은 사례** · “배달은 빨리 왔는데”와 “식어서 눅눅했어요”에 함께 반응했습니다. 원문에서 언제 식었는지 확인하기 어려워 저장소 작성자는 배달 불만을 0으로 판정했습니다. 다른 경계 사례는 리뷰가 눅눅함의 원인으로 포장 방식을 지목해 역시 0으로 판정했습니다. (`105365`, `105063`)

두 별점 구간에서 같은 수를 뽑았고 48건은 AI 검수에 의존했습니다. 수치는 이 표본에서 두 기준이 어디서 틀리는지 확인하는 데 사용했습니다. [판정과 원문 근거](eval/delivery_reviewed.csv) · [비교 결과와 누락·오탐 ID](eval/delivery_reviewed.json)

## 비교를 다시 실행하기

```bash
uv sync --locked
uv run --locked python -m korean_review_agent.evaluate_delivery --reviewed-labels eval/delivery_reviewed.csv
```

[기존 AI 초벌 라벨로 계산한 예비 결과](eval/delivery_preliminary.json)는 별도로 남겼습니다. 별점과 초벌 라벨이 가려진 검수표를 새로 만들려면 다음 명령을 실행합니다.

```bash
uv run --locked python -m korean_review_agent.evaluate_delivery --review-sheet data/evaluation/delivery_review.csv
```

검수표의 `delivery_complaint`에는 불만이 있으면 `1`, 없으면 `0`을 입력합니다. `1`에는 `evidence`에 본문 표현을 옮겨 적습니다. 50건을 모두 표시하면 다음 명령으로 사람 라벨과 비교할 수 있습니다.

```bash
uv run --locked python -m korean_review_agent.evaluate_delivery --human-labels data/evaluation/delivery_review.csv
```

## 새 리뷰 24건 검수

가이드 작성에 읽은 40건, 기존 검수 대상 200건, 조회 예시에 사용한 리뷰와 본문이 겹치는 건을 제외했습니다. 원문에 별점 표현이 들어간 리뷰도 제외한 뒤 배달 별점 1~3점과 4~5점에서 12건씩 뽑아 순서를 섞었습니다. [고정 표본 ID](eval/delivery_holdout_ids.csv)

```bash
uv run --locked python -m korean_review_agent.evaluate_delivery --holdout \
  --review-sheet data/evaluation/delivery_holdout_review.csv
```

검수표에는 리뷰 ID와 본문, 빈 판정 칸과 근거 칸만 들어갑니다. 24건 검수가 끝나면 같은 표본에서 별점, 기존 키워드, 원문 근거 조회 규칙을 비교합니다. 새 규칙의 판단 보류는 별도로 표시하고, 실제 불만을 보류하면 누락에도 포함합니다. 사람 검수 결과는 아직 준비 중입니다.

```bash
uv run --locked python -m korean_review_agent.evaluate_delivery --holdout \
  --human-labels data/evaluation/delivery_holdout_review.csv
```

## 데이터와 가게별 통계

[한국어 배달 리뷰 데이터](https://data.mendeley.com/datasets/rnyrpzyw3h/2)는 리뷰 128,668건을 제공하며 라이선스는 CC BY 4.0입니다. 비교 표본을 만들 때 기존 검수 대상 200건의 ID와 본문을 정제한 SQLite 데이터와 대조했습니다. 배달 별점이 비어 있는 7건을 제외하고, ID 순으로 정렬한 각 별점 구간에서 `Random(20261202)`로 25건씩 뽑아 순서를 섞었습니다. [고정 표본 ID와 점수](eval/delivery_sample.csv)

가게·기간 조회나 새 리뷰 검수표 생성에 필요한 DB를 만들려면 한국어 원본 파일을 `data/raw/Reviews Written in Korean.csv`에 두고 다음 명령을 실행합니다.

```bash
uv run --locked python -m korean_review_agent.prepare_db
uv run --locked pytest -q
```

원본의 `BiasFree`는 별점과 사진 유무를 고려해 붙인 표시입니다. 비교 표본을 뽑을 때 이 값을 필터로 쓰지 않았습니다.
