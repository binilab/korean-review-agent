# korean-review-agent

배달앱 리뷰를 근거로 사장님의 질문에 답하는 리뷰 분석 Agent (개발 중)

예: "이벤트 리뷰 빼고, 작년 배달 불만 어땠어?" → 통계 도구로 비율 계산 + 리뷰 검색(RAG)으로 근거 제시

## 데이터

Bias-Free Dataset of Food Delivery App Reviews with Data Poisoning Attacks
- 출처: Mendeley Data, https://data.mendeley.com/datasets/rnyrpzyw3h/2
- DOI: 10.17632/rnyrpzyw3h.2
- 라이선스: CC BY 4.0
- 국내 배달앱 음식점 135곳의 한국어 리뷰 128,668개

데이터 파일은 저장소에 포함하지 않습니다. 위 링크에서 `Reviews Written in Korean.csv`를 받아 `data/raw/`에 넣으세요.

## 실행

```bash
uv sync
uv run python -m korean_review_agent.prepare_db 
```

## 진행 상황

- [x] 데이터 탐색: `notebooks/01_data_exploration.ipynb`