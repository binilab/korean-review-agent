"""LLM(OpenAI)으로 평가셋 리뷰에 불만 라벨을 붙인다 (AI 초벌 라벨링).

라벨 기준은 eval/LABELING_GUIDE.md 한 곳에서만 관리한다 (사람·AI 공통).
시험 실행(5개, 저장 안 함): uv run python -c "from korean_review_agent.labeling import main; main(limit=5)"
전체 실행(200개 → eval/labels_ai.csv): uv run python -m korean_review_agent.labeling
"""

import os 

import pandas as pd 
from dotenv import load_dotenv
from openai import OpenAI 
from pydantic import BaseModel, Field 

from korean_review_agent.prepare_db import PROJECT_ROOT

load_dotenv()

EVAL_DIR = PROJECT_ROOT / "eval"
GUIDE_PATH = EVAL_DIR / "LABELING_GUIDE.md"
INPUT_PATH = EVAL_DIR / "review_labels.csv"
OUTPUT_PATH = EVAL_DIR / "labels_ai.csv"  

LABEL_COLS = ["delivery", "taste", "quantity", "order_error", "service"]
MODEL = os.getenv("LABELING_MODEL", "gpt-6-luna")

class ReviewLabels(BaseModel):
    """AI가 채울 신청서 양식. reason을 맨 앞에 둬서 '생각 → 판단' 순서로 쓰게 한다."""
    reason: str = Field(description="판단 근거를 한국어 한 문장으로")
    delivery: bool = Field(description="배달 불만: 늦음, 배달 중 상태 악화(식음·불음·샘·녹음), 배달기사·배달 방식")
    taste: bool = Field(description="맛·품질 불만: 맛없음, 짬, 덜 익음, 비린내, 질김, 신선도, 위생")
    quantity: bool = Field(description="양 불만: 양 적음, 고기·구성 부족")
    order_error: bool = Field(description="주문 실수: 누락, 다른 메뉴, 옵션 미반영")
    service: bool = Field(description="가게 응대 불만: 요청사항 무시, 연락 안 됨, 불친절, 약속 불이행, 포장 부실")
    uncertain: bool = Field(description="가이드로 판단하기 애매하면 true")

def build_instructions(guide: str) -> str:
    """가이드 문서를 그대로 넣은 지시문을 만든다."""
    return (
        "너는 배달앱 리뷰 라벨러다. 아래 가이드의 라벨 정의와 판단 기준을 그대로 따른다.\n"
        "리뷰 글만 보고 판단한다. 해당하는 불만이 없으면 모든 라벨을 false로 둔다.\n\n"
        f"{guide}"
    )

def label_review(client: OpenAI, instructions: str, review:str) -> ReviewLabels:
    """리뷰 1개를 보내고, 양식(ReviewLabels)대로 채워진 답을 받는다."""

    response = client.responses.parse(
        model = MODEL,
        input = [
            {'role': "system", "content": instructions},
            {'role': "user", "content": review},
        ],
        text_format = ReviewLabels
    )
    return response.output_parsed


def main(limit:int | None= None) -> None: 
    """limit을 주면 앞에서 그만큼만 처리하고 화면에만 출력(저장 안 함)."""

    if limit is None and OUTPUT_PATH.exists():
        print("이미 파일이 있어서 실행하지 않았습니다:", OUTPUT_PATH)
        return 

    instructions = build_instructions(GUIDE_PATH.read_text(encoding='utf-8'))
    reviews = pd.read_csv(INPUT_PATH, encoding='utf-8-sig')
    if limit is not None:
        reviews = reviews.head(limit)

    client = OpenAI()
    total = len(reviews)
    rows = []


    for i, row in enumerate(reviews.itertuples(), start=1):
        labels = label_review(client, instructions, row.review)

        record = {"review_id": row.review_id, "review": row.review}

        for col in LABEL_COLS:
            record[col] = int(getattr(labels, col))
        record["uncertain"] = int(labels.uncertain)
        record["reason"] = labels.reason
        rows.append(record)

        print(f"[{i}/{total}] review_id= {row.review_id} 완료")

    result = pd.DataFrame(rows)

    if limit is not None:
        print(result.drop(columns='review_id').to_string())
        return 

    result.to_csv(OUTPUT_PATH, index=False, encoding="utf-8-sig")
    print(f"저장 완료: {OUTPUT_PATH} (모델: {MODEL})")

if __name__ == "__main__":
    main()

