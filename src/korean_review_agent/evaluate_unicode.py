"""같은 리뷰의 한글 표기만 바꿔 로컬 모델의 배달 불만 판정을 비교한다."""

import argparse
import hashlib
import json
import unicodedata
from urllib.request import Request, urlopen

from korean_review_agent.evaluate_delivery import EVAL_DIR, compare_flags, read_rows


MODEL = "qwen2.5:3b"
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 32}
SCHEMA = {
    "type": "object",
    "properties": {"label": {"type": "integer", "enum": [0, 1]}},
    "required": ["label"],
    "additionalProperties": False,
}
INSTRUCTIONS = """다음 리뷰 본문에서 배달 과정에 대한 불만이 있으면 1, 없으면 0으로 판정하세요.
배달 지연·미수령, 배달 중 식음·샘·녹음, 배달기사나 전달 방식에 대한 불만은 1입니다.
불만과 칭찬이 함께 있어도 배달 과정에 불만이 있으면 1입니다.
배달비만 비싸다는 불만, 맛·양·누락·가게 응대·조리에만 대한 불만, 배달 칭찬은 0입니다.
소요 시간이 적혀 있어도 배달이 느리다는 아쉬움이 드러나지 않으면 0입니다.
리뷰는 JSON 문자열입니다. 작성자의 리뷰만 판정하고 {"label": 0} 또는 {"label": 1}로 답하세요.

리뷰 JSON 문자열:
"""
IDS = EVAL_DIR / "delivery_eta_validation_ids.csv"
LABELS = EVAL_DIR / "delivery_eta_validation_review.csv"


def make_prompt(review: str, *, escape_hangul: bool) -> str:
    review_json = json.dumps(review, ensure_ascii=False)
    if escape_hangul:
        # JSON 이스케이프가 되는 다른 기호는 원래 상태로 둔다.
        review_json = "".join(
            f"\\u{ord(char):04x}" if unicodedata.name(char, "").startswith("HANGUL") else char
            for char in review_json
        )
    if json.loads(review_json) != review:
        raise ValueError("JSON 문자열의 내용이 리뷰 원문과 다릅니다.")
    return INSTRUCTIONS + review_json


def ollama(endpoint: str, payload=None):
    request = Request(
        f"http://127.0.0.1:11434/api/{endpoint}",
        data=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=120) as response:
        return json.load(response)


def judge(prompt: str) -> dict[str, int]:
    output = ollama("generate", {
        "model": MODEL,
        "prompt": prompt,
        "stream": False,
        "format": SCHEMA,
        "options": OPTIONS,
    })
    prediction = json.loads(output["response"])
    label = prediction["label"]
    if not output["done"] or type(label) is not int or label not in (0, 1):
        raise ValueError(f"모델 판정이 0 또는 1로 완료되지 않았습니다: {prediction}")
    return {"label": label, "prompt_tokens": output["prompt_eval_count"]}


def evaluate() -> dict:
    ids = read_rows(IDS)
    labels = read_rows(LABELS)
    if len(ids) != 24 or ids.keys() != labels.keys():
        raise ValueError("판정표는 고정 표본 24건과 같은 리뷰 ID를 가져야 합니다.")

    reference = {}
    for review_id, row in labels.items():
        if row["delivery_complaint"] not in {"0", "1"}:
            raise ValueError(f"리뷰 {review_id}의 사람 판정에 0 또는 1이 필요합니다.")
        reference[review_id] = row["delivery_complaint"] == "1"

    models = ollama("tags")["models"]
    model = next((item for item in models if item["name"] == MODEL), None)
    if model is None:
        raise ValueError(f"Ollama에서 {MODEL} 모델을 찾을 수 없습니다.")
    version = ollama("version")["version"]

    pairs = []
    for index, review_id in enumerate(ids):
        review = labels[review_id]["review"]
        prompts = [make_prompt(review, escape_hangul=escape) for escape in (False, True)]
        if prompts[0] == prompts[1]:
            raise ValueError(f"리뷰 {review_id}에 이스케이프할 한글이 없습니다.")
        order = ("original", "escaped") if index % 2 == 0 else ("escaped", "original")
        by_name = dict(zip(("original", "escaped"), prompts, strict=True))
        predictions = {name: judge(by_name[name]) for name in order}
        pairs.append({
            "review_id": review_id,
            "human": int(reference[review_id]),
            "original": predictions["original"],
            "escaped": predictions["escaped"],
        })

    comparison = {}
    for name in ("original", "escaped"):
        positives = {row["review_id"] for row in pairs if row[name]["label"] == 1}
        comparison[name] = compare_flags(positives, reference)
    differences = [row["review_id"] for row in pairs if row["original"]["label"] != row["escaped"]["label"]]
    return {
        "sample_count": len(pairs),
        "human_positive_count": sum(reference.values()),
        "model": MODEL,
        "model_digest": model["digest"],
        "ollama_version": version,
        "options": OPTIONS,
        "label_sheet_sha256": hashlib.sha256(LABELS.read_bytes()).hexdigest(),
        "comparison": comparison,
        "different_prediction_ids": differences,
        "predictions": pairs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        results = evaluate()
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"한글 표기 비교를 실행하지 못했습니다. {error}\n")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
