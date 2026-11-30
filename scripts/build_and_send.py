"""Build a free RSS-based daily digest, publish its static page, send Kakao link."""

from __future__ import annotations

import base64
import argparse
import email.utils
import html
import json
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "site"
KST = timezone(timedelta(hours=9))
TIMEOUT = 25
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "DailyBriefing/1.0 (personal digest)"})

TARGET_PER_CATEGORY = 10
MAX_PER_CATEGORY = 15
FEEDS = [
    ("정치", ["한국 정치 뉴스", "국회 정당 여야 정치 뉴스", "한국 정부 대통령 정책 뉴스", "한국 지방정치 선거 정당 뉴스", "한국 외교 안보 국방 정책 뉴스"]),
    ("경제", ["한국 경제 뉴스", "한국 금리 물가 환율 금융 뉴스", "한국 부동산 건설 경제 뉴스", "한국 산업 수출 무역 공급망 뉴스", "한국 고용 소비 재정 경제정책 뉴스"]),
    ("사회", ["한국 사회 뉴스", "한국 사건 사고 안전 재난 뉴스", "한국 교육 학교 대학 뉴스", "한국 의료 보건 복지 뉴스", "한국 노동 주거 환경 사회문제 뉴스"]),
    ("미국·세계", ["국제 세계 뉴스", "미국 정치 경제 뉴스", "중국 일본 유럽 국제 뉴스", "국제 외교 안보 분쟁 뉴스", "세계 기후 에너지 과학 기술 뉴스"]),
    ("주식·기업", ["한국 증시 코스피 코스닥 주식 뉴스", "미국 증시 나스닥 뉴욕증시 주식 뉴스", "한국 기업 실적 공시 투자 뉴스", "미국 기업 실적 주가 뉴스", "반도체 AI 배터리 자동차 기업 뉴스"]),
]
COMPANIES = {
    "삼성전자": "005930.KS", "SK하이닉스": "000660.KS", "현대차": "005380.KS",
    "LG에너지솔루션": "373220.KS", "네이버": "035420.KS", "카카오": "035720.KS",
    "애플": "AAPL", "엔비디아": "NVDA", "마이크로소프트": "MSFT",
    "테슬라": "TSLA", "아마존": "AMZN", "구글": "GOOGL", "메타": "META",
}


def get_feed(category: str, query: str, window_start: datetime, window_end: datetime) -> list[dict]:
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": query, "hl": "ko", "gl": "KR", "ceid": "KR:ko"}
    )
    response = SESSION.get(url, timeout=TIMEOUT)
    response.raise_for_status()
    root = ET.fromstring(response.content)
    articles = []
    for node in root.findall("./channel/item"):
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        desc = node.findtext("description") or ""
        source = node.find("source")
        published = node.findtext("pubDate") or ""
        if not title or not link:
            continue
        try:
            published_at = email.utils.parsedate_to_datetime(published)
            if published_at.tzinfo is None:
                published_at = published_at.replace(tzinfo=timezone.utc)
            published_at = published_at.astimezone(KST)
        except (TypeError, ValueError, OverflowError):
            # Only include articles whose publication time can be verified.
            continue
        if not window_start <= published_at <= window_end:
            continue
        summary = re.sub(r"<[^>]+>", " ", desc)
        summary = html.unescape(re.sub(r"\s+", " ", summary)).strip()
        summary = re.sub(r"\s*<[^>]*$", "", summary)[:900]
        articles.append({
            "category": category, "title": html.unescape(title), "url": link,
            "summary": summary or "원문에서 세부 내용과 발표 시점을 확인하세요.",
            "source": html.unescape(source.text.strip()) if source is not None and source.text else "Google 뉴스",
            "published": published,
        })
    return articles


def collect_news(window_start: datetime, window_end: datetime) -> list[dict]:
    selected, seen_urls = [], set()
    selected_by_category = {category: [] for category, _ in FEEDS}
    all_titles = []

    def is_duplicate(title: str) -> bool:
        normalized = re.sub(r"[^가-힣a-z0-9]", "", title.lower())
        if not normalized:
            return True
        for previous in all_titles:
            previous_normalized = re.sub(r"[^가-힣a-z0-9]", "", previous.lower())
            if normalized == previous_normalized or (
                min(len(normalized), len(previous_normalized)) >= 12
                and (normalized in previous_normalized or previous_normalized in normalized)
            ):
                return True
        return False

    # Search several angles for every topic. Fill each section to ten stories
    # when recent coverage allows, and include up to fifteen for busy news days.
    for category, queries in FEEDS:
        for query in queries:
            if len(selected_by_category[category]) >= MAX_PER_CATEGORY:
                break
            try:
                articles = get_feed(category, query, window_start, window_end)
            except (requests.RequestException, ET.ParseError) as exc:
                print(f"RSS 수집 실패 ({category}): {type(exc).__name__}")
                continue
            for item in articles:
                if item["url"] in seen_urls or is_duplicate(item["title"]):
                    continue
                seen_urls.add(item["url"])
                all_titles.append(item["title"])
                selected_by_category[category].append(item)
                if len(selected_by_category[category]) >= MAX_PER_CATEGORY:
                    break
        selected.extend(selected_by_category[category])
        print(f"{category}: {len(selected_by_category[category])}건 수집")

    return selected


def market_snapshot() -> list[dict]:
    symbols = {"코스피": "%5EKS11", "코스닥": "%5EKQ11", "S&P 500": "%5EGSPC", "나스닥 종합": "%5EIXIC"}
    result = []
    for name, symbol in symbols.items():
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=5d&interval=1d"
            data = SESSION.get(url, timeout=TIMEOUT).json()["chart"]["result"][0]
            quote = data["indicators"]["quote"][0]["close"]
            closes = [value for value in quote if value is not None]
            if len(closes) >= 2:
                change = (closes[-1] / closes[-2] - 1) * 100
                result.append({"label": name, "value": f"최근 종가 {closes[-1]:,.2f} ({change:+.2f}%)"})
            elif closes:
                result.append({"label": name, "value": f"최근 종가 {closes[-1]:,.2f} (비교값 없음)"})
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
            print(f"시세 수집 실패 ({name}): {type(exc).__name__}")
            result.append({"label": name, "value": "시세를 가져오지 못했습니다. 원문 시세를 확인하세요."})
    return result


def watch_candidates(news: list[dict]) -> list[dict]:
    found = []
    titles = " ".join(item["title"] for item in news).lower()
    for company, symbol in COMPANIES.items():
        if company.lower() in titles or symbol.lower() in titles:
            found.append({"company": company, "symbol": symbol,
                          "reason": "오늘 수집된 기사 제목에 기업명이 포함됐습니다. 기사 내용과 실적·공시를 추가 확인하세요."})
    return found[:6]


def render(report: dict, public_url: str) -> None:
    sections = {}
    for item in report["news"]:
        sections.setdefault(item["category"], []).append(item)
    cards = []
    for category, items in sections.items():
        cards.append(f"<section><h2>{html.escape(category)} · {len(items)}건</h2>")
        for index, item in enumerate(items, start=1):
            cards.append(f"<article><h3>{index}. " + html.escape(item["title"]) + "</h3>")
            cards.append("<p>" + html.escape(item["summary"]) + "</p>")
            cards.append(f'<p class="source">출처: {html.escape(item["source"])} · <a href="{html.escape(item["url"], quote=True)}">원문 보기</a></p></article>')
        cards.append("</section>")
    markets = "".join(f"<li><b>{html.escape(x['label'])}</b>: {html.escape(x['value'])}</li>" for x in report["markets"])
    stocks = "".join(f"<li><b>{html.escape(x['company'])} ({html.escape(x['symbol'])})</b> — {html.escape(x['reason'])}</li>" for x in report["watch_candidates"])
    stock_section = f"<section><h2>관심 종목·지켜볼 기업</h2><ul>{stocks}</ul><p>기사 노출 기준의 관찰 후보이며 매수 추천이 아닙니다.</p></section>" if stocks else "<section><h2>관심 종목·지켜볼 기업</h2><p>오늘 기사에서 사전 등록 기업명이 확인되지 않았습니다. 기사 노출만으로 종목을 억지로 선정하지 않습니다.</p></section>"
    title = report["title"]
    desc = report["description"]
    page = f'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><meta name="description" content="{html.escape(desc, quote=True)}">
<meta property="og:type" content="website"><meta property="og:title" content="{html.escape(title, quote=True)}"><meta property="og:description" content="{html.escape(desc, quote=True)}"><meta property="og:site_name" content="오늘의 뉴스·시장 브리핑"><meta property="og:url" content="{html.escape(public_url, quote=True)}">
<style>body{{max-width:820px;margin:24px auto;padding:0 16px 60px;font:16px/1.7 system-ui,sans-serif;color:#202124}}header{{border-bottom:1px solid #ddd}}section{{margin:22px 0;padding:18px;border:1px solid #e5e5e5;border-radius:12px}}h1{{line-height:1.3}}h2{{font-size:1.2rem;margin-top:0}}h3{{font-size:1.05rem}}.meta,.source{{color:#666;font-size:.9rem}}a{{color:#1558b0}}</style></head><body>
<header><p class="meta">기사 기준: {html.escape(report['coverage_start'])} ~ {html.escape(report['coverage_end'])} KST · 한국·미국</p><h1>{html.escape(title)}</h1><p>{html.escape(desc)}</p></header>
<section><h2>시장 한눈에 보기</h2><ul>{markets}</ul><p class="meta">무료 공개 시세 제공처 기준 참고값이며, 장 마감 데이터는 최신 실시간 시세와 다를 수 있습니다.</p></section>
{''.join(cards)}{stock_section}<p class="meta">뉴스 원문 링크와 공개된 제목·요약을 바탕으로 만든 참고 자료입니다. 주식 관련 내용은 투자 권유가 아닙니다. 정확한 사실, 시각, 공시를 원문에서 확인하세요.</p></body></html>'''
    OUT.mkdir(exist_ok=True)
    (OUT / "index.html").write_text(page, encoding="utf-8")
    (OUT / "briefing.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def github_update_secret(name: str, value: str) -> None:
    from nacl.public import PublicKey, SealedBox

    repo = os.environ["GITHUB_REPOSITORY"]
    token = os.environ["GH_SECRETS_TOKEN"]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    base = f"https://api.github.com/repos/{repo}/actions/secrets"
    key_response = SESSION.get(base + "/public-key", headers=headers, timeout=TIMEOUT)
    key_response.raise_for_status()
    key = key_response.json()
    encrypted = SealedBox(PublicKey(base64.b64decode(key["key"]))).encrypt(value.encode("utf-8"))
    payload = {"encrypted_value": base64.b64encode(encrypted).decode("ascii"), "key_id": key["key_id"]}
    put = SESSION.put(f"{base}/{name}", headers=headers, json=payload, timeout=TIMEOUT)
    put.raise_for_status()


def send_kakao(report_url: str) -> None:
    rest_key = os.environ["KAKAO_REST_API_KEY"]
    client_secret = os.getenv("KAKAO_CLIENT_SECRET", "")
    refresh_token = os.environ["KAKAO_REFRESH_TOKEN"]
    token_data = {"grant_type": "refresh_token", "client_id": rest_key, "refresh_token": refresh_token}
    if client_secret:
        token_data["client_secret"] = client_secret
    response = SESSION.post("https://kauth.kakao.com/oauth/token", data=token_data, timeout=TIMEOUT)
    if not response.ok:
        # Kakao's response explains whether the refresh token, REST key, or
        # client secret was rejected. Print only the OAuth error fields; never
        # print request data, which contains credentials.
        try:
            error = response.json()
            safe_error = {key: error.get(key) for key in ("error", "error_description", "error_code") if error.get(key)}
        except ValueError:
            safe_error = {"error": "invalid_response", "error_description": "Kakao returned a non-JSON error response."}
        raise RuntimeError(f"Kakao token refresh failed (HTTP {response.status_code}): {json.dumps(safe_error, ensure_ascii=False)}")
    response.raise_for_status()
    tokens = response.json()
    if tokens.get("refresh_token"):
        github_update_secret("KAKAO_REFRESH_TOKEN", tokens["refresh_token"])
        print("Kakao refresh token was rotated and saved to repository secrets.")
    sent = SESSION.post("https://kapi.kakao.com/v2/api/talk/memo/scrap/send",
                        headers={"Authorization": f"Bearer {tokens['access_token']}"},
                        data={"request_url": report_url}, timeout=TIMEOUT)
    sent.raise_for_status()
    print("Kakao briefing link send completed.")


def build_report() -> tuple[dict, str]:
    now = datetime.now(KST)
    window_end = now.replace(hour=6, minute=30, second=0, microsecond=0)
    if now < window_end:
        window_end -= timedelta(days=1)
    window_start = window_end - timedelta(hours=24)
    news = collect_news(window_start, window_end)
    if len(news) < 3:
        raise RuntimeError(f"최신 뉴스가 3건 미만이라 발송을 중단합니다: {len(news)}건")
    category_counts = {category: sum(item["category"] == category for item in news) for category, _ in FEEDS}
    description = "전날 오전 6시 30분부터 오늘 오전 6시 30분까지 공개된 정치·경제·사회·미국·세계·주식·기업 이슈를 분야별 10건 이상, 기사 많은 날 최대 15건까지 정리합니다."
    short_sections = [f"{category} {count}건" for category, count in category_counts.items() if count < TARGET_PER_CATEGORY]
    if short_sections:
        description += " 오늘 수집량: " + " · ".join(short_sections) + " (최근 공개 기사 부족 시 줄어들 수 있음)."
    report = {
        "date": now.strftime("%Y년 %m월 %d일"),
        "coverage_start": window_start.strftime("%Y-%m-%d %H:%M"),
        "coverage_end": window_end.strftime("%Y-%m-%d %H:%M"),
        "title": f"오늘의 뉴스·시장 브리핑 | {now:%m월 %d일}",
        "description": description,
        "markets": market_snapshot(), "news": news,
        "category_counts": category_counts,
        "watch_candidates": watch_candidates(news),
    }
    public_url = os.environ["PUBLIC_URL"].rstrip("/")
    render(report, public_url)
    print(f"briefing generated: {now.isoformat()} | articles={len(news)}")
    return report, public_url


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--send-only", action="store_true")
    args = parser.parse_args()
    page_url = os.environ["PUBLIC_URL"].rstrip("/")
    if not args.send_only:
        build_report()
    if not args.build_only:
        send_kakao(page_url)
