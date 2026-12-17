import { test } from 'node:test';
import assert from 'node:assert/strict';
import { adapt, groupBenefits, type Benefit } from '../src/benefits.ts';
import { reviewPairs } from '../src/benefitGroups.ts';
import { item, snapshot, NOW } from './fixtures.ts';

const card = (n:number, overrides:Record<string,unknown>={}) =>
  adapt(snapshot([item({url:'https://mediahub.seoul.go.kr/archives/'+n,
    title:'‘별빛 정원’ 안내',summary:'시립공원 별빛 정원 야간 관람',...overrides})]),NOW).items[0];

test('표기만 다른 제목과 같은 조건은 순서와 관계없이 같은 대표 원문으로 묶는다',()=>{
  const a=card(1), b=card(2,{title:"'별빛 정원' 안내"});
  assert.deepEqual(groupBenefits([b,a]),[[a,b]]);
  assert.deepEqual(groupBenefits([a,b]),[[a,b]]);
  assert.deepEqual(reviewPairs([a]),[]);
});

test('대상, 회차, 금액, 장소, 지역, 기간이 다른 안내는 합치지 않는다',()=>{
  const a=card(1);
  for(const change of [{labels:{audience:'청년'}},{title:'‘별빛 정원’ 2차 안내'},
      {summary:'시립공원 별빛 정원 5천 원 할인'},{conditions:'참여비 만 원'},
      {summary:'다른 공원 별빛 정원 야간 관람'},{districts:['종로구']},{valid_from:'2026-11-02'}]){
    assert.equal(groupBenefits([a,card(2,change)]).length,2);
  }
});

test('사업명이 제목과 요약에 나뉘어도 지역·비용 표기 충돌을 찾으며 다른 회차와 대상은 제외한다',()=>{
  const a=card(1,{labels:{},districts:['중구']});
  const b=card(2,{title:'공원 소식',summary:"시립공원 '별빛 정원' 개방",labels:{},districts:['종로구'],fee_status:'free'});
  const pairs=reviewPairs([a,b]);
  assert.equal(pairs.length,1);
  assert.deepEqual(pairs[0].differences,['지역','비용']);
  for(const change of [{title:'2차 공원 소식'},{valid_from:null},{valid_until:'2026-11-08'},
      {labels:{audience:'구민 한정'}},{source:'culture'},{summary:'별개의 소식'}]){
    assert.deepEqual(reviewPairs([a,{...b,...change} as Benefit]),[]);
  }
});

test('지역 한정 프로그램과 다른 장소의 동명 강좌는 지역 충돌이 아니다',()=>{
  const a=card(1,{summary:'강서도서관 독서 행사',districts:['강서구']});
  const b=card(2,{summary:'송파도서관 독서 행사',districts:['송파구']});
  assert.deepEqual(reviewPairs([a,b]),[]);
  assert.deepEqual(reviewPairs([a,{...b,summary:'구민 한정 독서 행사'}]),[]);
});
