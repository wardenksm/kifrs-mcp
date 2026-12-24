from __future__ import annotations

import argparse
import asyncio
import html
import os
import re
import time
import urllib.parse
from dataclasses import dataclass
from typing import Any

import httpx
from bs4 import BeautifulSoup
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

BASE_URL = "https://db.kasb.or.kr"
DEFAULT_TIMEOUT = 15.0
MAX_RETRIES = 3
CACHE_TTL_SECONDS = 600  # 10 minutes
SEARCH_CACHE_TTL_SECONDS = 300  # 5 minutes

DEFAULT_HOST = os.getenv("HOST", "0.0.0.0")
DEFAULT_PORT = int(os.getenv("PORT", "8000"))
STATELESS_HTTP = os.getenv("MCP_STATELESS_HTTP", "true").lower() in {"1", "true", "yes"}

mcp = FastMCP(
    "kifrs-kasb",
    instructions=(
        "한국회계기준원(KASB) 회계기준 DB(https://db.kasb.or.kr/standard)에서 "
        "K-IFRS(한국채택국제회계기준) 기준서 목록, 키워드 검색, 문단 원문을 실시간으로 조회하는 MCP 서버입니다. "
        "답변 시 항상 반환된 기준서 번호·명칭, 문단 번호, 원본 URL을 함께 인용하세요."
    ),
    host=DEFAULT_HOST,
    port=DEFAULT_PORT,
    streamable_http_path="/mcp",
    stateless_http=STATELESS_HTTP,
)


@mcp.custom_route("/health", methods=["GET"])
async def health_check(_request: Request) -> JSONResponse:
    """클라우드 헬스체크용 엔드포인트."""
    return JSONResponse({"status": "ok"})


@dataclass(frozen=True)
class StandardMeta:
    std_num: str
    standard_no: str
    title: str
    category: str
    superseded: bool = False
    hide_number: bool = False


# https://db.kasb.or.kr/standard 의 typeStds.KIFRS 및 stdMap 기반 K-IFRS 전용 레지스트리
KIFRS_REGISTRY: dict[str, StandardMeta] = {
    "1000": StandardMeta("1000", "개념체계", "재무보고를 위한 개념체계", "개념체계", hide_number=True),
    "1001": StandardMeta("1001", "제1001호", "재무제표 표시", "기업회계기준서"),
    "1002": StandardMeta("1002", "제1002호", "재고자산", "기업회계기준서"),
    "1007": StandardMeta("1007", "제1007호", "현금흐름표", "기업회계기준서"),
    "1008": StandardMeta("1008", "제1008호", "회계정책, 회계추정치 변경과 오류", "기업회계기준서"),
    "1010": StandardMeta("1010", "제1010호", "보고기간후사건", "기업회계기준서"),
    "1011": StandardMeta("1011", "제1011호", "(구)건설계약", "기업회계기준서", superseded=True),
    "1012": StandardMeta("1012", "제1012호", "법인세", "기업회계기준서"),
    "1016": StandardMeta("1016", "제1016호", "유형자산", "기업회계기준서"),
    "1017": StandardMeta("1017", "제1017호", "(구)리스", "기업회계기준서", superseded=True),
    "1018": StandardMeta("1018", "제1018호", "(구)수익", "기업회계기준서", superseded=True),
    "1019": StandardMeta("1019", "제1019호", "종업원급여", "기업회계기준서"),
    "1020": StandardMeta("1020", "제1020호", "정부보조금의 회계처리와 정부지원의 공시", "기업회계기준서"),
    "1021": StandardMeta("1021", "제1021호", "환율변동효과", "기업회계기준서"),
    "1023": StandardMeta("1023", "제1023호", "차입원가", "기업회계기준서"),
    "1024": StandardMeta("1024", "제1024호", "특수관계자 공시", "기업회계기준서"),
    "1026": StandardMeta("1026", "제1026호", "퇴직급여제도에 의한 회계처리와 보고", "기업회계기준서"),
    "1027": StandardMeta("1027", "제1027호", "별도재무제표", "기업회계기준서"),
    "1028": StandardMeta("1028", "제1028호", "관계기업과 공동기업에 대한 투자", "기업회계기준서"),
    "1029": StandardMeta("1029", "제1029호", "초인플레이션 경제에서의 재무보고", "기업회계기준서"),
    "1032": StandardMeta("1032", "제1032호", "금융상품: 표시", "기업회계기준서"),
    "1033": StandardMeta("1033", "제1033호", "주당이익", "기업회계기준서"),
    "1034": StandardMeta("1034", "제1034호", "중간재무보고", "기업회계기준서"),
    "1036": StandardMeta("1036", "제1036호", "자산손상", "기업회계기준서"),
    "1037": StandardMeta("1037", "제1037호", "충당부채, 우발부채, 우발자산", "기업회계기준서"),
    "1038": StandardMeta("1038", "제1038호", "무형자산", "기업회계기준서"),
    "1039": StandardMeta("1039", "제1039호", "금융상품: 인식과 측정", "기업회계기준서"),
    "1040": StandardMeta("1040", "제1040호", "투자부동산", "기업회계기준서"),
    "1041": StandardMeta("1041", "제1041호", "농림어업", "기업회계기준서"),
    "1101": StandardMeta("1101", "제1101호", "한국채택국제회계기준의 최초채택", "기업회계기준서"),
    "1102": StandardMeta("1102", "제1102호", "주식기준보상", "기업회계기준서"),
    "1103": StandardMeta("1103", "제1103호", "사업결합", "기업회계기준서"),
    "1104": StandardMeta("1104", "제1104호", "(구)보험계약", "기업회계기준서", superseded=True),
    "1105": StandardMeta("1105", "제1105호", "매각예정비유동자산과 중단영업", "기업회계기준서"),
    "1106": StandardMeta("1106", "제1106호", "광물자원의 탐사와 평가", "기업회계기준서"),
    "1107": StandardMeta("1107", "제1107호", "금융상품: 공시", "기업회계기준서"),
    "1108": StandardMeta("1108", "제1108호", "영업부문", "기업회계기준서"),
    "1109": StandardMeta("1109", "제1109호", "금융상품", "기업회계기준서"),
    "1110": StandardMeta("1110", "제1110호", "연결재무제표", "기업회계기준서"),
    "1111": StandardMeta("1111", "제1111호", "공동약정", "기업회계기준서"),
    "1112": StandardMeta("1112", "제1112호", "타 기업에 대한 지분의 공시", "기업회계기준서"),
    "1113": StandardMeta("1113", "제1113호", "공정가치 측정", "기업회계기준서"),
    "1114": StandardMeta("1114", "제1114호", "규제이연계정", "기업회계기준서"),
    "1115": StandardMeta("1115", "제1115호", "고객과의 계약에서 생기는 수익", "기업회계기준서"),
    "1116": StandardMeta("1116", "제1116호", "리스", "기업회계기준서"),
    "1117": StandardMeta("1117", "제1117호", "보험계약", "기업회계기준서"),
    "1118": StandardMeta("1118", "제1118호", "재무제표 표시와 공시(조기적용가능)", "기업회계기준서"),
    "2010": StandardMeta("2010", "제2010호", "정부지원: 영업활동과 특정한 관련이 없는 경우", "기업회계기준해석서"),
    "2025": StandardMeta("2025", "제2025호", "법인세: 기업이나 주주의 납세지위 변동", "기업회계기준해석서"),
    "2029": StandardMeta("2029", "제2029호", "민간투자사업: 공시", "기업회계기준해석서"),
    "2032": StandardMeta("2032", "제2032호", "무형자산: 웹 사이트 원가", "기업회계기준해석서"),
    "2101": StandardMeta("2101", "제2101호", "사후처리 및 복구관련 충당부채의 변경", "기업회계기준해석서"),
    "2102": StandardMeta("2102", "제2102호", "조합원 지분과 유사 지분", "기업회계기준해석서"),
    "2105": StandardMeta("2105", "제2105호", "사후처리, 복구 및 환경정화를 위한 기금의 지분에 대한 권리", "기업회계기준해석서"),
    "2106": StandardMeta("2106", "제2106호", "특정 시장에 참여함에 따라 발생하는 부채: 폐전기·전자제품", "기업회계기준해석서"),
    "2107": StandardMeta("2107", "제2107호", "기업회계기준서 제1029호 '초인플레이션 경제에서의 재무보고'에 따른 재작성 방법의 적용", "기업회계기준해석서"),
    "2110": StandardMeta("2110", "제2110호", "중간재무보고와 손상", "기업회계기준해석서"),
    "2112": StandardMeta("2112", "제2112호", "민간투자사업", "기업회계기준해석서"),
    "2114": StandardMeta("2114", "제2114호", "기업회계기준서 제1019호: 확정급여자산한도, 최소적립요건 및 그 상호작용", "기업회계기준해석서"),
    "2116": StandardMeta("2116", "제2116호", "해외사업장순투자의 위험회피", "기업회계기준해석서"),
    "2117": StandardMeta("2117", "제2117호", "소유주에 대한 비현금자산의 분배", "기업회계기준해석서"),
    "2119": StandardMeta("2119", "제2119호", "지분상품에 의한 금융부채의 소멸", "기업회계기준해석서"),
    "2120": StandardMeta("2120", "제2120호", "노천광산 생산단계의 박토원가", "기업회계기준해석서"),
    "2121": StandardMeta("2121", "제2121호", "부담금", "기업회계기준해석서"),
    "2122": StandardMeta("2122", "제2122호", "외화 거래와 선지급·선수취 대가", "기업회계기준해석서"),
    "2123": StandardMeta("2123", "제2123호", "법인세 처리의 불확실성", "기업회계기준해석서"),
    "1191": StandardMeta("1191", "실무서", "경영진설명서 작성을 위한 개념체계 번역서", "실무서·기타", hide_number=True),
    "1192": StandardMeta("1192", "실무서", "중요성에 대한 판단 번역서", "실무서·기타", hide_number=True),
    "10121": StandardMeta("10121", "적용의견서", "회계기준 적용의견서", "실무서·기타", hide_number=True),
}


class TTLCache:
    """Simple in-memory TTL cache with max-entry eviction."""

    def __init__(self, default_ttl: int = CACHE_TTL_SECONDS, max_entries: int = 512) -> None:
        self._store: dict[str, tuple[float, Any]] = {}
        self._default_ttl = default_ttl
        self._max_entries = max_entries

    def get(self, key: str) -> Any | None:
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        return value

    def set(self, key: str, value: Any, ttl: int | None = None) -> None:
        if len(self._store) >= self._max_entries:
            now = time.monotonic()
            expired_keys = [k for k, (exp, _) in self._store.items() if exp <= now]
            for k in expired_keys:
                self._store.pop(k, None)
            if len(self._store) >= self._max_entries:
                oldest_key = next(iter(self._store))
                self._store.pop(oldest_key, None)
        ttl_val = self._default_ttl if ttl is None else ttl
        self._store[key] = (time.monotonic() + ttl_val, value)


class KASBClient:
    """Async HTTP client for KASB DB API with TTL caching and retry logic."""

    def __init__(self) -> None:
        self._cache = TTLCache()
        self._headers = {
            "User-Agent": "Mozilla/5.0 (compatible; KIFRS-MCP/1.0)",
            "Accept": "application/json, text/plain, */*",
            "Referer": f"{BASE_URL}/standard",
        }

    async def get_json(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        cache_ttl: int = CACHE_TTL_SECONDS,
    ) -> Any:
        query_str = urllib.parse.urlencode(sorted(params.items())) if params else ""
        cache_key = f"{path}?{query_str}" if query_str else path
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        last_exc: Exception | None = None
        async with httpx.AsyncClient(
            base_url=BASE_URL,
            headers=self._headers,
            timeout=DEFAULT_TIMEOUT,
            follow_redirects=True,
        ) as client:
            for attempt in range(1, MAX_RETRIES + 1):
                try:
                    resp = await client.get(path, params=params)
                    if resp.status_code >= 500:
                        raise httpx.HTTPStatusError(
                            f"KASB 서버 오류 (HTTP {resp.status_code})",
                            request=resp.request,
                            response=resp,
                        )
                    resp.raise_for_status()
                    data = resp.json()
                    self._cache.set(cache_key, data, ttl=cache_ttl)
                    return data
                except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
                    last_exc = exc
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500:
                        raise
                    if attempt < MAX_RETRIES:
                        await asyncio.sleep(0.5 * (2 ** (attempt - 1)))
        raise RuntimeError(f"KASB API 요청 실패 ({path}): {last_exc}")


kasb_client = KASBClient()


def clean_html(raw_html: str) -> str:
    """Convert KASB HTML paragraph snippets into clean, readable plain text."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    # Preserve block breaks cleanly
    for br in soup.find_all("br"):
        br.replace_with("\n")
    text = soup.get_text(separator=" ", strip=False)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned.strip()


def normalize_std_num(standard_no: str) -> str:
    """Normalize inputs like '제1115호', 'K-IFRS 1115', '1115' -> '1115' and verify K-IFRS."""
    raw = standard_no.strip()
    if not raw:
        raise ValueError("기준서 번호(standard_no)를 입력해 주세요. 예: '1115' 또는 '제1115호'")

    if raw in ("개념체계", "재무보고를 위한 개념체계"):
        return "1000"

    digits_match = re.search(r"\d+", raw)
    if not digits_match:
        # Try title substring match among K-IFRS standards
        for meta in KIFRS_REGISTRY.values():
            if raw in meta.title:
                return meta.std_num
        raise ValueError(f"유효한 K-IFRS 기준서 번호를 찾을 수 없습니다: '{standard_no}'")

    std_num = digits_match.group(0)
    if std_num not in KIFRS_REGISTRY:
        raise ValueError(
            f"'{standard_no}'(기준서 번호 {std_num})는 K-IFRS(한국채택국제회계기준) 목록에 없습니다. "
            "본 MCP는 일반기업회계기준·감사기준 등을 제외한 K-IFRS만 지원합니다. "
            "list_kifrs_standards()로 지원되는 K-IFRS 번호를 확인해 주세요."
        )
    return std_num


def format_standard_label(meta: StandardMeta) -> str:
    if meta.hide_number:
        return f"K-IFRS {meta.title} ({meta.std_num})"
    return f"K-IFRS {meta.standard_no} {meta.title}"


def standard_index_url(std_num: str) -> str:
    return f"{BASE_URL}/standard/index/{std_num}"


def document_url(std_num: str, document_id: str | None = None) -> str:
    if document_id:
        return f"{BASE_URL}/s/{std_num}/{document_id}"
    return f"{BASE_URL}/s/{std_num}"


@mcp.tool()
async def list_kifrs_standards(include_superseded: bool = False) -> dict[str, Any]:
    """현재 KASB DB에 등록된 K-IFRS(한국채택국제회계기준) 기준서 및 해석서 목록을 조회합니다.

    일반기업회계기준·감사기준 등은 제외하고 K-IFRS만 반환합니다.

    Args:
        include_superseded: True이면 대체·폐지된 구 기준서(제1011호, 제1017호, 제1018호, 제1104호)도 포함합니다. 기본값은 False입니다.
    """
    try:
        counts_data = await kasb_client.get_json("/api/standard", params={"searchWord": ""})
        std_counts: dict[str, int] = counts_data.get("standards", {}).get("stdCountObj", {})
    except Exception as exc:
        return {
            "error": f"KASB 기준서 목록을 불러오는 중 오류가 발생했습니다: {exc}",
            "source_url": f"{BASE_URL}/standard",
        }

    items: list[dict[str, Any]] = []
    for std_num, meta in KIFRS_REGISTRY.items():
        if meta.superseded and not include_superseded:
            continue
        para_count = std_counts.get(std_num, 0)
        if para_count == 0 and std_num not in std_counts:
            continue
        items.append(
            {
                "std_num": meta.std_num,
                "standard_no": meta.standard_no,
                "title": meta.title,
                "full_name": format_standard_label(meta),
                "category": meta.category,
                "paragraph_count": para_count,
                "superseded": meta.superseded,
                "source_url": standard_index_url(meta.std_num),
            }
        )

    return {
        "standard_system": "K-IFRS (한국채택국제회계기준)",
        "total_standards": len(items),
        "include_superseded": include_superseded,
        "standards": items,
        "source_url": f"{BASE_URL}/standard",
    }


@mcp.tool()
async def search_kifrs(
    query: str,
    standard_no: str | None = None,
    limit: int = 15,
) -> dict[str, Any]:
    """키워드로 K-IFRS 기준서 및 문단을 실시간 검색합니다.

    일반기업회계기준 등 타 기준서는 자동으로 제외하고 K-IFRS 결과만 반환합니다.

    Args:
        query: 검색할 키워드 또는 기준서 번호 (예: '리스부채', '수행의무', '1115')
        standard_no: 특정 K-IFRS 기준서 내에서만 검색하려면 번호 입력 (예: '1116', '제1115호'). 생략 시 전체 K-IFRS 검색.
        limit: 반환할 최대 문단 결과 수 (기본값 15, 최대 30)
    """
    q = query.strip()
    if not q:
        return {"error": "검색어(query)를 입력해 주세요."}

    safe_limit = max(1, min(limit, 30))

    target_std_num: str | None = None
    if standard_no and standard_no.strip():
        try:
            target_std_num = normalize_std_num(standard_no)
        except ValueError as exc:
            return {"error": str(exc)}

    # 1) 기준서 번호/제목 직접 매칭 (예: "1115", "제1116호", "리스")
    q_digits = re.fullmatch(r"(?:K-IFRS\s*)?(?:제\s*)?(\d{4,5})(?:\s*호)?", q, re.IGNORECASE)
    matched_standards: list[dict[str, Any]] = []
    for meta in KIFRS_REGISTRY.values():
        if target_std_num and meta.std_num != target_std_num:
            continue
        if (q_digits and q_digits.group(1) == meta.std_num) or (q.lower() in meta.title.lower()) or (q == meta.std_num):
            matched_standards.append(
                {
                    "std_num": meta.std_num,
                    "standard_no": meta.standard_no,
                    "title": meta.title,
                    "full_name": format_standard_label(meta),
                    "category": meta.category,
                    "source_url": standard_index_url(meta.std_num),
                }
            )

    # 2) 검색 대상 K-IFRS 기준서 결정
    try:
        if target_std_num:
            candidate_std_nums = [target_std_num]
            std_hit_counts = {target_std_num: None}
        else:
            encoded_q = urllib.parse.quote(q, safe="")
            basic_res = await kasb_client.get_json(
                f"/api/basic/search/{encoded_q}",
                cache_ttl=SEARCH_CACHE_TTL_SECONDS,
            )
            raw_stds = basic_res.get("searchStds", [])
            # K-IFRS만 필터링
            kifrs_hits = [
                (str(item["STD_NUM"]), int(item.get("COUNT", 0)))
                for item in raw_stds
                if str(item.get("STD_NUM")) in KIFRS_REGISTRY
            ]
            kifrs_hits.sort(key=lambda x: x[1], reverse=True)
            std_hit_counts = dict(kifrs_hits)
            candidate_std_nums = [s for s, _ in kifrs_hits[:5]]
    except Exception as exc:
        return {
            "error": f"KASB 검색 API 호출 중 오류가 발생했습니다: {exc}",
            "query": q,
            "source_url": f"{BASE_URL}/search/{urllib.parse.quote(q)}",
        }

    # 3) 상위 K-IFRS 기준서별 문단 상세 검색 (/api/search/total/paragraphs)
    paragraph_results: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    async def fetch_std_paragraphs(std_num: str) -> list[dict[str, Any]]:
        try:
            data = await kasb_client.get_json(
                "/api/search/total/paragraphs",
                params={"searchWord": q, "stdNum": std_num},
                cache_ttl=SEARCH_CACHE_TTL_SECONDS,
            )
            return data.get("paragraphs", [])
        except Exception:
            return []

    if candidate_std_nums:
        batches = await asyncio.gather(*(fetch_std_paragraphs(s) for s in candidate_std_nums))
        for std_num, paras in zip(candidate_std_nums, batches):
            meta = KIFRS_REGISTRY[std_num]
            for p in paras:
                # API 응답의 standardType도 KIFRS 계열인지 이중 확인
                std_type = str(p.get("standardType", "KIFRS"))
                if std_type and not std_type.startswith("KIFRS"):
                    continue
                unique_key = str(p.get("uniqueKey") or f"{std_num}-{p.get('paraNum', '')}")
                if unique_key in seen_keys:
                    continue
                seen_keys.add(unique_key)

                full_content_parts = p.get("fullContent") or []
                if isinstance(full_content_parts, list):
                    raw_excerpt = " ".join(str(part) for part in full_content_parts)
                else:
                    raw_excerpt = str(full_content_parts)
                excerpt = clean_html(raw_excerpt)
                if len(excerpt) > 350:
                    excerpt = excerpt[:347] + "..."

                para_num = str(p.get("paraNum") or "")
                doc_id = p.get("documentId")
                paragraph_results.append(
                    {
                        "std_num": std_num,
                        "standard_no": meta.standard_no,
                        "standard_title": meta.title,
                        "full_name": format_standard_label(meta),
                        "paragraph_no": para_num,
                        "excerpt": excerpt,
                        "source_url": document_url(std_num, doc_id),
                    }
                )
                if len(paragraph_results) >= safe_limit:
                    break
            if len(paragraph_results) >= safe_limit:
                break

    return {
        "query": q,
        "standard_system": "K-IFRS (한국채택국제회계기준)",
        "matched_standards": matched_standards,
        "kifrs_hit_summary": [
            {
                "std_num": s,
                "standard_no": KIFRS_REGISTRY[s].standard_no,
                "title": KIFRS_REGISTRY[s].title,
                "hit_count": std_hit_counts.get(s),
                "source_url": standard_index_url(s),
            }
            for s in candidate_std_nums
        ],
        "total_returned_paragraphs": len(paragraph_results),
        "paragraphs": paragraph_results,
        "search_url": f"{BASE_URL}/search/{urllib.parse.quote(q)}",
    }


@mcp.tool()
async def get_kifrs_paragraph(
    standard_no: str,
    paragraph_no: str | None = None,
) -> dict[str, Any]:
    """특정 K-IFRS 기준서의 지정한 문단 원문을 조회합니다.

    문단 번호(paragraph_no)를 입력하지 않으면 해당 기준서의 전체 목차(TOC)와 문단 범위 개요를 반환합니다.

    Args:
        standard_no: K-IFRS 기준서 번호 (예: '1115', '제1115호', '1116', '제2123호')
        paragraph_no: 조회할 문단 번호 (예: '31', '문단 31', 'BC12', 'B20', '한31.1'). 생략 시 목차 반환.
    """
    try:
        std_num = normalize_std_num(standard_no)
    except ValueError as exc:
        return {"error": str(exc)}

    meta = KIFRS_REGISTRY[std_num]
    raw_para = (paragraph_no or "").strip()

    # 문단 번호 미입력 시: 기준서 목차(TOC) 반환
    if not raw_para:
        try:
            idx_data = await kasb_client.get_json(f"/api/standard-indexes/{std_num}")
        except Exception as exc:
            return {
                "error": f"기준서 목차 조회 중 오류가 발생했습니다: {exc}",
                "standard_no": meta.standard_no,
                "standard_title": meta.title,
                "source_url": standard_index_url(std_num),
            }

        raw_indexes = idx_data.get("standardIndexes", [])
        toc: list[dict[str, Any]] = []
        for node in raw_indexes:
            if node.get("delYn") == 1 or node.get("isHidden") == 1:
                continue
            doc_id = node.get("documentId")
            toc.append(
                {
                    "level": node.get("level"),
                    "title": node.get("title"),
                    "paragraph_range": node.get("ref") or None,
                    "document_id": doc_id,
                    "source_url": document_url(std_num, doc_id),
                }
            )

        return {
            "std_num": std_num,
            "standard_no": meta.standard_no,
            "standard_title": meta.title,
            "full_name": format_standard_label(meta),
            "paragraph_no": None,
            "mode": "table_of_contents",
            "total_sections": len(toc),
            "toc": toc,
            "source_url": standard_index_url(std_num),
        }

    # 문단 번호 정규화 ("문단 31" -> "31", "para BC12" -> "BC12")
    clean_para = re.sub(r"^(?:문단|para(?:graph)?\.?)\s*", "", raw_para, flags=re.IGNORECASE).strip()

    try:
        encoded_para = urllib.parse.quote(clean_para, safe="")
        data = await kasb_client.get_json(f"/api/paragraphs/content/{std_num}/{encoded_para}")
    except Exception as exc:
        return {
            "error": f"문단 조회 중 오류가 발생했습니다: {exc}",
            "standard_no": meta.standard_no,
            "standard_title": meta.title,
            "paragraph_no": clean_para,
            "source_url": standard_index_url(std_num),
        }

    para_contents = data.get("paraContents") or []
    if not para_contents:
        return {
            "error": (
                f"{format_standard_label(meta)}에서 문단 '{clean_para}'을(를) 찾을 수 없습니다. "
                "paragraph_no를 비워 목차(문단 범위)를 먼저 확인하거나 search_kifrs로 검색해 보세요."
            ),
            "std_num": std_num,
            "standard_no": meta.standard_no,
            "standard_title": meta.title,
            "paragraph_no": clean_para,
            "source_url": standard_index_url(std_num),
        }

    entry = para_contents[0]
    doc_id = entry.get("documentId")
    content_text = clean_html(entry.get("paraContent") or "")
    if not content_text:
        content_text = str(entry.get("fullContent") or "").strip()

    faq_docs = [d.strip() for d in str(entry.get("faqDocNumbers") or "").split(",") if d.strip()]

    return {
        "std_num": std_num,
        "standard_no": meta.standard_no,
        "standard_title": meta.title,
        "full_name": format_standard_label(meta),
        "paragraph_no": str(entry.get("paraNum") or clean_para),
        "content": content_text,
        "related_qna_docs": faq_docs,
        "source_url": document_url(std_num, doc_id),
    }

def main() -> None:
    parser = argparse.ArgumentParser(
        description="K-IFRS KASB MCP Server (기본: Streamable HTTP /mcp, 로컬 stdio는 --stdio 사용)"
    )
    parser.add_argument(
        "--stdio",
        action="store_true",
        help="로컬 MCP 클라이언트용 stdio 전송 모드로 실행합니다.",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="HTTP 바인드 호스트 (기본값: HOST 환경변수 또는 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_PORT,
        help="HTTP 바인드 포트 (기본값: PORT 환경변수 또는 8000)",
    )
    args = parser.parse_args()

    if args.stdio:
        mcp.run(transport="stdio")
    else:
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()

