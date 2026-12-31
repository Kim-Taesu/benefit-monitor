"""유통 행사 자동 공개 전 점검. 원문에 없는 날짜나 단위를 추정하지 않는다."""
from datetime import date
import re

SOURCES = {'retail', 'emart24', 'emart24_events'}
REASONS = {'retail_period': '행사 기간과 표시 날짜 불일치',
           'retail_unit': '상품 가격 단위 미확인',
           'retail_payment': '상품별 결제 조건 구분 필요'}

_DAY = r'(?:(\d{4})\s*[년./-]\s*)?(\d{1,2})\s*[월./-]\s*(\d{1,2})\s*일?'
_RANGE = re.compile(r'(?<!\d)' + _DAY + r'\s*(?:\([월화수목금토일]\)\s*)?(?:부터|[~～∼–—])\s*(?:'
                    + _DAY + r'|(\d{1,2})\s*일)')
_UNTIL = re.compile(r'(?<!\d)' + _DAY + r'\s*까지')
_PRICE = re.compile(r'\d[\d,]*\s*원(?!\s*(?:이상|이하|당|할인|적립|환급|쿠폰|상당|캐시백))')
_UNIT = re.compile(r'(?:\d+\s*(?:kg|g|ml|l|그램|킬로그램|개|팩|봉|병|박스|세트|마리|판|통|캔|장|매|입)|'
                   r'(?:개|팩|봉|병|박스|세트|마리|판|통|캔|장|매)당)', re.I)
_EITHER = re.compile(r'카드\s*결제\s*(?:또는|혹은|이나|나|/)[^.,]*포인트\s*적립')


def _matches(value, year, month, day):
    if not value:
        return False
    expected = date.fromisoformat(value)
    return ((not year or int(year) == expected.year)
            and (int(month), int(day)) == (expected.month, expected.day))


def _period(match):
    _, m, d, _, em, ed, short = match.groups()
    return int(m), int(d), int(em or m), int(ed or short)


def _prices(text):
    return {re.sub(r'\D', '', m.group()) for m in _PRICE.finditer(text)}


def _price_evidence(parts, bodies, event):
    # 같은 가격이 나온 원문 문장에 별도 기간·결제 제한이 있으면 상품 문구에도 있어야 한다.
    offers = [(part, _prices(part)) for part in parts]
    if not offers:
        return None
    for body in bodies:
        for line in re.split(r'\n|(?<=[.!?])\s+', body):
            if '원' not in line:
                continue
            prices = _prices(line)
            for part, amounts in offers:
                if not prices.intersection(amounts):
                    continue
                units = {re.sub(r'\s', '', u.lower()) for u in _UNIT.findall(line)}
                if units and not any(re.sub(r'\s', '', u.lower()) in units for u in _UNIT.findall(part)):
                    return 'retail_unit'
                for match in _RANGE.finditer(line):
                    period = _period(match)
                    if period != event and not any(_period(p) == period for p in _RANGE.finditer(part)):
                        return 'retail_period'
                if '행사카드' in line and ('행사카드' not in part or _EITHER.search(part)):
                    return 'retail_payment'
                if '포인트 적립' in line and '포인트 적립' not in part:
                    return 'retail_payment'
    return None


def hold_reason(item, bodies=()):
    if item.get('source') not in SOURCES:
        return None
    summary = item.get('summary') or ''
    end = item.get('valid_until')
    event = None
    for match in _RANGE.finditer(summary):
        event = _period(match)
        y, m, d, ey, em, ed, short = match.groups()
        if (not _matches(item.get('valid_from'), y, m, d)
                or not _matches(end, ey, em or m, ed or short)):
            return 'retail_period'
    if any(not _matches(end, *match.groups()) for match in _UNTIL.finditer(summary)):
        return 'retail_period'

    # 쉼표로 나열된 다른 상품의 단위나 결제 조건을 빌려 쓰지 않는다.
    text = summary + '. ' + (item.get('conditions') or '')
    parts = re.split(r'(?<!\d),|,(?!\d)|[.;\n](?!\d)', text)
    offers = [part for part in parts if _PRICE.search(part)]
    if any(not _UNIT.search(part) for part in offers):
        return 'retail_unit'
    if len(offers) > 1 and _EITHER.search(text):
        return 'retail_payment'
    return _price_evidence(offers, bodies, event)
