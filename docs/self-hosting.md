# 다른 팀을 위한 설치 안내

이 안내서는 소스 코드를 내려받아 **자기 GitHub 저장소, Cloudflare 계정, Telegram 봇으로 별도 서비스를 운영하는 방법**을 설명합니다. 원본 서비스 운영자의 계정이나 API 키는 필요하지 않습니다. D1만 연결하면 끝나는 구조는 아니며, 웹페이지를 제공할 Worker와 알림·번역 설정도 함께 준비합니다.

공지 알림만 받고 싶다면 운영자가 안내한 가입 페이지에서 구독을 신청하면 됩니다. 별도 설치는 필요하지 않습니다. 공개 공지 목록은 가입 없이 이용할 수 있습니다.

## 설치 후 구성

| 실행 위치 | 담당 기능 |
| --- | --- |
| Cloudflare Worker | 가입 페이지, 구독 신청·승인, 매분 RSS 확인, Telegram·Discord 알림, 공지 열람 |
| Cloudflare D1 | 신청·구독 정보, 발송 기록, 국문·영문 HTML·TXT 저장 |
| GitHub Actions의 Ubuntu | Python으로 원문 파싱·번역·검증, 복구 큐 처리, 완성 문서의 D1 게시 |

설치에 사용하는 PC는 운영 중 켜 둘 필요가 없습니다. Discord까지 제공하는 경우에도 **관리자 승인용 Telegram 봇과 관리자 계정은 필요**합니다.

## 알림만 구독하려는 경우

운영자가 제공한 가입 페이지에서 플랫폼을 선택합니다.

- **Telegram:** QR 또는 버튼으로 봇 열기 → **시작** → `/알림신청 성명` 전송 → 관리자 승인. 구독을 해제할 때는 봇에 `/stop`을 보냅니다.
- **Discord:** 자기 서버에 알림용 텍스트 채널 준비 → 가입 페이지의 QR 또는 버튼 → Discord에서 서버·채널 선택 후 허용 → 사이트로 돌아와 성명 입력·신청 → 관리자 승인. 모바일 푸시를 받으려면 앱·OS 알림과 서버·채널의 알림 설정도 켭니다. 연결한 채널의 웹훅을 삭제하거나 운영자에게 해제를 요청하면 구독을 중단할 수 있습니다.

이후 새 공지가 알림으로 전달됩니다. 공지 목록·국문·영문 문서는 가입 없이 열람할 수 있습니다. 새 서비스 자체를 운영하려는 사람만 아래 설치 과정을 진행합니다.

## 1. 준비할 계정과 프로그램

- GitHub 계정과 **새 Public 저장소**: 기본 브랜치는 `main`으로 사용합니다.
- Cloudflare 계정: Workers Free와 D1을 사용합니다.
- Telegram 계정: BotFather에서 전용 봇을 만들고 가입 신청을 승인합니다.
- Discord 계정과 앱: Discord 구독 기능을 제공할 때 준비합니다.
- 설치 PC의 [Git](https://git-scm.com/downloads)과 [Node.js](https://nodejs.org/) 22 이상.

명령 예시는 Windows PowerShell 기준입니다. 아래의 `YOUR-OWNER`, `YOUR-REPO`, `YOUR-SUBDOMAIN`은 설치자의 값으로 바꿉니다.

무료 운영은 각 서비스의 무료 한도 안에서 가능합니다. Public 저장소의 표준 GitHub-hosted Ubuntu 러너를 사용하고, Cloudflare와 번역 서비스에서 유료 기능을 별도로 활성화하지 않는 구성을 기준으로 합니다. 무료 한도와 번역 제공자의 서비스 상태에 따라 실행이 제한되거나 지연될 수 있습니다.

## 2. 소스 코드를 자기 저장소에 올리기

1. 원본 저장소에서 **Code → Download ZIP**을 누르고 압축을 풉니다.
2. GitHub에 빈 Public 저장소를 만듭니다. 이 단계에서는 README나 라이선스를 자동 생성하지 않습니다.
3. 압축을 푼 폴더에서 `package.json`, `src`, `scripts`, `.github`가 보이는 위치로 이동합니다.
4. 아래 명령으로 자기 저장소에 올립니다.

```powershell
git init -b main
git config user.name "YOUR-GITHUB-USERNAME"
git config user.email "YOUR-COMMIT-EMAIL"
git add -- . ':(exclude).github/workflows/publish-notices.yml'
git commit -m "Initial service setup"
git remote add origin https://github.com/YOUR-OWNER/YOUR-REPO.git
git push -u origin main
```

`YOUR-COMMIT-EMAIL`에는 GitHub에서 사용할 커밋 이메일을 넣습니다. 개인 이메일을 공개하고 싶지 않다면 GitHub **Settings → Emails**에서 확인한 `noreply` 주소를 사용합니다. 첫 `git push`에서 인증을 요청하면 자기 GitHub 계정으로 로그인합니다.

**공지 게시용 `publish-notices.yml` 한 파일은 10단계에서 올립니다.** Worker와 게시 인증을 준비하기 전에 실행되는 일을 피하기 위한 순서입니다. 파일 자체는 로컬 `.github/workflows/` 폴더에 그대로 둡니다. 나머지 `.github` 파일과 `migrations` 폴더는 함께 올립니다.

ZIP 파일 자체를 저장소에 업로드하는 것으로는 실행되지 않습니다. 압축을 푼 소스가 저장소 최상위에 있어야 합니다. 브라우저 업로드는 한 번에 올릴 수 있는 파일 수가 제한되므로 이 안내에서는 Git을 사용합니다.

Fork를 사용하는 경우에는 먼저 **Publish KISA notices to D1** 워크플로를 비활성 상태로 두고, 이후 설정을 마친 다음 10단계에서 활성화합니다. 원본 저장소의 Secrets는 새 운영 환경에서 사용할 수 없으므로 아래 값을 직접 등록합니다.

라이선스 파일은 함께 배포합니다. 원본 ZIP에는 기존에 생성한 공개 KISA 공지 스냅숏이 포함될 수 있지만, 운영 중인 구독자 DB나 Secret 설정은 포함되지 않습니다.

## 3. Telegram 봇과 관리자 정보 준비

1. Telegram의 공식 [BotFather](https://t.me/BotFather)에서 `/newbot`으로 전용 봇을 만듭니다.
2. 발급받은 **봇 토큰**을 보관하고, 봇 사용자 이름을 확인합니다.
3. `/setjoingroups`에서 해당 봇의 그룹 추가를 **Disable**로 설정합니다.
4. 관리자로 사용할 Telegram 계정에서 새 봇을 열어 `/start`를 보냅니다. 관리자 정보 확인이 끝날 때까지 다른 사람에게 봇 주소를 배포하지 않습니다.
5. 소스 폴더의 PowerShell에서 실행합니다.

```powershell
npm ci
$env:TELEGRAM_BOT_TOKEN = Read-Host "BotFather에서 발급받은 봇 토큰"
npm run setup:telegram
Remove-Item Env:TELEGRAM_BOT_TOKEN
```

토큰을 명령문에 직접 적는 대신 입력받습니다. `Read-Host`의 일반 입력은 화면에 표시되므로 개인 터미널에서 실행합니다.

성공하면 다음 값이 출력됩니다. 7단계에서 사용하므로 안전하게 보관합니다.

| 출력 이름 | 의미 |
| --- | --- |
| `BOT_USERNAME` | `@`를 제외한 봇 사용자 이름 |
| `ADMIN_TELEGRAM_USER_ID` | 관리자 Telegram 계정의 숫자 ID |
| `TELEGRAM_WEBHOOK_SECRET` | Telegram 요청을 검증하는 임의의 비밀값 |

이 스크립트는 새 봇의 최근 개인 메시지에서 관리자 ID를 확인합니다. `No private message found`가 나오면 관리자가 봇에 `/start`를 보낸 뒤 다시 실행합니다. **이미 운영 중인 다른 봇의 토큰을 재사용하지 않습니다.**

## 4. Cloudflare 계정과 D1 준비

1. [Cloudflare 대시보드](https://dash.cloudflare.com/)에서 운영할 계정을 선택합니다.
2. Workers & Pages에서 해당 계정의 `workers.dev` 서브도메인을 확인하거나 설정합니다.
3. D1에서 새 데이터베이스를 만듭니다. 예를 들어 `team-boho-notices`라는 이름을 사용할 수 있습니다.
4. **Account ID, Database ID, Database Name**을 확인합니다.
5. 이 계정에 한정된 배포용 API 토큰을 만듭니다. 이 구성에 필요한 권한은 **Account → Workers Scripts → Edit**, **Account → D1 → Edit**입니다.

기본 Worker 이름은 `notice`이므로 서비스 주소는 `https://notice.YOUR-SUBDOMAIN.workers.dev` 형태입니다. 같은 계정에 이미 `notice` Worker가 있다면 별도 계정을 사용하거나, 최초 배포 전에 `wrangler.template.json`의 `name`을 다른 이름으로 바꾸고 이후 주소에도 그 이름을 사용합니다. 같은 이름으로 배포하면 기존 Worker를 갱신합니다.

기존 서비스의 D1을 연결하지 말고 이번 설치용 DB를 사용합니다. 테이블은 다음 배포에서 저장소의 `migrations/*.sql` 전체를 순서대로 적용해 생성합니다. DB 스키마를 수작업으로 옮길 필요는 없습니다.

## 5. GitHub Secrets와 Variables 등록

**자기 저장소 → Settings → Secrets and variables → Actions**에서 등록합니다. Secret은 비밀값, Variable은 일반 설정값입니다.

### Repository secrets

| 이름 | 입력할 값 |
| --- | --- |
| `PUBLIC_BOT_CLOUDFLARE_API_TOKEN` | 4단계에서 만든 Cloudflare 배포 토큰 |
| `PUBLIC_BOT_CLOUDFLARE_ACCOUNT_ID` | 이번 설치를 운영할 Cloudflare Account ID |

### Repository variables

| 이름 | 입력할 값 |
| --- | --- |
| `CLOUDFLARE_D1_DATABASE_ID` | 새 D1의 Database ID |
| `CLOUDFLARE_D1_DATABASE_NAME` | 새 D1의 Database Name |
| `BOT_USERNAME` | 3단계에서 확인한 봇 사용자 이름 |
| `PUBLIC_BASE_URL` | **자기 Worker의 HTTPS 주소**, 예: `https://notice.YOUR-SUBDOMAIN.workers.dev` |
| `CLOUDFLARE_DEPLOY_ENABLED` | `true` |
| `ENABLE_CRON` | **처음에는 `false`** |

`PUBLIC_BASE_URL`은 반드시 입력합니다. 현재 코드에는 원본 서비스 주소가 기본값으로 남아 있어, 생략하면 자기 Worker에 게시하지 못합니다. 경로·쿼리 없이 주소의 도메인 부분만 입력합니다.

아래 한도는 생략하면 기본값을 사용합니다.

| Variable | 기본값 | 의미 |
| --- | --- | --- |
| `MAX_SUBSCRIBERS` | `50` | 플랫폼별 구독 상한 |
| `BROADCAST_BATCH_SIZE` | `20` | 실행당 Telegram 공지 발송 수 상한 |
| `MAX_PENDING_APPLICATIONS` | `100` | 플랫폼별 승인 대기 상한 |
| `MAX_APPLICATIONS_PER_HOUR` | `20` | 플랫폼별 시간당 신규 신청 상한 |
| `ADMIN_NOTIFICATION_BATCH_SIZE` | `5` | Telegram 구독 신청의 관리자 알림 배치 상한 |

## 6. 첫 Worker 배포

1. GitHub **Actions → Verify and deploy bot → Run workflow**를 실행합니다.
2. `verify`와 `deploy` 작업이 모두 성공하는지 확인합니다.
3. 배포 작업이 D1 마이그레이션을 적용하고 Worker에 `DB` 바인딩을 연결합니다.
4. Cloudflare에서 배포된 Worker의 실제 주소를 확인합니다.
5. 주소가 5단계의 `PUBLIC_BASE_URL`과 다르면 Variable을 수정하고 같은 워크플로를 다시 실행합니다.

`deploy`가 `skipped`이면 `CLOUDFLARE_DEPLOY_ENABLED=true`인지 확인합니다. 이 단계에서는 `ENABLE_CRON=false`이므로 아직 매분 RSS 확인을 시작하지 않습니다.

## 7. Worker Secrets와 Telegram 웹훅 등록

Cloudflare **Workers & Pages → 자기 Worker → Settings → Variables and Secrets**에서 다음 항목을 **Secret** 유형으로 추가하고 변경 사항을 배포합니다.

| Secret | 입력할 값 |
| --- | --- |
| `TELEGRAM_BOT_TOKEN` | 자기 봇의 BotFather 토큰 |
| `TELEGRAM_WEBHOOK_SECRET` | 3단계에서 생성한 값 |
| `ADMIN_TELEGRAM_USER_ID` | 3단계에서 확인한 관리자 숫자 ID |

이후 소스 폴더에서 아래 명령으로 Telegram 웹훅을 연결합니다.

```powershell
$env:TELEGRAM_BOT_TOKEN = Read-Host "봇 토큰"
$env:TELEGRAM_WEBHOOK_SECRET = Read-Host "Worker Secret에 등록한 웹훅 비밀값"
$env:WORKER_BASE_URL = "https://notice.YOUR-SUBDOMAIN.workers.dev"
node scripts/set-webhook.mjs
Remove-Item Env:TELEGRAM_BOT_TOKEN
Remove-Item Env:TELEGRAM_WEBHOOK_SECRET
Remove-Item Env:WORKER_BASE_URL
```

성공하면 `Telegram webhook configured at .../telegram/webhook`이 출력됩니다. 봇 토큰이나 웹훅 비밀값을 소스 파일·README·공개 Issue에 적지 않습니다.

## 8. 새 공지의 문서 생성을 즉시 요청하도록 연결

GitHub의 **Settings → Developer settings → Personal access tokens → Fine-grained tokens**에서 다음 토큰을 만듭니다.

- Repository access: **자기 설치 저장소 한 개**.
- Repository permissions: **Actions → Read and write**.
- 발급한 토큰은 Cloudflare Worker의 **Secret `NOTICE_WORKFLOW_TOKEN`**에 등록합니다.

Worker의 일반 설정 `NOTICE_WORKFLOW_REPOSITORY`에는 `YOUR-OWNER/YOUR-REPO`가 들어 있어야 합니다. GitHub 배포 워크플로가 자기 저장소 이름으로 자동 지정합니다. 이 값은 Worker의 실행 요청 대상이면서, 문서 게시용 GitHub OIDC 인증에서 허용하는 저장소입니다.

PAT는 Worker가 새 공지를 찾았을 때 GitHub에 실행을 요청하는 용도입니다. **D1에 문서를 게시할 때는 GitHub Actions의 단기 OIDC 인증을 사용**합니다. PAT를 생략하거나 만료된 경우에도 10단계의 예약 Actions가 이어받지만, 즉시 실행 요청은 사용할 수 없습니다.

## 9. 번역 경로 설정

설정 위치는 **자기 GitHub 저장소의 Actions Secrets**입니다. Worker Secrets와 구분합니다.

| Secret | 필요한 경우 |
| --- | --- |
| `PUBLIC_NOTICE_GEMINI_API_KEY` | Gemini 보조 번역 경로를 사용할 때 |
| `PUBLIC_NOTICE_TRANSLATION_ACCOUNT_ID` | Cloudflare Workers AI 번역을 사용할 때의 계정 ID |
| `PUBLIC_NOTICE_TRANSLATION_API_TOKEN` | 해당 계정의 Workers AI 실행 권한을 가진 토큰 |
| `PUBLIC_NOTICE_MYMEMORY_CONTACT_EMAIL` | MyMemory 요청에 연락용 이메일을 전달할 때 |

Gemini를 사용한다면 [Google AI Studio](https://aistudio.google.com/app/apikey)에서 **자기 무료 티어 키**를 발급해 등록합니다. 결제 계정을 연결하지 않는 구성을 기준으로 합니다. 모델을 직접 지정할 때만 Actions Variable `PUBLIC_NOTICE_GEMINI_MODEL`에 자기 프로젝트에서 사용할 수 있는 모델명을 넣습니다.

키가 없어도 Google Translate 웹 경로·MyMemory·오프라인 OPUS-MT 경로가 있지만, 원본 운영 환경과 같은 보조 경로까지 사용하려면 각 제공자를 자기 계정으로 설정합니다. 오프라인 모델은 Actions에서 내려받아 준비하며 첫 실행은 캐시가 있는 실행보다 오래 걸릴 수 있습니다. 외부 번역의 제한·차단이나 모델 준비 실패 시에는 복구 큐를 통해 재시도하므로 즉시 완료를 보장하지 않습니다.

Cloudflare Workers AI와 MyMemory 연락용 이메일은 선택 사항입니다. 무료 한도와 모델 제공 여부는 각 제공자의 현재 안내를 확인합니다. 번역 대상으로는 공개 KISA 공지만 사용합니다.

## 10. 공지 게시와 매분 확인 시작

### 공지 게시 Actions 추가

ZIP으로 설치했다면 로컬에서 보관한 워크플로를 이제 올립니다.

```powershell
git add -- .github/workflows/publish-notices.yml
git commit -m "Enable bilingual notice publication"
git push origin main
```

Fork로 설치했다면 이때 **Publish KISA notices to D1** 워크플로를 활성화합니다. GitHub Actions 사용 권한도 허용되어 있어야 합니다.

추가 커밋은 D1 게시 작업을 시작합니다. 기존 공개 문서 스냅숏이 있다면 자기 D1에 게시합니다. 작업이 성공하면 자기 주소의 `/notices/`에서 목록을 확인합니다.

**Actions → Publish KISA notices to D1 → Run workflow**에서 입력을 비워 실행하면 누락 문서를 점검합니다. 특정 공지를 확인하려면 KISA 원문의 `notice_url`과 해당 공지의 `notice_title`을 모두 입력합니다. 문서 생성·게시 확인용이며, 이 수동 작업 자체가 과거 공지를 구독자에게 재발송하지는 않습니다.

### Worker Cron 활성화

1. Actions Variable `ENABLE_CRON`을 `true`로 바꿉니다.
2. **Verify and deploy bot**을 다시 실행합니다.
3. Cloudflare Worker의 Cron Triggers에 `* * * * *`가 등록됐는지 확인합니다.

첫 RSS 실행은 기존 공지를 기준 상태로 저장하고 과거 공지를 알림으로 보내지 않습니다. 이후 새 공지는 승인된 구독자에게 발송합니다.

| 실행 주체 | 주기와 역할 |
| --- | --- |
| Worker Cron | 매분 RSS 확인, 발송 대기 처리, 신청 알림, 문서 생성 요청 |
| 게시 Actions | 5분마다 RSS·첫 목록 점검, 30분마다 최근 14일 점검, 하루 한 번 보관 범위 원문 점검·만료 정리 |
| 새 공지 즉시 요청 | Worker가 GitHub API로 게시 Actions 실행 요청 |

예약 설정은 정확한 알림 도착 시각을 보장하지 않습니다. GitHub 대기열·번역 처리 시간·외부 API 상태에 따라 문서 게시가 늦어질 수 있습니다. 알림 발송과 문서 생성은 별도로 진행되고, 두 언어가 완성되기 전에는 준비 화면을 표시합니다.

## 11. Discord 구독 추가

Telegram만 제공한다면 이 단계를 건너뜁니다. Discord 설정이 완성되면 가입 페이지에 Discord 신청 화면과 QR이 표시됩니다.

1. [Discord Developer Portal](https://discord.com/developers/applications)에서 자기 앱을 만듭니다.
2. **OAuth2 → Redirects**에 `https://notice.YOUR-SUBDOMAIN.workers.dev/discord/callback`을 등록합니다.
3. Cloudflare Worker에 아래 세 값을 **Secret**으로 등록하고 배포합니다.

| Secret | 값 |
| --- | --- |
| `DISCORD_CLIENT_ID` | 앱의 Application ID |
| `DISCORD_CLIENT_SECRET` | 앱의 OAuth2 Client Secret |
| `DISCORD_WEBHOOK_KEY` | 임의의 32바이트를 64자리 16진수로 표현한 암호화 키 |

암호화 키는 설치 PC에서 아래 명령으로 생성할 수 있습니다. 출력된 값은 Worker Secret에만 넣습니다.

```powershell
node -e "process.stdout.write(require('node:crypto').randomBytes(32).toString('hex'))"
```

이미 Discord 구독자가 있는 운영 환경에서는 이 키를 임의로 다시 생성하지 않습니다. 기존 웹훅 자격 증명을 복호화하는 데 같은 키가 필요합니다.

별도 Discord 봇 토큰이나 공용 알림 서버를 만들 필요는 없습니다. 사용자는 자기 서버의 채널을 연결하고, 운영자는 Telegram에서 신청을 승인합니다. 모든 구독자에게 공용 웹훅 URL 하나를 배포하는 방식이 아닙니다.

## 12. 설치 완료 확인

| 확인 항목 | 기대 결과 |
| --- | --- |
| 자기 Worker의 `/healthz` | HTTP 200과 `ok: true` |
| 가입 페이지와 QR | 자기 Telegram 봇·자기 Worker 주소로 연결 |
| Telegram `/알림신청 성명` | 지정한 관리자에게 신청이 도착하고 승인 가능 |
| Discord 신청 | 자기 앱에서 채널 허용 → 사이트 성명 제출 → 관리자 승인 |
| `/notices/`와 공지의 국문·영문 링크 | 자기 D1의 문서 열람, 복사, 제목별 TXT 다운로드 |
| 게시 Actions 실행 요약 | 처리한 공지 수와 재처리 대기 수 확인 |
| Worker Cron 실행 이력 | 매분 예약 설정과 실행 결과 확인 |

**Actions가 초록색이라는 이유만으로 모든 공지의 번역이 끝난 것은 아닙니다.** 개별 실패를 큐에 보관하고 작업을 정상 종료할 수 있습니다. 실행 요약의 `remain queued`, 해당 공지의 국문·영문 페이지와 TXT까지 함께 확인합니다. 구조·CVE·버전·URL 보존 검사는 의미상 오역을 모두 판별하는 검사는 아닙니다.

정상 공지의 실제 알림은 초기 RSS 기준 저장 이후에 감지한 새 공지로 확인합니다. 발표·설치 확인용 알림은 운영 구독자와 분리한 테스트 봇·채널에서 검증합니다.

## 설치 중 자주 막히는 부분

| 현상 | 확인할 내용 |
| --- | --- |
| Worker 배포가 건너뛰어짐 | `CLOUDFLARE_DEPLOY_ENABLED=true`, `main` 브랜치, Actions 실행 허용 여부 |
| 마이그레이션·배포 인증 실패 | Cloudflare API 토큰의 계정 범위·Workers Scripts/D1 권한, Account ID와 DB ID |
| D1 게시가 HTTP 401 | `PUBLIC_BASE_URL`, Worker의 `NOTICE_WORKFLOW_REPOSITORY`, 자기 저장소의 `main`에서 실행했는지 |
| 봇 신청에 응답이 없음 | 자기 봇에 `/start`를 보냈는지, 웹훅 연결과 비밀값 일치, 신청 제한·거절 기록 |
| 관리자 신청 알림이 안 옴 | 관리자 숫자 ID, 관리자가 봇을 시작했는지, Worker Cron 활성화·실행 결과 |
| Discord가 연결 준비 중으로 표시됨 | Discord Secret 세 개와 값의 형식, Worker 주소·Redirect URI 일치 |
| 문서가 계속 준비 중 | 게시 Actions의 큐·번역 로그, D1 게시 성공 여부, 양언어 생성 여부 |
| 알림은 오지만 휴대폰 푸시가 안 뜸 | 앱·OS 알림, Discord 서버·채널 음소거와 모바일 푸시 설정 |

## 운영 중 변경과 보관

- 다른 팀의 설치본을 수정할 때는 **자기 저장소의 `main`**에 반영합니다. 배포가 활성화되어 있으면 CI 검사 후 Worker를 갱신합니다.
- 저장소 README의 가입·공지 목록 링크도 자기 주소로 바꿉니다. 런타임의 QR은 `BOT_USERNAME`과 `PUBLIC_BASE_URL`에서 생성합니다.
- 원문을 처음 확인할 때는 과거 수정에 대한 알림 없이 기준선을 만듭니다. 이후 확인된 본문 수정부터 문서 갱신과 재알림을 수행합니다. 목록의 노란색 점은 현재 국문 본문이 원문과 달라 갱신 중일 때만 표시하고 반영 후 지웁니다. 과거 수정 이력은 공지 하단에서 확인합니다.
- 공개 공지 문서는 발행일 기준 12개월이 지나면 정리됩니다. 만료 링크에는 안내와 KISA 원문 링크를 제공합니다. 발송 중복 방지 기록은 유지합니다.
- 기존 봇 토큰·D1·Discord 암호화 키를 새로 만드는 일은 서비스 이전과 다릅니다. 운영 데이터와 키를 유지할 변경인지 먼저 구분합니다.
- 신청 정보·이름·계정 ID를 소스, 공개 로그, 발표 캡처에 넣지 않습니다. 처리·보관 범위는 [개인정보 처리 안내](../PRIVACY.md)를 확인합니다.

관리 명령과 원문 동기화·복구 정책의 자세한 내용은 [운영 안내](operations.md), 코드와 실행 설정은 [.github/workflows](../.github/workflows/) 및 [wrangler.template.json](../wrangler.template.json)을 참고합니다.

## 공식 문서

- [GitHub 소스 ZIP 다운로드](https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives)
- [GitHub 파일 업로드 한도](https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository)
- [Cloudflare와 GitHub Actions 배포](https://developers.cloudflare.com/workers/ci-cd/external-cicd/github-actions/)
- [D1 생성과 연결](https://developers.cloudflare.com/d1/get-started/)
- [Worker Secrets](https://developers.cloudflare.com/workers/configuration/secrets/)
- [Workers 무료 한도](https://developers.cloudflare.com/workers/platform/limits/)
- [D1 무료 한도](https://developers.cloudflare.com/d1/platform/pricing/)
- [Gemini API 요금과 무료 티어](https://ai.google.dev/gemini-api/docs/pricing)
