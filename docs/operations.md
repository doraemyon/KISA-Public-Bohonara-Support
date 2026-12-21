# 설치·운영 안내

[서비스 소개와 화면](../README.md)

새 계정에 처음 설치할 때는 [다른 팀을 위한 설치 안내](self-hosting.md)를 따라 진행합니다. 이 문서는 운영 중 사용하는 명령과 처리 정책을 함께 설명합니다.

## 주요 기능

- 반응형 가입 안내 페이지와 Telegram·Discord QR
- 관리자 개인 Telegram의 가입 승인·거절 버튼
- 시간당 신청·승인 대기·구독자 수 상한
- 일회용·다회용 만료 초대 링크도 보조 수단으로 유지
- `/start`, `/stop`, `/status`, `/help` 구독 명령
- 관리자 전용 `/applications`, `/approve`, `/reject`, `/reopen`, `/invite`, `/subscribers`, `/revoke`
- 구독자 수 상한 강제 적용(기본 50명)
- 한 번에 최대 20명씩 분할 발송
- 실패 지수 백오프 재시도
- 봇 차단·탈퇴 사용자의 구독 자동 정리
- KISA 기존 공지로 최초 상태를 만들고 과거 공지는 발송하지 않음
- Worker 주소에서 국문·영문 공지 열람, 복사, 다운로드

```text
GitHub Public 저장소 ──배포──> Cloudflare Worker
                                  ├─ 공개 가입 페이지 + Telegram·Discord QR
                                  ├─ Telegram·Discord 구독 신청과 관리자 승인
                                  ├─ KISA RSS 1분 확인
                                  └─ Cloudflare D1 (비공개 신청·구독 정보)
```

## 가입 신청과 접근 통제

Worker 첫 화면의 QR 또는 버튼으로 Telegram 봇을 열고 **시작**을 누릅니다. 봇의 개인 채팅에 `/알림신청 성명`을 입력합니다. 예를 들어 `/알림신청 이예원`처럼 보냅니다. 관리자가 성명과 Telegram 신청자를 확인해 승인하면 구독이 시작됩니다.

```text
[KISA 알림 봇 가입 신청]
표시 이름: ...
Telegram 사용자명: @...
성명: ...
Chat ID: ...

[승인] [거절]
```

- 가입 페이지에는 관리자 API나 신청자 목록이 없습니다.
- 승인 callback은 webhook secret과 `ADMIN_TELEGRAM_USER_ID`를 모두 확인합니다.
- 표시 이름, Telegram 사용자명, 신청 성명은 승인 또는 거절 시 D1 신청 기록에서 삭제합니다.
- 같은 chat ID는 한 번만 신청할 수 있습니다.
- 시간당 신규 신청은 기본 20건, 전체 승인 대기는 기본 100건입니다.
- 관리자 신청 알림은 분당 최대 5건으로 제한합니다.
- 성명 입력 안내는 같은 대화에 분당 한 번, 봇 전체에서 분당 최대 5회로 제한합니다. 신청 결과는 관리자 처리 후 전달됩니다.
- 기존 제한형 초대 링크도 관리자가 필요할 때 사용할 수 있습니다.
- 초대 코드 원문은 DB에 저장하지 않고 SHA-256 해시만 저장합니다.
- 사용 횟수는 1~20회, 유효기간은 1~30일로 제한합니다.
- 구독자 최대 인원은 배포 변수로 제한합니다.
- 관리자가 아닌 사용자는 초대 생성, 승인·거절, 신청자·구독자 조회와 강제 해제를 실행할 수 없습니다.

## 공지 열람

GitHub Actions의 Python 작업이 국문·영문 문서를 생성·검증하고 D1에 게시합니다. Worker는 D1에서 완성 문서를 읽어 `/notices/` 아래의 공개 주소로 제공합니다. 양쪽 문서가 준비되기 전에는 같은 주소에서 게시 상태를 자동으로 확인합니다.

## 화면 테마

헤더 오른쪽의 태양·달 버튼으로 라이트·다크 모드를 전환합니다. 기본값은 기기 테마와 관계없이 다크입니다. 선택은 현재 탭의 브라우저 `sessionStorage`에만 유지하며, 테마 때문에 서버·D1·쿠키를 사용하지 않습니다. 저장된 정보가 없는 새 세션은 다크로 시작합니다. 브라우저 저장소가 차단돼도 현재 페이지의 전환은 동작합니다.

## 비용과 한도

팀 단위 사용은 Cloudflare Workers와 D1 무료 범위에서 운영할 수 있습니다. 예약 실행 한 번에 공지 알림 20건과 관리자 신청 알림 5건 이하로 제한해 Telegram 대량 발송 제한과 Workers 외부 요청 제한 아래에 둡니다.

- [Cloudflare Workers Free 한도](https://developers.cloudflare.com/workers/platform/limits/)
- [Cloudflare D1 가격과 무료 한도](https://developers.cloudflare.com/d1/platform/pricing/)
- [Telegram Bot 발송 제한](https://core.telegram.org/bots/faq#broadcasting-to-users)

## 1. 새 Telegram 봇 만들기 — 사용자 작업 필요

1. Telegram에서 공식 `@BotFather`를 엽니다.
2. `/newbot`으로 이 프로젝트 전용 봇을 만듭니다.
3. 봇 사용자 이름과 HTTP API token을 복사합니다.
4. BotFather의 `/setjoingroups`에서 이 봇의 그룹 추가를 **Disable**로 설정합니다.
5. 새 봇에게 `/start`를 한 번 보냅니다.

Telegram 정책상 봇 생성과 token 발급은 BotFather에서 계정 소유자가 직접 해야 합니다. 봇 token은 Issue, 채팅, 코드에 올리지 마세요.

### Telegram 초기 설정 자동화

Webhook을 연결하기 전에 개인 PC PowerShell에서 실행합니다.

```powershell
$env:TELEGRAM_BOT_TOKEN = "BotFather_token"
npm ci
npm run setup:telegram
Remove-Item Env:TELEGRAM_BOT_TOKEN
```

스크립트가 bot token 검증, 봇 사용자 이름 조회, 명령어·설명 등록, 관리자 숫자 ID 확인과 webhook secret 생성을 처리합니다. 출력된 `BOT_USERNAME`, `ADMIN_TELEGRAM_USER_ID`, `TELEGRAM_WEBHOOK_SECRET`은 다음 설정에 사용합니다.

### Discord 알림 구독 연결

가입 페이지의 Discord QR을 스캔하거나 신청 링크를 엽니다. Discord에서 자신이 관리하는 텍스트 채널을 선택해 연결을 허용한 뒤, 사이트에서 성명을 제출하면 구독 신청이 접수됩니다. 관리자가 텔레그램의 비공개 관리자 채팅에서 신청을 승인하면 이후 새 KISA 공지를 해당 채널에 보냅니다. 구독자와 관리자는 각자 Discord 채널에서 활동합니다.

#### 운영자 설정

1. [Discord Developer Portal](https://discord.com/developers/applications)에서 앱을 만듭니다. **OAuth2 → Redirects**에 운영 Worker의 `/discord/callback` 주소를 정확히 추가합니다. 이 프로젝트의 운영 주소는 `https://notice.bohonara.workers.dev/discord/callback`입니다.
2. Worker의 **Settings → Variables and Secrets**에 아래 세 값을 **Secret**으로 저장합니다.

   | Secret | 값 |
   | --- | --- |
   | `DISCORD_CLIENT_ID` | Discord 앱의 Application ID |
   | `DISCORD_CLIENT_SECRET` | Discord 앱의 OAuth2 Client Secret |
   | `DISCORD_WEBHOOK_KEY` | 웹훅 자격 증명 암호화 키. 임의로 생성한 32바이트를 64자리 16진수로 입력 |

   로컬에서 암호화 키를 생성해 Worker에 직접 저장하려면 아래 명령을 실행합니다. 기존 연결을 보관하려면 최초 설정에서만 생성합니다.

   ```powershell
   node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('hex'))" | node node_modules/wrangler/bin/wrangler.js secret put DISCORD_WEBHOOK_KEY --config .wrangler/deploy.jsonc
   ```

3. QR로 신청하고 텔레그램 관리자 채팅의 **승인** 버튼을 누릅니다. `/discordapplications`로 대기 신청을 다시 열 수 있습니다. 연결을 해제할 때는 같은 채팅에서 `/discordrevoke 신청번호`를 실행합니다.

#### 구독자가 사용하는 방법

1. 본인이 웹훅을 관리할 수 있는 Discord 서버에 비공개 텍스트 채널을 마련합니다.
2. [가입 페이지](https://notice.bohonara.workers.dev/)의 **Discord에서 신청**을 누르거나 QR을 스캔합니다. Discord 화면에서 채널을 선택하고 연결을 허용한 뒤, 사이트에서 성명을 입력합니다.
3. 승인 후 새 공지가 선택한 채널에 게시되며 연결한 Discord 계정이 멘션됩니다. 휴대폰에서 알림을 받으려면 서버의 **모바일 푸시 알림**과 기기의 Discord 알림을 켜고, 서버와 채널의 음소거를 해제하세요. 구독을 취소하려면 Discord의 채널 웹훅을 삭제하세요.

Discord는 채널 연결 권한을 확인합니다. 신청자가 선택한 채널의 공개 범위는 신청자 본인이 확인해야 합니다. 신청자가 입력한 성명은 관리자 승인과 구독 관리에 사용합니다. 처리용 신청 기록에서는 삭제하지만, 관리 기록의 보관기간은 [개인정보 처리 안내](../PRIVACY.md)를 따릅니다. 공개 공지 목록과 국문·영문 문서는 누구나 열람할 수 있습니다.

Discord 앱에서 연결을 허용한 뒤 다른 브라우저가 열리면, 처음 QR을 열었던 브라우저로 돌아갑니다. 가입 페이지의 **Discord에서 신청**을 다시 누르면 성명 입력으로 넘어갑니다. 처음 시작한 브라우저를 다시 열 수 없으면 기본 브라우저에서 신청을 새로 시작합니다.

#### 반복 신청 제한

Discord 연결 시작과 성명 제출은 각각 접속 IP별로, Telegram의 `/start`와 `/알림신청`은 계정별로 Cloudflare 위치당 분당 6회를 기준으로 제한합니다. Discord는 1분 후에 다시 시도하라는 안내를 표시하고, Telegram은 제한된 명령에 답장하지 않습니다. `MAX_APPLICATIONS_PER_HOUR`와 `MAX_PENDING_APPLICATIONS`는 플랫폼별로 각각 적용됩니다.

## 2. Cloudflare D1 만들기

1. [Cloudflare Dashboard](https://dash.cloudflare.com/)에 무료 계정을 만듭니다.
2. **Storage & databases → D1 SQL database → Create database**로 이동합니다.
3. 데이터베이스 이름을 `kisa-public-bohonara-support`로 지정합니다.
4. 생성된 **Database ID**를 복사합니다.

D1 데이터는 GitHub에 공개되지 않습니다.

## 3. Cloudflare API token 만들기

Cloudflare **My Profile → API Tokens → Create Token**에서 이 계정에 한정된 배포용 token을 만듭니다.

필요한 권한:

- Account → Workers Scripts → Edit
- Account → D1 → Edit

Cloudflare Account ID도 Dashboard에서 확인합니다.

## 4. GitHub 설정

저장소 **Settings → Secrets and variables → Actions**에서 설정합니다.

### Repository secrets

| 이름 | 값 |
| --- | --- |
| `PUBLIC_BOT_CLOUDFLARE_API_TOKEN` | 앞 단계에서 발급한 공개 봇 배포용 Cloudflare API token |
| `PUBLIC_BOT_CLOUDFLARE_ACCOUNT_ID` | 공개 봇을 배포할 Cloudflare Account ID |

Telegram token은 GitHub에 등록하지 않습니다. 첫 배포 후 Cloudflare Worker Secret에 직접 등록합니다.

### Repository variables

| 이름 | 값 |
| --- | --- |
| `CLOUDFLARE_D1_DATABASE_ID` | D1 Database ID |
| `CLOUDFLARE_D1_DATABASE_NAME` | `kisa-public-bohonara-support` |
| `BOT_USERNAME` | `@`를 제외한 BotFather 봇 사용자 이름 |
| `PUBLIC_BASE_URL` | Telegram 버튼에 사용할 Worker의 공개 HTTPS 주소 |
| `MAX_SUBSCRIBERS` | 권장 `50` |
| `BROADCAST_BATCH_SIZE` | 권장 `20`, 최대 `20` |
| `MAX_PENDING_APPLICATIONS` | 권장 `100` |
| `MAX_APPLICATIONS_PER_HOUR` | 권장 `20` |
| `ADMIN_NOTIFICATION_BATCH_SIZE` | 권장 `5`, 최대 `5` |
| `CLOUDFLARE_DEPLOY_ENABLED` | 첫 배포를 시작할 때 `true` |
| `ENABLE_CRON` | 처음에는 반드시 `false` |

`CLOUDFLARE_DEPLOY_ENABLED`가 `true`가 되기 전에는 GitHub Actions가 테스트만 실행하고 Cloudflare에는 배포하지 않습니다.

## 5. 첫 배포

1. **Actions → Verify and deploy bot → Run workflow**를 실행합니다.
2. D1 migration과 Worker 배포가 성공했는지 확인합니다.
3. Cloudflare **Workers & Pages**에서 생성된 `notice` Worker를 엽니다.
4. `https://notice.<계정-서브도메인>.workers.dev/` 주소를 복사합니다. 이 주소가 가입 QR 페이지입니다.

첫 배포에서는 `ENABLE_CRON=false`이므로 아직 RSS 확인 작업이 실행되지 않습니다.

## 6. Worker Secrets 등록

Cloudflare Worker의 **Settings → Variables and Secrets → Add**에서 모두 **Secret** 유형으로 등록합니다.

| Secret | 값 |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | BotFather HTTP API token |
| `TELEGRAM_WEBHOOK_SECRET` | `setup:telegram`이 출력한 값 |
| `ADMIN_TELEGRAM_USER_ID` | `setup:telegram`이 출력한 관리자 숫자 ID |
| `NOTICE_WORKFLOW_TOKEN` | 새 RSS 공지를 발견하면 포맷터를 즉시 실행하는 GitHub PAT (선택 사항) |

이 값들은 Cloudflare에 암호화되어 저장되고 공개 GitHub 저장소에는 들어가지 않습니다.

## 7. Telegram Webhook 연결 자동화

개인 PC PowerShell에서 실행합니다. `WORKER_BASE_URL`에는 아래 예시의 `YOUR-SUBDOMAIN`을 실제 Cloudflare 계정 서브도메인으로 바꿔 넣습니다.

```powershell
$env:TELEGRAM_BOT_TOKEN = "BotFather_token"
$env:TELEGRAM_WEBHOOK_SECRET = "Cloudflare에_등록한_동일한_값"
$env:ADMIN_TELEGRAM_USER_ID = "관리자_숫자_ID"
$env:WORKER_BASE_URL = "https://notice.YOUR-SUBDOMAIN.workers.dev"
npm run setup:telegram
Remove-Item Env:TELEGRAM_BOT_TOKEN
Remove-Item Env:TELEGRAM_WEBHOOK_SECRET
Remove-Item Env:ADMIN_TELEGRAM_USER_ID
Remove-Item Env:WORKER_BASE_URL
```

이 실행이 Telegram의 `message`, `callback_query` webhook과 봇 명령·설명을 함께 설정합니다.

상태 확인:

```text
https://notice.YOUR-SUBDOMAIN.workers.dev/healthz
```

가입 페이지는 Worker 기본 주소입니다.

```text
https://notice.YOUR-SUBDOMAIN.workers.dev/
```

## 8. 1분 공지 확인 활성화

1. GitHub Repository variable `ENABLE_CRON`을 `true`로 변경합니다.
2. **Verify and deploy bot** workflow를 다시 실행합니다.
3. 첫 Cron 실행은 현재 RSS를 기준 상태로만 저장하며 기존 공지는 발송하지 않습니다. 이후 가입 신청 알림과 새 공지 확인이 매분 실행됩니다.

## 9. 가입 승인과 보조 초대 링크

신규 신청은 관리자 Telegram에 승인·거절 버튼으로 도착합니다. 버튼을 사용할 수 없을 때는 `/approve CHAT_ID` 또는 `/reject CHAT_ID`로 동일하게 처리할 수 있습니다.

신청 정보가 비어 있는 이전 신청은 Telegram에서 `/알림신청 성명`을 보내면 다시 접수됩니다.

거절한 사용자의 재신청을 허용하려면 다음 명령으로 거절 기록을 삭제합니다.

```text
/reopen CHAT_ID
```

승인 절차를 건너뛰는 제한형 링크가 필요할 때만 기존 초대 명령을 사용합니다.

관리자 계정으로 새 봇에게 보냅니다.

```text
/invite 1 7
```

한 번 사용할 수 있고 7일 뒤 만료되는 초대 링크가 생성됩니다. 여러 명이 함께 사용할 링크는 다음처럼 만들 수 있습니다.

```text
/invite 10 3
```

### 명령어

| 명령 | 권한 | 설명 |
| --- | --- | --- |
| `/start` | 신청자 | 가입 방법 안내 |
| `/알림신청 성명` | 신청자 | 본인의 성명으로 승인 신청 |
| `/start 초대코드` | 초대 사용자 | 관리자 생성 링크로 즉시 구독 |
| `/status` | 사용자 | 구독 상태 확인 |
| `/stop` | 사용자 | 구독 해제 및 구독 데이터 삭제 |
| `/applications` | 관리자 | 승인 대기 신청 수 확인 |
| `/approve CHAT_ID` | 관리자 | 가입 신청 승인 |
| `/reject CHAT_ID` | 관리자 | 가입 신청 거절 |
| `/reopen CHAT_ID` | 관리자 | 다시 신청할 수 있도록 기록 삭제 |
| `/invite [횟수] [일수]` | 관리자 | 초대 링크 생성 |
| `/subscribers` | 관리자 | 현재 구독자 수 확인 |
| `/revoke CHAT_ID` | 관리자 | 특정 구독 해제 |

## 로컬 검증

```powershell
npm ci
npm run check
```

## 보안 원칙

- 모든 Secret은 GitHub 또는 Cloudflare의 Secret 저장소에만 입력합니다.
- 구독자 목록을 저장소, 로그, Artifact에 출력하지 않습니다.
- 성명·플랫폼 프로필은 비공개 구독 관리 기록에 보관하며, 구독 종료 후 30일이 지나면 삭제합니다.
- 공개 가입 페이지에는 관리자 기능이나 D1 접근 경로를 두지 않습니다.
- 초대 링크는 필요한 사람에게만 전달하고 넉넉한 다회용 링크를 만들지 않습니다.
- `MAX_SUBSCRIBERS`와 `BROADCAST_BATCH_SIZE`를 불필요하게 높이지 않습니다.

취약점 제보 방법은 [SECURITY.md](../SECURITY.md), 저장 데이터 범위는 [PRIVACY.md](../PRIVACY.md)를 참고하세요.

## 국문·영문 공지 게시

공지 목록, 국문·영문 페이지와 텍스트 다운로드는 기존 주소에서 Worker가 D1 데이터를 읽어 제공합니다.
`site/notices/`는 검증을 마친 문서와 재게시용 스냅숏을 보관합니다. Python 포맷터가 기존 번역 경로와 검증 규칙을 적용하고, 국문·영문 HTML과 다운로드 파일을 한 번에 D1에 저장합니다. 게시가 끝날 때까지 기존 Telegram 링크에는 준비 화면이 표시됩니다.

- **새 공지 감지 즉시 시작:** 이 저장소에만 접근 가능한 GitHub fine-grained PAT에 **Actions: Read and write**를 부여하고 Worker Secret `NOTICE_WORKFLOW_TOKEN`에 등록합니다. 토큰이 없거나 호출이 실패하면 5분 간격으로 예약된 RSS 확인이 이어받습니다. GitHub 예약 실행은 지연될 수 있습니다.
- **번역 설정:** 공개 봇 저장소의 Actions Secrets에 기존 Gemini 키를 `PUBLIC_NOTICE_GEMINI_API_KEY`로 등록합니다. 모델을 지정했다면 Actions Variable `PUBLIC_NOTICE_GEMINI_MODEL`에도 같은 모델명을 넣습니다. Workers AI를 사용 중이면 기존 계정 ID와 API 토큰을 각각 `PUBLIC_NOTICE_TRANSLATION_ACCOUNT_ID`와 `PUBLIC_NOTICE_TRANSLATION_API_TOKEN`으로 등록합니다. MyMemory 연락 이메일은 `PUBLIC_NOTICE_MYMEMORY_CONTACT_EMAIL`을 사용합니다.
- **문서 게시 인증:** `Publish KISA notices to D1` 워크플로는 GitHub Actions의 단기 OIDC 토큰을 사용합니다. D1 게시를 위한 장기 Cloudflare 토큰을 추가로 저장할 필요가 없습니다. Worker 변수 `NOTICE_WORKFLOW_REPOSITORY`는 게시를 허용할 GitHub 저장소 이름입니다. CI용 Wrangler 설정을 만들 때 `github.repository`로 지정합니다.
- **복구:** 30분마다 KISA 게시판의 최근 14일을 대조합니다. 매일 02시 17분(KST) 예약은 보관 공지를 확인하며 최근 3개월의 누락 공지도 복구 대상에 넣습니다. 수동 전체 실행은 최근 3개월 내의 새 누락 공지를 찾습니다. 번역 실패는 큐에 남겨 해당 공지의 다음 확인 작업에서 재시도합니다. D1에 덜 올라간 문서는 다음 게시 실행에서 다시 게시합니다.

`python -m unittest discover -s tests`로 번역 및 서식 검사를, `npm run check`로 Worker 검사를 실행합니다.


## 공지 보관기간

공개 국문·영문 문서는 발행일 기준 12개월을 초과하면 만료됩니다. 기준일과 같은 날짜의 문서는 유지하며, 윤년 2월 29일의 전년도 기준일은 2월 28일로 계산합니다. 날짜가 없거나 잘못된 문서는 임의로 삭제하지 않습니다.

기존 자동 게시 작업이 한국 시간 날짜별로 D1 정리를 한 번 수행합니다. 실패하면 다음 게시 실행에서 재시도하며, 정리가 끝난 후에만 완료 날짜를 저장합니다. 저장소에서는 만료된 국문·영문 HTML/TXT를 정리하고 최소 메타데이터를 남깁니다. 게시기는 만료 문서를 업로드·목록에서 제외합니다. D1의 만료 기록·본문 삭제·목록 변경은 하나의 트랜잭션으로 처리합니다. GitHub의 이전 커밋 기록은 삭제하지 않습니다.

알림 중복 방지를 위한 공지번호와 발송 기록은 이 정리 대상에 포함하지 않습니다. 만료된 HTML/TXT 링크와 상태 확인 주소는 HTTP 410을 반환하며 KISA 원문을 안내합니다. 만료 기록은 오래된 게시 작업의 문서 복원을 차단합니다.



## 원문 삭제·재등록 동기화

화면의 공지 번호는 KISA 게시판의 현재 순번이며 고정 식별자가 아닙니다. 저장·발송 중복 판단에는 원문 URL의 `nttId`를 사용합니다. KISA가 공지를 내리거나 재등록하면 순번이 재사용될 수 있습니다.

5분 RSS 확인 시 첫 목록 페이지도 대조하며, 페이지가 다음 장으로 이어질 수 있는 가장 오래된 게시일은 삭제 판단에서 제외합니다. 30분 점검은 최근 14일을, 매일 전체 점검은 현재 보관 중인 가장 오래된 문서까지 대조합니다. 페이지 연속성·중복 ID·중복 순번 검증이 실패하면 삭제하지 않습니다. 정상적으로 읽고 검증한 완전한 날짜 범위의 목록에서 한 번 빠진 공지는 같은 실행에서 즉시 제외합니다. 삭제 판정을 위해 본문 URL 재조회나 다음 실행을 기다리지 않습니다. 목록의 타임아웃·429·403·5xx·형식 오류·페이지 불연속이 발생하면 그 목록 자체를 삭제 근거로 사용하지 않습니다. 같은 번호의 재게시 및 내용 변경 검증은 삭제 판정과 별도로 원문 본문을 새로 받아 수행하며, 검증 실패 시 재게시 문서의 공개를 보류합니다.

번호의 소유 ID, 제목, 게시일이 바뀌거나 삭제됐던 ID가 돌아오면 원문을 새로 받아 HTML의 실제 ID·제목·게시일과 본문 SHA-256을 검증합니다. 이전에 검증한 ID라도 재등장한 경우는 다시 검증합니다. 본문이 달라지거나 검증이 끝나지 않은 재게시 문서는 목록과 기존 본문에서 잠시 제외하고 준비 중 화면을 제공합니다. 국문·영문 및 TXT가 모두 완성된 뒤 원자적으로 교체하며, 오래된 배포 작업이 이전 번역을 복원할 수 없습니다. 확인된 삭제·갱신 대기는 번역 작업에 앞서 D1에 반영하고, 변경이 없으면 이 추가 게시 단계는 생략합니다.

제목만 같은 공지는 합치지 않습니다. 제목과 본문 전체를 공백 정규화한 SHA-256이 일치하고 현재 원문 목록에 있는 경우에만 대체 문서를 연결합니다. 내려간 공지는 목록·국문·영문 HTML/TXT에서 제외하고 D1에서도 본문을 삭제합니다. 원문 이탈 기록과 새 목록은 한 트랜잭션으로 반영하며 이전 작업이 문서를 복원하지 못하도록 합니다. 이미 발송된 알림과 중복 방지 기록은 삭제하지 않으며, 아직 발송되지 않은 이탈 공지는 전송을 중단합니다.

원문이 다시 목록에 나타나면 최신 검증 시각을 기록하고 번역·게시 복구 대상으로 돌립니다. 같은 ID의 제목 변경은 새 문서를 생성하도록 표시합니다. KISA 게시일과 RSS 날짜가 다르면 화면의 날짜는 공식 목록의 게시일을 우선합니다.

### 본문 수정 감지와 변경 확인 이력

공지번호·제목·게시일이 그대로인 경우에도 원문을 다시 읽어 SHA-256을 비교합니다. 최근 14일 공지는 마지막 확인 후 30분이 지나면 일반 예약 실행에서 최대 20건까지 재확인합니다. 발행 후 14일이 지난 공지는 매일 02시 17분(KST) 예약에서 원문과 복구 대기 건을 따로 확인합니다. 같은 날 이미 확인한 원문은 건너뜁니다. 조회 시간 한도에 도달하면 마지막 확인이 오래된 공지를 다음 일일 작업에서 우선합니다. GitHub 예약 지연이나 KISA 조회 실패가 있으면 반영은 늦어질 수 있습니다.

현재 저장된 국문 TXT에서 제목·본문을 직접 읽어, 확인된 KISA 원문과 비교합니다. 자동 생성한 요약과 영문 번역은 원문 수정 판정에 포함하지 않습니다. 실제 본문이 다르면 기존 공지번호의 문서를 갱신 대기 상태로 두고, 검증된 국문·영문 HTML·TXT를 함께 다시 게시합니다. 일시적인 조회 오류만으로 변경·삭제를 확정하지 않습니다. 빈 줄·들여쓰기 등 의미 없는 공백 차이는 정규화합니다. 첨부파일명 목록만 바뀐 경우는 첨부 안내만 갱신하며 본문 수정 이력·노란색 표시·재알림을 만들지 않습니다. 같은 이름으로 교체된 첨부파일의 바이너리 내용까지 비교하지는 않습니다.

변경 확인 이력은 공지 페이지의 제일 하단에 국문·영문으로 표시합니다. 시각은 한국 시간(KST)이며, **서비스가 원문 변경을 확인한 시각**입니다. KISA가 실제로 편집한 정확한 시각을 뜻하지 않습니다. 이 기능을 적용하기 전의 수정 이력은 소급해 추정하지 않습니다. 같은 변경의 번역 재시도로 이력이 중복 추가되지 않으며, 이력은 전체 내용 복사·TXT 본문에는 포함하지 않습니다.

각 문서는 **현재 원문을 처음 대조할 때 알림 없이 기준선을 만듭니다.** 기존 저장본과 차이가 있어도 이 첫 차이는 과거 변경일 수 있으므로 문서·이력만 갱신하고 재알림을 보내지 않습니다. 기준선을 만든 뒤 다시 확인한 원문이 달라졌을 때부터 재알림 대상입니다. 저장소를 다른 팀으로 복제하면 해당 저장소에서 새 기준선을 만듭니다.

발송 정책 전환 전에 대기 중이던 수정 알림은 제외하고, 그 이전 시각의 수정 요청과 기준선 증명이 없는 옛 게시 요청도 D1에서 차단합니다. 정확한 KISA 편집 시각을 알 수 없으므로, 첫 원문 비교 전에 발생한 변경은 문서와 이력에만 반영합니다. 최초 기준선 확인은 각 공지의 확인 일정에 맞춰 수행합니다.

목록의 **연한 노란색 원형 표시**는 현재 저장된 국문 본문과 마지막으로 정상 확인한 KISA 원문이 달라 갱신을 기다리는 상태입니다. 확인된 본문 갱신 대기는 목록에 남기되, 문서 링크에서는 국문·영문이 완성될 때까지 준비 중 화면을 제공합니다. 반영이 끝나 두 본문이 같아지면 점을 지웁니다. 과거 수정 이력이나 읽음 상태를 뜻하지 않으며, 실제 수정 이력과 이전 저장본은 공지 하단에 별도로 유지합니다. 확인에 실패했거나 본문 차이가 증명되지 않은 항목에는 점을 붙이지 않습니다.

수정 알림은 **발행일과 변경 확인일이 한국 시간(KST)으로 같은 공지**만 보냅니다. 번역·게시·발송 재시도 중 자정이 지나도 발송하지 않습니다. 다음 날 이후 확인한 변경은 국문·영문 문서와 변경 이력만 갱신합니다. 당일 조건을 만족한 수정의 국문·영문 문서가 모두 게시되면 현재 구독 중인 Telegram 계정과 승인된 Discord 채널에 다음 형식으로 재알림을 보냅니다. 국문·영문 버튼은 기존과 같은 공지번호의 갱신된 문서로 연결합니다.

오래된 공지의 변경은 국문·영문 문서와 변경 이력에만 반영합니다. 두 언어의 갱신이 완료될 때까지 기존 문서를 보여주며, 번역이나 게시가 재시도돼도 Telegram·Discord 알림을 생성하지 않습니다.

```text
[공지 본문 변경 알림]
<공지 제목>
YYYY-MM-DD HH:mm
```

시각은 한국 시간(KST)이며, Telegram에서는 첫 줄을 굵게 표시합니다. 수정 알림에는 추가 설명이나 Discord 멘션을 붙이지 않습니다. 공지 열기·국문·영문 버튼은 유지합니다.

### 이전 공지 내용 보관

D1의 `notice_document_versions`에 덮어쓰기 전의 국문·영문 HTML/TXT를 한 묶음으로 저장합니다. 번역 대기로 기존 문서를 잠시 내릴 때도 먼저 저장하며, 일반적인 디자인 재배포는 새 원문 수정으로 취급하지 않습니다. 저장본은 불변이며 같은 게시 요청을 재실행해도 덮어쓰지 않습니다.

공지 하단 **이전 공지 내용**의 국문·영문 링크는 `/notices/<공지 ID>/revisions/<버전 ID>/ko/` 또는 `en/`으로 연결됩니다. 이전 버전에는 구분 안내와 최신 공지 링크가 표시되며, 복사·TXT 저장·언어 전환도 제공합니다. 이전 버전의 첨부파일 링크는 현재 KISA 원문을 참조하므로, 과거 첨부파일 자체를 보존하는 기능은 아닙니다.

기능 추가 전에 이미 갱신된 공지는 Git 기록에서 변경 전 원문 지문이 일치하고 두 언어가 모두 있는 저장본만 복원합니다. 게시 작업의 체크아웃에는 전체 Git 이력이 필요합니다(`fetch-depth: 0`). 일치하는 기록이 없으면 이전 내용을 추정해 만들지 않습니다. 이전 버전 복원은 알림 이벤트나 발송 대기열을 만들지 않습니다.

이전 버전도 해당 공지의 발행일 기준 1년 보관 정책을 따릅니다. 만료·원문 삭제 시 D1 저장본을 함께 제거하고 이전 링크도 만료·제공 중단 안내를 반환합니다. 번역 대기는 삭제와 구분해 저장본을 유지합니다. 이력 데이터가 포함된 D1을 이전할 때에는 `notice_document_versions`도 함께 옮겨야 합니다.

수정 식별자별로 발송 대기를 한 번 생성하므로, 같은 문서의 반복 게시가 발송 대기를 다시 만들지 않습니다. 발송 대기 중 추가 수정이 게시되면 최신 수정 건으로 갱신합니다. 일반 알림과 같은 발송 배치 상한·재시도 경로를 사용하며, 공지번호는 유지합니다. 기존 공지가 삭제되고 다른 공지번호로 재등록된 경우는 별도의 새 공지로 처리될 수 있습니다.

### 점검 비용과 요청량

정기 실행 주기는 기존 5분·30분·하루 한 번을 유지합니다. 추가 원문 확인은 GitHub Actions에서 KISA로 직접 요청하며, 한 실행당 최대 20개, 요청당 12초로 제한합니다. 확인 한도에 걸린 항목은 보류하고 다음 해당 범위 점검으로 넘깁니다. 내용이 같으면 번역 API를 다시 호출하지 않습니다.

이 공개 저장소의 표준 Ubuntu 러너는 [GitHub Actions 무료 대상](https://docs.github.com/en/billing/concepts/product-billing/github-actions)입니다. 정기 실행은 하루 337회(5분 288회 + 30분 48회 + 일일 1회)이며 새 공지의 즉시 실행은 별도입니다. 기존 게시 확인에서 문서 150개의 해시를 매번 읽는다고 가정하면 약 50,550행/일로, D1 무료 읽기 500만 행/일의 약 1.01%입니다. 실제 DB 사용량에는 다른 조회·구독·알림 처리와 인덱스 조회도 포함됩니다. [D1 무료 한도](https://developers.cloudflare.com/d1/platform/pricing/)는 읽기 500만 행/일·쓰기 10만 행/일이며, [Workers 무료 요청 한도](https://developers.cloudflare.com/workers/platform/limits/)는 10만 회/일입니다. 검증을 위해 새 유료 서비스나 별도 Worker 예약 작업을 추가하지 않습니다.

## 이미지 본문 공지

본문 텍스트가 없는 공지도 제목·요약과 전체 내용 복사 버튼을 제공합니다. 본문 자리에는 `<본문 없음>`(영문은 `<No body text>`)을 가운데 정렬한 별도 안내로 표시합니다. 복사·TXT에는 제목과 요약만 들어가며, 이 안내와 사진·이미지 주소는 포함하지 않습니다. 원본 사진이 있으면 아래에 원래 순서대로 표시합니다.

글과 사진이 함께 있는 공지는 실제 글을 기존 형식으로 제공하고 원본 사진도 함께 표시합니다. 사진 속 글자는 추출하거나 번역하지 않으며 외부 AI 서비스로 보내지 않습니다. 영문 페이지에서도 사진은 한국어 원본 그대로이고 실제 텍스트 본문만 번역합니다.

KISA 이미지 링크는 브라우저가 원본을 표시합니다. 원문 HTML에 Base64로 포함된 PNG·JPEG·GIF·WebP는 파일 형식·크기·SHA-256을 검사한 뒤 원본 바이트를 `notice_images`에 한 번 저장하고, 국문·영문에서 같은 이미지 주소를 사용합니다. 이미지 내용은 인식하거나 번역하지 않습니다. 공지 보관기간 만료·삭제 시 이미지도 정리합니다. 이미지 자체를 클릭하면 원래 크기로 볼 수 있습니다. 사진만 달라지면 본문 수정 알림은 만들지 않습니다. 일반 텍스트 공지는 기존의 번역·줄번호·복사·TXT 기능을 유지합니다.

수동으로 문서만 복구할 때는 **Publish KISA notices to D1 → Run workflow**에서 해당 `notice_url`, `notice_title`, **Recover documents without creating revision notifications**(`silent=true`)를 지정합니다. 기존 일반 알림의 발송 완료 기록은 초기화하지 않습니다. Worker가 자동으로 호출할 때는 이 옵션의 기본값이 `false`이므로 이후의 실제 본문 수정 알림 정책을 유지합니다.

## 긴 표를 Excel로 저장하기

2026년 12월 20일(한국 시간)부터 처음 게시하는 새 공지에 적용합니다. 원문의 HTML 표 한 개에 머리글과 빈 행을 제외한 데이터가 30행 이상이면 **엑셀 저장 (.xlsx)** 과 **엑셀용 XML 복사**가 표시됩니다. 여러 표의 행 수를 합산하거나 CVE 개수를 세지 않습니다. 이전 공지와 기준 미만인 공지에는 기존 **텍스트 저장** 버튼이 유지됩니다.

국문 페이지는 국문 표를, 영문 페이지는 이미 번역된 영문 표를 제공합니다. 대상 표가 여러 개면 시트를 나눕니다. 각 시트는 B2에서 시작하며 2행에 필터와 틀 고정이 적용됩니다. 모든 셀에 얇은 선을 넣고 표 바깥은 굵은 선으로 두릅니다.

기본 문안에는 표가 그대로 보입니다. 엑셀 다운로드 버튼 아래의 **첨부파일 사용**을 켜면 표 대신 제목 바로 다음 줄에 `- 첨부파일 참조`가 표시됩니다. 영문 문구는 `- See the attachment`입니다. 작은 표와 참고 링크는 그대로 남습니다.

**전체 내용 복사**는 현재 화면의 문안을 복사합니다. 첨부파일 참조 문안을 보낼 때는 해당 언어의 엑셀 파일을 따로 첨부하세요. 언어를 바꿔도 선택이 유지되며 주소 끝에 `#attachment`를 붙이면 참조 문안이 바로 열립니다.

서식을 포함한 표를 텍스트로 옮기려면 다음 순서를 따르세요.

1. **전체 내용 복사** 옆의 **엑셀용 XML 복사**(영문은 **Copy Excel XML**)를 누릅니다. 자동 복사가 차단되면 표시된 XML을 직접 복사합니다.
2. 메모장에 붙여넣습니다. **다른 이름으로 저장**에서 파일 형식을 **모든 파일**, 인코딩을 **UTF-8**로 선택하고 `표.xml`로 저장합니다.
3. Excel의 **파일 → 열기**에서 `표.xml`을 선택합니다. **다른 이름으로 저장 → Excel 97–2003 통합 문서 (*.xls)** 를 선택합니다. 파일 이름만 `.xls`로 바꾸면 변환되지 않습니다.

Excel 2003 XML을 지원하는 버전이 필요합니다. 하나2.0 L 글꼴이 설치되지 않은 기기에서는 대체 글꼴로 표시될 수 있습니다. 영문 셀을 원문 표와 정확히 연결할 수 없거나 게시 용량을 초과하면 해당 내보내기만 생략하고 작업 로그에 경고를 남깁니다.

## 서비스 업데이트 게시판

가입 페이지와 보안공지 목록의 **업데이트** 메뉴에서 `/updates/` 게시판을 엽니다. 글은 웹에서만 제공하며 보안공지 수집, 구독자 알림, 1년 보관 정책과 분리됩니다.

새 글은 `src/service-updates.ts`의 `updates` 배열 맨 앞에 추가합니다. 새 번호(`id`), 게시일(`date`), 국문과 영문의 제목 및 본문(`ko`, `en`)을 작성하고 Worker를 배포하세요. 본문에는 직접 검토한 HTML만 사용합니다. 기존 링크를 유지하려면 한 번 게시한 번호를 바꾸지 마세요.

## 공지 알림 일시 중지

D1의 `bot_state`에서 `notice_delivery_paused`를 `1`로 등록하면 Telegram과 Discord의 공지 발송을 중지합니다. 마이그레이션 0023부터 지원합니다. 활성화할 때는 `INSERT OR REPLACE INTO bot_state(key,value) VALUES('notice_delivery_paused','1');`을 사용합니다. 기존 대기 건과 이후 생성되는 신규·수정 공지는 건너뛴 것으로 기록됩니다. 이미 전송 중인 요청을 회수할 수는 없습니다.

수집·문서 게시·가입 처리는 계속됩니다. 운영자가 발송 재개를 결정하면 이 키만 삭제합니다. 중지 중 건너뛴 발송 건은 재개 시 다시 대기열에 들어가지 않습니다.

## 신청 정보 관리

관리자 웹 화면과 관리 API는 제공하지 않습니다. 가입 신청은 지정된 Telegram 관리자에게 전달되며, 승인·거절 후에도 원래 신청 정보와 처리 결과를 같은 메시지에 보존합니다. 운영 DB의 신청·구독 기록과 보관기간 정책은 공개 공지 목록과 분리합니다.
