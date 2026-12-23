from __future__ import annotations

import base64
import io
import json
import mimetypes
from html import escape
from pathlib import Path
from textwrap import dedent

import pandas as pd
import requests
import streamlit as st
from PIL import Image

from option_cards import PRICE_SHEET, SANTA_FE, santa_fe_panel

ROOT = Path(__file__).resolve().parent
VEHICLE_MASTER = ROOT / "vehicle_master.csv"
OPTION_SUMMARY = ROOT / "data" / "option_summary.csv"
OPTION_MENTIONS = ROOT / "data" / "option_mentions.csv"
NOTIFICATIONS = ROOT / "data" / "notifications.json"
LINK_STATUS = ROOT / "data" / "link_status.csv"
NEWCAR_ROADMAP = ROOT / "data" / "newcar_roadmap.csv"
NEWCAR_ROADMAP_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vTTCzFCPz6nPFnu-oRoTjB16Ng7hhPAy811JU3DZcnSKglptFHHf3hLOVIXN4Y-yis7_RZhK52_Ys1m/pub?gid=1952505960&single=true&output=csv"
CAR_IMAGE_DIR = ROOT / "assets" / "cars"
HEADER_IMAGE = ROOT / "assets" / "header.png"
APP_ICON = ROOT / "assets" / "icon.png"
APPROVED_IMAGE_SOURCE_TYPES = {"official_newsroom", "official_site", "official_press_release", "trusted_auto_portal", "manual"}

st.set_page_config(
    page_title="영맨 헬퍼",
    page_icon=Image.open(APP_ICON) if APP_ICON.exists() else "🚗",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(f"<style>{(ROOT / 'assets' / 'night-garage.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def safe_str(value: object, default: str = "") -> str:
    if pd.isna(value):
        return default
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return default
    return text


def html_text(value: object, default: str = "") -> str:
    return escape(safe_str(value, default))


def file_version(path: Path) -> int:
    return path.stat().st_mtime_ns if path.exists() else 0


def display_units(value: object) -> str:
    text = safe_str(value)
    return "업데이트 예정" if not text or text == "업데이트 필요" else text


def display_rank_change(value: object) -> str:
    text = safe_str(value)
    return "-" if not text or text in {"-", "업데이트 필요"} else text


def is_pdf_url(url: str) -> bool:
    clean = safe_str(url).split("?", 1)[0].split("#", 1)[0].lower()
    return clean.endswith(".pdf")


def is_hybrid_price_url(url: str) -> bool:
    filename = safe_str(url).split("?", 1)[0].split("#", 1)[0].rsplit("/", 1)[-1].lower()
    tokens = filename.replace("-", "_").replace(".", "_").split("_")
    return "hybrid" in filename or "hev" in tokens or "phev" in tokens


def price_button_label(url: str, has_hybrid_pair: bool = False) -> str:
    lower = safe_str(url).lower()
    if "mercedes-benz.co.kr/passengercars/models/price-list" in lower or "hyundai.com/kr/ko/c/purchase-guid/catalog" in lower:
        return "공식 전체 가격표"
    if "genesis.com/kr/ko/support/download-center" in lower:
        return "공홈 가격표/카탈로그 보기"
    if not is_pdf_url(url):
        return "공홈 가격표 보기"
    if "price_pv5-cargo" in lower:
        return "공식 가격표(카고)"
    if "price_pv5-passenger" in lower:
        return "공식 가격표(패신저)"
    if is_hybrid_price_url(url):
        return "공식 가격표(하이브리드)"
    if has_hybrid_pair:
        return "공식 가격표(일반)"
    return "공식 가격표"


def price_links(row: pd.Series) -> list[tuple[str, str, bool]]:
    documents = []
    for key in ["price_url", "catalog_url"]:
        url = safe_str(row.get(key))
        if url.startswith("http") and url not in [item[1] for item in documents]:
            # The supplemental field can contain either a catalog or another price list.
            filename = url.split("?", 1)[0].rsplit("/", 1)[-1].lower()
            is_price = key == "price_url" or "price" in filename
            documents.append((key, url, is_price))
    has_hybrid_pair = any(is_price and is_hybrid_price_url(url) for _, url, is_price in documents) and sum(is_price for _, _, is_price in documents) > 1
    links = []
    for idx, (_, url, is_price) in enumerate(documents):
        label = price_button_label(url, has_hybrid_pair) if is_price else "공식 카탈로그" if is_pdf_url(url) else "공식 모델 안내"
        links.append((url, label, idx > 0))
    return links


def consultation_sentence(vehicle_name: str, option_name: str, sales_point: str) -> str:
    if sales_point:
        return f"{vehicle_name} 상담에서는 '{option_name}'을 {sales_point} 관점으로 설명하면 좋습니다."
    return f"{vehicle_name} 상담에서는 '{option_name}'을 고객이 바로 체감할 수 있는 편의·안전 포인트로 설명하면 좋습니다."


@st.cache_data(show_spinner=False)
def image_file_to_data_url(path: Path) -> str:
    # 히어로·썸네일 이미지를 base64로 바꾸는 작업을 매번 반복하지 않고
    # 파일이 바뀌지 않는 한 한 번만 수행합니다.
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def vehicle_image_source(row: pd.Series) -> str | Path | None:
    if safe_str(row.get("image_review_status")).lower() != "approved":
        return None
    if safe_str(row.get("image_source_type")).lower() not in APPROVED_IMAGE_SOURCE_TYPES:
        return None
    image_file = safe_str(row.get("image_file"))
    if image_file:
        for candidate in [ROOT / image_file, CAR_IMAGE_DIR / image_file, CAR_IMAGE_DIR / Path(image_file).name]:
            if candidate.exists() and candidate.is_file():
                return candidate
    image_url = safe_str(row.get("image_url"))
    return image_url if image_url.startswith("http") else None


def vehicle_thumb_html(source: str | Path | None, name: str) -> str:
    if isinstance(source, Path) and source.exists():
        src = image_file_to_data_url(source)
        return f'<img src="{src}" class="vehicle-thumb" alt="{html_text(name)}">'
    source_text = safe_str(source)
    if source_text.startswith("http"):
        return f'<img src="{escape(source_text)}" class="vehicle-thumb" alt="{html_text(name)}">'
    return '<div class="car-placeholder">이미지 확인중</div>'


def show_half_width_image(source: str | Path) -> None:
    _, center, _ = st.columns([1, 2, 1])
    with center:
        st.image(source, width="stretch")


@st.cache_data(show_spinner=False)
def load_vehicles(version: int, revision: str = "") -> pd.DataFrame:
    if not VEHICLE_MASTER.exists():
        return pd.DataFrame()
    df = pd.read_csv(VEHICLE_MASTER)
    df.columns = [c.replace("\ufeff", "").strip() for c in df.columns]
    defaults = {
        "rank": range(1, len(df) + 1), "rank_change": "-", "brand": "", "model": "", "vehicle": "",
        "units_sold": "업데이트 필요", "segment": "", "powertrain": "", "target_tag": "",
        "image_url": "", "image_file": "", "image_source_url": "", "image_source_type": "",
        "image_review_status": "", "price_url": "", "catalog_url": "", "active": "Y", "note": "", "source_period": "",
    }
    for col, default in defaults.items():
        if col not in df.columns:
            df[col] = list(default) if col == "rank" else default
    df["rank"] = pd.to_numeric(df["rank"], errors="coerce").fillna(999).astype(int)
    df["vehicle_name"] = df.apply(lambda r: safe_str(r.get("vehicle")) or f"{safe_str(r.get('brand'))} {safe_str(r.get('model'))}".strip(), axis=1)
    df["has_price"] = df["price_url"].fillna("").astype(str).str.startswith("http")
    df["has_catalog"] = df["catalog_url"].fillna("").astype(str).str.startswith("http")
    df["has_pdf"] = df["has_price"] | df["has_catalog"]
    return df.sort_values("rank").reset_index(drop=True)


@st.cache_data(show_spinner=False)
def load_options(version: int) -> pd.DataFrame:
    if not OPTION_SUMMARY.exists():
        return pd.DataFrame()
    df = pd.read_csv(OPTION_SUMMARY)
    df.columns = [c.replace("\ufeff", "").strip() for c in df.columns]
    return df


@st.cache_data(show_spinner=False)
def load_mentions(version: int) -> pd.DataFrame:
    if not OPTION_MENTIONS.exists():
        return pd.DataFrame()
    df = pd.read_csv(OPTION_MENTIONS)
    df.columns = [c.replace("\ufeff", "").strip() for c in df.columns]
    return df


@st.cache_data(show_spinner=False)
def load_notifications(version: int) -> list[dict]:
    if not NOTIFICATIONS.exists():
        return []
    try:
        data = json.loads(NOTIFICATIONS.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


@st.cache_data(show_spinner=False)
def load_price_checks(version: int) -> pd.DataFrame:
    columns = ["vehicle", "url", "verification_status", "verification_detail", "checked_at", "download_status"]
    if not LINK_STATUS.exists():
        return pd.DataFrame(columns=columns)
    df = pd.read_csv(LINK_STATUS, dtype=str).fillna("")
    df.columns = [c.replace("\ufeff", "").strip() for c in df.columns]
    for col in columns + ["doc_type", "status_code", "error"]:
        if col not in df.columns:
            df[col] = ""
    # Older snapshots called all access/network failures ERROR. Reclassify their
    # recorded evidence without claiming a fresh check or changing URLs.
    legacy = df["verification_status"].eq("ERROR")
    restricted = df["status_code"].isin(["401", "403", "429"])
    missing = df["status_code"].isin(["404", "410"])
    df.loc[legacy & restricted, "verification_status"] = "ACCESS_RESTRICTED"
    df.loc[legacy & ~restricted & ~missing, "verification_status"] = "CHECK_UNAVAILABLE"
    df = df[df["doc_type"].astype(str).eq("가격표")].copy()
    return df.sort_values("checked_at").drop_duplicates(["vehicle", "url"], keep="last")[columns]


@st.cache_data(show_spinner=False, ttl=3600)
def load_newcar_roadmap() -> pd.DataFrame:
    # 구글 시트는 첫 화면을 그리기 전에 받아오던 외부 요청이라,
    # 느릴 때 앱 전체가 멈춰 보였습니다. 5초 타임아웃을 두고,
    # 실패하면 로컬 파일로 바로 대체해 첫 화면을 막지 않습니다.
    # 캐시도 10분에서 1시간으로 늘려 외부 요청 횟수를 줄였습니다.
    df = None
    if NEWCAR_ROADMAP_URL:
        try:
            resp = requests.get(NEWCAR_ROADMAP_URL, timeout=5)
            resp.raise_for_status()
            df = pd.read_csv(io.StringIO(resp.content.decode("utf-8", errors="ignore")))
        except Exception:
            df = None
    if df is None:
        if not NEWCAR_ROADMAP.exists():
            return pd.DataFrame()
        df = pd.read_csv(NEWCAR_ROADMAP)
    df.columns = [c.replace("\ufeff", "").strip() for c in df.columns]
    launch_values = df["launch_date"] if "launch_date" in df.columns else pd.Series([None] * len(df))
    source_values = df["source_date"] if "source_date" in df.columns else pd.Series([None] * len(df))
    checked_values = df["last_checked"] if "last_checked" in df.columns else pd.Series([None] * len(df))
    df["launch_dt"] = pd.to_datetime(launch_values, errors="coerce")
    df["source_dt"] = pd.to_datetime(source_values, errors="coerce", utc=True).dt.tz_convert(None)
    df["checked_dt"] = pd.to_datetime(checked_values, errors="coerce")
    df["priority"] = pd.to_numeric(df.get("priority"), errors="coerce").fillna(99).astype(int)
    return df


def render_link_button(url: str, label: str, secondary: bool = False, disabled_label: str | None = None) -> None:
    url = safe_str(url)
    if url.startswith("http"):
        cls = "pdf-button secondary" if secondary else "pdf-button"
        st.markdown(f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer" class="{cls}">{html_text(label)}</a>', unsafe_allow_html=True)
    else:
        st.markdown(f'<div class="pdf-button disabled">{html_text(disabled_label or f"{label} 없음")}</div>', unsafe_allow_html=True)


def dday_label(value: object) -> str:
    launch_dt = pd.to_datetime(value, errors="coerce")
    if pd.isna(launch_dt):
        return "일정 확인"
    diff = (launch_dt.normalize() - pd.Timestamp.today().normalize()).days
    if diff > 0:
        return f"D-{diff}"
    if diff == 0:
        return "D-Day"
    return f"D+{abs(diff)}"


def confidence_label(value: object) -> str:
    return {"confirmed": "공식 확인", "likely": "출시 유력", "rumor": "검증 필요"}.get(safe_str(value).lower(), "확인중")


def price_status_label(value: object) -> str:
    return {"available": "가격표 있음", "pending": "가격표 대기", "none": "가격표 없음"}.get(safe_str(value).lower(), "가격표 확인중")


def price_verification_label(value: object) -> str:
    return {
        "MATCHED": "차종명 일치 · 세대/연식 미검증",
        "OFFICIAL_PAGE": "공식 페이지",
        "BROWSER_REQUIRED": "브라우저 확인",
        "TEXT_UNAVAILABLE": "내용 확인 필요",
        "MISMATCH": "차종 불일치 의심",
        "INVALID_PDF": "PDF 파일 확인 필요",
        "ERROR": "문서 없음 · 링크 확인 필요",
        "ACCESS_RESTRICTED": "자동 검사 접근 제한 · 직접 확인",
        "CHECK_UNAVAILABLE": "자동 검사 미완료 · 직접 확인",
    }.get(safe_str(value).upper(), "검수 대기")


def price_check_label(row) -> str:
    label = price_verification_label(row.get("verification_status"))
    if safe_str(row.get("download_status")) == "VERIFIED_PDF":
        return "PDF 다운로드 확인 · " + label
    return label


def price_audit_html(row: pd.Series) -> str:
    status = safe_str(row.get("verification_status"))
    label = price_check_label(row)
    checked = safe_str(row.get("price_checked_at"))[:10]
    css = "error" if status.upper() in {"MISMATCH", "ERROR", "INVALID_PDF"} else "review" if status.upper() in {"BROWSER_REQUIRED", "TEXT_UNAVAILABLE", "ACCESS_RESTRICTED", "CHECK_UNAVAILABLE"} else ""
    suffix = f" · {checked}" if checked else ""
    return f'<div class="price-audit {css}">가격표 검수: {html_text(label + suffix)}</div>'


def notification_meta(item: dict) -> str:
    date = safe_str(item.get("article_date")) or safe_str(item.get("date")) or safe_str(item.get("created_at")) or safe_str(item.get("published"))
    vehicle = safe_str(item.get("vehicle"))
    if not vehicle:
        vehicle = f"{safe_str(item.get('brand'))} {safe_str(item.get('model'))}".strip()
    source = safe_str(item.get("source"))
    date = f"기사일 {date}" if item.get("article_date") else date
    return " · ".join(part for part in [date, vehicle, source] if part)


def show_notifications(items: list[dict]) -> None:
    if not items:
        return
    cards = [f"""
    <div class="notice-zone">
      <div class="notice-head">
        <div class="notice-title">가격표·업무 알림</div>
        <div class="notice-count">{len(items[:5])}건</div>
      </div>
    """]
    for item in items[:5]:
        severity = safe_str(item.get("severity"), "info").lower()
        if severity not in {"info", "warning", "critical"}:
            severity = "info"
        title = html_text(item.get("title"), "알림")
        body = html_text(item.get("body"))
        meta = html_text(notification_meta(item))
        link = safe_str(item.get("link"))
        link_html = f'<a class="notice-link" href="{escape(link)}" target="_blank" rel="noopener noreferrer">자세히 보기</a>' if link.startswith("http") else ""
        body_html = f'<div class="notice-body">{body}</div>' if body else ""
        meta_html = f'<div class="notice-meta">{meta}</div>' if meta else ""
        cards.append(f"""
        <div class="notice-card {severity}">
          <div class="notice-card-title">{title}</div>
          {body_html}
          {meta_html}
          {link_html}
        </div>
        """)
    cards.append("</div>")
    st.markdown("\n".join(dedent(card).strip() for card in cards), unsafe_allow_html=True)


BLOCKED_NEWS_SOURCES = ("mshale", "naver blog", "네이버 블로그", "youtube", "유튜브", "gwaramedia", "바카라")


def roadmap_source_usable(value: object) -> bool:
    title = safe_str(value).lower()
    return bool(title) and not any(blocked in title for blocked in BLOCKED_NEWS_SOURCES)


def roadmap_freshness(row: pd.Series) -> str:
    source_dt = pd.to_datetime(row.get("source_dt"), errors="coerce")
    checked_dt = pd.to_datetime(row.get("checked_dt"), errors="coerce")
    parts = []
    if not pd.isna(source_dt):
        parts.append(f"기사 {source_dt:%Y-%m-%d}")
    if not pd.isna(checked_dt):
        parts.append(f"검증 {checked_dt:%Y-%m-%d}")
    return " · ".join(parts)


def filtered_newcars(newcars: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    if newcars.empty:
        return pd.DataFrame(), pd.DataFrame()

    work = newcars.copy()
    today = pd.Timestamp.today().normalize()
    statuses = work.get("status", pd.Series([""] * len(work))).astype(str).str.strip().str.lower()
    confidence = work.get("launch_confidence", pd.Series([""] * len(work))).astype(str).str.strip().str.lower()
    price_status = work.get("price_status", pd.Series([""] * len(work))).astype(str).str.strip().str.lower()
    launch_dt = work.get("launch_dt", pd.Series([pd.NaT] * len(work)))
    source_dt = work.get("source_dt", pd.Series([pd.NaT] * len(work)))
    trusted = work.get("source_title", pd.Series([""] * len(work))).map(roadmap_source_usable)
    validated = trusted & confidence.eq("confirmed") & price_status.isin(["available", "pending"])

    source_recent = source_dt.between(today - pd.Timedelta(days=14), today + pd.Timedelta(days=1))
    recent_window = launch_dt.between(today - pd.Timedelta(days=14), today)
    upcoming_window = launch_dt.between(today, today + pd.Timedelta(days=60))

    upcoming = work[(statuses == "upcoming") & validated & (upcoming_window | (launch_dt.isna() & source_recent))].copy()
    recent = work[(statuses == "recent") & validated & (recent_window | (launch_dt.isna() & source_recent))].copy()

    for data in (upcoming, recent):
        model = data.get("model", pd.Series([""] * len(data), index=data.index)).fillna("").astype(str)
        vehicle = data.get("vehicle", pd.Series([""] * len(data), index=data.index)).fillna("").astype(str)
        brand = data.get("brand", pd.Series([""] * len(data), index=data.index)).fillna("").astype(str)
        data["_vehicle_key"] = (brand + "|" + model.where(model.str.strip().ne(""), vehicle)).str.lower().str.replace(r"[^0-9a-z가-힣]+", "", regex=True)

    if not upcoming.empty:
        upcoming["_sort_launch"] = upcoming["launch_dt"].fillna(today + pd.Timedelta(days=61))
        upcoming = upcoming.sort_values(["_sort_launch", "source_dt", "checked_dt"], ascending=[True, False, False]).drop_duplicates("_vehicle_key").head(5)
    if not recent.empty:
        recent["_sort_recent"] = recent["launch_dt"].fillna(recent["source_dt"]).fillna(recent["checked_dt"])
        recent = recent.sort_values(["_sort_recent", "source_dt", "checked_dt"], ascending=[False, False, False]).drop_duplicates("_vehicle_key").head(5)

    return upcoming, recent


def show_newcar_premium_zone(newcars: pd.DataFrame) -> None:
    upcoming, recent = filtered_newcars(newcars)
    total = len(upcoming) + len(recent)
    parts = [f"""
    <div class="premium-zone"><div class="premium-head"><div>
    <div class="premium-title">신차 출시 로드맵</div>
    <div class="premium-sub">향후 60일 출시 예정 차량과 최근 2주 출시 차량의 가격표를 먼저 확인합니다.</div>
    </div><div class="premium-badge">{total}건</div></div>
    """]
    if total == 0:
        parts.append('<div class="roadmap-card"><div class="roadmap-car">업데이트 대기</div><div class="roadmap-summary">현재 D+60 출시 예정 또는 최근 2주 내 출시 차량 데이터가 없습니다.</div></div>')
    if not upcoming.empty:
        parts.append('<div class="roadmap-section-label">출시 예정 D+60</div>')
        for _, row in upcoming.iterrows():
            source_url = safe_str(row.get("source_url"))
            source_html = f'<div class="roadmap-summary"><a href="{escape(source_url)}" target="_blank" rel="noopener noreferrer">출처 확인</a></div>' if source_url.startswith("http") else ""
            launch_date = html_text(row.get("launch_date"))
            parts.append(f"""
            <div class="roadmap-card"><div class="roadmap-topline"><div>
            <div class="roadmap-car">{html_text(row.get('vehicle'), '신차')}</div>
            <div class="small-muted">{launch_date + ' 출시 예정' if launch_date else '출시 일정 확인중'}</div>
            </div><div class="roadmap-dday">{html_text(dday_label(row.get('launch_dt')))}</div></div>
            <div class="roadmap-summary">{html_text(row.get('summary'), '출시 일정 확인 필요')}</div>
            <div class="small-muted">출시 신뢰도: {html_text(confidence_label(row.get('launch_confidence')))} · 가격표: {html_text(price_status_label(row.get('price_status')))}</div><div class="small-muted">{html_text(roadmap_freshness(row))}</div>{source_html}</div>
            """)
    if not recent.empty:
        parts.append('<div class="roadmap-section-label">최근 출시 / 가격표</div>')
        for _, row in recent.iterrows():
            links_html = ""
            for url, label in [(safe_str(row.get("price_url")), "신차 가격표 바로보기"), (safe_str(row.get("catalog_url")), "신차 카탈로그 바로보기")]:
                if url.startswith("http"):
                    cls = "pdf-button secondary" if "카탈로그" in label else "pdf-button"
                    links_html += f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer" class="{cls}">{html_text(label)}</a>'
            launch_date = html_text(row.get("launch_date"))
            parts.append(f"""
            <div class="roadmap-card"><div class="roadmap-topline"><div>
            <div class="roadmap-car">{html_text(row.get('vehicle'), '신차')}</div>
            <div class="small-muted">{launch_date + ' 출시' if launch_date else '최근 출시/가격 공개'}</div>
            </div><div class="roadmap-dday">{html_text(dday_label(row.get('launch_dt')))}</div></div>
            <div class="roadmap-summary">{html_text(row.get('summary'), '최근 출시 차량입니다.')}</div>
            <div class="small-muted">출시 신뢰도: {html_text(confidence_label(row.get('launch_confidence')))} · 가격표: {html_text(price_status_label(row.get('price_status')))}</div><div class="small-muted">{html_text(roadmap_freshness(row))}</div>{links_html}</div>
            """)
    parts.append("</div>")
    st.markdown("\n".join(dedent(part).strip() for part in parts), unsafe_allow_html=True)


def show_updates_preview(notifications: list[dict], newcars: pd.DataFrame) -> None:
    """Stable editorial previews of the same source-backed secondary content."""
    status_path = ROOT / "data" / "notification_refresh.json"
    try:
        refresh = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        refresh = {}
    if refresh.get("checked_at") and refresh.get("status") != "success":
        st.caption("소식 갱신 실패 · 이전 소식 유지")
    visible_notifications = notifications[:5]
    price_updates = [item for item in visible_notifications if safe_str(item.get("source")) == "price_link_checker"]
    notice = next(iter(price_updates or visible_notifications), None)
    upcoming, recent = filtered_newcars(newcars)
    roadmap = pd.concat([upcoming, recent], ignore_index=True)
    if notice:
        notice_title = html_text(notice.get("title"), "알림")
        notice_date = safe_str(notice.get("article_date")) or safe_str(notice.get("date")) or safe_str(notice.get("created_at")) or safe_str(notice.get("published"))
        if notice.get("article_date"):
            notice_date = f"기사일 {notice_date}"
        notice_vehicle = safe_str(notice.get("vehicle")) or f"{safe_str(notice.get('brand'))} {safe_str(notice.get('model'))}".strip()
        notice_meta = html_text(" · ".join(value for value in [notice_date, notice_vehicle] if value))
    else:
        notice_title, notice_meta = "등록된 알림이 없습니다", "새로운 알림이 등록되면 표시합니다."
    notice_link = safe_str(notice.get("link")) if notice else ""
    notice_title = f'<a href="{escape(notice_link)}" target="_blank" rel="noopener noreferrer">{notice_title}</a>' if notice_link.startswith("http") else notice_title
    if not roadmap.empty:
        row = roadmap.iloc[0]
        roadmap_title = html_text(row.get("vehicle"), "신차")
        launch_date = safe_str(row.get("launch_date"))
        timing = f"{launch_date} · {dday_label(row.get('launch_dt'))}" if launch_date else "출시 일정 확인중"
        roadmap_meta = html_text(f"{timing} · {confidence_label(row.get('launch_confidence'))} · {price_status_label(row.get('price_status'))}")
    else:
        roadmap_title, roadmap_meta = "업데이트 대기", "현재 확인된 출시 예정·최근 출시 차량이 없습니다."
    st.markdown(f"""
    <section class="updates-preview" aria-label="가격표 알림과 신차 소식">
      <article class="update-preview" data-preview="notice">
        <div class="update-eyebrow">가격표·업무 알림 <span>{len(visible_notifications)}건</span></div>
        <div class="update-title">{notice_title}</div><div class="update-meta">{notice_meta}</div>
      </article>
      <article class="update-preview" data-preview="roadmap">
        <div class="update-eyebrow">신차 출시 로드맵 <span>{len(roadmap)}건</span></div>
        <div class="update-title">{roadmap_title}</div><div class="update-meta">{roadmap_meta}</div>
      </article>
    </section>
    """, unsafe_allow_html=True)
    with st.expander(f"소식 전체보기 · 알림 {len(visible_notifications)}건 / 로드맵 {len(roadmap)}건"):
        if refresh.get("checked_at"):
            state = "갱신 완료" if refresh.get("status") == "success" else "갱신 실패 · 이전 소식 유지"
            st.caption(f"소식 자동 확인: {refresh['checked_at']} · {state} (기사일과 다름)")
        else:
            st.caption("표시 날짜는 기사 발행일입니다. 소식 자동 확인 시각은 아직 기록되지 않았습니다.")
        show_notifications(notifications)
        show_newcar_premium_zone(newcars)


def filter_vehicles(df: pd.DataFrame) -> pd.DataFrame:
    with st.container(key="rank_filters"):
        search_col, segment_col = st.columns([3, 1])
    search = search_col.text_input("차량명 검색", placeholder="예: 싼타페, 쏘렌토")
    segments = ["전체"] + sorted([safe_str(v) for v in df.get("segment", pd.Series()).dropna().unique().tolist() if safe_str(v)])
    selected_segment = segment_col.selectbox("차급 필터", segments, index=0)
    filtered = df.copy()
    if search.strip():
        query = search.strip().lower()
        matches = filtered["vehicle_name"].str.lower().str.contains(query, na=False, regex=False)
        if query in (SANTA_FE, "현대 " + SANTA_FE):
            matches |= filtered["has_santa_fe_options"]
        filtered = filtered[matches]
    if selected_segment != "전체":
        filtered = filtered[filtered["segment"].astype(str) == selected_segment]
    return filtered.reset_index(drop=True)


def rank_link(url: str, label: str, style: str, context: str = "") -> str:
    accessible = f' aria-label="{escape(context)} {escape(label)} (새 탭)"' if context else ""
    return (
        f'<a class="{style}" href="{escape(url)}" target="_blank" rel="noopener noreferrer"{accessible}>'
        f'{escape(label)}<span class="rank-icon" aria-hidden="true">open_in_new</span></a>'
    )


def show_vehicle_card(row: pd.Series) -> None:
    name = safe_str(row.get("vehicle_name"))
    rank = safe_str(row.get("rank"))
    rank_change = display_rank_change(row.get("rank_change"))
    units = display_units(row.get("units_sold"))
    segment = safe_str(row.get("segment"))
    specs = " · ".join(filter(None, [segment, safe_str(row.get("powertrain"))]))
    target = safe_str(row.get("target_tag"))
    pilot = row["has_santa_fe_options"]
    panel_id = f"rank-options-{rank}"
    links = price_links(row)
    extra_links = []
    if pilot:
        price = rank_link(PRICE_SHEET, "가격표 보기", "rank-price", SANTA_FE + " 가솔린")
        extra_links = [
            rank_link(url, "기존 " + label.removeprefix("공식 "), "rank-extra", name)
            for url, label, _ in links if url.split("#")[0] != PRICE_SHEET.split("#")[0]
        ]
        options = santa_fe_panel(panel_id + "-rail")
    else:
        price = '<span class="rank-price disabled">공식 PDF 확인 필요</span>'
        if links and row["has_price"]:
            url, label, _ = links[0]
            price = rank_link(url, "가격표 보기" if label == "공식 가격표" else label, "rank-price", name)
        extra_links = [
            rank_link(url, label, "rank-extra", name)
            for url, label, secondary in links if secondary or not row["has_price"]
        ]
        options = (
            f'<div class="consult-pending"><strong>{html_text(name)} 주요 옵션</strong>'
            '<span>이 차량의 옵션별 추가금과 선택 조건은 아직 확인 중입니다.</span></div>'
        )
    note = safe_str(row.get("note"))
    note_html = f'<div class="card-note">비고: {html_text(note)}</div>' if note else ""
    audit_html = price_audit_html(row)
    audit_label = "기존 문서 검수" if pilot else "문서 검수"
    if safe_str(row.get("verification_status")) not in ("MATCHED", "OFFICIAL_PAGE"):
        audit_label = price_check_label(row)
    elif "미검증" in audit_html:
        audit_label = "세대/연식 미검증" if pilot else "문서 검수 · 세대/연식 미검증"
    if target:
        note_html += f'<div class="card-note">상담 태그 · {html_text(target)}</div>'
    status_html = '<span class="status-badge">확인 필요</span>' if safe_str(row.get("active"), "Y").upper() == "N" else ""
    thumb_html = vehicle_thumb_html(vehicle_image_source(row), name)
    context = '<span class="model-context">더 뉴 싼타페 · 가솔린</span>' if pilot else ""
    st.markdown(f"""
    <article class="vehicle-card" aria-label="{html_text(rank)}위 {html_text(name)}">
      <div class="vehicle-summary">
        <div class="vehicle-rank"><span class="rank-badge">{html_text(rank)}</span><span class="rank-change" aria-label="변동 {html_text(rank_change)}">{html_text(rank_change)}</span></div>
        <div class="vehicle-image">{thumb_html}</div>
        <div class="vehicle-info"><div class="vehicle-name">{html_text(name)}{status_html}</div><div class="vehicle-meta">{html_text(specs)}</div></div>
        <div class="vehicle-stats"><div class="vehicle-units">{html_text(units)}<span> 대</span></div><div class="vehicle-meta">{html_text(row.get('source_period'))}</div></div>
        <div class="vehicle-actions">{context}{price}<button type="button" class="option-trigger" aria-expanded="false" aria-controls="{panel_id}">
          <span class="show-label">주요 옵션 보기</span><span class="hide-label">주요 옵션 접기</span><span class="rank-icon" aria-hidden="true">expand_more</span>
        </button></div>
        <div class="vehicle-resources">{"".join(extra_links)}<details class="document-check"><summary>{html_text(audit_label)}</summary>{audit_html}{note_html}</details></div>
      </div>
      <section class="consult-panel" id="{panel_id}" aria-label="{html_text(name)} 주요 옵션" hidden>{options}</section>
    </article>
    """, unsafe_allow_html=True)


def rank_table(df: pd.DataFrame) -> pd.DataFrame:
    table = df[["rank", "rank_change", "vehicle_name", "source_period", "units_sold", "segment", "verification_status", "active"]].copy()
    table["rank_change"] = table["rank_change"].apply(display_rank_change)
    table["units_sold"] = table["units_sold"].apply(display_units)
    table["verification_status"] = df.apply(price_check_label, axis=1)
    table["active"] = table["active"].astype(str).str.upper().map(lambda value: "확인 필요" if value == "N" else "활성")
    table.columns = ["순위", "이전 대비", "차량", "기준월", "판매/등록대수", "차급", "가격표 검수", "상태"]
    return table


def show_sales_period(df: pd.DataFrame) -> None:
    periods = sorted(df.get("source_period", pd.Series(dtype=str)).dropna().unique())
    st.caption("판매/등록 기준: " + " · ".join(periods) + " | 출처: 다나와자동차  \n순위변동은 이전 앱 반영 순위 대비입니다. 가격표는 판매월과 별개로 확인된 최신 공식 자료를 연결합니다.")
    if len({p.split()[-1] for p in periods}) > 1:
        st.caption("국산·수입 기준월이 다른 참고 순위입니다. 각 시장에서 확인 가능한 최신 공개 모델별 집계를 사용합니다.")


def show_rank_section(df: pd.DataFrame) -> None:
    st.markdown('<h2 class="mobile-section-title">국산·수입 통합 TOP50</h2>', unsafe_allow_html=True)
    show_sales_period(df)
    # Keep the published name and units. If both versions enter the rankings,
    # only the new version should present this price sheet.
    current_model = (df["brand"] == "현대") & (df["model"] == SANTA_FE)
    pilot = current_model if current_model.any() else (df["brand"] == "현대") & (df["model"] == "싼타페")
    filtered = filter_vehicles(df.assign(has_santa_fe_options=pilot))
    st.caption(f"표시 차량: {len(filtered)}개")
    if filtered.empty:
        st.info("검색 결과가 없습니다. 차량명을 바꾸거나 차급 필터를 전체로 선택해 주세요.")
        return
    # 첫 화면에는 50개 카드를 한 번에 그리지 않고 10개만 먼저 보여줍니다.
    # 카드마다 이미지를 인라인으로 심다 보니 초기 HTML이 커져서 느려졌습니다.
    limit = int(st.session_state.get("rank_limit", 10))
    with st.container(key="sales_rows"):
        st.markdown('<div class="rank-list-head"><span>순위</span><span>차량</span><span>판매·등록 대수</span><span>가격표 · 주요 옵션</span></div>', unsafe_allow_html=True)
        for _, row in filtered.head(limit).iterrows():
            show_vehicle_card(row)
    # Only execute the checked-in controls. Vehicle and search data stay outside the script.
    controls = (ROOT / "assets" / "rank-options.js").read_text(encoding="utf-8")
    st.html(f"<script>{controls}</script>", unsafe_allow_javascript=True)
    if len(filtered) > limit:
        if st.button(f"더 보기 ({len(filtered) - limit}개 남음)"):
            st.session_state["rank_limit"] = limit + 10
            st.rerun()


def show_pdf_section(df: pd.DataFrame) -> None:
    st.markdown('<h2 class="mobile-section-title">공식 가격표·PDF 바로가기</h2>', unsafe_allow_html=True)
    show_sales_period(df)
    keyword = st.text_input("가격표 검색", placeholder="예: 쏘렌토, 그랜저, 카니발")
    filtered = df.copy()
    if keyword.strip():
        filtered = filtered[filtered["vehicle_name"].str.lower().str.contains(keyword.strip().lower(), na=False, regex=False)]
    if filtered.empty:
        st.info("검색 결과가 없습니다. 다른 차량명을 입력해 주세요.")
    for _, row in filtered.iterrows():
        with st.expander(f"{int(row['rank'])}위 · {row['vehicle_name']}"):
            st.write(f"**차급:** {safe_str(row.get('segment')) or '-'}  /  **영업 태그:** {safe_str(row.get('target_tag')) or '-'}")
            links = price_links(row)
            if links:
                for url, label, secondary in links:
                    render_link_button(url, label, secondary=secondary)
            else:
                render_link_button("", "공식 가격표 보기", disabled_label="공식 PDF 확인 필요")
            if safe_str(row.get("note")):
                st.caption(f"비고: {safe_str(row.get('note'))}")
            checked = safe_str(row.get("price_checked_at"))[:10]
            st.caption(f"가격표 검수: {price_check_label(row)}" + (f" · {checked}" if checked else ""))


def show_option_section(df: pd.DataFrame, options: pd.DataFrame, mentions: pd.DataFrame) -> None:
    st.markdown('<h2 class="mobile-section-title">차량별 관심 옵션·기능 설명</h2>', unsafe_allow_html=True)
    st.caption("TOP10 차량 중심으로 상담 문장을 먼저 보여줍니다. 운영 시 공식 가격표와 안내 문구를 주기적으로 업데이트할 수 있습니다.")
    top10 = df[df["rank"] <= 10].copy()
    scope = st.radio("옵션 표시 범위", ["TOP10 데모", "전체 차량"], horizontal=True)
    choices = (top10 if scope == "TOP10 데모" and not top10.empty else df)["vehicle_name"].tolist()
    selected = st.selectbox("차량 선택", choices)
    row = df[df["vehicle_name"] == selected].iloc[0]
    brand, model, vehicle_name = safe_str(row.get("brand")), safe_str(row.get("model")), safe_str(row.get("vehicle_name"))
    if brand == "현대" and model == "싼타페":
        st.caption("아래 설명은 기존 싼타페 기준입니다. 더 뉴 싼타페 가솔린은 TOP50의 ‘주요 옵션 보기’에서 확인하세요.")
    matched = options[(options["brand"].astype(str) == brand) & (options["model"].astype(str) == model)] if not options.empty else pd.DataFrame()
    if matched.empty:
        st.info("아직 옵션 설명 데이터가 없습니다.")
        return
    matched_mentions = mentions[(mentions["brand"].astype(str) == brand) & (mentions["model"].astype(str) == model)] if not mentions.empty else pd.DataFrame()
    for _, opt in matched.iterrows():
        option_name = safe_str(opt.get("option_name"), "관심 옵션")
        function = safe_str(opt.get("function"), "차량 이용 편의성과 안전성을 높이는 기능")
        sales_point = safe_str(opt.get("sales_point"))
        mention_html = '<div class="small-muted">온라인 언급률 데이터는 아직 준비되지 않았습니다.</div>'
        if not matched_mentions.empty:
            mention_rows = matched_mentions[matched_mentions["option_name"].astype(str) == option_name]
            if not mention_rows.empty:
                mention = mention_rows.iloc[0]
                keywords = safe_str(mention.get("keywords")).replace(";", " · ")
                mention_html = f'<div class="mention-brief"><strong>온라인 언급률 {html_text(mention.get("mention_rate"), "0")}%</strong><div>언급 수 {html_text(mention.get("mention_count"), "0")}/{html_text(mention.get("total_mentions"), "0")}</div><div>주요 키워드: {html_text(keywords)}</div></div>'
        status_html = f'<div class="small-muted">{html_text(opt.get("data_status"))}</div>' if safe_str(opt.get("data_status")) else ""
        st.markdown(f'<div class="option-card"><div class="option-name">{html_text(option_name)}</div>{mention_html}<div class="option-label">쉬운 설명</div><div class="effect-body">{html_text(function)}</div><div class="option-label">고객에게 이렇게 설명</div><div class="talking-point">{html_text(consultation_sentence(vehicle_name, option_name, sales_point))}</div>{status_html}</div>', unsafe_allow_html=True)
    st.info("옵션명·설명은 영업 상담 보조용 요약입니다. 실제 적용 트림, 옵션 구성, 가격은 반드시 공식 가격표를 확인하세요.")


def show_effect_section() -> None:
    st.markdown('<h2 class="mobile-section-title">업무효과</h2>', unsafe_allow_html=True)
    st.caption("영맨 헬퍼는 공개 자료 기반 정보를 한 화면에 모아 상담 준비 과정을 표준화합니다.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="effect-card"><div class="effect-title">기존 업무 방식</div><ul class="effect-list"><li>차량 판매순위 확인</li><li>브랜드별 가격표 검색</li><li>옵션 설명 별도 확인</li><li>신차/가격 변경 이슈 개별 확인</li></ul></div>', unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="effect-card"><div class="effect-title">영맨 헬퍼 적용 후</div><ul class="effect-list"><li>TOP50 순위와 공식 가격표를 한 화면에서 확인</li><li>차량별 옵션 설명을 상담 문장으로 확인</li><li>신차 출시·가격표 이슈를 상단에서 빠르게 확인</li><li>공식/공개 자료 기반으로 보안 부담 최소화</li></ul></div>', unsafe_allow_html=True)
    for title, body in [
        ("영업 준비 시간 단축", "여러 사이트를 따로 열지 않고 순위, 가격표, 옵션 설명을 한 흐름에서 확인합니다."),
        ("가격표 확인 누락 감소", "공식 링크가 없는 차량은 '공식 PDF 확인 필요'로 분리해 확인 대상을 명확히 보여줍니다."),
        ("신차/가격 변경 이슈 빠른 공유", "신차, 가격표, 업무공지 알림을 상단 카드로 노출하고 운영 시 주기적 업데이트로 확장 가능합니다."),
        ("고객 상담 품질 표준화", "옵션 기능을 쉬운 설명과 상담 포인트로 나누어 신규 영업 담당자도 같은 기준으로 설명할 수 있습니다."),
        ("보안 리스크 최소화", "고객 개인정보 없이 공식/공개(public) 정보만 사용하는 영업 보조 대시보드입니다."),
    ]:
        st.markdown(f'<div class="effect-card"><div class="effect-title">{html_text(title)}</div><div class="effect-body">{html_text(body)}</div></div>', unsafe_allow_html=True)
    st.markdown('<div class="demo-note">외부 자동 수집은 운영 단계에서 주기적 업데이트 기능으로 확장할 수 있습니다.</div>', unsafe_allow_html=True)


def show_summary_metrics(df: pd.DataFrame) -> None:
    st.markdown('<h2 class="mobile-section-title">운영 데이터 요약</h2>', unsafe_allow_html=True)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("관리 차종", f"{len(df)}개")
    m2.metric("공식링크", f"{int(df['has_pdf'].sum()) if not df.empty else 0}개")
    m3.metric("활성", f"{int((df['active'].astype(str).str.upper() == 'Y').sum()) if not df.empty else 0}개")
    verified = df["verification_status"].astype(str).str.upper().isin({"MATCHED", "OFFICIAL_PAGE", "BROWSER_REQUIRED"}).sum() if not df.empty else 0
    m4.metric("가격표 검수기록", f"{int(verified)}개")


def main() -> None:
    st.markdown(
        '<div class="garage-brand"><span class="brand-mark" aria-hidden="true">'
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" '
        'stroke-linecap="round" stroke-linejoin="round"><path d="M4 16v-3l2-5h12l2 5v3H4Z"/>'
        '<path d="M4 13h16M7 16v2m10-2v2M7 14.5h.5m9 0h.5"/></svg></span>'
        '<strong>영맨헬퍼</strong><small>차량 정보 대시보드</small></div>',
        unsafe_allow_html=True,
    )
    df = load_vehicles(file_version(VEHICLE_MASTER), "2026-10-02-price-image-audit")
    price_checks = load_price_checks(file_version(LINK_STATUS))
    if not price_checks.empty:
        price_checks = price_checks.rename(columns={"checked_at": "price_checked_at", "url": "price_url"})
        df = df.merge(price_checks, on=["vehicle", "price_url"], how="left", validate="many_to_one")
    for col in ["verification_status", "verification_detail", "price_checked_at"]:
        if col not in df.columns:
            df[col] = ""
    options = load_options(file_version(OPTION_SUMMARY))
    mentions = load_mentions(file_version(OPTION_MENTIONS))
    notifications = load_notifications(file_version(NOTIFICATIONS))
    newcars = load_newcar_roadmap()
    if df.empty:
        st.error("vehicle_master.csv 파일을 찾을 수 없거나 데이터가 비어 있습니다.")
        return
    tab1, tab2, tab3, tab4 = st.tabs(["TOP50", "가격표", "옵션", "업무효과"])
    with tab1:
        hero_path = ROOT / "assets" / "night-garage-hero.png"
        hero_image = f'<img src="{image_file_to_data_url(hero_path)}" alt="" aria-hidden="true">' if hero_path.exists() else ""
        st.markdown(f'<section class="garage-hero">{hero_image}<div class="garage-hero-copy"><h1>영맨헬퍼</h1><p>차량 판매순위부터 가격표까지 원클릭으로</p></div></section>', unsafe_allow_html=True)
        show_updates_preview(notifications, newcars)
        show_rank_section(df)
    with tab2:
        show_pdf_section(df)
    with tab3:
        show_option_section(df, options, mentions)
    with tab4:
        show_effect_section()
    st.divider()
    show_summary_metrics(df)



if __name__ == "__main__":
    main()

