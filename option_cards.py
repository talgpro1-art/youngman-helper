"""Reviewed gasoline options for the December 2026 Santa Fe price sheet."""
from __future__ import annotations

from dataclasses import dataclass
from html import escape


SANTA_FE = "더 뉴 싼타페"
POWERTRAIN = "가솔린 2.5 터보"
TRIMS = ("익스클루시브", "H-Pick")
PRICE_SHEET = "https://www.hyundai.com/contents/repn-car/catalog/the-new-santafe_price.pdf#page=2"


@dataclass(frozen=True)
class Selection:
    eligible: int
    selected: int

    @property
    def rate(self) -> float | None:
        if type(self.eligible) is not int or type(self.selected) is not int:
            return None
        if self.eligible <= 0 or not 0 <= self.selected <= self.eligible:
            return None
        return self.selected / self.eligible

    def label(self) -> str:
        if self.rate is None:
            return ""
        return f"최근 1년 출고 차량 {self.eligible:,}대 중 {self.selected:,}대 선택"


@dataclass(frozen=True)
class Price:
    trim: str
    amount: str
    condition: str
    breakdown: str = ""


@dataclass(frozen=True)
class Option:
    name: str
    symbol: str
    prices: tuple[Price, ...]
    explanation: str


# The December 18 price sheet lists standard equipment on p. 1 and packages
# on p. 2. The existing monthly sales row and its earlier documents are separate.
OPTIONS = (
    Option(
        "빌트인 캠 2 Plus", "videocam",
        (
            Price("익스클루시브", "총 145만 원", "단독 선택 불가 · 17인치 플레오스 필수",
                  "플레오스 75만 원 + 캠 70만 원"),
            Price("H-Pick", "70만 원", "17인치 플레오스 기본 장착 · 캠만 추가"),
        ),
        "주행 중은 물론 주차 중에도 녹화할 수 있어요.",
    ),
    Option(
        "HTRAC", "route",
        (Price("두 트림 공통", "250만 원", "사륜구동과 험로주행모드가 함께 적용됩니다."),),
        "눈길이나 험로에서 구동력을 조절해요.",
    ),
    Option(
        "6인승", "airline_seat_recline_normal",
        (Price("두 트림 공통", "104만 원", "2열 전동 독립시트와 3열 시트 구성입니다. 7인승과 중복 선택할 수 없습니다."),),
        "2열에 두 분이 따로 앉아 편하게 쉴 수 있어요.",
    ),
    Option(
        "7인승", "groups",
        (Price("두 트림 공통", "69만 원", "2열 3인 시트와 3열 시트 구성입니다. 6인승과 중복 선택할 수 없습니다."),),
        "2열 시트를 앞으로 밀어 3열에 탈 수 있어요.",
    ),
    Option(
        "듀얼 와이드 선루프", "wb_sunny",
        (
            Price("익스클루시브", "120만 원", "루프랙과 함께 선택"),
            Price("H-Pick", "110만 원", "루프랙 기본 장착 · 선루프만 추가"),
        ),
        "뒷좌석까지 햇빛이 들어와 더 환해져요.",
    ),
    Option(
        "헤드업 디스플레이", "speed",
        (
            Price("익스클루시브", "총 140만 원", "17인치 플레오스 필수",
                  "플레오스 75만 원 + HUD 65만 원"),
            Price("H-Pick", "기본 장착", "별도 추가금 없음"),
        ),
        "앞을 보면서 주행 정보를 확인할 수 있어요.",
    ),
)


def card_html(option: Option, approved_selection: Selection | None = None) -> str:
    # The renderer accepts only an already-approved aggregate for this option.
    count = approved_selection.label() if approved_selection else ""
    statistic = f'<div class="option-count">{count}</div>' if count else ""
    prices = "".join(
        f'<div class="trim-price"><div><span>{escape(p.trim)}</span>'
        f'<strong>{escape(p.amount)}</strong></div><p>{escape(p.condition)}'
        f'{"<br>" + escape(p.breakdown) if p.breakdown else ""}</p></div>'
        for p in option.prices
    )
    return (
        '<li class="consult-card">'
        '<div role="heading" aria-level="4" class="consult-title">'
        f'<span class="rank-icon" aria-hidden="true">{option.symbol}</span>{escape(option.name)}</div>'
        f'<div class="trim-prices">{prices}</div>'
        f'<p class="consult-tip">{escape(option.explanation)}</p>{statistic}</li>'
    )


def santa_fe_panel(track_id: str) -> str:
    # No CDP feed is configured. Unverified or missing counts have no UI.
    cards = "".join(card_html(item) for item in OPTIONS)
    return (
        '<div class="consult-head"><div>'
        f'<div role="heading" aria-level="3" class="consult-title">{SANTA_FE} 주요 옵션</div>'
        f'<div class="consult-spec">{POWERTRAIN} <span>·</span> {" · ".join(TRIMS)}</div></div>'
        '<div class="rail-controls">'
        f'<button type="button" data-move="-1" aria-label="이전 옵션" aria-controls="{track_id}" disabled>'
        '<span class="rank-icon" aria-hidden="true">chevron_left</span></button>'
        f'<button type="button" data-move="1" aria-label="다음 옵션" aria-controls="{track_id}">'
        '<span class="rank-icon" aria-hidden="true">chevron_right</span></button></div></div>'
        f'<ul id="{track_id}" class="consult-rail" tabindex="0" aria-label="주요 옵션 카드">{cards}</ul>'
        '<div class="consult-source">'
        f'<a href="{PRICE_SHEET}" target="_blank" rel="noopener noreferrer">'
        '현대자동차 공식 가격표 2쪽<span class="rank-icon" aria-hidden="true">open_in_new</span></a>'
        '<span>2026. 12. 18. 기준</span></div>'
    )
