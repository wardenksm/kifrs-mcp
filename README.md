# K-IFRS KASB MCP Server (`kifrs-kasb`)

한국회계기준원(KASB) 회계기준 DB([https://db.kasb.or.kr/standard](https://db.kasb.or.kr/standard))에서 **K-IFRS(한국채택국제회계기준)**만 실시간으로 검색·조회할 수 있는 Python `FastMCP` 기반 MCP(Model Context Protocol) 서버입니다.

일반기업회계기준(K-GAAP), 감사기준 등 타 기준서는 자동으로 제외하고 K-IFRS 기준서·해석서·개념체계만 필터링하여 반환합니다.

기본 전송 모드는 원격 웹 MCP 커넥터(Claude 웹, Gemini 웹 등)용 **Streamable HTTP (`/mcp`)**이며, 로컬 데스크톱 환경에서는 `--stdio` 옵션으로 기존 stdio 모드도 사용할 수 있습니다.

## 프로젝트 구조

```text
kifrs-mcp/
├── kifrs_mcp.py       # FastMCP 서버 본체 (Streamable HTTP /mcp, /health, --stdio 지원)
├── requirements.txt   # 의존성 패키지 목록 (mcp, httpx, beautifulsoup4, uvicorn, starlette)
├── Dockerfile         # Cloud Run / Render / Railway 배포용 경량 컨테이너 정의
└── README.md          # 설치, 로컬/원격 실행 및 MCP 커넥터 등록 안내
```

## KASB 내부 API 분석 요약

`https://db.kasb.or.kr/standard`는 React SPA로 동작하며, 브라우저 동적 렌더링 없이 아래 내부 REST API를 `httpx`로 직접 호출하여 실시간 JSON 데이터를 조회합니다.

| 기능 | 엔드포인트 | Method | 비고 |
| --- | --- | --- | --- |
| 기준서별 문단 수 조회 | `/api/standard?searchWord=` | `GET` | K-IFRS 코드(`1000`~`1118`, `2010`~`2123` 등)만 필터링 |
| 키워드 통합 검색 | `/api/basic/search/{query}` | `GET` | 기준서별 검색 건수(`searchStds`)에서 K-IFRS만 추출 |
| 기준서 내 문단 검색 | `/api/search/total/paragraphs?searchWord={query}&stdNum={stdNum}` | `GET` | `standardType == "KIFRS"` 확인, `documentId`, `paraNum`, 발췌문 반환 |
| 기준서 목차(TOC) 조회 | `/api/standard-indexes/{stdNum}` | `GET` | 섹션 제목, 문단 범위(`ref`), `documentId` 트리 반환 |
| 특정 문단 원문 조회 | `/api/paragraphs/content/{stdNum}/{paraNum}` | `GET` | HTML 원문(`paraContent`) 및 관련 질의회신(`faqDocNumbers`) 반환 |

## 제공 Tool 목록

1. **`list_kifrs_standards(include_superseded: bool = False)`**
   - 현재 DB에 있는 K-IFRS 기준서·해석서 번호, 명칭, 분류, 문단 수, 원본 URL을 반환합니다.
   - `include_superseded=True` 지정 시 대체·폐지된 구 기준서(제1011호, 제1017호, 제1018호, 제1104호)도 포함합니다.
2. **`search_kifrs(query: str, standard_no: str | None = None, limit: int = 15)`**
   - 키워드(예: `"리스부채"`, `"수행의무"`) 또는 기준서 번호(예: `"1115"`)로 K-IFRS 기준서 및 문단을 검색합니다.
   - 모든 결과에 기준서 번호·명칭, 문단 번호, 발췌문, 원본 URL(`https://db.kasb.or.kr/s/{stdNum}/{documentId}`)을 포함합니다.
3. **`get_kifrs_paragraph(standard_no: str, paragraph_no: str | None = None)`**
   - 특정 K-IFRS 기준서의 지정한 문단(예: `"31"`, `"문단 31"`, `"BC12"`, `"B20"`) 원문을 조회합니다.
   - `paragraph_no`를 생략하면 해당 기준서의 전체 목차(TOC)와 문단 범위 개요를 반환합니다.

## 설치 및 실행 방법

```bash
cd /home/antigravity/kifrs-mcp
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Streamable HTTP 모드 실행 (기본값)

```bash
# 기본: HOST=0.0.0.0, PORT=8000 -> http://0.0.0.0:8000/mcp, http://0.0.0.0:8000/health
python kifrs_mcp.py

# 포트/호스트 지정 예시
PORT=8080 HOST=0.0.0.0 python kifrs_mcp.py
```

- MCP 엔드포인트: `http://<HOST>:<PORT>/mcp`
- 헬스체크 엔드포인트: `GET http://<HOST>:<PORT>/health` → `{"status": "ok"}`
- 환경변수:
  - `HOST`: 바인드 주소 (기본값 `0.0.0.0`)
  - `PORT`: 수신 포트 (기본값 `8000`, Cloud Run/Render/Railway의 `PORT` 자동 인식)
  - `MCP_STATELESS_HTTP`: 서버리스/멀티인스턴스 호환을 위한 무상태 HTTP 모드 (기본값 `true`)

### 로컬 stdio 모드 실행

```bash
python kifrs_mcp.py --stdio
```

## 로컬 MCP 클라이언트 설정 예시 (`stdio`)

### 1. Claude Desktop (`claude_desktop_config.json`)

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "kifrs-kasb": {
      "command": "/home/antigravity/kifrs-mcp/.venv/bin/python",
      "args": ["/home/antigravity/kifrs-mcp/kifrs_mcp.py", "--stdio"]
    }
  }
}
```

### 2. Antigravity MCP 설정 (`mcp_config.json`)

```json
{
  "mcpServers": {
    "kifrs-kasb": {
      "command": "/home/antigravity/kifrs-mcp/.venv/bin/python",
      "args": ["/home/antigravity/kifrs-mcp/kifrs_mcp.py", "--stdio"],
      "disabled": false
    }
  }
}
```

> 로컬 PC에서 실행할 경우 `command`와 `args` 경로를 해당 환경의 Python 가상환경 및 `kifrs_mcp.py` 절대 경로로 변경하세요.

---

## 원격 HTTPS 배포 방법 (Streamable HTTP)

포함된 `Dockerfile`은 `PORT` 환경변수를 자동으로 읽으므로 아래 클라우드 플랫폼에 바로 배포할 수 있습니다.

### 1. Render 배포

1. 이 프로젝트 폴더(`kifrs_mcp.py`, `requirements.txt`, `Dockerfile`)를 GitHub 저장소에 푸시합니다.
2. [Render 대시보드](https://dashboard.render.com/)에서 **New + → Web Service**를 선택하고 저장소를 연결합니다.
3. 설정값:
   - **Language / Runtime**: `Docker` (저장소 루트의 `Dockerfile` 자동 인식)
   - **Health Check Path**: `/health`
   - **Instance Type**: Free 또는 Starter
4. 배포가 완료되면 발급된 HTTPS 도메인 뒤에 `/mcp`를 붙인 주소가 원격 MCP URL이 됩니다.
   - 예: `https://kifrs-mcp.onrender.com/mcp`

### 2. Google Cloud Run 배포

Google Cloud SDK(`gcloud`)가 설치된 환경에서 프로젝트 디렉터리(`/home/antigravity/kifrs-mcp`)로 이동한 뒤 아래 명령으로 컨테이너 빌드와 배포를 한 번에 수행할 수 있습니다.

```bash
gcloud run deploy kifrs-mcp \
  --source . \
  --region asia-northeast3 \
  --allow-unauthenticated \
  --port 8080
```

- Cloud Run은 컨테이너에 `PORT=8080` 환경변수를 주입하며, `kifrs_mcp.py`가 이를 자동으로 읽어 바인딩합니다.
- 배포 완료 후 출력되는 Service URL 뒤에 `/mcp`를 붙여서 사용합니다.
  - 예: `https://kifrs-mcp-xxxxxxxxxx-du.a.run.app/mcp`
- 헬스체크 확인: `https://kifrs-mcp-xxxxxxxxxx-du.a.run.app/health` → `{"status": "ok"}`

### 3. Docker 로컬 빌드 및 실행 테스트

```bash
docker build -t kifrs-mcp .
docker run --rm -p 8000:8000 -e PORT=8000 kifrs-mcp
```

---

## 웹 MCP 커넥터 등록 방법

배포 후 발급된 원격 URL 형식은 **`https://<도메인>/mcp`** 입니다.

### Claude 웹 (Claude.ai)
1. Claude 웹 좌측 하단 **Settings(설정) → Connectors(커넥터)** 메뉴로 이동합니다.
2. **Add custom connector(커스텀 커넥터 추가)**를 클릭합니다.
3. 정보를 입력하고 저장합니다.
   - **Name**: `K-IFRS KASB`
   - **Remote MCP server URL**: `https://<도메인>/mcp`
4. 새 대화에서 커넥터를 활성화한 뒤 `"K-IFRS 제1116호 리스부채 최초 측정 문단 찾아줘"`처럼 질문하면 도구가 자동 호출됩니다.

### Gemini 웹 / 기타 원격 Streamable HTTP 지원 클라이언트
1. 클라이언트의 **MCP / Extensions / 커스텀 커넥터 설정**에서 **Streamable HTTP (Remote MCP)** 추가 메뉴를 엽니다.
2. 서버 엔드포인트 URL로 `https://<도메인>/mcp`를 입력합니다 (별도 인증 헤더 없이 공개 조회 가능).
3. JSON 설정을 지원하는 원격 MCP 클라이언트의 경우 아래와 같이 등록합니다:

```json
{
  "mcpServers": {
    "kifrs-kasb": {
      "url": "https://<도메인>/mcp"
    }
  }
}
```

## 안정성 기능

- **인메모리 TTL 캐싱**: 기준서 목록/목차/문단 원문은 10분(600초), 검색 결과는 5분(300초) 동안 캐시하여 KASB 서버에 대한 중복 요청을 방지합니다.
- **타임아웃 및 재시도**: 요청당 15초 타임아웃과 최대 3회 지수 백오프 재시도를 적용했습니다.
- **출처 표기**: AI가 정확한 근거를 제시할 수 있도록 모든 응답에 `기준서 번호·명칭`, `문단 번호`, `원본 URL`을 포함합니다.
