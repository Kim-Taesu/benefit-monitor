"""서울 소재 국립 미술관·박물관의 현재 전시 목록. 상세 검증 전 후보만 만든다."""
import json
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urljoin

from .rss import AGENT, fetch
from ..robots import allowed
from ..validation import official


MMCA = 'https://www.mmca.go.kr/exhibitions/'
MUSEUM = 'https://www.museum.go.kr'
MUSEUM_DETAIL = re.compile(r'/MUSEUM/contents/M0202010000\.do\?schM=view&menuId=current&exhiSpThemId=[0-9]+&listType=gallery')


def current(start, end, today):
    try:
        return date.fromisoformat(start) <= today <= date.fromisoformat(end)
    except (TypeError, ValueError):
        return False


def mmca_rows(data, code, venue, today):
    page = json.loads(data)
    if page.get('exhFlag') != '1' or not isinstance(page.get('exhibitionsList'), list):
        raise ValueError('Invalid MMCA current exhibition list')
    if not page['exhibitionsList'] and page.get('paginationInfo', {}).get('totalRecordCount') != 0:
        raise ValueError('Missing MMCA exhibition rows')
    for row in page['exhibitionsList']:
        key = row.get('exhId')
        if (row.get('exhPlaCd') != code or row.get('exhPlaNm') != venue
                or not isinstance(key, str) or not re.fullmatch('[0-9]+', key)
                or not current(row.get('exhStDt'), row.get('exhEdDt'), today)):
            continue
        yield MMCA + 'exhibitionsDetail.do?exhFlag=1&exhId=' + key, venue + '관 전시', row.get('exhTitle')


class MuseumCards(HTMLParser):
    """같은 주소의 포스터와 제목 중 현재전시 라벨 바로 뒤의 제목만 쓴다."""
    def __init__(self):
        super().__init__()
        self.cards = []
        self.reset_card()

    def reset_card(self):
        self.field = self.kind = self.path = self.title = ''
        self.parts = []
        self.active = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get('class') or '').split()
        if tag == 'div' and 'txt' in classes:
            self.reset_card()
        if tag == 'span' and 'label-type' in classes:
            self.field = tag
        elif tag == 'a' and self.active and self.kind:
            self.path = attrs.get('href') or ''
            self.field = tag
        elif tag == 'p' and 'date' in classes and self.title:
            self.field = tag
        else:
            return
        self.parts = []

    def handle_data(self, data):
        if self.field:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag != self.field:
            return
        text = ' '.join(' '.join(self.parts).split())
        self.field = ''
        if tag == 'span':
            if text == '현재전시':
                self.active = True
            elif self.active and text in ('특별전', '테마전'):
                self.kind = text
            else:
                self.reset_card()
        elif tag == 'a':
            self.title = text
        elif tag == 'p':
            if MUSEUM_DETAIL.fullmatch(self.path):
                self.cards.append((self.path, self.kind, self.title, text))
            self.reset_card()


def museum_rows(data, today):
    parser = MuseumCards()
    parser.feed(data.decode('utf-8'))
    parser.close()
    if not parser.cards:
        raise ValueError('No current museum cards found')
    for path, kind, title, period in parser.cards:
        start, _, end = period.partition('~')
        if current(start.strip(), end.strip(), today):
            yield urljoin(MUSEUM, path), kind, title


def collect(source, now, robot):
    domains = source['domains']

    def read(url):
        if not official(url, domains) or not allowed(robot, url, AGENT):
            raise ValueError('Exhibition listing not allowed')
        return fetch(url, domains)

    today = now.date()
    rows = []
    if source['collector'] == 'mmca_exhibitions':
        for code, venue in [('130', '서울'), ('120', '덕수궁')]:
            url = MMCA + 'AjaxExhibitionList.do?searchExhPlaCd=' + code + '&exhFlag=1&sort=1'
            rows.extend(mmca_rows(read(url), code, venue, today))
    else:
        rows.extend(museum_rows(read(source['routes'][0]), today))
    items = {}
    for url, kind, title in rows:
        if (not isinstance(title, str) or not title.strip() or not official(url, domains)
                or not allowed(robot, url, AGENT)):
            continue
        items[url] = dict(source=source['id'], url=url, title=' '.join(title.split())[:240],
                          summary=f"{source['name']} {kind} 목록에서 발견한 전시 후보. 상세 조건 검증 필요.",
                          needs_recheck=True)
    if rows and not items:
        raise ValueError('No eligible exhibition details')
    return list(items.values())
