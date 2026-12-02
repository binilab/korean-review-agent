# 배달 리뷰 분석

배달 별점은 좋은데 본문에는 배달이 늦었다고 적힌 리뷰가 있습니다. 가게별 리뷰 통계에서 이런 불만까지 확인할 수 있도록 별점 기준과 본문 기준을 비교합니다.

## 별점과 본문 비교

기존 통계는 배달 별점이 3점 이하인 리뷰를 셉니다. 기존 검수 대상 200건에서 배달 별점 1~3점 25건, 4~5점 25건을 고정해 두 기준을 비교했습니다. 본문 기준은 배달 관련 단어와 불만을 나타내는 단어가 모두 있는 리뷰를 고릅니다.

| 기준 | 찾은 후보 | AI 초벌 라벨에 있지만 기준에서 놓친 후보 | 해당 기준에서만 잡은 후보 |
|---|---:|---:|---:|
| 배달 별점 3점 이하 | 25 | 3 | 9 |
| 본문 키워드 | 8 | 11 | 0 |

AI 초벌 라벨은 50건 중 19건을 배달 불만으로 표시했습니다. 그중 3건은 배달 별점이 4~5점이었습니다. 예를 들어 `54388`은 이 별점 구간에 있지만 본문에는 배달이 조금 오래 걸렸다는 표현이 있습니다. 키워드 기준은 초벌 라벨이 표시한 후보 11건을 놓쳤습니다.

이 숫자는 **기존 AI 초벌 라벨과의 예비 비교**입니다. 두 별점 구간에서 같은 수를 뽑았으므로 서비스 전체의 불만 비율로도 해석할 수 없습니다. 사람 검수표는 별점과 AI 라벨을 가리고, 불만으로 판단한 경우에는 본문에서 해당 표현을 옮겨 적도록 구성했습니다. [비교 결과 원본](eval/delivery_preliminary.json)

## 비교를 다시 실행하기

```bash
uv sync --locked
uv run --locked python -m korean_review_agent.evaluate_delivery
uv run --locked python -m korean_review_agent.evaluate_delivery --review-sheet data/evaluation/delivery_review.csv
```

검수표의 `delivery_complaint`에는 불만이 있으면 `1`, 없으면 `0`을 입력합니다. `1`에는 `evidence`에 본문 표현을 옮겨 적습니다. 50건을 모두 표시하면 다음 명령으로 사람 라벨과 비교할 수 있습니다.

```bash
uv run --locked python -m korean_review_agent.evaluate_delivery --human-labels data/evaluation/delivery_review.csv
```

## 데이터와 가게별 통계

[한국어 배달 리뷰 데이터](https://data.mendeley.com/datasets/rnyrpzyw3h/2)는 리뷰 128,668건을 제공하며 라이선스는 CC BY 4.0입니다. 비교 표본을 만들 때 기존 검수 대상 200건의 ID와 본문을 정제한 SQLite 데이터와 대조했습니다. 배달 별점이 비어 있는 7건을 제외하고, ID 순으로 정렬한 각 별점 구간에서 `Random(20261202)`로 25건씩 뽑아 순서를 섞었습니다. [고정 표본 ID와 점수](eval/delivery_sample.csv)

가게·기간별 통계를 실행하려면 한국어 원본 파일을 `data/raw/Reviews Written in Korean.csv`에 두고 다음 명령을 실행합니다.

```bash
uv run --locked python -m korean_review_agent.prepare_db
uv run --locked pytest -q
```

원본의 `BiasFree`는 별점과 사진 유무를 고려해 붙인 표시입니다. 예비 비교에는 이 값을 필터로 쓰지 않았습니다.
