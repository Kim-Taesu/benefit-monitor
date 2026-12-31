"""목록에서 사라진 축제의 취소 여부만 읽는다. 공개 목록을 수정하지 않는다."""
from html.parser import HTMLParser
from http.client import HTTPException
import json
from pathlib import Path
import time
from urllib.request import Request, build_opener

from . import cost_policy, festivals
from .collectors.rss import AGENT, LIMIT
from .research_probe import NoRedirect
from .robots import allowed, crawl_delay
from .validation import official

MAX_DETAILS = 4
ROBOTS = festivals.BASE + '/robots.txt'


class _Detail(HTMLParser):
    """추천 축제나 소개 문구 대신 해당 포스터의 상태와 제목을 읽는다."""
    def __init__(self):
        super().__init__()
        self.blocks = []
        self.links = []
        self.names = []
        self.states = []
        self.capture = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get('class') or '').split()
        if tag == 'link' and attrs.get('rel') == 'canonical':
            self.links.append(attrs.get('href'))
        if tag in ('section', 'div'):
            self.blocks.append((tag, classes))
        if not (any(t == 'section' and 'poster_title' in c for t, c in self.blocks)
                and any('festival_info' in c for _, c in self.blocks)):
            return
        if tag == 'h2' and attrs.get('id') == 'festival_head':
            self.capture = (tag, self.names, [])
        if tag == 'p' and 'time_num' in classes:
            if (len(self.blocks) >= 2 and 'status_wrap' in self.blocks[-2][1]
                    and {'timer-area', 'cancel'}.issubset(self.blocks[-1][1])):
                self.capture = (tag, self.states, [])
            else:
                self.states.append('')

    def handle_data(self, data):
        if self.capture:
            self.capture[2].append(data)

    def handle_endtag(self, tag):
        if self.capture and self.capture[0] == tag:
            _, values, parts = self.capture
            values.append(' '.join(''.join(parts).split()))
            self.capture = None
        if tag in ('section', 'div') and self.blocks and self.blocks[-1][0] == tag:
            self.blocks.pop()


def cancelled(body, row):
    page = _Detail()
    page.feed(body)
    page.close()
    expected = festivals.DETAIL + row['id']
    return (page.links in ([expected], [expected.replace(festivals.BASE, festivals.BASE + ':443')])
            and page.names == [row['name']] and page.states == ['축제 취소'])


def _read(url):
    cost_policy.budget.consume()
    request = Request(url, headers={'User-Agent': AGENT})
    with build_opener(NoRedirect()).open(request, timeout=10) as response:
        if response.status != 200 or response.url != url:
            raise ValueError('Unexpected response')
        if url != ROBOTS and response.headers.get_content_type() != 'text/html':
            raise ValueError('Expected HTML')
        body = response.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError('Response too large')
        return body.decode('utf-8')


def confirm(rows):
    """robots 1회와 최대 4건. 실패·미확인 항목은 원래 경고에 남긴다."""
    pending = {r['id']: r for r in rows if isinstance(r['id'], str) and festivals.ID.fullmatch(r['id'])
               and r.get('url') == festivals.DETAIL + r['id']}
    if not pending:
        return set()
    confirmed = set()
    try:
        config = json.loads((Path(__file__).resolve().parents[1] / 'sources/kfes.json').read_text(encoding='utf-8'))
        if config['status'] != 'active' or not official(ROBOTS, config['collect']['domains']):
            return confirmed
        rules = _read(ROBOTS)
        delay = crawl_delay(rules, AGENT)
        if delay > 15:
            return confirmed
        for ident, row in list(pending.items())[:MAX_DETAILS]:
            url = festivals.DETAIL + ident
            if not allowed(rules, url, AGENT):
                continue
            if delay:
                time.sleep(delay)
            if cancelled(_read(url), row):
                confirmed.add(ident)
    except (OSError, HTTPException, ValueError, RuntimeError, KeyError):
        # 같은 호스트에 연속으로 실패 요청을 보내지 않는다.
        pass
    return confirmed
