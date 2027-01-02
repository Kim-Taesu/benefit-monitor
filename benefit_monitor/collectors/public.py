"""Official public lists: SH notices, heritage events (no key) and 공유누리 courses (keyed OpenAPI).

Every result is a review candidate (needs_recheck=True). List metadata such as a
title-based status or a "free" filter is never treated as a verified benefit.
Parsing follows the public page structures documented by the MIT-licensed
NomaDamas/k-skill project (sh-notice-search,
korean-heritage-search), reimplemented with the standard library.
"""
import html as htmlmod
import re
import sys
import xml.etree.ElementTree as ET
from urllib.error import HTTPError
from urllib.parse import urlsplit

from .rss import AGENT, fetch
from ..robots import allowed
from ..operations import timeout_stage
from ..validation import official
from .. import cost_policy, eshare_api, collection_network

CANDIDATE = "공식 목록에서 발견한 후보. 상세 조건 검증 필요."


def _text(fragment):
    fragment = re.sub(r"<[^>]+>", " ", fragment or "")
    return " ".join(htmlmod.unescape(fragment).split())


def _robots(route, domains):
    u = urlsplit(route)
    try:
        return fetch(f"{u.scheme}://{u.netloc}/robots.txt", domains).decode("utf-8", "replace")
    except HTTPError as error:
        if error.code != 404:
            raise
        return ""


def _require_allowed(robot, url):
    if not allowed(robot, url, AGENT):
        message = f"robots disallows collection: {urlsplit(url).netloc}{urlsplit(url).path}"
        print(message, file=sys.stderr)
        raise ValueError(message)


# --- SH (서울주택도시개발공사) notice boards -------------------------------------------------
SH_BASE = "https://www.i-sh.co.kr"
SH_BOARDS = {
    "rent": ("/app/lay2/program/S1T294C297/www/brd/m_247", "2", "주택임대"),
    "sale": ("/app/lay2/program/S1T294C296/www/brd/m_244", "1", "주택분양"),
    "purchase": ("/app/lay2/program/S1T294C3379/www/brd/m_247", "512", "주택매입"),
}
SH_CLOSED = re.compile(r"당첨|발표|마감|계약결과|결과|완료|종료|취소|매입공고|유효기간 연장")
SH_OPEN = re.compile(r"모집|신청|접수|공고")


def sh_list_url(board):
    path, seq, _ = SH_BOARDS[board]
    return f"{SH_BASE}{path}/list.do?multi_itm_seq={seq}&page=1"


def sh_detail_url(board, seq):
    path, item, _ = SH_BOARDS[board]
    return f"{SH_BASE}{path}/view.do?multi_itm_seq={item}&seq={seq}"


def parse_sh_list(page, board):
    area = re.search(r'<div\b[^>]*id=["\']listTb["\'][^>]*>.*?<tbody[^>]*>(.*?)</tbody>', page, re.S | re.I)
    if not area:
        raise ValueError("Unexpected SH list markup")
    rows = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", area.group(1), re.S | re.I):
        seq = re.search(r"getDetailView\(\s*['\"]?(\d+)['\"]?\s*\)", row)
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S | re.I)
        if not seq or len(cells) < 4:
            continue
        title = re.sub(r"^NEW\s*", "", _text(re.sub(r'<span\b[^>]*icoNew[^>]*>.*?</span>', " ", cells[1], flags=re.S)))
        rows.append(dict(seq=seq.group(1), title=title, department=_text(cells[2]), registered=_text(cells[3])))
    return rows


def collect_sh(source):
    boards = source.get("boards", ["rent"])
    robot = _robots(SH_BASE + "/", source["domains"])
    result, seen = [], set()
    for board in boards:
        route = sh_list_url(board)
        _require_allowed(robot, route)
        for row in parse_sh_list(fetch(route, source["domains"]).decode("utf-8", "replace"), board):
            title = row["title"]
            # Title words decide only whether a notice is worth reviewing; status stays unverified.
            # The same notice is cross-posted on several boards; keep the first board's URL.
            if not title or row["seq"] in seen or SH_CLOSED.search(title) or not SH_OPEN.search(title):
                continue
            seen.add(row["seq"])
            url = sh_detail_url(board, row["seq"])
            if official(url, source["domains"]) and allowed(robot, url, AGENT):
                result.append(dict(source=source["id"], url=url, title=f"[SH {SH_BOARDS[board][2]}] {title}"[:240],
                                   summary=CANDIDATE, needs_recheck=True))
    if not result:
        raise ValueError("No open-looking SH notices; manual review required")
    return result


# --- 공유누리 (eshare.go.kr) 교육·강좌 via the keyed OpenAPI (user-approved 2026-12-08) ------------
def collect_eshare(source, now):
    """robots.txt disallows every 공유누리 page (2026-12-08), so the search page is no longer read; the
    issued OpenAPI lists Seoul courses and each candidate links its own official page (see eshare_api)."""
    budget = collection_network.api_budget(eshare_api.Budget, eshare_api.COLLECT_LIMIT)
    picked, counts = eshare_api.education_candidates(eshare_api.key(), now, source["domains"], budget)
    print("eshare api: " + " ".join(f"{k}={v}" for k, v in counts.items()) + f" requests={budget.used}", file=sys.stderr)
    if not picked:
        raise ValueError("No usable Sharenuri courses; manual review required")
    # Infrastructure is free; course fees do not restrict discovery and freeYn is not a verified fee status.
    return [dict(source=source["id"], url=row["instUrlAddr"], title=eshare_api.title(row),
                 summary=CANDIDATE, needs_recheck=True) for row in picked]


# --- 국가유산청 monthly heritage events ---------------------------------------------------
HERITAGE_EVENTS = "https://www.khs.go.kr/cha/openapi/selectEventListOpenapi.do"


class NoEligibleLink(ValueError):
    """목록은 읽었지만 허용된 지역·공식 상세 링크가 없다."""


def parse_heritage_events(body):
    try:
        root = ET.fromstring(body)
    except ET.ParseError as error:
        raise ValueError("Invalid heritage XML") from error
    if root.tag.rsplit("}", 1)[-1] != "result":
        raise ValueError("Unexpected heritage event XML")
    rows = []
    for item in root.findall("./{*}item"):
        if any(item.find("{*}"+tag) is None for tag in ("subTitle", "subPath", "sido")):
            raise ValueError("Unexpected heritage item XML")
        value = lambda name: _text((item.findtext("{*}"+name) or "").replace("<br>", " "))
        rows.append(dict(title=value("subTitle"), url=value("subPath"), sido=value("sido"),
                         gugun=value("gugun"), start=value("sDate"), end=value("eDate")))
    return rows


def collect_heritage(source, now):
    robot = _robots(HERITAGE_EVENTS, source["domains"])
    result, seen = [], set()
    parsed = 0
    blocked = False
    months = [(now.year, now.month)]
    if source.get("include_next_month"):
        months.append((now.year + (now.month == 12), now.month % 12 + 1))
    for year, month in months:
        route = f"{HERITAGE_EVENTS}?searchYear={year}&searchMonth={month}"
        _require_allowed(robot, route)
        for row in parse_heritage_events(fetch(route, source["domains"])):
            if row["title"] and row["sido"] and row["url"]:
                parsed += 1
            region = row["sido"] + " " + row["gugun"]
            if source.get("regions") and not any(r in region for r in source["regions"]):
                continue
            # Event links can point to other heritage sites; keep only allow-listed official hosts.
            same_host = urlsplit(row["url"]).hostname == urlsplit(HERITAGE_EVENTS).hostname
            if same_host and not allowed(robot, row["url"], AGENT):
                blocked = True
                continue
            if (row["title"] and official(row["url"], source["domains"]) and row["url"] not in seen):
                seen.add(row["url"])
                result.append(dict(source=source["id"], url=row["url"], title=f"[국가유산] {row['title']}"[:240],
                                   summary=CANDIDATE, needs_recheck=True))
    if not result:
        if blocked:
            raise ValueError("robots disallows heritage detail")
        if parsed:
            raise NoEligibleLink("No linkable heritage events in configured regions")
        raise ValueError("No usable heritage rows; manual review required")
    return result


def collect(source, now):
    kind = source["collector"]
    if kind in ("mmca_exhibitions", "museum_exhibitions"):
        from . import exhibitions
        with timeout_stage("robots"):
            robot = _robots(source["routes"][0], source["domains"])
        with timeout_stage("listing"):
            return exhibitions.collect(source, now, robot)
    if kind == "sh_notice":
        return collect_sh(source)
    if kind == "eshare":
        return collect_eshare(source, now)
    if kind == "heritage_events":
        return collect_heritage(source, now)
    raise ValueError("Unknown collector")
