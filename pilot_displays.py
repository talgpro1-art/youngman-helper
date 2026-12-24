"""Presentation for the TOP50 local pilot. All inputs are aggregate or public."""
from html import escape

from urllib.parse import urlsplit




def clean(value):
    return " ".join(str(value or "").split())


def e(value):
    return escape(clean(value), quote=True)


def symbol(name):
    return f'<span class="rank-icon" aria-hidden="true">{e(name)}</span>'


def link(url, caption, title=""):
    url = clean(url)
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname:
            return ""
    except ValueError:
        return ""
    return (f'<a href="{e(url)}" title="{e(title or caption)}" target="_blank" '
            f'rel="noopener noreferrer">{e(caption)}{symbol("open_in_new")}</a>')


# Only combine these known articles on the same event and publication date.
# Other notices, including price checker warnings, keep their full message.
BRIEFS = {
    "“결국 가격까지 공개됐다” 현대차 더 뉴 싼타페, 하이브리드 4,314만원부터 계약 개시 - Daum": ("하이브리드 4,314만 원부터 계약 시작", "다음"),
    "스웨디시 럭셔리' 볼보 신형 XC90 가격 공개, T8 울트라 1억 1620만원 - 다나와 자동차": ("T8 울트라 가격 1억 1,620만 원 공개", "다나와 자동차"),
    "신형 싼타페, 얼마나 비싸졌나...‘더 뉴 싼타페’ 가격 공개 - 교통뉴스": ("신형 싼타페 가격 공개", "교통뉴스"),
    "현대자동차, 더 뉴 싼타페 계약 개시 | 뉴스 | 현대자동차그룹 - Hyundai Motor Group": ("더 뉴 싼타페 계약 시작", "현대차그룹"),
    "제네시스 G80 하이브리드 출시... 가격 6880만 원 - https://www.mocar.kr/": ("6,880만 원에 출시", "모카"),
}


def _news_row(date, vehicle, message, links, detail="", severity=""):
    flag = '<span class="ym-urgent">긴급</span>' if severity == "critical" else ""
    return (f'<div class="ym-row"><time>{e(date)}</time><div class="ym-model">{flag}{e(vehicle)}</div>'
            f'<div class="ym-text">{e(message)}{detail}</div><div class="ym-links">{links}</div></div>')


def _band(icon, name, count, preview, rows, hint):
    return (f'<details class="ym-band"><summary><span class="ym-label">{symbol(icon)}{e(name)}'
            f'<span class="ym-num">{count}</span></span><span class="ym-preview">{e(preview)}</span>'
            f'<span class="ym-hint">{e(hint)}</span>{symbol("expand_more")}</summary>'
            f'<div class="ym-rows">{rows or "<div class=ym-empty>등록된 소식이 없습니다.</div>"}</div></details>')


def news_html(items, launches, refresh):
    groups = {}
    for i, item in enumerate(items):
        title = clean(item.get("title"))
        date = next((clean(item.get(k))[:10] for k in ("article_date", "date", "created_at", "published")
                     if clean(item.get(k))), "")
        model = clean(item.get("vehicle")) or clean(f'{item.get("brand", "")} {item.get("model", "")}') or "업무 알림"
        brief = BRIEFS.get(title) if item.get("source") == "newcar_watch_verified" else None
        key = (date, model, None if brief and model == "현대 더 뉴 싼타페" else i)
        headline, medium = brief or (title or "업무 알림", "원문")
        body = clean(item.get("body"))
        detail = f'<small>{e(body)}</small>' if not brief and body and body != title else ""
        group = groups.setdefault(key, [headline, [], detail, item.get("severity")])
        group[1].append(link(item.get("link"), medium, title))
    notices = "".join(_news_row(d, m, h, "".join(links), detail, severity)
                      for (d, m, _), (h, links, detail, severity) in groups.items())
    preview = next((f"{m}   ·   {h}" for (_, m, _), (h, *_) in groups.items()), "등록된 소식이 없습니다.")
    price_alert = next((x for x in items if x.get("source") == "price_link_checker"), None)
    if price_alert:
        preview = " · ".join(clean(price_alert.get(k)) for k in ("vehicle", "title")
                             if clean(price_alert.get(k))) or "가격표 확인 필요"
    checked = clean(refresh.get("checked_at"))
    if checked:
        notices += f'<div class="ym-check">자동 확인 {e(checked)}</div>'
    schedules, next_car = {}, ""
    for index, row in enumerate(launches):
        name = row["vehicle"] or "신차"
        when = row["launch_date"] or ("일정 미정" if row["status"] == "출시 예정" else "날짜 미확인")
        if not next_car:
            # Dates belong to individual sources and can differ within a vehicle group.
            next_car = f'{name} · {row["status"]}'
        badges = " · ".join(x for x in [when, row["timing"] if row["launch_date"] else "",
                                         row["price"], row["freshness"]] if x)
        links = "".join(link(row[k], text, f"{name} {when} {text}") for k, text in
                        (("price_url", "가격표"), ("catalog_url", "카탈로그"), ("source_url", "출처")))
        # Do not pick one launch date when articles about the same car disagree.
        group_key = (row["status"], name, None if row["vehicle"] else index)
        schedules.setdefault(group_key, []).append(
            f'<div class="ym-event"><div class="ym-text">{e(row["summary"])}<small>{e(badges)}</small></div>'
            f'<div class="ym-links">{links}</div></div>')
    calendar = [f'<div class="ym-row ym-schedule"><span>{e(status)}</span><div class="ym-model">{e(name)}</div>'
                f'<div class="ym-stories">{"".join(stories)}</div></div>'
                for (status, name, _), stories in schedules.items()]
    hint = f"차량 {len(groups)}종 · 기사 발행일 기준" if items and all(x.get("article_date") for x in items) and len(groups) == len({k[1] for k in groups}) else "알림 날짜 기준"
    return ('<section class="ym-news" aria-label="차량 소식">' +
            _band("newspaper", "가격·계약 소식" if all(x.get("title") in BRIEFS for x in items) else "가격표·업무 알림",
                  len(items), preview, notices, hint) +
            _band("calendar_month", "신차 출시 일정", len(calendar), next_car or "확인된 일정이 없습니다.",
                  "".join(calendar), "최근 2주 · 향후 60일") + '</section>')
