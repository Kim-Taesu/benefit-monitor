"""공유누리 OPEN API: Seoul 교육·강좌 list and resource detail (user-approved 2026-12-08).

www.eshare.go.kr's robots.txt disallows every path (checked 2026-12-08), so 공유누리 pages are never
fetched. The key the operator issued opens only the documented /eshare-openapi/ endpoints, which are the
sanctioned channel this module calls. They answer only POST with a JSON body: GET returns 400 "잘못된요청"
for any key (공유누리 admin answer, 2024-12-12).

The key comes only from the ESHARE_API_KEY environment variable (GitHub Actions Secret). It sits in the
request path, so an HTTP error is re-raised as a ValueError with its context suppressed, and no request
URL is logged, cached or published.

Budget (approved 100 a day, separate from the shared public budget): COLLECT_LIMIT calls per collection
run, and READ_DAILY detail calls per reader state and Seoul day. The AI run keeps its state across runs; a
collection run starts a fresh one. Readers prefetch 50 resources per call. Two collection runs and the AI
run: 2 x (10 + 25) + 25 = 95.
"""
from datetime import timedelta
import html
import json
import os
import re
from threading import Lock
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, build_opener
from zoneinfo import ZoneInfo

from .collectors.rss import AGENT, LIMIT
from .research_probe import NoRedirect, RedirectBlocked
from .validation import official
from .operations import timeout_stage
from . import collection_network as network

ENV = "ESHARE_API_KEY"
HOST = "www.eshare.go.kr"
BASE = f"https://{HOST}/eshare-openapi"
EDU_LIST = "rsrc/list/040000"  # 공유자원 교육·강좌 목록
DETAIL = "rsrc/detail"         # 상세 공유자원 정보
SEOUL_CODE = "11"
SEOUL = ZoneInfo("Asia/Seoul")
ROWS = 100           # the API's largest page
MAX_LIST_PAGES = 3   # 2026-12-08: 144 Seoul courses changed in 30 days
DETAIL_BATCH = 50    # verified: one detail call answers 50 numbers
RECENT_DAYS = 30
MAX_CANDIDATES = 20  # the AI review has a daily research budget; 973 Seoul courses would flood it
PER_INSTITUTION = 5  # one district's catalogue must not take every slot
MIN_TEXT = 20        # 공유누리-registered resources whose intro is only an image cannot be checked
COLLECT_LIMIT = 10
READ_DAILY = 25


class Budget:
    def __init__(self, limit, used=0):
        self.limit, self.used, self.lock = limit, used, Lock()

    def consume(self):
        with self.lock:
            if self.used >= self.limit:
                raise RuntimeError("Sharenuri API request budget exhausted; stop until next run")
            self.used += 1


def key():
    return os.environ.get(ENV, "").strip()


def network_open(request):
    return build_opener(NoRedirect(), *network.handlers()).open(request, timeout=20)


def call(path, body, api_key, budget):
    """POST one documented endpoint. Never lets the key-bearing URL out in an error."""
    if not api_key:
        raise ValueError(ENV + " missing; 공유누리 OpenAPI not called")
    budget.consume()
    request = Request(f"{BASE}/{path}/{quote(api_key, safe='')}", data=json.dumps(body).encode(), method="POST",
                      headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": AGENT})
    try:
        with network_open(request) as response:
            raw = network.read(response, LIMIT + 1)
    except HTTPError as error:
        code = error.code
        error.close()
        # Not an HTTPError: callers read 401/403/404 as a removed page and withdraw items, but here it means
        # a key or approval problem. Only a resource missing from a good answer is "gone" (official_reader).
        raise ValueError(f"Sharenuri API http_{code}") from None
    except RedirectBlocked:
        # check_auto withdraws items on RedirectBlocked, and its target may repeat the key-bearing path.
        raise ValueError("Sharenuri API redirect not followed") from None
    if len(raw) > LIMIT:
        raise ValueError("Sharenuri API response too large")
    data = json.loads(raw.decode("utf-8", "strict"))
    if not isinstance(data, dict) or data.get("resultCode") != "OK":
        code = data.get("resultCode") if isinstance(data, dict) else None
        raise ValueError("Sharenuri API result " + re.sub(r"[^A-Za-z_ ]", "", str(code))[:30])
    rows = data.get("data") or []
    if not isinstance(rows, list):
        raise ValueError("Sharenuri API data is not a list")
    return [r for r in rows if isinstance(r, dict)]


def _collect_call(path, body, api_key, budget):
    """Retry a read-only collection query once, charging both attempts."""
    stage = "listing" if path == EDU_LIST else "detail"
    try:
        with network.attempt(stage, 1, budget):
            return call(path, body, api_key, budget)
    except (TimeoutError, ConnectionResetError, URLError) as error:
        if isinstance(error, URLError) and not isinstance(error.reason, (TimeoutError, ConnectionResetError)):
            raise
        if budget.used >= budget.limit or not network.retry_now("api_first" if stage == "listing" else stage):
            raise
    sleep(1)
    with network.attempt(stage, 2, budget):
        return call(path, body, api_key, budget)


def text(fragment):
    fragment = re.sub(r"<[^>]+>", " ", str(fragment or ""))
    return " ".join(html.unescape(fragment).replace("​", " ").split())


def usable(row):
    return row.get("delYn") != "Y" and row.get("usePsblYn") == "Y" and row.get("rsrcAprvYn") == "Y"


def resource_no(url):
    return (parse_qs(urlsplit(url).query).get("rsrc_no") or [""])[0]


def document_text(row):
    """The official body for a 공유누리 resource. freeYn is left out: it contradicts the intro's own fees
    (2026-12-08: 어린이 미술 freeYn=Y, intro "10,000/1개월")."""
    place = " ".join(p for p in (text(row.get("addr")), text(row.get("daddr"))) if p)
    parts = (("자원명", text(row.get("rsrcNm"))), ("관리기관", text(row.get("rsrcInstNm"))),
             ("분류", text(row.get("rsrcClsNm"))), ("위치", place),
             ("소개", text(row.get("rsrcIntr"))), ("주의사항", text(row.get("atpn"))))
    return "\n".join(f"{label}: {value}" for label, value in parts if value)


def title(row):
    return f"[공유누리] {text(row.get('rsrcNm'))} · {text(row.get('rsrcInstNm'))}"[:240]


def education_candidates(api_key, now, domains, budget):
    """Seoul courses changed in RECENT_DAYS, usable, whose own page is on an allowlisted host: newest first,
    PER_INSTITUTION each, MAX_CANDIDATES in all. Returns (details, counts of what was left out)."""
    today = now.astimezone(SEOUL).date()
    query = dict(numOfRows=ROWS, ctpvCd=SEOUL_CODE, updBgngYmd=(today - timedelta(days=RECENT_DAYS)).strftime("%Y%m%d"),
                 updEndYmd=today.strftime("%Y%m%d"))
    listed = []
    for page in range(1, MAX_LIST_PAGES + 1):
        with timeout_stage("listing"):
            rows = _collect_call(EDU_LIST, dict(pageNo=page, **query), api_key, budget)
        listed += rows
        if len(rows) < ROWS:
            break
    numbers = list(dict.fromkeys(r["rsrcNo"] for r in listed
                                 if isinstance(r.get("rsrcNo"), str) and official(str(r.get("instUrlAddr") or ""), domains)))
    details = []
    for start in range(0, len(numbers), DETAIL_BATCH):
        with timeout_stage("detail"):
            details += _collect_call(DETAIL, dict(rsrcNoList=numbers[start:start + DETAIL_BATCH]), api_key, budget)
    counts = dict(listed=len(listed), outside_allowlist=len(listed) - len(numbers), unusable=0, no_text=0, capped=0)
    picked, per_institution = [], {}
    for row in sorted(details, key=lambda r: (str(r.get("updYmd") or ""), str(r.get("rsrcNo") or "")), reverse=True):
        url = str(row.get("instUrlAddr") or "")
        if not usable(row) or not official(url, domains):
            counts["unusable"] += 1
            continue
        if urlsplit(url).hostname == HOST and len(text(row.get("rsrcIntr")) + text(row.get("atpn"))) < MIN_TEXT:
            counts["no_text"] += 1
            continue
        institution = str(row.get("rsrcInstCd") or row.get("rsrcInstNm") or "")
        if len(picked) >= MAX_CANDIDATES or per_institution.get(institution, 0) >= PER_INSTITUTION:
            counts["capped"] += 1
            continue
        per_institution[institution] = per_institution.get(institution, 0) + 1
        picked.append(row)
    return picked, counts
