import {test} from 'node:test';
import assert from 'node:assert/strict';
import {cartTotals,ownFunds} from '../src/planning.ts';
import {reminders} from '../src/calendar.ts';
import {recruitmentStatus} from '../src/health.ts';
import {readPins,writePins} from '../src/localPins.ts';
import type {PriceRow} from '../src/groceries.ts';
test('동일 규격의 주간 차액만 계산하고 누락과 비정상 수량을 구분한다',()=>{
 const row={current:3000,currentLabel:'당일',kind:'produce',weekAgo:3500} as PriceRow;
 assert.deepEqual(cartTotals([{row,count:2}]),{total:6000,change:-1000,missing:0});
 assert.equal(cartTotals([{row,count:2},{row:{...row,weekAgo:null},count:1}])?.change,null);
 assert.equal(cartTotals([{row:{...row,currentLabel:'1일전'},count:2}])?.change,null);
 for(const count of [0,1.2,-1,100,NaN])assert.equal(cartTotals([{row,count}]),null);
});
test('자기자금은 선택한 공급가와 직접 입력한 대출 및 추가비용으로 계산한다',()=>{
 assert.equal(ownFunds(48680,30000,1200),19880);
 for(const value of [50000,-1,0.2,NaN])assert.equal(ownFunds(48680,value,0),null);
});
test('신청 마감 시간대, 줄바꿈, 지난 일정, 임박한 일정의 알림 제외',()=>{
 const now=Date.parse('2026-12-27T06:00+09:00');
 const row={title:'마감\nBEGIN:VEVENT',link:'https://example.org/',when:now+2*86400000};
 const text=reminders([row],now);
 assert.match(text,/DTSTART:20261228T210000Z/);
 assert.equal(text.split('\r\n').filter(v=>v==='BEGIN:VEVENT').length,1);
 assert.match(text,/TRIGGER:-P1D/);
 assert.doesNotMatch(reminders([row],now+90000000),/VALARM/);
 assert.equal(reminders([row],row.when),'');
});
test('게시일로 접수 종료를 추정하지 않고 저장소 오류를 처리한다',()=>{
 assert.equal(recruitmentStatus('11월 프로그램 모집'),'접수 기간 원문 확인');
 assert.equal(recruitmentStatus('신청 종료'),'종료 안내');
 assert.deepEqual(readPins(null),[]);
 assert.equal(writePins(null,[]),false);
});
