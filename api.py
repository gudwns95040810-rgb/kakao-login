"""Local Kakao login and 'send to me' demo for Windows development."""

import json
import os
import secrets
from pathlib import Path
from urllib.parse import urlencode

import requests
from dotenv import load_dotenv
from flask import Flask, abort, redirect, render_template, request, session, url_for

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET") or secrets.token_hex(32)

REST_API_KEY = os.getenv("KAKAO_REST_API_KEY", "").strip()
CLIENT_SECRET = os.getenv("KAKAO_CLIENT_SECRET", "").strip()
REDIRECT_URI = os.getenv("KAKAO_REDIRECT_URI", "http://localhost:4000/redirect").strip()
AUTH_URL = "https://kauth.kakao.com/oauth/authorize"
TOKEN_URL = "https://kauth.kakao.com/oauth/token"
MESSAGE_URL = "https://kapi.kakao.com/v2/api/talk/memo/default/send"
SCRAP_MESSAGE_URL = "https://kapi.kakao.com/v2/api/talk/memo/scrap/send"
PROJECT_DIR = Path(__file__).resolve().parent
REPORT_FILE = PROJECT_DIR / "briefing.json"
TOKEN_FILE = PROJECT_DIR / "kakao_token.json"
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
OG_IMAGE_URL = os.getenv("BRIEFING_OG_IMAGE_URL", "").strip()

# Demo-only in-memory token store. Restarting this server requires Kakao login again.
TOKENS = {}


def current_token():
    sid = session.get("sid")
    return TOKENS.get(sid) if sid else None


def load_report():
    """Load the latest generated report without exposing local secrets."""
    if not REPORT_FILE.exists():
        return None
    try:
        return json.loads(REPORT_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


@app.get("/")
def home():
    return render_template(
        "index.html", logged_in=current_token() is not None, result=None,
        public_url=f"{PUBLIC_BASE_URL}/briefing" if PUBLIC_BASE_URL else None,
    )


@app.get("/briefing")
def briefing():
    report = load_report()
    title = (report or {}).get("title", "오늘의 뉴스·시장 브리핑")
    description = (report or {}).get(
        "description", "오늘의 주요 이슈와 한국·미국 시장 흐름을 정리한 브리핑입니다."
    )
    return render_template(
        "briefing.html", report=report, title=title, description=description,
        og_image_url=OG_IMAGE_URL,
    )


@app.get("/authorize")
def authorize():
    if not REST_API_KEY:
        abort(500, "KAKAO_REST_API_KEY를 .env 파일에 입력하세요.")
    state = secrets.token_urlsafe(24)
    session["oauth_state"] = state
    query = urlencode({
        "client_id": REST_API_KEY,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "state": state,
        "scope": "talk_message",
    })
    return redirect(f"{AUTH_URL}?{query}")


@app.get("/redirect")
def kakao_redirect():
    if request.args.get("error"):
        return f"카카오 로그인 오류: {request.args.get('error_description', request.args['error'])}", 400
    if request.args.get("state") != session.get("oauth_state"):
        abort(400, "로그인 확인값이 일치하지 않습니다. 다시 로그인하세요.")
    code = request.args.get("code")
    if not code:
        abort(400, "인가 코드가 전달되지 않았습니다.")

    data = {
        "grant_type": "authorization_code",
        "client_id": REST_API_KEY,
        "redirect_uri": REDIRECT_URI,
        "code": code,
    }
    if CLIENT_SECRET:
        data["client_secret"] = CLIENT_SECRET

    response = requests.post(TOKEN_URL, data=data, timeout=20)
    if not response.ok:
        return f"토큰 발급 실패 ({response.status_code}): {response.text}", response.status_code

    token_data = response.json()
    # Keep the initial refresh token locally so the user can add it to the
    # private GitHub Actions secret store. Never print the token in the page.
    TOKEN_FILE.write_text(json.dumps(token_data, ensure_ascii=False, indent=2), encoding="utf-8")
    sid = secrets.token_urlsafe(24)
    TOKENS[sid] = token_data
    session.clear()
    session["sid"] = sid
    return redirect(url_for("home"))


@app.post("/send")
def send_to_me():
    token_data = current_token()
    if not token_data:
        return redirect(url_for("authorize"))

    text = (request.form.get("text") or "카카오톡 메시지 연동 테스트입니다.").strip()[:1000]
    template = {
        "object_type": "text",
        "text": text,
        "link": {
            "web_url": "https://developers.kakao.com/",
            "mobile_web_url": "https://developers.kakao.com/",
        },
    }
    response = requests.post(
        MESSAGE_URL,
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
        data={"template_object": json.dumps(template, ensure_ascii=False)},
        timeout=20,
    )
    result = f"HTTP {response.status_code}: {response.text}"
    return render_template(
        "index.html", logged_in=True, result=result,
        public_url=f"{PUBLIC_BASE_URL}/briefing" if PUBLIC_BASE_URL else None,
    )


@app.post("/send-briefing-link")
def send_briefing_link():
    token_data = current_token()
    if not token_data:
        return redirect(url_for("authorize"))
    if not PUBLIC_BASE_URL or "localhost" in PUBLIC_BASE_URL or "127.0.0.1" in PUBLIC_BASE_URL:
        return render_template(
            "index.html", logged_in=True,
            result="공개 웹 주소가 아직 설정되지 않았습니다. 배포 후 PUBLIC_BASE_URL을 입력하세요.",
            public_url=None,
        )

    response = requests.post(
        SCRAP_MESSAGE_URL,
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
        data={"request_url": f"{PUBLIC_BASE_URL}/briefing"},
        timeout=20,
    )
    result = f"HTTP {response.status_code}: {response.text}"
    return render_template(
        "index.html", logged_in=True, result=result,
        public_url=f"{PUBLIC_BASE_URL}/briefing",
    )


@app.post("/logout")
def logout():
    sid = session.pop("sid", None)
    if sid:
        TOKENS.pop(sid, None)
    session.clear()
    return redirect(url_for("home"))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=4000, debug=False)
