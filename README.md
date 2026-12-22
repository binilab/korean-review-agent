# 배달 리뷰 분석

배달 별점은 좋은데 본문에는 배달이 늦었다고 적힌 리뷰가 있습니다. 별점만 보면 놓치는 이런 리뷰를 본문에서 찾아보는 개인 프로젝트입니다.

가게와 기간을 넣으면 배달 불만으로 보이는 리뷰와 그렇게 판단한 문장을 같이 보여줍니다.

```text
가게 301021 | 2020-12-13 ~ 2020-12-13 | 리뷰 4건
배달 불만 후보 1건 | 판단 보류 0건
2020-12-13 | 리뷰 54388 | 배달 4점 | 후보 · 배달 지연 | "배달도 조금 오래걸리긴했어요"
```

## 한글 표기만 바꿔 모델 판정 비교

[Haystack](https://github.com/deepset-ai/haystack/pull/13957)과 [DeepEval](https://github.com/confident-ai/deepeval/pull/3788)에서 한글이 `\uXXXX`로 바뀐 채 모델에 들어가는 버그를 고쳤습니다. 이게 실제 판정에도 영향을 주는지 배달 리뷰로 확인했습니다.

![배달 불만 리뷰 9건 중 한글 그대로는 8건, 길이만 늘리면 7건, 이스케이프하면 0건을 찾음](docs/unicode-comparison.png)

직접 읽고 분류한 리뷰 24건 중 배달 불만은 9건이었습니다. 한글을 그대로 넣었을 때는 8건을 찾았는데, 같은 리뷰를 `\uXXXX`로 바꿔 넣으니 하나도 찾지 못했습니다. 글이 길어진 탓인지 보려고 한글 앞에 의미 없는 줄을 붙여 길이만 맞춰 봤더니 7건을 찾았습니다. 길이보다는 표기 때문으로 보입니다.

모델 하나(Qwen2.5 3B)와 리뷰 24건으로 본 결과라 다른 모델에서도 같을지는 모릅니다. [실험 조건과 문항별 결과](docs/EVALUATION.md#한글-표기만-바꿔-모델-판정-비교)

## 규칙으로 찾아보기

처음에는 정규식 규칙으로 불만을 찾으려고 했습니다. 놓친 리뷰를 보고 규칙을 추가하면 그 리뷰는 잡히는데, 새 리뷰를 가져오면 또 놓쳤습니다. "1시간이 예상 시간이었는데 1시간 20분이나"처럼 사람마다 쓰는 말이 달랐습니다.

별점을 가리고 직접 분류한 리뷰 72건(24건씩 세 번, 배달 불만 19건)으로 비교한 결과입니다.

| 방법 | 찾은 불만 | 잘못 고른 리뷰 |
|---|---:|---:|
| 배달 별점 3점 이하 | 17 / 19 | 19 |
| 본문 키워드 | 8 / 19 | 0 |
| 정규식 규칙 | 3 / 19 | 0 |

별점은 많이 찾지만 상관없는 리뷰도 많이 골랐고, 추가한 규칙은 단순한 키워드보다도 적게 찾았습니다. 규칙은 고치면서 쟀기 때문에 세 번의 버전이 조금씩 다릅니다. [회차별 결과와 놓친 리뷰](docs/EVALUATION.md)

## 실행

Python과 [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
uv sync --locked
uv run --locked pytest -q
```

가게별 조회를 하려면 아래 데이터의 한국어 파일을 `data/raw/Reviews Written in Korean.csv`에 두고 DB를 만듭니다.

```bash
uv run --locked python -m korean_review_agent.prepare_db
uv run --locked python -m korean_review_agent.delivery_complaints \
  --restaurant 301021 --start 2020-12-13 --end 2020-12-13
```

더 많은 조회 예시와 규칙이 하는 일은 [사용법](docs/USAGE.md)에 있습니다.

## 데이터

Hyunggu Jung, Hyunmin Lee, SeungYoung Oh, JinHyun Han(2024)의 *Bias-Free Dataset of Food Delivery App Reviews with Data Poisoning Attacks*에서 한국어 리뷰를 정제해 일부를 쓰고, 평가용 판정을 추가했습니다. [Mendeley Data V2 · DOI 10.17632/rnyrpzyw3h.2](https://doi.org/10.17632/rnyrpzyw3h.2) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
