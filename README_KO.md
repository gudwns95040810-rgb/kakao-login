# 매일 카카오톡 뉴스·시장 브리핑

매일 한국시간 오전 6시 30분에 공개 RSS 뉴스와 공개 시장 시세를 모아 정적 브리핑 페이지를 만들고, 페이지 링크를 카카오톡 '나에게 보내기'로 전송합니다. 사용자의 PC나 Flask 창은 켜둘 필요가 없습니다.

## 비용과 공개 범위

- GitHub 무료 계정의 **공개 저장소**와 GitHub Pages, 공개 저장소 GitHub Actions 표준 실행기를 사용합니다.
- 보고서와 코드가 공개됩니다. REST API 키, 클라이언트 시크릿, 리프레시 토큰은 GitHub Actions Secrets에만 넣습니다.
- 유료 AI API를 사용하지 않습니다. 기사 제목과 공개 RSS 요약을 정리하므로 AI가 맥락을 종합한 분석은 제공하지 않습니다.
- 뉴스 수집은 Google News RSS, 지수 시세는 Yahoo Finance 공개 차트 응답을 참고합니다. 제공처 변경·요청 제한으로 수집이 실패할 수 있고, 지수 값은 실시간 시세가 아닐 수 있습니다.
- 종목 후보는 등록해 둔 기업명이 오늘 기사 제목에 나타난 경우에만 표시합니다. 이는 매수 추천이나 종목 전수 탐색이 아닙니다.
- GitHub 예약 실행은 부하에 따라 늦어질 수 있습니다. 공개 저장소는 60일간 저장소 활동이 없으면 예약 실행이 자동 비활성화될 수 있으므로, 이 작업은 매일 보고서 JSON을 커밋합니다.

## 처음 한 번만 할 설정

### 1. 카카오 앱을 안전하게 정리

이전 화면 캡처에 클라이언트 시크릿이 노출된 적이 있으므로, 배포 전에 카카오디벨로퍼스에서 클라이언트 시크릿을 재발급하고 기존 값을 폐기하세요. 새 REST API 키를 발급받은 경우에는 그 값도 사용하면 됩니다. 채팅, 코드, 저장소에 키 값을 붙여 넣지 마세요.

카카오 메시지는 사용자가 로그인해 받은 권한으로 본인의 '나에게 보내기'에만 보냅니다. 앱의 카카오 로그인과 `talk_message` 동의항목을 켜 두어야 합니다.

### 2. PC에서 리프레시 토큰 파일 만들기

프로젝트 폴더에서 CMD를 열어 실행 중인 Flask 창이 있다면 `Ctrl+C`로 종료하고, 아래를 한 줄씩 입력합니다.

```cmd
.venv\Scripts\activate
python api.py
```

브라우저에서 `http://localhost:4000`을 열고 **카카오 로그인**을 한 번 완료합니다. 로그인 후 프로젝트 폴더에 `kakao_token.json`이 만들어집니다. 메모장으로 이 파일을 열어 `refresh_token`의 값만 복사합니다. 이 파일에는 접근 토큰도 있으므로 다른 곳에 공유하거나 업로드하지 않습니다. `.gitignore`에 제외 규칙이 들어 있습니다.

### 3. GitHub 공개 저장소 만들기

1. [GitHub](https://github.com/)에 무료 계정으로 로그인합니다.
2. 우측 상단 `+` → **New repository**를 선택합니다.
3. 저장소 이름을 예를 들어 `daily-news-briefing`으로 정하고, **Public**을 선택합니다. 빈 저장소로 만들고 README, .gitignore, 라이선스 자동 생성은 선택하지 않습니다.
4. 이 프로젝트 파일을 저장소에 업로드합니다. 업로드할 항목은 프로젝트 파일 전체이며, 아래 항목은 절대로 올리지 않습니다: `.env`, `.venv` 폴더, `kakao_token.json`, 로컬 `briefing.json`.
5. 업로드가 끝나면 저장소의 **Settings → Pages → Build and deployment → Source**에서 **GitHub Actions**를 선택합니다.

공개 저장소이므로 `api.py`, 뉴스 수집 코드, 생성된 브리핑 JSON과 웹 페이지는 다른 사람도 볼 수 있습니다. 개인 이름·전화번호·계정 정보는 보고서에 넣지 않습니다.

### 4. GitHub Actions 비밀 값 등록

저장소의 **Settings → Secrets and variables → Actions → New repository secret**에서 아래 네 항목을 각각 추가합니다.

| 이름 | 값 |
|---|---|
| `KAKAO_REST_API_KEY` | 카카오디벨로퍼스의 현재 REST API 키 |
| `KAKAO_CLIENT_SECRET` | 재발급 후 활성화한 클라이언트 시크릿 |
| `KAKAO_REFRESH_TOKEN` | `kakao_token.json` 안의 `refresh_token` 값만 |
| `GH_SECRETS_TOKEN` | 다음 단계에서 만든 GitHub fine-grained token |

GitHub는 secret 값을 등록 후 다시 보여주지 않습니다. 오타가 있으면 같은 이름의 secret을 다시 편집해 저장합니다.

### 5. 토큰 자동 갱신용 GitHub 토큰 만들기

카카오 리프레시 토큰은 만료가 가까워지면 갱신 응답에 새 리프레시 토큰이 포함될 수 있고, 새 토큰이 발급되면 기존 값은 더 이상 쓰면 안 됩니다. 이 프로젝트는 새 값을 GitHub secret에 자동 저장합니다.

1. GitHub 프로필 → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Resource owner를 본인 계정으로, Repository access를 이 브리핑 저장소 하나로 제한합니다.
3. Repository permissions에서 **Secrets: Read and write**만 허용합니다. 다른 저장소 권한은 주지 않습니다.
4. 토큰을 생성해 화면에서 한 번 복사하고, 바로 위 4번 방법으로 `GH_SECRETS_TOKEN` secret에 저장합니다.

이 권한은 해당 저장소의 Actions secrets를 수정할 수 있습니다. 토큰 만료 기간을 기록해 두고, 만료 전에 새 토큰을 만들어 secret을 교체해야 합니다. 토큰 문자열은 채팅에 보내지 않습니다.

### 6. GitHub Pages 도메인을 카카오에 등록

저장소 주소가 `https://github.com/내아이디/daily-news-briefing`이라면 페이지 주소는 `https://내아이디.github.io/daily-news-briefing/`입니다.

카카오디벨로퍼스 앱의 **제품 링크 관리 → 웹 도메인**에 `https://내아이디.github.io`를 등록합니다. 저장소 이름이나 끝의 `/`는 도메인 칸에 넣지 않습니다. 카카오가 스크랩 메시지를 보내려면 요청 URL 도메인이 앱 설정에 등록돼 있어야 합니다.

## 첫 실행 확인

1. 저장소의 **Actions** 탭에서 `Daily Kakao briefing` workflow를 엽니다.
2. **Run workflow**를 눌러 한 번 실행합니다. 첫 실행은 뉴스 수집과 Pages 최초 배포 때문에 시간이 더 걸릴 수 있습니다.
3. 실행 단계가 모두 초록색으로 끝나는지 확인합니다. `Publish the briefing page` 뒤에 `Send the page link to KakaoTalk` 단계가 성공해야 발송된 것입니다.
4. `https://내아이디.github.io/daily-news-briefing/`가 열리는지, 카카오톡 '나와의 채팅'에 링크 미리보기가 오는지 확인합니다.
5. 자동 예약은 매일 06:30 KST입니다. GitHub 부하에 따라 지연될 수 있습니다.

## 매일 만들어지는 내용

- 정치, 경제, 사회, 미국·세계, 주식·기업의 5개 분야별 최신 이슈를 기본 10건씩, 기사 수가 충분한 날에는 분야별 최대 15건까지 제공합니다. RSS에서 최근 기사가 적은 분야는 실제 수집된 건수만 표시합니다.
- 카카오톡에는 전체 브리핑 페이지 링크를 보내므로, 카카오톡 메시지 글자 제한과 무관하게 페이지에서 모든 기사 제목·요약·원문 링크를 볼 수 있습니다.
- 코스피·코스닥·S&P 500·나스닥의 최근 공개 종가 변화
- 오늘 기사 제목에 기업명이 나온 경우의 관찰 후보와 원문 링크
- 기사 제목·공개 요약·언론사·원문 링크

## 로컬 카카오 연동 테스트

기존 Flask 테스트 화면은 그대로 남아 있습니다. 로컬 로그인 시험용 `.env`는 PC 안에서만 보관합니다. 자동 브리핑을 위해 Flask 앱을 매일 실행할 필요는 없습니다.
