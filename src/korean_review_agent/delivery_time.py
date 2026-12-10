"""리뷰에 적힌 안내 시간과 실제 소요 시간을 분으로 읽는다."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
import re


LONG_DELIVERY_MINUTES = 90
HOUR_WORDS = {
    word: hours
    for hours, word in enumerate(("한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉", "열"), start=1)
}


def _duration_pattern(prefix: str = "") -> str:
    hours = "|".join(HOUR_WORDS)
    return (
        rf"(?:(?P<{prefix}hours>[0-9]{{1,2}}|{hours})\s*시간"
        rf"(?:\s*(?:(?P<{prefix}half>반)|(?P<{prefix}minutes>[0-9]{{1,2}})\s*분))?"
        rf"|(?P<{prefix}minutes_only>[0-9]{{1,3}})\s*분)"
    )


def _minutes(match: re.Match[str], prefix: str = "") -> int:
    hours = match[f"{prefix}hours"] or "0"
    hour_count = int(hours) if hours.isdecimal() else HOUR_WORDS[hours]
    minutes = int(match[f"{prefix}minutes"] or match[f"{prefix}minutes_only"] or "0")
    return hour_count * 60 + minutes + (30 if match[f"{prefix}half"] else 0)


PAST_DURATION = r"걸렸(?!을|으면|다면|는지)\w*"
DELIVERY_DURATION = re.compile(
    r"(?:배달|배송)(?:이|은|는|도|에|까지)?\s*(?:오(?:는\s*데|기까지)\s*)?"
    r"(?:(?:무려|거의|약|총|대략|예상\s*보다|한(?=\s*[0-9]))\s*)?"
    rf"{_duration_pattern()}\s*(?:(?:이나|정도|넘게|이상|가량)\s*)?{PAST_DURATION}"
)

ETA_LABEL = (
    r"(?:배달|배송)?\s*(?:예상|안내(?:된)?)\s*"
    r"(?:(?:배달|배송|소요)\s*)?(?:시간\s*(?:이|은|으로)?\s*)?"
)
ETA_TRANSITION = (
    r"(?:이었는데|였는데|이랬는데|인데|"
    r"(?P<reported>이라더니|이라고\s*(?:했는데|안내했는데|뜨더니)|"
    r"(?:을|를)?\s*누르(?:시고|셨는데|고)))"
)
ACTUAL_LABEL = r"(?:(?:배달|배송)\s*(?:시간)?\s*(?:이|은|에|는)?|실제로?|항상|딱|결국|무려|약)"
ACTUAL_END = rf"(?:{PAST_DURATION}|걸립니다|걸려요|(?:만에|뒤에|후에)\s*(?:[왔왓]|옴|도착)\w*)"
ETA_AND_ACTUAL = re.compile(
    rf"(?P<label>{ETA_LABEL})?(?:(?:배달|배송)\s*(?:시간이?|은|이)?\s*)?"
    rf"(?<![0-9.]){_duration_pattern('expected_')}\s*"
    rf"{ETA_TRANSITION}\s*[,，]?\s*(?:{ACTUAL_LABEL}\s*){{0,4}}"
    rf"{_duration_pattern('actual_')}\s*(?:정도\s*)?(?:이|가)?\s*{ACTUAL_END}"
)
DELIVERY_OR_ARRIVAL = re.compile(r"배달(?!비)|배송|(?:만에|뒤에|후에)\s*(?:[왔왓]|옴|도착)")
UNRELATED_OR_RANGE = re.compile(
    r"(?:조리|요리|식사)(?:\s*(?:의|과정|(?:소요\s*)?시간)[은이을]?)?\s*$|[~～–-]\s*$"
)
REPORTED_DELAY = re.compile(
    r"(?:(?:(?:도착|배달|배송)\s*)?(?:예상|예정|안내)\s*시간|"
    r"(?:앱|요기요|배민)(?:에서|으로|로)\s*(?:나온|표시된)\s*시간|"
    rf"(?:배달|배송)[이은는도]?\s*(?:예상|예정|안내)(?:됐던|되었던|된)?\s*{_duration_pattern('reported_')})"
    rf"\s*보다\s*{_duration_pattern('late_')}\s*(?P<qualifier>넘게|이상|정도)?\s*"
    rf"(?:더\s*(?:{PAST_DURATION}|걸려(?:서|요))|늦(?:었(?!을|으면|다면|는지)\w*|어서|어요|습니다))"
    rf"(?:\s*총\s*{_duration_pattern('total_')}\s*(?:(?P<approx_total>정도)\s*)?{PAST_DURATION})?"
)


@dataclass(frozen=True)
class DeliveryTimeComparison:
    expected_minutes: int
    actual_minutes: int

    @property
    def late_minutes(self) -> int:
        return self.actual_minutes - self.expected_minutes


@dataclass(frozen=True)
class ReportedDelay:
    late_minutes: int
    qualifier: str
    expected_minutes: int | None = None
    actual_minutes: int | None = None
    actual_approximate: bool = False


def reported_delay(review: str) -> tuple[str, ReportedDelay] | None:
    for match in REPORTED_DELAY.finditer(review):
        if UNRELATED_OR_RANGE.search(review[max(0, match.start() - 24):match.start()]):
            continue
        late = _minutes(match, "late_")
        if late:
            expected = _minutes(match, "reported_") if match["reported_hours"] or match["reported_minutes_only"] else None
            actual = _minutes(match, "total_") if match["total_hours"] or match["total_minutes_only"] else None
            return match.group(), ReportedDelay(
                late, match["qualifier"] or "", expected, actual, bool(match["approx_total"]),
            )
    return None


def delivery_time_comparisons(review: str) -> Iterator[tuple[re.Match[str], DeliveryTimeComparison]]:
    for match in ETA_AND_ACTUAL.finditer(review):
        if UNRELATED_OR_RANGE.search(review[max(0, match.start() - 24):match.start()]):
            continue
        if not (match["label"] or (match["reported"] and DELIVERY_OR_ARRIVAL.search(match.group()))):
            continue
        yield match, DeliveryTimeComparison(_minutes(match, "expected_"), _minutes(match, "actual_"))


def long_delivery_evidence(review: str, *, compared: Sequence[re.Match[str]] = ()) -> str | None:
    for match in DELIVERY_DURATION.finditer(review):
        # 두 시간을 비교할 수 있는 문구는 안내 시간과의 차이로 판단한다.
        if any(paired.start() <= match.start() < paired.end() for paired in compared):
            continue
        if _minutes(match) >= LONG_DELIVERY_MINUTES:
            return match.group()
    return None
