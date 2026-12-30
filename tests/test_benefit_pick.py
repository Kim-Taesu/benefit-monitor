import json
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from benefit_monitor import benefit_pick as bp
from benefit_monitor.store import load, save

NOW = datetime.fromisoformat('2026-11-14T07:00:00+09:00')


def row(source, url, title, summary, conditions, fee, valid_from=None, valid_until=None, deadline_at=None, labels=None):
    return dict(source=source, url=url, title=title, summary=summary, conditions=conditions, districts=[],
                verified_at='2026-11-04T20:11:09+09:00', valid_from=valid_from, valid_until=valid_until,
                deadline_at=deadline_at, validity_kind='fixed' if valid_until else 'ongoing', fee_status=fee,
                needs_recheck=False, payment_terms={}, labels=labels or {}, review={'kind': 'human'},
                display_until='2026-11-18T20:11:09+09:00')


# Real 2026-11-14 rows from briefing-data (trimmed to the fields the pick reads).
COGPE = row('seoul', 'https://mediahub.seoul.go.kr/archives/2019868', "최대 15% 할인! 서울사랑상품권 '코.그.페' 행사",
            '서울사랑상품권 결제 추가 5% 페이백',
            '10월29일~11월15일 광역·25개 구 서울사랑상품권 결제액의 추가 5% 페이백. 기존 보유 대상 상품권도 포함. 별도 신청 없이 10월 결제분은 '
            '11월20일, 11월 결제분은 12월20일 상품권 지급 예정. 구매 할인·기존 페이백은 상품권별로 달라 모두 15% 혜택이 아님. 구매비용 발생.',
            'paid', '2026-10-29', '2026-11-15', labels={'category': '할인·적립', 'region': '서울', 'action': '결제 시 적용'})
BUS = row('seoul', 'https://mediahub.seoul.go.kr/archives/2019836', '청계 A01 무료 야간 자율주행버스',
          '평일 저녁 청계광장~광장시장 무료 자율주행버스',
          '평일 19:00~23:50 운행 안내(주말·공휴일 미운행), 청계광장 출발 막차 23:00. 30분 간격 하루9회, 최대8명 탑승.', 'free',
          '2026-10-22', labels={'category': '생활지원', 'region': '서울 청계광장~광장시장', 'action': '바로 이용'})
ROOM = row('seoul', 'https://mediahub.seoul.go.kr/archives/2019121', "완벽 방음에 최신 장비 갖춘 '화상면접실'이 무료! '서울청년센터 성북'",
           '성북청년센터 화상면접실 무료 이용',
           '서울 생활권 19~39세 청년. 공공서비스예약 신청 후 승인 및 신분 확인 필요. 평일10~21시·토10~16시, 월5회·하루1회 최대4시간.', 'free',
           labels={'category': '생활지원', 'region': '서울 성북구', 'action': '신청·예약 필요'})
YOGA = row('eshare', 'https://www.eshare.go.kr/UserPortal/Upv/UprResrcEdu/index.do?rsrc_no=EJ29L5730846&rsrc_dcd=CPS001.006',
           '[공유누리] 요가(오전2반) · 서울 성북구 종암로25길 29 (종암동)', '서울 성북구 종암동 자치회관 요가(오전2반) 강좌, 월·수·금 11:00~12:00',
           '방문시 요금납부; 예약승인 후 공공목적 취소 가능. 비용: 기본요금 25,000원, 강좌 수강료 75,000원(분기). 결제 조건: 방문시 요금납부',
           'paid')
ITEMS = [YOGA, ROOM, BUS, COGPE]
CID, BID, RID, YID = (bp.item_id(r) for r in (COGPE, BUS, ROOM, YOGA))
SUMMARY = '서울사랑상품권 추가 페이백 행사로 결제를 챙겨 보고, 청계 야간 자율주행버스도 타 보세요.'


def draft(summary=SUMMARY, picks=None):
    return dict(summary=summary, picks=picks if picks is not None else [
        dict(id=CID, line='결제액 추가 페이백, 상품권 구매 필요'), dict(id=BID, line='야간 자율주행버스 체험'), dict(id=RID, line='화상면접실 이용')])


def stored(day='2026-11-14', generated=NOW, source='ai', summary=SUMMARY, picks=None):
    if picks is None:
        picks = draft()['picks'] if source == 'ai' else [dict(id=CID, line=None)]
    return dict(schema_version=1, generated_at=generated.isoformat(), day=day, source=source,
                summary=summary if source == 'ai' else None, picks=picks)


def one(cid, line):
    # The summary names 서울사랑상품권, so it may only be used when that benefit is among the picks.
    others = [dict(id=BID, line='야간 자율주행버스 체험'), dict(id=RID, line='화상면접실 이용')]
    others = [p for p in others if p['id'] != cid] + [dict(id=YID, line='종암동 요가 강좌')]
    return draft(summary=SUMMARY if cid == CID else '서울에서 챙겨 볼 만한 혜택 몇 가지를 골라 보았어요 확인하세요.',
                 picks=[dict(id=cid, line=line)] + others[:2])


HOST = bp.host(ITEMS, NOW)


class HostTests(unittest.TestCase):
    def test_item_id(self):
        self.assertEqual(len(CID), 12)
        self.assertEqual(CID, bp.item_id(dict(source='seoul', url=COGPE['url'])))

    def test_host_orders_by_deadline(self):
        self.assertEqual(HOST['candidates'][0]['title'], COGPE['title'])
        self.assertEqual((HOST['schema_version'], HOST['mode'], HOST['synthetic'], HOST['day']),
                         ('benefit-input-v1', 'api_agent', False, '2026-11-14'))
        rest = [c['title'] for c in HOST['candidates'][1:]]
        self.assertEqual(rest, sorted(rest))
        first = HOST['candidates'][0]
        self.assertEqual((first['category'], first['region'], first['fee_status']), ('할인·적립', '서울', 'paid'))
        self.assertLessEqual(len(first['conditions']), 200)
        long = dict(COGPE, conditions=COGPE['conditions'] + '가' * 100)
        self.assertEqual(len(bp.host([long, BUS, ROOM], NOW)['candidates'][0]['conditions']), 200)
        self.assertGreater(len(bp._rows([long], NOW)[0]['conditions']), 200)  # only the model copy is trimmed

    def test_host_none_below_minimum(self):
        self.assertIsNone(bp.host(ITEMS[:2], NOW))

    def test_ended_items_are_not_candidates(self):
        later = datetime.fromisoformat('2026-11-16T07:00:00+09:00')
        self.assertNotIn(COGPE['title'], [c['title'] for c in bp.host(ITEMS, later)['candidates']] if bp.host(ITEMS, later) else [])


class ReviewTests(unittest.TestCase):
    def test_review_ok(self):
        self.assertEqual(bp.review(draft(), HOST), [])

    def test_max_percent_rejected(self):
        self.assertIn('claim', bp.review(one(CID, '최대 15% 할인'), HOST))

    def test_price_words_are_allowed(self):
        # 2026-11-18 user decision: summary and lines may talk about cost (free or paid); the page still shows
        # each line's fee_status from the data. Only spelled-out amounts stay banned, as numbers.
        for line in ('결제 비용이 들어요', '상품권 구매 필요', '결제 면제는 아니에요', '반액 페이백', '부담 없이',
                     '입장료 안내', '절반 가격', '돈으로 받아요', '참가비 있음'):
            self.assertEqual(bp.review(one(CID, line), HOST), [], line)
        for line in ('무료 버스', '공짜로 타는 버스', '무상 운행 버스', '무료, 비용 없어요', '부담 없이 타는 무료 버스',
                     'FREE 버스', '비용이 없어요', '돈 안 들어요', '결제 없이 타요'):
            self.assertEqual(bp.review(one(BID, line), HOST), [], line)
        for summary in ('서울사랑상품권 행사와 청계 무료 야간 자율주행버스를 챙겨 보세요.',
                        '서울사랑상품권 행사는 결제 비용이 들고 화상면접실은 무료예요 확인해 보세요.'):
            self.assertEqual(bp.review(draft(summary=summary), HOST), [], summary)

    def test_line_must_not_call_a_paid_benefit_free(self):
        # A line belongs to one benefit, and the page shows its fee_status right beside it: "무료" on a paid or
        # unknown benefit contradicts the data (evaluation case B02).
        for cid, line in ((CID, '무료 버스'), (YID, '무료 요가 강좌'), (CID, '공짜 수업'), (YID, '무상 지원'),
                          (CID, 'FREE 혜택'), (CID, '비용이 없어요'), (YID, '돈 안 들어요'), (CID, '결제 없이 이용'),
                          (YID, '비용 안 들어요')):
            self.assertIn('free', bp.review(one(cid, line), HOST), line)

    def test_spelled_out_amounts_are_numbers(self):
        for line in ('오 퍼센트 할인', '천원', '만 원 할인', '삼억 원'):
            self.assertIn('number', bp.review(one(CID, line), HOST), line)

    def test_plain_lines_pass(self):
        for line in ('시민 프로그램 안내', '돈가스 체험', '프로젝트 참여', '프로모션 소개', '돈암동 센터', '부담스럽게 느끼지 않게'):
            self.assertEqual(bp.review(one(BID, line), HOST), [], line)
        self.assertEqual(bp.review(one(CID, '결제액 추가 페이백, 상품권으로 받아요'), HOST), [])
        self.assertEqual(bp.review(one(BID, '야간 자율주행버스 체험'), HOST), [])

    def test_summary_distinguishes_names_from_particles_and_parts_of_words(self):
        for title, phrase in [("'광화문 마켓'에서 즐기는 크리스마스", '서울광장에서 스케이트를'),
                              ('서울광장 겨울 나들이', '겨울숲 체험을'),
                              ('미리 살수록 커지는 상품권', '미리내집을'),
                              ('전시 연계 해설', '전시해설을'),
                              ('시니어 동행상점', '시니어핏을')]:
            host = bp.host([dict(YOGA, title=title), ROOM, BUS, dict(COGPE, title=phrase)], NOW)
            self.assertEqual(bp.review(draft(summary=phrase+' 즐기고 화상면접실도 살펴보세요.'), host), [], title)
        host = bp.host([dict(YOGA, title="'광화문 마켓'에서 즐기는 크리스마스"), ROOM, BUS, COGPE], NOW)
        for word in ['광화문 마켓에서', '광화문 마켓도']:
            self.assertIn('summary_item', bp.review(draft(summary=word+' 야간 자율주행버스와 함께 즐겨 보세요.'), host))

    def test_shared_location_and_generic_terms_are_not_other_event_names(self):
        cases = [
            ("'광화문 마켓'에서 즐기는 크리스마스", '광화문에 숨은 어린이 역사탐험대', '광화문에서 어린이 역사탐험대를'),
            ('서울광장 겨울 나들이', '겨울에도 찜! 하늘전망대', '겨울에도 하늘전망대를'),
            ('할인 시니어 동행상점', '이마트 선물세트', '이마트 할인 선물세트를'),
            ('상설 심폐소생술 교육', '서울하수도과학관 전시해설', '서울하수도과학관 상설 전시해설을'),
            ('수원 도자기 공방', '성곽 걷기', '수원에서 성곽 걷기를'),
        ]
        for other, title, phrase in cases:
            host = bp.host([dict(YOGA, title=other), ROOM, BUS,
                            dict(COGPE, title=title, summary='수원에서 진행하는 성곽 걷기')], NOW)
            self.assertEqual(bp.review(draft(summary=phrase+' 살펴보세요. 화상면접실도 있어요.'), host), [], phrase)
        host = bp.host([dict(YOGA, title=cases[0][0]), ROOM, BUS, dict(COGPE, title=cases[0][1])], NOW)
        self.assertIn('summary_item', bp.review(draft(summary='광화문 마켓에서 어린이 역사탐험대도 살펴보세요.'), host))

    def test_summary_names_unpicked_benefit(self):
        bad = bp.review(draft(summary='화상면접실은 무료로 쓰고 요가 강좌도 무료예요 확인해 보세요.',
                              picks=[dict(id=RID, line='화상면접실 이용'), dict(id=BID, line='버스 체험'), dict(id=CID, line='상품권으로 받아요')]), HOST)
        self.assertTrue({'free', 'summary_item'} & set(bad), bad)
        self.assertIn('summary_item', bp.review(draft(summary='청계 A01 야간 자율주행버스와 종암동 자치회관 요가(오전2반) 안내예요.'), HOST))

    def test_eligibility_and_stock_words(self):
        self.assertIn('claim', bp.review(draft(summary='서울사랑상품권 페이백은 누구나 결제하면 되니 챙기세요.'), HOST))
        for word in ('누구든', '전원', '반드시', '신청하면', '바로 받아요', '모두 받아요'):
            self.assertIn('claim', bp.review(one(BID, '무료, ' + word), HOST), word)
        self.assertIn('claim', bp.review(one(BID, '무료, 받을 수 있어요'), HOST))
        for word in ('남은 자리', '잔여석', '소진 전까지', '자리 있음'):
            self.assertIn('stock', bp.review(one(BID, '무료, ' + word), HOST), word)
        self.assertNotIn('stock', bp.review(one(BID, '무료, 마감 임박'), HOST))

    def test_no_digits_or_relative_time(self):
        for line in ('11/15 시작, 결제 구매', '11/15 부터 구매 5% 페이백', '15% 할인, 구매', '이번 주 일요일까지 구매', '내일까지 결제',
                     '５만원 구매', '모레 결제', '다음주 구매', '주말 구매', '월말까지 결제', '연말 구매', '오늘 결제'):
            self.assertIn('number', bp.review(one(CID, line), HOST), line)
        for text in ('11/15에 끝나요 서울사랑상품권 결제', '이번 주말 서울사랑상품권 결제를 챙기세요 꼭이요'):
            self.assertIn('number', bp.review(draft(summary=text), HOST), text)

    def test_urgency_words_rejected(self):
        # The page shows the deadline; text never pushes (2026-11-14 review).
        for word in ('마감 임박', '곧 끝나요', '곧끝나요', '곧 마감', '막바지', '서두르세요', '서둘러 신청', '서둘러요', '마지막 기회', '놓치기 전에', '놓치기전에'):
            self.assertIn('urgency', bp.review(one(BID, '버스 체험, ' + word), HOST), word)
        self.assertIn('urgency', bp.review(draft(summary='서울사랑상품권 페이백 행사가 곧 끝나니 결제를 챙겨 보세요.'), HOST))
        self.assertEqual(bp.review(draft(), HOST), [])

    def test_control_characters_are_markup(self):
        for ch in ('\t', '\x00', '\x1f'):
            self.assertIn('markup', bp.review(one(BID, f'버스{ch}체험'), HOST), repr(ch))

    def test_shape_ids_lengths_and_markup(self):
        self.assertEqual(bp.review({'summary': SUMMARY}, HOST), ['draft_shape'])
        self.assertEqual(bp.review(draft(picks=[dict(id=CID, line='x', extra=1)]), HOST), ['draft_shape'])
        self.assertIn('picks_count', bp.review(draft(picks=draft()['picks'][:2]), HOST))
        self.assertIn('picks_unknown', bp.review(one('zzz', '무료'), HOST))
        self.assertIn('picks_duplicate', bp.review(draft(picks=[dict(id=BID, line='무료')] * 3), HOST))
        self.assertIn('line_length', bp.review(one(BID, '무료' * 30), HOST))
        self.assertIn('line_length', bp.review(one(BID, ''), HOST))
        self.assertIn('summary_length', bp.review(draft(summary='짧아요'), HOST))
        self.assertIn('markup', bp.review(one(BID, '무료 <b>'), HOST))
        self.assertIn('markup', bp.review(draft(summary=SUMMARY + ' https://x.kr'), HOST))


# Real 2026-11-19 titles. That day's summary was dropped for "5060 세대" copied from the first one.
NEXT = row('seoul', 'https://mediahub.seoul.go.kr/archives/2020100', "5060세대의 경험이 인사이트로…'넥스트아카데미' 특강 신청하세요!",
           '서울시민대학 5060세대 특강', '서울시민대학 특강 신청', 'free')
FUN = row('seoul', 'https://mediahub.seoul.go.kr/archives/2020101', "'펀스테이션' 9호점 신목동역에 오픈! 러너지원공간·스크린 파크골프장",
          '양천구 펀스테이션 개관', '러너지원공간 이용', 'free')
SHORT = row('seoul', 'https://mediahub.seoul.go.kr/archives/2020028', "서울의 매력에 '숏' 빠져봐! 60초 숏폼 공모전…총상금 1천만원",
            '서울 홍보 숏폼 공모전', '11월 27일까지 접수', 'free', valid_until='2026-11-27')
NAMED = bp.host([NEXT, FUN, SHORT, BUS, ROOM], NOW)
NID, FID, SID = (bp.item_id(r) for r in (NEXT, FUN, SHORT))


def named(summary, picks):
    return dict(summary=summary, picks=[dict(id=i, line=l) for i, l in picks])


class NameNumberTests(unittest.TestCase):
    """2026-11-19 (user "123 진행"): a number glued to a name in the benefit's own title may be copied."""

    def test_numbers_that_name_the_benefit_in_its_title_pass(self):
        for picks in (((NID, '5060 세대 특강'), (FID, '9호점 러너지원공간'), (BID, '야간 자율주행버스 체험')),
                      ((NID, '5060세대가 듣는 특강'), (FID, '펀스테이션 9호점'), (RID, '화상면접실 이용'))):
            self.assertEqual(bp.review(named('넥스트아카데미 특강과 펀스테이션 새 지점을 둘러보세요.', picks), NAMED), [], picks)
        summary = '넥스트아카데미에서 5060세대 특강을 듣고 펀스테이션 9호점도 들러 보세요.'
        self.assertEqual(bp.review(named(summary, ((NID, '시민대학 특강'), (FID, '러너지원공간'), (BID, '버스 체험'))), NAMED), [])

    def test_dates_amounts_durations_and_other_benefits_numbers_stay_banned(self):
        base = ((NID, '시민대학 특강'), (FID, '러너지원공간'))
        for line in ('60초 숏폼 공모전', '총상금 1천만원 공모전', '11월 접수 공모전', '5060세대 공모전'):
            self.assertIn('number', bp.review(named('넥스트아카데미 특강을 챙겨 보세요 확인하세요.', base + ((SID, line),)), NAMED), line)
        # A title number used for a benefit whose title does not have it.
        self.assertIn('number', bp.review(named('넥스트아카데미 특강을 챙겨 보세요 확인하세요.', base + ((BID, '9호점 버스'),)), NAMED))
        # In the summary, only the picked benefits' title numbers count.
        self.assertIn('number', bp.review(named('넥스트아카데미와 펀스테이션 9호점을 챙겨 보세요.',
                                                ((NID, '시민대학 특강'), (BID, '버스 체험'), (RID, '면접실'))), NAMED))
        # A percent in a title is an amount, not a name (COGPE: "최대 15% 할인").
        self.assertIn('number', bp.review(one(CID, '15% 할인 결제'), HOST))


class PublicTests(unittest.TestCase):
    def test_public_fills_source_url(self):
        pick = bp.public(stored(), ITEMS, [], NOW)
        self.assertEqual((pick['source'], pick['summary']), ('ai', SUMMARY))
        by_id = {bp.item_id(r): r for r in ITEMS}
        for line in pick['picks']:
            self.assertEqual(set(line), {'id', 'source', 'url', 'line'})
            self.assertEqual((line['source'], line['url']), (by_id[line['id']]['source'], by_id[line['id']]['url']))

    def test_public_accepts_its_own_output(self):
        # Snapshot and admin republish re-check an already public pick (lines carry source/url).
        first = bp.public(stored(), ITEMS, [], NOW)
        again = bp.public(first, ITEMS, [], NOW)
        self.assertEqual(again, first)
        self.assertEqual(again['source'], 'ai')
        forged = deepcopy(first)
        forged['picks'][0]['url'] = 'https://example.com/other'
        self.assertEqual(bp.public(forged, ITEMS, [], NOW)['source'], 'rule')

    def test_public_drops_missing_items(self):
        pick = bp.public(stored(), [r for r in ITEMS if r is not COGPE], [], NOW)
        self.assertEqual(pick['source'], 'rule')
        self.assertIsNone(pick['summary'])
        self.assertEqual(len(pick['picks']), 3)
        self.assertTrue(all(p['line'] is None for p in pick['picks']))

    def test_public_removes_one_line_and_summary_keeps_enough_lines(self):
        extra = row('seoul', 'https://x.kr/1', '제철 차 학습라운지', '무료 교육 운영', '16개 프로그램 무료 운영', 'free')
        four = draft(picks=draft()['picks'] + [dict(id=bp.item_id(extra), line='학습라운지 교육')])['picks']
        items = [r for r in ITEMS + [extra] if r is not COGPE]
        pick = bp.public(stored(picks=four), items, [], NOW)
        self.assertEqual(pick['source'], 'ai')
        self.assertIsNone(pick['summary'])
        self.assertEqual([p['id'] for p in pick['picks']], [BID, RID, bp.item_id(extra)])

    def test_public_is_idempotent_after_a_dropped_line(self):
        extra = row('seoul', 'https://x.kr/1', '제철 차 학습라운지', '무료 교육 운영', '16개 프로그램 무료 운영', 'free')
        four = draft(picks=draft()['picks'] + [dict(id=bp.item_id(extra), line='학습라운지 교육')])['picks']
        items = [r for r in ITEMS + [extra] if r is not COGPE]
        first = bp.public(stored(picks=four), items, [], NOW)
        self.assertEqual((first['source'], first['summary']), ('ai', None))
        self.assertEqual(bp.public(first, items, [], NOW), first)
        self.assertEqual(bp.public(bp.public(first, items, [], NOW), items, [], NOW), first)

    def test_old_rule_pick_is_rebuilt_from_current_candidates(self):
        weeks = datetime.fromisoformat('2026-12-05T07:00:00+09:00')
        items = ITEMS + [row('seoul', f'https://x.kr/{i}', f'혜택 번호 {i}', '요약', '조건', 'free') for i in range(3)]
        old = stored(source='rule', picks=[dict(id=CID, line=None), dict(id=BID, line=None)])
        pick = bp.public(old, items, [], weeks)
        expected = bp._fill(bp.rule_pick(bp._input(bp._rows(items, weeks), weeks), weeks), items)
        self.assertEqual(pick, expected)
        self.assertEqual(pick['day'], '2026-12-05')
        self.assertNotIn(CID, [p['id'] for p in pick['picks']])

    def test_stale_and_mute(self):
        old = bp.public(stored(generated=NOW - timedelta(hours=37)), ITEMS, [], NOW)
        self.assertEqual((old['source'], old['summary']), ('rule', None))
        mute = [{'kind': 'benefit_pick_text', 'day': '2026-11-14'}]
        pick = bp.public(stored(), ITEMS, mute, NOW)
        self.assertEqual((pick['source'], pick['summary']), ('rule', None))
        self.assertTrue(all(set(p) == {'id', 'source', 'url', 'line'} for p in pick['picks']))
        other = [{'kind': 'benefit_pick_text', 'day': '2026-11-13'}]
        self.assertEqual(bp.public(stored(), ITEMS, other, NOW)['source'], 'ai')
        self.assertEqual(bp.apply_mute(stored(), ITEMS, mute, NOW)['source'], 'rule')

    def test_public_rejects_bad_shape_and_future(self):
        self.assertIsNone(bp.public(None, ITEMS, [], NOW))
        self.assertIsNone(bp.public(dict(stored(), extra=1), ITEMS, [], NOW))
        self.assertIsNone(bp.public(stored(generated=NOW + timedelta(hours=1)), ITEMS, [], NOW))
        self.assertIsNone(bp.public(stored(), [], [], NOW))
        self.assertIsNone(bp.public(stored(), ITEMS[:2], [], NOW))  # below the 3-line floor

    def test_public_rereviews_against_current_items(self):
        bad = stored(picks=[dict(id=CID, line='결제액 추가 페이백'), dict(id=BID, line='누구나 타는 버스'), dict(id=RID, line='화상면접실 이용')])
        self.assertEqual(bp.public(bad, ITEMS, [], NOW)['source'], 'rule')

    def test_rule_pick_order_and_size(self):
        many = ITEMS + [row('seoul', f'https://x.kr/{i}', f'혜택 번호 {i}', '요약', '조건', 'free') for i in range(5)]
        rule = bp.rule_pick(bp.host(many, NOW), NOW)
        self.assertEqual((rule['source'], rule['summary'], rule['day']), ('rule', None, '2026-11-14'))
        self.assertEqual(len(rule['picks']), 5)
        self.assertEqual(rule['picks'][0], dict(id=CID, line=None))


class RefreshTests(unittest.TestCase):
    def run_refresh(self, invoke_result=None, model=None, execute=True, root=None, items=ITEMS, now=NOW):
        if root is None:
            tmp = tempfile.TemporaryDirectory(dir=Path(bp.__file__).resolve().parents[1])
            self.addCleanup(tmp.cleanup)
            root = Path(tmp.name)
        calls = []

        def invoke(r, kind, path, variant=None):
            # 2026-11-25: the regular benefit pick runs with adaptive-high (pick_common.REGULAR_VARIANTS).
            self.assertEqual(variant, 'adaptive-high')
            calls.append((kind, json.loads(Path(path).read_text())))
            self.assertEqual(load(root / 'cache/benefit_pick/days.json', {})['days']['2026-11-14']['status'], 'attempted')
            if model is not None:
                save(root / '.tools/claude-trial/live/runs/run1/result.json', model)
            return invoke_result or {'status': 'validated_draft', 'run_id': 'run1'}
        with patch.object(bp, 'invoke', side_effect=invoke), patch.object(bp, 'TRIAL_RUNS', root / '.tools/claude-trial/live/runs'):
            result = bp.refresh(root, now, execute=execute, items=items)
        return result, calls, load(root / 'cache/benefit_pick/pick.json', None), root

    def test_refresh_one_call_a_day(self):
        result, calls, pick, root = self.run_refresh(model=draft())
        self.assertEqual([k for k, _ in calls], ['benefit'])
        self.assertEqual(calls[0][1], HOST)
        self.assertEqual((pick['source'], pick['summary'], result['source']), ('ai', SUMMARY, 'ai'))
        result, calls, pick, _ = self.run_refresh(root=root, model=draft())
        self.assertEqual((calls, pick['source']), ([], 'ai'))

    def test_refresh_rule_on_rejected_and_review_failure(self):
        result, calls, pick, root = self.run_refresh(invoke_result={'status': 'rejected_draft', 'run_id': None})
        self.assertEqual((pick['source'], len(calls)), ('rule', 1))
        _, calls, pick, _ = self.run_refresh(root=root)
        self.assertEqual((calls, pick['source']), ([], 'rule'))
        result, _, pick, _ = self.run_refresh(model=one(CID, '최대 15% 할인'))
        self.assertEqual(pick['source'], 'rule')
        self.assertIn('claim', result['errors'])

    def test_summary_only_conflict_salvages_checked_lines_without_second_call(self):
        for line, expected in [('화상면접실 이용', 'ai'), ('종암동 요가 강좌', 'rule'), ('누구나 이용', 'rule')]:
            with self.subTest(line=line), tempfile.TemporaryDirectory(dir=Path(bp.__file__).resolve().parents[1]) as tmp:
                root = Path(tmp)
                run = root / '.tools/claude-trial/live/runs' / ('a' * 64)
                bad = draft(summary='종암동 요가 강좌와 화상면접실을 함께 살펴보세요.')
                bad['picks'][2]['line'] = line
                save(run / 'input.json', HOST)
                save(run / 'validation.json', {'valid': False, 'errors': bp.review(bad, HOST)})
                save(run / 'normalized-output.json', bad)
                result, calls, pick, _ = self.run_refresh(root=root, invoke_result={'status':'rejected_draft','run_id':'a' * 64})
                self.assertEqual((len(calls), pick['source'], pick['summary']), (1, expected, None))
                self.assertNotIn('요가', str(result))
                if expected == 'ai':
                    self.assertIn('summary:'+YID+':word', result['detail'])
                    self.assertEqual(pick['picks'], bad['picks'])
                    self.assertEqual(bp.public(pick, ITEMS, [], NOW)['source'], 'ai')
                    self.assertEqual(bp.public(pick, ITEMS, [dict(kind=bp.TAKEDOWN_KIND, day=HOST['day'])], NOW)['source'], 'rule')

    def test_rejected_summary_cannot_reuse_different_candidate_input(self):
        with tempfile.TemporaryDirectory(dir=Path(bp.__file__).resolve().parents[1]) as tmp:
            root = Path(tmp)
            run = root / '.tools/claude-trial/live/runs' / ('b' * 64)
            save(run / 'validation.json', {'valid': False, 'errors': ['summary_item']})
            save(run / 'input.json', dict(HOST, day='2026-11-13'))
            save(run / 'normalized-output.json', draft(summary='종암동 요가 강좌와 화상면접실을 함께 살펴보세요.'))
            result, _, pick, _ = self.run_refresh(root=root, invoke_result={'status':'rejected_draft','run_id':'b' * 64})
            self.assertEqual((pick['source'], result['detail']), ('rule', ['input_mismatch']))

    def test_refresh_reports_why_a_draft_was_rejected(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(bp.__file__).resolve().parents[1])
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        run = root / '.tools/claude-trial/live/runs/run2'
        save(run / 'validation.json', {'valid': False, 'errors': ['claim']})
        save(run / 'rejected-result.json', one(CID, '누구나 받아요'))
        result, _, pick, _ = self.run_refresh(root=root, invoke_result={'status': 'rejected_draft', 'run_id': 'run2'})
        self.assertEqual((pick['source'], result['errors'], result['detail']), ('rule', ['claim'], []))

    def test_no_spend_without_execute(self):
        _, calls, pick, _ = self.run_refresh(execute=False)
        self.assertEqual((calls, pick['source']), ([], 'rule'))

    def test_few_items_give_no_candidates(self):
        result, calls, pick, _ = self.run_refresh(items=[])
        self.assertEqual((result['status'], calls, pick), ('no_candidates', [], None))
        result, calls, pick, _ = self.run_refresh(items=ITEMS[:2])  # below the 3-line floor: no card, no paid call
        self.assertEqual((result['status'], calls, pick), ('no_candidates', [], None))

    def test_missing_report_means_no_candidates_and_no_call(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(bp.__file__).resolve().parents[1])
        self.addCleanup(tmp.cleanup)
        with patch.object(bp, 'invoke') as mocked, patch('benefit_monitor.publish.payload', side_effect=ValueError('no report')):
            result = bp.refresh(Path(tmp.name), NOW, execute=True)
        self.assertEqual(result['status'], 'no_candidates')
        mocked.assert_not_called()


if __name__ == '__main__':
    unittest.main()
