import {esc,fmt,money,tone} from './app.js'

import {local as t} from './i18n.js'
const labels={stakes:t('级别','Stakes'),position:t('位置','Position'),month:t('月份','Month'),source:t('平台','Room')}
let selected='stakes',preferOpen
const heading=t('盈利明细','Results by group')
const rateNames={vpip:['v','vn'],pfr:['p','pn'],threeBet:['three','threeOpp'],wtsd:['shown','saw'],wsd:['showWon','showKnown'],wwsf:['sawWon','sawKnown']}
const countLabel=t('玩家手','Player hands')
const metric=(key,unit)=>({
 players:countLabel,net:t('净盈利','Won')+' '+unit,bb100:'bb/100',ev:'EV '+unit,
 ev100:'EV bb/100',diff:t('净额 − EV','Won − EV'),rake:t('抽水 BB','Rake BB'),
 rake100:t('抽水 bb/100','Rake bb/100'),vpip:'VPIP',pfr:'PFR',threeBet:'3Bet',
 wtsd:'WTSD',wsd:'W$SD',wwsf:'WWSF'
})[key]
const metrics=['players','net','bb100','ev','ev100','vpip','pfr','threeBet','wtsd','wsd','wwsf','rake','rake100','diff']
function describe(key,multi){
 return ({
  players:t('每位入选玩家每手计一次。','One row per selected player per deal.'),
  net:t('已结算玩家手的净盈利。','Net profit on settled player hands.'),
  bb100:t('按每手大盲换算，分母为已结算玩家手。','Per-hand BB normalization, divided by settled player hands.'),
  ev:t('已知 All-in EV 小计。','Sum of known all-in EV.'),
  ev100:t('只用 EV 已知的玩家手。','Player hands with known EV only.'),
  diff:t('仅比较同一批 EV 已知玩家手。','Compared on the same player hands with known EV.'),
  rake:t('基础与 Extra 按净出资比例分摊。','Base and extra rake weighted by net contributions.'),
  rake100:t('按全部入选玩家手计算，包括零出资。','All selected player hands, including zero contributions.'),
  vpip:t('自愿入池，不含强制盲注与抓盲。','Voluntarily invested preflop, excluding forced posts.'),
  pfr:t('翻前主动加注，不含抓盲。','Voluntary preflop raise, excluding straddles.'),
  threeBet:multi?t('直接面对一次完整首加、有合法加注权且无人冷跟。','Facing a full open with a legal raise and no intervening call.'):t('六人桌直接面对 2 至不足 3.3 BB 的非全下首加，排除挤压、前注和抓盲。','Six-handed, facing a non-all-in open of 2 to below 3.3 BB. Excludes squeezes, antes and straddles.'),
  wtsd:t('所有见翻牌玩家手中进入摊牌的比例。','Reached showdown among all players who saw the flop.'),
  wsd:t('见翻牌且摊牌的已结算玩家手中，净盈利为正的比例。','Net winners among settled showdowns after seeing the flop.'),
  wwsf:t('见翻牌的已结算玩家手中，净盈利为正的比例。','Net winners among settled player hands that saw the flop.')
 })[key]
}
function title(dim,k){
 if(dim==='position'&&(k==='ST'||k==='BTN/ST'))return k+' · '+t('抓盲','Straddle')
 if(dim!=='stakes')return String(k)
 const [currency,bb,st]=k
 return `${currency} · BB ${bb}${st?' / ST'+(st>0?' '+st:''):''}`
}
function drill(dim,row,report,s){
 if(s.lo||s.hi)return
 const k=row.key
 if(dim==='position'&&k!=='?')return {positions:[k]}
 if(dim==='source'&&(report.multi||(!s.subject?.group&&!s.opponent?.group&&!(s.subject?.ids?.length>1)&&!(s.opponent?.ids?.length>1))))return {source:k}
 if(dim==='month'){
  const [y,m]=k.split('-').map(Number)
  const start=k+'-01',end=k+'-'+new Date(Date.UTC(y,m,0)).getUTCDate()
  return {start:s.start>start?s.start:start,end:s.end&&s.end<end?s.end:end}
 }
 // Cash stakes are indexed by all three components. Do not drop the
 // zero straddle, as that explicitly means an ordinary table.
 if(dim==='stakes'&&k[0]==='CHIPS')return {bb:k[1]}
 if(dim==='stakes'&&report.multi)return {currency:k[0],bb:k[1],straddle:k[2]}
 // The packed GG reader can drill on BB only when that BB is unambiguous.
 if(dim==='stakes'&&report.stakes.filter(x=>x.key[1]===k[1]).length===1)return {bb:k[1]}
}
function renderCell(row,key,total,multi){
 const n=row[key],pair=rateNames[key],rake=key.startsWith('rake'),count=key==='players'
 const denom=rake?'covered':key==='bb100'||key==='net'?'known':key==='ev'||key==='ev100'||key==='diff'?'evKnown':null
 const sample=pair?pair.map(k=>fmt(row[k])).join(' / '):denom?fmt(row[denom])+' / '+fmt(row.players):''
 const partial=denom&&n!=null&&row[denom]<row.players
 const desc=describe(key,multi)+(sample?'  '+sample:'')
 const value=pair?(n==null?'—':fmt(n,1)+'%'):rake?fmt(n,2):count?fmt(n):money(Math.abs(n)<1e-8&&n!=null?0:n)
 const width=count&&total?(row.players*100/total).toFixed(2):0
 return `<td class="${n==null?'pt-missing':pair||count||rake?'':tone(Math.abs(n)<1e-8?0:n)}" title="${esc(desc)}">${count?`<i style="width:${width}%"></i>`:''}${value}${partial?'<sup>∗</sup>':''}</td>`
}
export function mountProfitTable(ctx,curve){
 const {scope:s,root,signal}=ctx
 const el=document.createElement('section')
 el.className='profit-table'
 el.setAttribute('aria-label',heading)
 root.querySelector('.chart-block').after(el)
 const large=curve.player_hands>1500000
 let open=preferOpen??!large, report, pending, error='', sort='', descending=true
 const tabs=Object.keys(labels)
 const columns=ctx.meta.mtt?metrics.filter(k=>!k.startsWith('rake')):metrics
 const unit=ctx.meta.multi?'BB':s.unit
 function render(){
  if(signal.aborted)return
  const scroll=el.querySelector('.pt-scroll')
  const x=scroll?.scrollLeft||0
  el.dataset.open=open?'1':'0'
  el.innerHTML=`<div class="pt-tabs" role="group" aria-label="${heading}">
  ${tabs.map(d=>`<button type="button" data-dim="${d}" aria-pressed="${d===selected&&open}">${labels[d]}</button>`).join('')}
  <span class="spacer"></span><small>${fmt(curve.player_hands)} ${countLabel}</small>
  <button type="button" class="pt-switch" aria-controls="pt-content" aria-expanded="${open}">${open?t('收起','Collapse'):t('展开明细','Show breakdown')} ${open?'⌃':'⌄'}</button></div>
  <div id="pt-content"${open?'':' hidden'}></div>`
  if(!open)return
  const content=el.querySelector('#pt-content')
  if(!report){
   content.innerHTML=error?`<div class="pt-state" role="alert">${esc(error)} <button class="btn pt-retry">${t('重试','Retry')}</button></div>`:
    `<div class="pt-state" role="status">${t('正在统计所选玩家手…','Grouping selected player hands…')}</div>`
   return
  }
  const rows=report[selected].slice()
  if(sort==='key'&&descending)rows.reverse()
  else if(sort&&sort!=='key')rows.sort((a,b)=>a[sort]==null?+(b[sort]!=null):b[sort]==null?-1:(a[sort]-b[sort])*(descending?-1:1))
  const total=report.summary
  function name(r,i){
   const label=esc(title(selected,r.key))
   const filter=drill(selected,r,report,s)
   return filter?`<button data-drill="${i}" title="${t('按此条件查看曲线','Filter this curve')}">${label}</button>`:label
  }
  const row=(r,i)=>`<tr><th scope="row">${i==null?t('合计','Total'):name(r,i)}</th>${columns.map(k=>renderCell(r,k,i==null?0:total.players,report.multi)).join('')}</tr>`
  const head=k=>{
   const current=sort===k
   const text=k==='key'?labels[selected]:metric(k,unit)
   return `<th scope="col"${current?' aria-sort="'+(descending?'descending':'ascending')+'"':''}><button type="button" data-sort="${k}" title="${esc(k==='key'?text:describe(k,report.multi))}">${text}${current?descending?' ↓':' ↑':''}</button></th>`
  }
  const notes=[]
  if([total.known,total.evKnown,total.covered].some(n=>n<total.players))notes.push(t('∗ 已知小计，悬停查看样本。','∗ Known values only. Hover for coverage.'))
  if(total.decisions<total.players)notes.push(fmt(total.players-total.decisions)+' '+t('个玩家手未计入行动与见翻牌统计。','player hands excluded from action and flop metrics.'))
  content.innerHTML=`<div class="pt-scroll" tabindex="0" role="region" aria-label="${labels[selected]}">
   <table aria-label="${heading} · ${labels[selected]}"><thead><tr>${['key',...columns].map(head).join('')}</tr></thead>
   <tbody>${rows.map(row).join('')}</tbody><tfoot>${row(total)}</tfoot></table></div>${notes.length?`<small class="pt-foot">${notes.join(' ')}</small>`:''}`
  content.querySelector('.pt-scroll').scrollLeft=x
  content.querySelectorAll('[data-drill]').forEach(b=>b.onclick=()=>ctx.apply(drill(selected,rows[+b.dataset.drill],report,s)))
 }
 async function load(){
  if(!open||report||pending||signal.aborted)return
  pending=true
  try{
   const data=await ctx.api('profit-table',{scope:s})
   if(signal.aborted||!el.isConnected)return
   const a=data.summary
   if(a.players!==curve.player_hands||a.known!==curve.known||a.evKnown!==curve.evKnown||
      Math.abs(a.net-curve.net)>1e-4||Math.abs(a.ev-curve.ev)>1e-4)throw Error(t('范围已变化，请刷新曲线。','Selection changed. Refresh the graph.'))
   report=data
  }catch(e){error=e.message}
  finally{pending=false;if(!signal.aborted&&el.isConnected)render()}
 }
 el.onclick=e=>{
  const b=e.target.closest('button')
  if(!b||b.hasAttribute('data-drill'))return
  if(b.hasAttribute('data-dim')){selected=b.dataset.dim;open=true;sort=''}
  else if(b.classList.contains('pt-switch')){open=!open;preferOpen=open}
  else if(b.hasAttribute('data-sort')){descending=sort===b.dataset.sort?!descending:true;sort=b.dataset.sort}
  else if(b.classList.contains('pt-retry'))error=''
  else return
  render()
  load()
  if(b.dataset.sort)el.querySelector(`[data-sort="${sort}"]`)?.focus({preventScroll:true})
 }
 render()
 // Wait until the graph has painted. The initial broad scan of very large
 // pools is opt-in and regular requests share the page's cancellation signal.
 requestAnimationFrame(()=>requestAnimationFrame(load))
}
