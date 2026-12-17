import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cardContent } from '../src/cardContent.ts';
import { item } from './fixtures.ts';

test('제목과 요약을 분리해도 대상, 최대치, 지급 단위와 예외 조건을 자르지 않는다', () => {
  for (const [title,summary] of [
    ['장기안심주택 모집','선정된 무주택 가구는 보증금에 따라 최대 7,000만 원을 무이자로 지원받을 수 있다.'],
    ['식사 인증 행사','참여 식당에서 식사하고 사진과 영수증을 올리면 승인 미션당 2,000포인트를 받는다.'],
    ['건강 검진','해당 지역의 주민 중 대상자만 신청할 수 있고, 일부 검사는 본인 부담이다.'],
  ]) {
    assert.deepEqual(cardContent(item({title,summary})), {heading:title, description:summary});
  }
});

test('보다 짧은 요약은 반복하지 않고, 조건 없는 금액을 제목으로 승격하지 않는다',()=>{
  const summary='일부 품목을 지정 카드로 결제하는 회원에게만 최대 30% 할인';
  assert.deepEqual(cardContent(item({title:'30% 할인',summary})),{heading:summary,description:''});
  assert.deepEqual(cardContent(item()),{heading:item().summary,description:''});
});

test('공유누리 강좌의 지역은 별도 표시하고 강좌명과 수강 조건은 보존한다',()=>{
  const summary='해당 구 거주 어린이가 참여하는 독서논술 프로그램으로 별도 재료비가 있다.';
  assert.deepEqual(cardContent(item({source:'eshare',title:'[공유누리] 독서논술 · 서울특별시 강서구',summary})),
    {heading:'독서논술',description:summary});
});

test('상품권 명칭은 요약과 일치할 때만 제목으로 쓰고 할인율과 한도는 함께 남긴다',()=>{
  const summary='지역상품권 구매 시 최대 10% 할인, 누적 구매 한도 100만원, 예산 소진 시 종료';
  assert.deepEqual(cardContent(item({title:'지역 상품권 10% 특별 할인',summary})),{heading:'지역 상품권',description:summary});
});

test('앱 이름과 상품권이 떨어져 있는 문장에서도 명칭과 구매 조건을 구분한다',()=>{
  const title='디지털 온누리상품권 10% 특별 할인';
  const summary='디지털온누리 앱에서 상품권을 구매할 때 10% 할인, 예산 소진 시 조기 종료';
  assert.deepEqual(cardContent(item({title,summary})),{heading:'디지털 온누리상품권',description:summary});
  const other=summary.replace('디지털온누리','다른');
  assert.equal(cardContent(item({title,summary:other})).heading,other);
});
