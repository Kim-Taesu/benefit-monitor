import type {PriceRow} from './groceries.ts';

// 모든 품목에 같은 주차의 값이 있어야 총액 차이를 보여 준다.
export function cartTotals(lines:{row:PriceRow;count:number}[]){
 let total=0,previous=0,missing=0;
 for(const {row,count} of lines){
  if(!Number.isSafeInteger(count)||count<1||count>99)return null;
  total+=row.current*count;
  if(row.kind==='produce'&&row.currentLabel==='당일'&&row.weekAgo)previous+=row.weekAgo*count;
  else missing++;
 }
 return {total,missing,change:missing?null:total-previous};
}

export function ownFunds(price:number,loan:number,cost:number){
 if(![price,loan,cost,price+cost].every(n=>Number.isSafeInteger(n)&&n>=0)||loan>price)return null;
 return price-loan+cost;
}
