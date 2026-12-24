from __future__ import annotations

import base64
import io
import hashlib
import json
import mimetypes
import re
from html import escape
from pathlib import Path

import pandas as pd
import requests
import streamlit as st
from PIL import Image

from pilot_displays import news_html
from option_cards import SANTA_FE, santa_fe_panel
from price_documents import audit_subject, price_documents
from eligibility import select_top50
from model_panels import QUOTE_STYLE, model_panel
from snapshot import read_edition
from vehicle_photos import verified_photo

ROOT = Path(__file__).resolve().parent
OPTION_MENTIONS = ROOT / "data" / "option_mentions.csv"
NOTIFICATIONS = ROOT / "data" / "notifications.json"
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
st.markdown(QUOTE_STYLE, unsafe_allow_html=True)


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


def display_rank_change(value: object) -> str:
    text = safe_str(value)
    return "-" if not text or text in {"-", "업데이트 필요"} else text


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
            if candidate.exists() and candidate.is_file() and not candidate.is_symlink():
                expected = safe_str(row.get("photo_digest"))
                if candidate.resolve().is_relative_to(ROOT.resolve()) and (not expected or hashlib.sha256(candidate.read_bytes()).hexdigest() == expected):
                    return candidate
    local = verified_photo(row)
    if local is not None:
        return local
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


def load_vehicles(edition):
    records=[]
    for entry in edition["records"]:
        v=entry["vehicle"]
        records.append(dict(v,vehicle_name=v["vehicle"],snapshot=entry,
                            has_price=bool(entry["prices"]),has_catalog=bool(entry["resources"]),
                            has_pdf=bool(entry["prices"] or entry["resources"])))
    return pd.DataFrame(select_top50(records))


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
    volume_pattern = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:만|천)?\s*대(?:\b|가|를|에|의|중|와|당|로|이|씩|는|인|나|다)")
    for col in ("summary", "source_title", "status", "vehicle", "brand", "model", "price_status", "launch_confidence"):
        if col in df:
            df[col] = df[col].map(lambda item: "출시 정보 확인" if isinstance(item, str) and volume_pattern.search(item) else item)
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
        "PRICE_REVIEWED": "차종·사양 확인",
        "CONFIGURATOR_ONLY": "현재 사양·추가금 미확인",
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


def unverified_urls(row):
    try:
        audit = json.loads((ROOT / "data/pilot_link_audit.json").read_text(encoding="utf-8"))["links"]
        prices, resources = price_documents(row)
        return [u for u, _ in prices + resources if audit.get(u.split("#")[0], {}).get("status") != 200]
    except (OSError, KeyError, ValueError):
        return []


def price_check_label(row) -> str:
    label = price_verification_label(row.get("verification_status"))
    if safe_str(row.get("download_status")) == "VERIFIED_PDF":
        label = "PDF 다운로드 기록 · " + label
    if unverified_urls(row):
        label += " · 일부 링크 자동 접속 제한(직접 확인)"
    return label


def price_audit_html(row: pd.Series, subject: str) -> str:
    status = safe_str(row.get("verification_status"))
    label = price_check_label(row)
    checked = safe_str(row.get("price_checked_at"))[:10]
    css = "error" if status.upper() in {"MISMATCH", "ERROR", "INVALID_PDF"} else "review" if status.upper() in {"CONFIGURATOR_ONLY", "BROWSER_REQUIRED", "TEXT_UNAVAILABLE", "ACCESS_RESTRICTED", "CHECK_UNAVAILABLE"} else ""
    suffix = f" · {checked}" if checked else ""
    return f'<div class="price-audit {css}">{html_text(subject)} 검수 · {html_text(label + suffix)}</div>'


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


def show_updates_preview(notifications: list[dict], newcars: pd.DataFrame) -> None:
    """Stable editorial previews of the same source-backed secondary content."""
    status_path = ROOT / "data" / "notification_refresh.json"
    try:
        refresh = json.loads(status_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        refresh = {}
    if refresh.get("checked_at") and refresh.get("status") != "success":
        st.caption("소식 갱신 실패 · 이전 소식 유지")
    upcoming, recent = filtered_newcars(newcars)
    launches = []
    for label, frame in [("출시 예정", upcoming), ("최근 출시", recent)]:
        for _, row in frame.iterrows():
            info = {key: safe_str(row.get(key)) for key in
                    ("vehicle", "launch_date", "summary", "source_url", "price_url", "catalog_url")}
            info.update(status=label, price=price_status_label(row.get("price_status")),
                        timing=dday_label(row.get("launch_dt")), freshness=roadmap_freshness(row))
            launches.append(info)
    st.markdown(news_html(notifications[:5], launches, refresh), unsafe_allow_html=True)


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
    segment = safe_str(row.get("segment"))
    specs = " · ".join(filter(None, [segment, safe_str(row.get("powertrain"))]))
    target = safe_str(row.get("target_tag"))
    pilot = row["has_santa_fe_options"]
    panel_id = f"rank-options-{rank}"
    prices, resources = price_documents(row)
    action_class = "vehicle-actions has-price-pair" if len(prices)>1 else "vehicle-actions"
    if len(prices)>2:
        action_class += " has-three"
    price = "".join(rank_link(url, label, "rank-price", name) for url,label in prices)
    if not price:
        price = '<span class="rank-price disabled">공식 PDF 확인 필요</span>'
    extra_links = [rank_link(url, label, "rank-extra", name) for url,label in resources]
    options = santa_fe_panel(panel_id + "-rail") if pilot else (
        f'<div class="consult-pending"><strong>{html_text(name)} 주요 옵션</strong>'
        '<span>이 차량의 옵션별 추가금과 선택 조건은 아직 확인 중입니다.</span></div>'
    )
    options = model_panel(row, panel_id + '-rail', options if pilot else '') or options
    note = safe_str(row.get("note"))
    note_html = f'<div class="card-note">비고: {html_text(note)}</div>' if note else ""
    subject = audit_subject(row, prices)
    audit_html = price_audit_html(row, subject)
    audit_label = subject + " 검수" if len(prices)>1 else "문서 검수"
    if safe_str(row.get("verification_status")) not in ("MATCHED", "OFFICIAL_PAGE", "PRICE_REVIEWED"):
        audit_label += " · " + price_check_label(row)
    elif "미검증" in audit_html:
        audit_label += " · 세대/연식 미검증"
    if target:
        note_html += f'<div class="card-note">상담 태그 · {html_text(target)}</div>'
    status_html = '<span class="status-badge">확인 필요</span>' if safe_str(row.get("active"), "Y").upper() == "N" else ""
    thumb_source = vehicle_image_source(row)
    thumb_html = vehicle_thumb_html(thumb_source, name)
    # This manufacturer photograph shows the X5 in a wide landscape.
    # Frame only this specific approved view closer in the small list cell.
    frame = " photo-landscape" if (isinstance(thumb_source, Path) and
        safe_str(row.get("image_url")).split("?")[0].endswith("/BMW-SEPTEMBER2026-OFFERS-X5-xDrive40i")) else ""
    context = '<span class="model-context">더 뉴 싼타페 · 가솔린</span>' if pilot else ""
    st.markdown(f"""
    <article class="vehicle-card" aria-label="{html_text(rank)}위 {html_text(name)}">
      <div class="vehicle-summary">
        <div class="vehicle-rank"><span class="rank-badge">{html_text(rank)}</span><span class="rank-change" aria-label="변동 {html_text(rank_change)}">{html_text(rank_change)}</span></div>
          <div class="vehicle-image{frame}">{thumb_html}</div>
        <div class="vehicle-info"><div class="vehicle-name">{html_text(name)}{status_html}</div><div class="vehicle-meta">{html_text(specs)}</div></div>
        <div class="vehicle-stats"><div class="vehicle-meta">{html_text(row.get('source_period'))}</div></div>
        <div class="{action_class}">{context}{price}<button type="button" class="option-trigger" aria-expanded="false" aria-controls="{panel_id}">
          <span class="show-label">주요 옵션 보기</span><span class="hide-label">주요 옵션 접기</span><span class="rank-icon" aria-hidden="true">expand_more</span>
        </button></div>
        <div class="vehicle-resources">{"".join(extra_links)}<details class="document-check"><summary>{html_text(audit_label)}</summary>{audit_html}{note_html}</details></div>
      </div>
      <section class="consult-panel" id="{panel_id}" aria-label="{html_text(name)} 주요 옵션" hidden>{options}</section>
    </article>
    """, unsafe_allow_html=True)


def rank_table(df: pd.DataFrame) -> pd.DataFrame:
    table = df[["rank", "rank_change", "vehicle_name", "source_period", "segment", "verification_status", "active"]].copy()
    table["rank_change"] = table["rank_change"].apply(display_rank_change)
    table["verification_status"] = df.apply(price_check_label, axis=1)
    table["active"] = table["active"].astype(str).str.upper().map(lambda value: "확인 필요" if value == "N" else "활성")
    table.columns = ["순위", "이전 대비", "차량", "기준월", "차급", "가격표 검수", "상태"]
    return table


def show_sales_period(df: pd.DataFrame) -> None:
    periods = sorted(df.get("source_period", pd.Series(dtype=str)).dropna().unique())
    st.caption("판매/등록 기준: " + " · ".join(periods) + " | 출처: 다나와자동차  \n순위 변동은 직전 반영 순위와 비교합니다. 가격과 견적 집계 기간은 차종별로 다릅니다.")
    if len({p.split()[-1] for p in periods}) > 1:
        st.caption("국산·수입 기준월이 다른 참고 순위입니다. 각 시장에서 확인 가능한 최신 공개 모델별 집계를 사용합니다.")


def show_rank_section(df: pd.DataFrame) -> None:
    st.markdown('<h2 class="mobile-section-title">국산·수입 통합 TOP50</h2>', unsafe_allow_html=True)
    show_sales_period(df)
    st.caption("버스와 버스·트럭 합산 항목을 제외하고 판매순으로 다시 매겼습니다.")
    filtered = filter_vehicles(df)
    st.caption(f"표시 차종 {len(filtered)}개")
    if filtered.empty:
        st.info("검색 결과가 없습니다. 차량명을 바꾸거나 차급 필터를 전체로 선택해 주세요.")
        return
    # 첫 화면에는 50개 카드를 한 번에 그리지 않고 10개만 먼저 보여줍니다.
    # 카드마다 이미지를 인라인으로 심다 보니 초기 HTML이 커져서 느려졌습니다.
    limit = int(st.session_state.get("rank_limit", 10))
    with st.container(key="sales_rows"):
        st.markdown('<div class="rank-list-head"><span>순위</span><span>차량</span><span>순위 기준월</span><span>가격표 · 주요 옵션</span></div>', unsafe_allow_html=True)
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
    st.caption("버스와 버스·트럭 합산 항목을 제외하고 판매순으로 다시 매겼습니다.")
    keyword = st.text_input("가격표 검색", placeholder="예: 쏘렌토, 그랜저, 카니발")
    filtered = df.copy()
    if keyword.strip():
        filtered = filtered[filtered["vehicle_name"].str.lower().str.contains(keyword.strip().lower(), na=False, regex=False)]
    if filtered.empty:
        st.info("검색 결과가 없습니다. 다른 차량명을 입력해 주세요.")
    for _, row in filtered.iterrows():
        with st.expander(f"{int(row['rank'])}위 · {row['vehicle_name']}"):
            st.write(f"**차급:** {safe_str(row.get('segment')) or '-'}  /  **영업 태그:** {safe_str(row.get('target_tag')) or '-'}")
            prices, resources = price_documents(row)
            if not prices:
                render_link_button("", "공식 가격표 보기", disabled_label="공식 PDF 확인 필요")
            for url, label in prices:
                render_link_button(url, label)
            for url, label in resources:
                render_link_button(url, label, secondary=True)
            if safe_str(row.get("note")):
                st.caption(f"비고: {safe_str(row.get('note'))}")
            checked = safe_str(row.get("price_checked_at"))[:10]
            st.caption(f"{audit_subject(row, prices)} 검수 · {price_check_label(row)}" + (f" · {checked}" if checked else ""))


def show_option_section(df: pd.DataFrame, options: pd.DataFrame, mentions: pd.DataFrame) -> None:
    st.markdown('<h2 class="mobile-section-title">차량별 관심 옵션·기능 설명</h2>', unsafe_allow_html=True)
    st.caption("차종별 상담 문장과 기능 설명을 확인하세요. 실제 적용 트림과 가격은 공식 가격표를 확인해 주세요.")
    top10 = df[df["rank"] <= 10].copy()
    scope = st.radio("옵션 표시 범위", ["TOP10", "전체 차량"], horizontal=True)
    choices = (top10 if scope == "TOP10" and not top10.empty else df)["vehicle_name"].tolist()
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
                mention_html = f'<div class="mention-brief"><strong>온라인 언급률(샘플) {html_text(mention.get("mention_rate"), "0")}%</strong><div>주요 키워드 · {html_text(keywords)}</div></div>'
        status_html = f'<div class="small-muted">{html_text(opt.get("data_status"))}</div>' if safe_str(opt.get("data_status")) else ""
        talk = sales_point if row["snapshot"].get("direct") else consultation_sentence(vehicle_name, option_name, sales_point)
        st.markdown(f'<div class="option-card"><div class="option-name">{html_text(option_name)}</div>{mention_html}<div class="option-label">쉬운 설명</div><div class="effect-body">{html_text(function)}</div><div class="option-label">고객에게 이렇게 설명</div><div class="talking-point">{html_text(talk)}</div>{status_html}</div>', unsafe_allow_html=True)
    st.info("옵션명·설명은 영업 상담 보조용 요약입니다. 실제 적용 트림, 옵션 구성, 가격은 반드시 공식 가격표를 확인하세요.")


def show_effect_section() -> None:
    st.markdown('<h2 class="mobile-section-title">업무효과</h2>', unsafe_allow_html=True)
    st.caption("영맨 헬퍼에서 공식 가격표와 견적 통계를 함께 확인할 수 있습니다.")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown('<div class="effect-card"><div class="effect-title">기존 업무 방식</div><ul class="effect-list"><li>차량 판매순위 확인</li><li>브랜드별 가격표 검색</li><li>옵션 설명 별도 확인</li><li>신차/가격 변경 이슈 개별 확인</li></ul></div>', unsafe_allow_html=True)
    with c2:
        st.markdown('<div class="effect-card"><div class="effect-title">영맨 헬퍼 적용 후</div><ul class="effect-list"><li>TOP50 순위와 공식 가격표를 한 화면에서 확인</li><li>차량별 옵션 설명을 상담 문장으로 확인</li><li>신차 출시·가격표 이슈를 상단에서 빠르게 확인</li><li>견적 선택률과 트림·사양 비중을 구분해 확인</li></ul></div>', unsafe_allow_html=True)
    for title, body in [
        ("영업 준비 시간 단축", "여러 사이트를 따로 열지 않고 순위, 가격표, 옵션 설명을 한 흐름에서 확인합니다."),
        ("가격표 확인 누락 감소", "공식 링크가 없는 차량은 '공식 PDF 확인 필요'로 분리해 확인 대상을 명확히 보여줍니다."),
        ("신차/가격 변경 이슈 빠른 공유", "신차, 가격표, 업무공지 알림을 상단 카드로 노출하고 운영 시 주기적 업데이트로 확장 가능합니다."),
        ("고객 상담 품질 표준화", "옵션 기능을 쉬운 설명과 상담 포인트로 나누어 신규 영업 담당자도 같은 기준으로 설명할 수 있습니다."),
        ("집계 기준", "가격표와 판매 순위는 공개 자료이며, 견적 선택률과 트림·사양 비중은 계약에 연결된 견적의 집계입니다."),
    ]:
        st.markdown(f'<div class="effect-card"><div class="effect-title">{html_text(title)}</div><div class="effect-body">{html_text(body)}</div></div>', unsafe_allow_html=True)
    st.markdown('<div class="demo-note">판매순위는 월간 검증 자료를 반영하고, 신차·가격표 소식은 기존 자동 갱신을 이용합니다.</div>', unsafe_allow_html=True)


def show_summary_metrics(df: pd.DataFrame) -> None:
    st.markdown('<h2 class="mobile-section-title">운영 데이터 요약</h2>', unsafe_allow_html=True)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("관리 차종", f"{len(df)}개")
    m2.metric("공식링크", f"{int(df['has_pdf'].sum()) if not df.empty else 0}개")
    m3.metric("활성", f"{int((df['active'].astype(str).str.upper() == 'Y').sum()) if not df.empty else 0}개")
    verified = df["verification_status"].astype(str).str.upper().isin({"MATCHED", "OFFICIAL_PAGE", "BROWSER_REQUIRED", "PRICE_REVIEWED"}).sum() if not df.empty else 0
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
    try:
        edition = read_edition(ROOT / "data" / "monthly.json")
        df = load_vehicles(edition)
        options = pd.DataFrame([s for entry in edition["records"] for s in entry["summary"]])
    except (OSError, ValueError, KeyError, TypeError):
        st.error("월간 자료 검증에 실패했습니다. 직전 검증본을 확인해 주세요.")
        return
    mentions = load_mentions(file_version(OPTION_MENTIONS))
    notifications = load_notifications(file_version(NOTIFICATIONS))
    newcars = load_newcar_roadmap()
    if df.empty:
        st.error("조회할 수 있는 차량이 없습니다.")
        return
    # Both the rank list and price tab must point to the same Santa Fe release.
    current_model = (df["brand"] == "현대") & (df["model"] == SANTA_FE)
    pilot = current_model if current_model.any() else (df["brand"] == "현대") & (df["model"] == "싼타페")
    df = df.assign(has_santa_fe_options=pilot)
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
