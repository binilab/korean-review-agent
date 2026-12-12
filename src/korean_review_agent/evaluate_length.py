"""이스케이프 입력에서 판정이 바뀐 이유가 프롬프트 길이 때문인지 확인한다.

한글 원문, 한글 이스케이프에 더해, 한글 원문 앞에 의미 없는 줄을 붙여
이스케이프 입력과 프롬프트 토큰 수를 맞춘 조건을 함께 판정한다.
"""

import argparse
import hashlib
import json
from urllib.request import Request, urlopen

from korean_review_agent.evaluate_delivery import compare_flags, read_rows
from korean_review_agent.evaluate_unicode import (
    IDS,
    LABELS,
    OPTIONS,
    SCHEMA,
    make_prompt,
)

CONDITIONS = ("original", "escaped", "padded")
PAD_LINE = "-" * 8
MAX_TOKEN_GAP = 3
# --no-think로 실행하면 False가 되어 생각 단계를 끈다. 기본값은 모델 설정을 그대로 쓴다.
THINK = None


def ollama(endpoint: str, payload=None):
    request = Request(
        f"http://127.0.0.1:11434/api/{endpoint}",
        data=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=300) as response:
        return json.load(response)


def padded_prompt(review: str, lines: int) -> str:
    """판정 지침과 리뷰는 그대로 두고 프롬프트 맨 앞에만 줄을 붙인다."""
    padding = "\n".join([PAD_LINE] * lines) + "\n\n" if lines else ""
    return padding + make_prompt(review, escape_hangul=False)


def generate(model: str, prompt: str, num_predict: int) -> dict:
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": SCHEMA,
        "options": {**OPTIONS, "num_predict": num_predict},
    }
    # 생각 단계를 먼저 출력하는 모델은 짧은 출력 한도 안에 판정이 나오지 않아 끈다.
    if THINK is not None:
        payload["think"] = THINK
    return ollama("generate", payload)


def count_tokens(model: str, prompt: str) -> int:
    return generate(model, prompt, 1)["prompt_eval_count"]


def match_length(model: str, review: str, target: int) -> tuple[str, int, int]:
    """이스케이프 입력과 토큰 수가 가장 가까운 패딩 줄 수를 찾는다."""
    base = count_tokens(model, padded_prompt(review, 0))
    probe = 8
    per_line = (count_tokens(model, padded_prompt(review, probe)) - base) / probe
    if per_line <= 0:
        raise ValueError("패딩 줄의 토큰 수를 계산하지 못했습니다.")
    lines = max(0, round((target - base) / per_line))
    best = None
    for _ in range(6):
        tokens = count_tokens(model, padded_prompt(review, lines))
        if best is None or abs(tokens - target) < abs(best[1] - target):
            best = (lines, tokens)
        if tokens == target:
            break
        lines = max(0, lines + (1 if tokens < target else -1))
    lines, tokens = best
    if abs(tokens - target) > MAX_TOKEN_GAP:
        raise ValueError(f"패딩 입력의 토큰 수({tokens})를 목표({target})에 맞추지 못했습니다.")
    return padded_prompt(review, lines), lines, tokens


def judge(model: str, prompt: str) -> dict[str, int]:
    output = generate(model, prompt, OPTIONS["num_predict"])
    if not output["response"].strip():
        raise ValueError("모델이 빈 응답을 돌려줬습니다. 생각 단계를 쓰는 모델이면 --no-think로 실행하세요.")
    label = json.loads(output["response"])["label"]
    if not output["done"] or type(label) is not int or label not in (0, 1):
        raise ValueError(f"모델 판정이 0 또는 1로 완료되지 않았습니다: {output['response']}")
    return {"label": label, "prompt_tokens": output["prompt_eval_count"]}


def evaluate(model_name: str) -> dict:
    ids = read_rows(IDS)
    labels = read_rows(LABELS)
    if len(ids) != 24 or ids.keys() != labels.keys():
        raise ValueError("판정표는 고정 표본 24건과 같은 리뷰 ID를 가져야 합니다.")
    reference = {review_id: row["delivery_complaint"] == "1" for review_id, row in labels.items()}

    model = next((item for item in ollama("tags")["models"] if item["name"] == model_name), None)
    if model is None:
        raise ValueError(f"Ollama에서 {model_name} 모델을 찾을 수 없습니다.")

    rows = []
    for index, review_id in enumerate(ids):
        review = labels[review_id]["review"]
        escaped_prompt = make_prompt(review, escape_hangul=True)
        target = count_tokens(model_name, escaped_prompt)
        padded, pad_lines, _ = match_length(model_name, review, target)
        prompts = {
            "original": make_prompt(review, escape_hangul=False),
            "escaped": escaped_prompt,
            "padded": padded,
        }
        # 리뷰마다 세 조건의 호출 순서를 돌려 순서 효과를 줄인다.
        order = CONDITIONS[index % 3:] + CONDITIONS[:index % 3]
        predictions = {name: judge(model_name, prompts[name]) for name in order}
        rows.append({
            "review_id": review_id,
            "human": int(reference[review_id]),
            "pad_lines": pad_lines,
            **{name: predictions[name] for name in CONDITIONS},
        })

    comparison = {
        name: compare_flags({row["review_id"] for row in rows if row[name]["label"] == 1}, reference)
        for name in CONDITIONS
    }
    return {
        "sample_count": len(rows),
        "human_positive_count": sum(reference.values()),
        "model": model_name,
        "model_digest": model["digest"],
        "ollama_version": ollama("version")["version"],
        "options": OPTIONS,
        "think": THINK,
        "pad_line": PAD_LINE,
        "label_sheet_sha256": hashlib.sha256(LABELS.read_bytes()).hexdigest(),
        "comparison": comparison,
        "predictions": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen2.5:3b")
    parser.add_argument("--no-think", action="store_true", help="생각 단계를 끄고 판정만 받는다")
    args = parser.parse_args()
    global THINK
    THINK = False if args.no_think else None
    try:
        results = evaluate(args.model)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"길이 비교를 실행하지 못했습니다. {error}\n")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
