import {english} from './i18n.js'
import {esc,fmt,money,tone} from './app.js'
import {cardOrder} from './line_cards.js'

const L=(zh,en)=>english?en:zh
const ratio=(n,d)=>d?n*100/d:null
const percent=v=>v==null?'—':fmt(v,2)+'%'
const count=v=>fmt(v)
const signedValue=v=>money(v)
const amount=(v,n)=>n?v:null
const fields={
 perDecision:[L('AP · BB / 次','AP · BB / hit'),s=>s.perDecision,signedValue,'known'],
 profit:[L('AP · 合计 BB','AP · total BB'),s=>amount(s.profit,s.known),signedValue,'known'],
 net:[L('整手净盈利 BB','Net BB'),s=>amount(s.net,s.known),signedValue,'known'],
 netRate:[L('净赢率 bb/100','Net bb/100'),s=>ratio(s.net,s.known),signedValue,'known'],
 hits:[L('命中手数','Hits'),s=>s.hits,count],
 opps:[L('目标机会','Target opportunities'),s=>s.opps,count],
 frequency:[L('命中 / 目标机会','Hits / target opps'),s=>ratio(s.hits,s.opps),percent],
 share:[L('占全部命中','Share of hits'),(s,d)=>ratio(s.hits,d.hits),percent],
 won:[L('盈利手占比','Winning hands'),s=>ratio(s.won,s.known),percent,'known'],
 showdown:[L('摊牌率','Showdown'),s=>ratio(s.shown,s.hits),percent],
 wsd:['W$SD',s=>ratio(s.shownWon,s.shownKnown),percent,'shownKnown'],
 ev:['All-in EV BB',s=>s.ev,signedValue,'evKnown'],
 evRate:['EV bb/100',s=>ratio(s.ev,s.evKnown),signedValue,'evKnown'],
 meanPot:[L('平均行动前底池 BB','Mean pot before BB'),s=>s.meanPot,v=>fmt(v,2)]
}
export const metrics=Object.fromEntries(Object.entries(fields).map(([key,[name]])=>[key,name]))
const span={row:40,col:12}
export function pivot({rows,overall,state,groups,axis,label,button}){
 const [a,b]=groups
 const [name,read,format,base]=fields[state.metric]
 const values=rows.map(x=>read(x.data,overall))
 const peak=values.reduce((v,n)=>Math.max(v,Math.abs(n||0)),0)||1
 // Retain the original bucket index. A sparse high-cardinality axis (e.g. combos)
 // should cost one map entry per bucket, not a dense table of all combinations.
 const cells=new Map()
 const axes=[new Map(),new Map()]
 rows.forEach(({key,data},index)=>{
  const r=key[a],c=key[b]
  if(!cells.has(r))cells.set(r,new Map())
  cells.get(r).set(c,index)
  axes[0].set(r,(axes[0].get(r)||0)+data.hits)
  axes[1].set(c,(axes[1].get(c)||0)+data.hits)
 })
 function keys(axis,i){
  const counts=axes[i],dim=groups[i]
  const all=[...counts.keys()].sort((x,y)=>
   Number(x==='unknown')-Number(y==='unknown')||
   cardOrder(dim,x)-cardOrder(dim,y)||
   (dim==='month'?x.localeCompare(y):counts.get(y)-counts.get(x)||x.localeCompare(y)))
  const start=(state[axis+'Page']||0)*span[axis]
  return all.slice(start,start+span[axis])
 }
 function pager(axis,n,title){
  const page=state[axis+'Page']||0,limit=span[axis],start=page*limit
  if(n<=limit)return ''
  return `<div class="row">${title} ${button(axis+'Page','‹',page-1,'btn',!page,L('上一页','Previous'))}
   <small>${fmt(start+1)}–${fmt(Math.min(n,start+limit))} / ${fmt(n)}</small>
   ${button(axis+'Page','›',page+1,'btn',start+limit>=n,L('下一页','Next'))}</div>`
 }
 const cols=keys('col',1),lines=keys('row',0)
 const selected=state.bucket
 function cell(r,c){
  const i=cells.get(r).get(c)
  if(i==null)return '<td class="la-empty">·</td>'
  const s=rows[i].data,v=values[i],value=format(v)
  const active=selected?.[a]===r&&selected?.[b]===c
  const signed=format===signedValue
  const hue=signed?tone(v):'level'
  const heat=v==null?0:.035+.19*Math.sqrt(Math.abs(v)/peak)
  const sample=base&&s[base]!==s.hits?fmt(s[base])+'/'+fmt(s.hits):fmt(s.hits)
  const tip=[label(r)+' × '+label(c),name+' '+value,L('命中 / 目标机会','Hits / target opps')+' '+fmt(s.hits)+' / '+fmt(s.opps),
   L('已结算','Settled')+' '+fmt(s.known),L('AP 合计 BB','AP total BB')+' '+money(amount(s.profit,s.known)),L('查看手牌','View hands')].join(' · ')
  return `<td><button class="la-cell ${hue}${active?' picked':''}" style="--heat:${heat}" type="button" data-line="bucket" data-val="${i}" title="${esc(tip)}" aria-label="${esc(tip)}" aria-pressed="${active}">
   <strong>${value}</strong><small>n=${sample}</small></button></td>`
 }
 const sampleName={known:L('已结算','settled'),evKnown:L('EV 已知','known EV'),shownKnown:L('已结算摊牌','settled showdowns')}[base]
 const legend=sampleName?L('n 为命中手数，样本不全时显示「'+sampleName+' / 命中」。','n counts hits. Partial samples show '+sampleName+' / hits.'):L('n 为命中手数。','n counts hits.')
 return `<div class="row la-pivot-note"><small>${legend} ${L('点格子查看手牌，· 表示无记录。','Select a cell for hands. A dot means no records.')}</small>
  <span class="spacer"></span>${pager('row',axes[0].size,L('行','Rows'))}${pager('col',axes[1].size,L('列','Columns'))}</div>
  <div class="la-scroll la-pivot"><table aria-label="${esc(axis(a)+' × '+axis(b)+' · '+name)}"><thead><tr>
  <th scope="col"><b>${esc(axis(a))} ↓</b><small>${esc(axis(b))} →</small></th>
  ${cols.map(c=>`<th scope="col">${esc(label(c))}</th>`).join('')}</tr></thead>
  <tbody>${lines.map(r=>`<tr><th scope="row">${esc(label(r))}</th>${cols.map(c=>cell(r,c)).join('')}</tr>`).join('')}</tbody></table></div>`
}
