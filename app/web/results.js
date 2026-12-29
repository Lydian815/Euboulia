import {mountReplay,finalBoards} from './replay.js'
import {tr,english,local} from './i18n.js'
import {playerCard,mountStats} from './player-card.js'
import {feePanel,currencyMark} from './fees.js'
import {mountProfitTable} from './profit-table.js'
import {S,$,btn,ib,fmt,money,pct,tone,esc,note,empty,pager,dialog,top,close,api,toast,go,apply,options,group,who,period,detail,persist,defaultHero} from './app.js'
let data,rows=[],repaint,handQ='',starred=false
const keys={net:[tr("净盈利"),'net'],showdown:[tr("摊牌"),'sd'],nonshowdown:[tr("非摊牌"),'ns'],ev:['All-in EV','ev']}
const marker=k=>`<i class="swatch ${keys[k][1]}"></i>`
const cards=c=>`<div class="pair">${(String(c||'').match(/[2-9TJQKA][cdhs]/gi)||[]).map(x=>`<span class="poker-card suit${x[1]}">${x[0]}<em>${({c:'♣',d:'♦',h:'♥',s:'♠'})[x[1]]}</em></span>`).join('')||'—'}</div>`
const cell=x=>`<b class="${tone(x)}">${money(x)}</b>`
const heading=()=>`<small>${esc([who(),period(),detail()].filter(Boolean).join(' · '))}</small>`
const dateAgo=n=>{const d=new Date(S.meta.end.slice(0,10)+'T00:00:00Z');d.setUTCDate(d.getUTCDate()-n+1);return d.toISOString().slice(0,10)}
function curveTarget(subject,mode='label',source=''){
 return apply({subject,mode,source,opponent:null,relation:'table'},['/popup','/mtt','/mtt-hud'].includes(S.page)?S.page:'/overview')
}
export function curveTools(s){
 const h=S.meta.heroPlayer,sub=s.subject,g=group(sub?.group)
 const isHero=h?sub?.ids?.length===1&&sub.ids[0]===h.id:sub?.hero
 const hero=h||S.meta.hasHero
 const chip=(action,text,on)=>btn(action,esc(text),'',on?'sel':'',`aria-pressed="${!!on}" ${on&&action!=='curve-all'?`data-scope-key="subject" title="${local('右键返回全池','Right-click to return to the pool')}"`:''}`)
 const hint=!sub?tr("同桌输赢会互相抵消"):g?fmt(g.count)+` ${tr("人名单 · 同手合并")}`:sub.ids?.length>1?fmt(sub.ids.length)+` ${tr("人 · 同手合并")}`:isHero&&!h?tr("按牌谱标记汇总"):''
 return `<div class="row curve-tools"><div class="periods" role="group" aria-label="${tr("统计对象")}">
 ${chip(hero?'curve-hero':'hero-menu',hero?'Hero':tr("设置 Hero"),isHero)}
 ${chip('curve-all',tr("全体合计"),!sub&&s.mode==='label')}
 ${chip('curve-groups',g?g.name+` ${tr("· 合计")}`:tr("分组合计"),g)}
 ${chip('pick',tr("选玩家"),sub&&!g&&!isHero)}</div>
 ${S.page==='/popup'?btn('go',icon('chart',15)+` ${tr("盈利曲线")}`,'/overview','btn stats-open'):btn('player-stats',icon('layout',15)+` ${tr("玩家统计 Popup")}`,'','btn stats-open')}
 ${hero?btn('hero-menu',h?tr("管理 Hero"):tr("设置 Hero"),'','quiet'):''}
 <small>${esc(hint)}</small></div>`
}
function curveGroups(){
 const rows=S.meta.groups.filter(g=>g.count)
 dialog(tr("分组合计"),`<div class="fields"><p>${tr("同一手里多人入选时，手数只记一手，每位入选玩家单独统计行动，赢率按已结算玩家手计算。")}</p>
 ${rows.map(g=>btn('curve-group',`<b>${esc(g.name)}</b><small>v${g.version} · ${fmt(g.count)} ${tr("人 ·")} ${esc(g.source||tr("全部来源"))}</small>`,g.id,'candidate'+(g.id===S.scope.subject?.group?' lit':''))).join('')||note(tr("还没有可用的名单。在玩家目录勾选成员即可保存分组。"))}
 <small>${tr("切换分组会保留日期、位置和牌局条件，清除对手及框选区间，并使用该名单的来源。")}</small></div>`,btn('close',tr("返回"))+btn('go',tr("手动新建分组"),'/players','btn solid'))
}
function heroMenu(){
 const h=S.meta.heroPlayer,subject=S.scope.subject,single=subject?.ids?.length===1?subject.ids[0]:null
 const p=dialog(tr("设置 Hero"),`<div class="fields"><p>${h?`${tr("当前 Hero ·")} `+esc(h.name)+' · '+esc(h.source):S.meta.hasHero?tr("当前使用牌谱中的 Hero 标记。"):tr("此库没有 Hero 标记，默认显示全体合计。")}</p>
 <small>${tr("指定玩家后，此库默认显示该玩家的曲线。只更改本库的显示偏好。")}</small>
 ${single&&single!==h?.id?btn('hero-pin',`${tr("设为 Hero ·")} `+esc(S.names[single]||single),single,'btn lit'):''}
 <input id="hero-search" aria-label="${tr("搜索 Hero")}" autofocus placeholder="${tr("输入玩家名或标识")}"><div id="hero-options"></div></div>`,(h?btn('hero-unpin',tr("取消手动标记")): '')+btn('close',tr("关闭")))
 const input=$('#hero-search',p),out=$('#hero-options',p)
 let timer,seq=0
 input.oninput=()=>{
  clearTimeout(timer)
  const current=++seq,q=input.value.trim()
  out.textContent=q?tr("正在查找…"):''
  if(!q)return
  timer=setTimeout(async()=>{
   try{
    const r=await api('players',{q,mode:'label',page:1,size:20,sort:'hands',desc:true})
    if(seq!==current||!p.isConnected)return
    out.innerHTML=r.rows.map(x=>btn('hero-pin',`<b>${esc(x.name)} ${tr("· 设为 Hero")}</b><small>${esc(x.source)} · ${fmt(x.hands)} ${tr("手")}</small>`,x.id,'candidate')).join('')||tr("未找到玩家")
   }catch(e){if(seq===current)out.textContent=e.message}
  },180)
 }
}
function chargeRow(m,unit,subject){
 const n=m?.players
 const individual=subject?.hero||subject?.ids?.length===1
 const item=(label,bb,cents)=>{
  const known=m?.covered>0
  const amount=known?fmt(unit==='USD'?cents/100:bb,2)+' '+unit:'—'
  const rate=known?fmt(bb*100/n,2):'—'
  return `<div class="fee-stat"><div><span>${label}</span><span class="fee-amount">${amount}</span></div><strong>${rate} <small>bb/100</small></strong></div>`
 }
 const {base=0,extra=0,baseUSD=0,extraUSD=0}=m||{}
 return item(individual?tr("个人分摊抽水"):tr("分摊抽水合计"),base+extra,baseUSD+extraUSD)+
  item(tr("基础抽水"),base,baseUSD)+item(tr("Extra 抽水"),extra,extraUSD)+
  (m&&m.covered<n?`<small class="fee-alert">${tr("已知小计 ·")} ${fmt(n-m.covered)} ${tr("个玩家手无法分摊，仍计入手数")}</small>`:'')
}
function evRate(r){
 if(!r.evKnown)return null
 return r.evRate??null
}
function seriesRate(r,k){
 const v=k==='net'?r.bb100:k==='ev'?evRate(r):r.known?(r.rates?.[k]??null):null
 return ' '+money(v)+' bb/100'
}
const paceHelp=tr("按筛选后的唯一手牌计时，多桌同时打只计一份时长。相邻手牌间隔超过 15 分钟时分场。每场从首手到末手，无时长的场次不参与计算。")
function duration(r){
 const s=r.activeSeconds
 if(!s)return '—'
 return [s>=3600?fmt(Math.floor(s/3600))+` ${tr("小时")}`:'',Math.floor(s%3600/60)?Math.floor(s%3600/60)+` ${tr("分")}`:'',s%60?s%60+` ${tr("秒")}`:''].filter(Boolean).join(' ')
}
export async function showResults(ctx){
 const {root,scope:s,signal}=ctx
 if(S.page==='/popup'){
  root.classList.add('popup-page')
  root.innerHTML=curveTools(s)+`<section class="stats-page-card" aria-label="${tr("玩家统计")}"></section>`
  return mountStats(root.querySelector('.stats-page-card'),s,signal)
 }
 if(S.page==='/hands')return hands(ctx)
 if(S.page==='/positions')return positions(ctx)
 const r=await ctx.api('overview',{scope:s,width:Math.max(320,root.clientWidth)})
 if(signal.aborted)return
 data=r
 r.evRate=s.unit!=='USD'&&r.evKnown&&r.ev!=null?r.ev*100/r.evKnown:null
 const periods=[[7,tr("7 天")],[30,tr("30 天")],[90,tr("90 天")],[0,tr("全部")]]
 const periodChip=([d,t])=>{
  const active=!s.lo&&(d?s.start===dateAgo(d)&&s.end===S.meta.end.slice(0,10):!s.start&&!s.end)
  return btn('period',t,d,active?'sel':'',active&&d?`data-scope-key="dates" title="${local('右键清除日期筛选','Right-click to clear dates')}"`:'')
 }
 const [a,b]=money(r.net).split('.')
 const partial=r.known<r.player_hands
 root.innerHTML=`<div class="headline"><button data-act="numbers" class="hero-metric"><span class="label">${partial?tr("净盈利 · 已知小计"):tr("净盈利")} · ${s.unit} ${icon('info',14)}</span>
 <span class="number">${a}${b?`<span class="cents">.${b}</span>`:''}</span></button>
 <div class="companions">${btn('go',`<span>${tr("手牌数")}</span><strong>${fmt(r.hands)}</strong>`,'/hands','mini-label')}
 ${btn('numbers',`<span>${tr("手数/小时")}</span><strong id="hands-per-hour">${fmt(r.handsPerHour,1)}</strong>`,'','mini-label pace-head',`title="${tr("有效时长")} ${duration(r)} · ${fmt(r.sessionCount)} ${tr("场。")}${paceHelp}"`)}
 <div class="mini-label"><span>${tr("赢率")}</span><strong class="metric-rate">${money(r.bb100)} <small>bb/100</small></strong></div>
 <div class="mini-label ev-head" title="${tr("按")} ${fmt(r.evKnown)} ${tr("个 EV 已知玩家手计算")}"><span>${marker('ev')}All-in EV</span><strong class="metric-rate"><span id="ev-rate">${money(evRate(r))}</span> <small>bb/100</small></strong></div></div>
 <div class="period-space"><div class="periods">${periods.map(periodChip).join('')}</div></div></div>
 <div class="row caption">${btn('numbers',`${esc(r.start?.slice(0,10)||'—')} – ${esc(r.end?.slice(0,10)||'—')}　·　${fmt(r.player_hands)} ${tr("玩家手")}${partial?`　${tr("·　已结算")} `+fmt(r.known):''}`,'','quiet')}<span class="spacer"></span>${btn('info',s.mode==='label'?tr("按显示名（含匿名 ID）"):tr("仅已核实账号"),'','quiet')}</div>
 ${curveTools(s)}${r.hands&&!S.meta.mtt?`<div class="chart-fees" aria-live="polite" aria-label="${tr("分摊抽水")}" aria-busy="true" title="${tr("基础和 Extra 分别按每位玩家扣除退回后的净出资占比分摊。分母为全部入选玩家手，含零出资。点击净盈利查看明细。")}">${chargeRow(null,s.unit,s.subject)}</div>`:''}<div class="chart-block">${r.hands?`<div class="plot"><svg id="graph" width="100%" height="100%" tabindex="0" role="img" aria-label="${tr("累计盈利，左右方向键移动，回车查看单手，拖选区间")}"></svg><div id="hover-line"></div><div id="drag-band"></div><div id="point-info"></div><div class="bubble"></div></div><div class="legend"></div>`:empty(tr("本期 0 手。当前条件没有匹配的手牌。"),btn('filter',tr("调整筛选"))+btn('reset',tr("重置范围")))}</div>
`
 if(r.hands){
 const svg=$('#graph'),plot=svg.parentElement
 const paint=()=>chart(svg,plot,r)
 const ro=new ResizeObserver(paint);ro.observe(plot);signal.addEventListener('abort',()=>ro.disconnect())
 r.rates=s.unit==='USD'||!r.known?{}:{showdown:r.showdown*100/r.known,nonshowdown:r.nonshowdown*100/r.known}
 repaint=paint;paint()
 mountProfitTable(ctx,r)
 if(S.meta.mtt)return
 const panel=root.querySelector('.chart-fees')
 ctx.api('chart-fees',{scope:s}).then(m=>{
  if(signal.aborted||!panel.isConnected)return
  if(m.total!==r.hands||m.players!==r.player_hands)throw Error(tr("范围已变化"))
  if(r.known)r.rates={showdown:m.sd*100/r.known,nonshowdown:m.ns*100/r.known}
  r.charges=m
  if(m.evKnown===r.evKnown&&m.evKnown)r.evRate=m.evBB*100/m.evKnown
  root.querySelector('#ev-rate').textContent=money(evRate(r))
  panel.innerHTML=chargeRow(m,s.unit,s.subject)
  panel.setAttribute('aria-busy','false')
  paint()
 }).catch(()=>{if(!signal.aborted&&panel.isConnected){panel.setAttribute('aria-busy','false');panel.innerHTML=`<small class="fee-alert">${tr("抽水统计未完成，请刷新盈利概览重试。")}</small>`}})
 }
}
function chart(svg,plot,r){
 const w=svg.clientWidth,h=svg.clientHeight
 if(!w||!h)return
 const pts=r.points,available=Object.keys(keys).filter(k=>r[k]!=null)
 let show=available.filter(k=>S.visible.includes(k))
 if(!show.length)show=available.slice(0,1)
 $('.legend').innerHTML=Object.entries(keys).map(([k,[name]])=>btn('series',marker(k)+name+(r[k]==null?` ${tr("· 缺数据")}`:seriesRate(r,k)+(k==='ev'?' · '+money(r.ev)+(r.evPartial?` ${tr("小计")}`:''):'')),k,'legend-item '+(show.includes(k)?'':'off'),r[k]==null?'disabled':`aria-pressed="${show.includes(k)}"`)).join('')
 let low=0,high=0
 for(const p of pts)for(const k of show){low=Math.min(low,p[k]??0);high=Math.max(high,p[k]??0)}
 const step=v=>{const power=10**Math.floor(Math.log10(v));return [1,1.5,2,2.5,3,4,5,7.5,10].find(x=>x*power>=v)*power||power*10}
 const dy=step((high-low||1)/Math.max(3,Math.min(8,h/54)))
 low=Math.floor(low/dy)*dy;high=Math.ceil(high/dy)*dy||(!low?dy:0)
 const l=22+Math.max(fmt(low,dy<1?2:0).length,fmt(high,dy<1?2:0).length)*7
 const span=Math.max(20,w-l-28),x=i=>l+span*i/r.hands,y=n=>10+(high-n)/(high-low)*(h-44)
 let html=''
 for(let n=low;n<=high+.001*dy;n+=dy)html+=`<line class="horizontal ${Math.abs(n)<.001?'zero':''}" x1="${l}" y1="${y(n)}" x2="${l+span}" y2="${y(n)}"/><text class="tick" text-anchor="end" x="${l-12}" y="${y(n)+4}">${fmt(n,dy%1?2:0)}</text>`
 const dx=Math.max(1,Math.ceil(step(r.hands/Math.max(2,span/90))))
 const endGap=Math.max(45,fmt(r.hands).length*7+12)
 for(let i=0;i===0||x(r.hands)-x(i)>endGap;i+=dx)html+=`<text class="tick" x="${x(i)}" y="${h-6}" text-anchor="middle">${fmt(i)}</text>`
 html+=`<text class="tick" x="${x(r.hands)}" y="${h-6}" text-anchor="middle">${fmt(r.hands)}</text>`
 // Keep the dashed EV visible when the whole pool's adjustments cancel.
 const paintOrder=[...show].reverse().filter(k=>k!=='ev')
 if(show.includes('ev'))paintOrder.push('ev')
 for(const k of paintOrder){
 let d='',move=true
 for(const p of pts){if(p[k]==null){move=true;continue}d+=(move?'M':'L')+x(p.i).toFixed(1)+' '+y(p[k]).toFixed(2);move=false}
 html+=`<path class="trail ${k}" d="${d}" stroke="var(--${keys[k][1]})" fill="none" stroke-linejoin="round"/>`
 }
 svg.innerHTML=html
 const at=e=>Math.max(1,Math.min(r.hands,Math.round((e.clientX-svg.getBoundingClientRect().left-l)/span*r.hands)))
 let drag=null,index=pts.length-1
 function hover(i){
 let a=0,b=pts.length-1
 while(a<b){const m=(a+b)>>1;if(pts[m].i<i)a=m+1;else b=m}
 index=a>1&&pts[a].i-i>i-pts[a-1].i?a-1:a
 const p=pts[index],u=x(p.i),bubble=$('.bubble',plot)
 plot.classList.add('hovering');$('#hover-line').style.left=u+'px'
 $('#point-info').innerHTML=show.filter(k=>p[k]!=null).map(k=>`<i style="left:${u}px;top:${y(p[k])}px;background:var(--${keys[k][1]})"></i>`).join('')
 bubble.innerHTML=`<header>${tr("第")} ${fmt(r.offset+p.i)}${english?'':' 手'}　${esc(p.date?.slice(0,10))}</header>`+show.map(k=>`<div>${marker(k)}${keys[k][0]}<strong>${money(p[k])}</strong></div>`).join('')
 bubble.style.left=Math.max(0,u+bubble.offsetWidth+18>w?u-bubble.offsetWidth-14:u+14)+'px';bubble.style.top='8px'
 }
 svg.onpointerdown=e=>{if(e.button!==0)return;svg.setPointerCapture(e.pointerId);drag=at(e);hover(drag)}
 svg.onpointermove=e=>{const i=at(e);hover(i);if(drag!=null){plot.classList.add('selecting');const band=$('#drag-band');band.style.left=x(Math.min(i,drag))+'px';band.style.width=Math.abs(x(i)-x(drag))+'px'}}
 svg.onpointerleave=()=>{if(drag==null)plot.classList.remove('hovering')}
 svg.onpointercancel=()=>{drag=null;plot.classList.remove('selecting','hovering')}
 svg.onpointerup=e=>{if(drag==null)return;const i=at(e),d=drag;svg.onpointercancel();if(Math.abs(x(i)-x(d))>4)apply({lo:r.offset+Math.min(i,d),hi:r.offset+Math.max(i,d)});else openHand(pts[index].id)}
 svg.onkeydown=e=>{if(e.key==='Enter')openHand(pts[index].id);if(['ArrowLeft','ArrowRight'].includes(e.key)){e.preventDefault();hover(pts[Math.max(1,Math.min(pts.length-1,index+(e.key==='ArrowLeft'?-1:1)))].i)}}
}
function numbers(){
 const r=data,d=r.drawdown||{}
 dialog(tr("盈利口径"),`<div class="fields">${heading()}${[[tr("唯一手牌"),fmt(r.hands)],[tr("手数/小时"),fmt(r.handsPerHour,1)],[tr("有效时长"),duration(r)],[tr("计时手牌"),fmt(r.timedHands)],[tr("有效场次"),fmt(r.sessionCount)],[tr("玩家手"),fmt(r.player_hands)],[tr("已知结算"),fmt(r.known)],[tr("摊牌"),money(r.showdown)],[tr("未摊牌"),money(r.nonshowdown)],[tr("未分类金额"),money(r.unclassified)],['All-in EV'+(r.evPartial?` ${tr("· 已知小计")}`:''),money(r.ev)],[tr("同样本净盈利"),money(r.evMatchedNet)],[tr("同样本净盈利 − EV"),money(r.evDiff)],[tr("All-in EV 赢率"),money(evRate(r))+' bb/100'],[tr("EV 已知玩家手"),fmt(r.evKnown)],[tr("EV 未知玩家手"),fmt(r.player_hands-r.evKnown)],[tr("最大回撤"),money(d.amount)]].map(([k,v])=>`<div class="row">${k}<span class="spacer"></span><b>${v}</b></div>`).join('')}
 ${note(paceHelp+` ${tr("全池和分组表示所选范围内的合计速度。")}`+(r.hands>r.timedHands?` ${tr("本次有")} `+fmt(r.hands-r.timedHands)+` ${tr("手所在场次无可计时的间隔。")}`:''))}
 ${note(`${tr("金额为")} ${S.scope.unit}${tr("。赢率按每手大盲换算，分母为已知结算玩家手。多人同手时每人分别计入一次。All-in EV 赢率按 EV 已知玩家手计算。全下后按已知底牌和当时的公共牌枚举余牌，用扣费后可分底池乘权益，再减实际投入。未发生有效全下或河牌才全下时保留实收净额。全体合计时对手间的调整会互相抵消。")}`)}
 ${r.charges?note(`${tr("抽水按每位玩家的净出资占整桌净出资的比例估算，分别分摊基础（Rake）与 Extra（Jackpot）。计算时扣除未跟注的退回金额，不含 Cash Drop 奖励。先按每手大盲换算，再按")} ${fmt(r.charges.players)} ${tr("个入选玩家手计算每百手费用，包括零出资。")}${r.charges.players>r.charges.covered?`${tr("有")} `+fmt(r.charges.players-r.charges.covered)+` ${tr("个玩家手无法分摊，金额和费率仅含已知部分。")}`:''}${tr("净盈利不重复扣费。")}${r.charges.mismatch?`${tr("其中")} `+fmt(r.charges.mismatch)+` ${tr("手牌的摘要底池与动作合计不符，按可见出资比例估算。")}`:''}`):''}
 ${r.evPartial?note(tr("部分玩家手因结算未核平、底牌不全或边池无法拆分而跳过。EV 小计与净盈利的样本可能不同。")):''}
 ${d.amount<0?btn('drawdown',`${tr("查看回撤 · 第")} ${fmt(r.offset+d.from+1)} ${tr("至")} ${fmt(r.offset+d.to)} ${tr("手")}`):''}${btn('csv',tr("导出手牌 CSV"))}</div>`)
}
async function hands({root,scope,api}){
 const r=await api('hands',{scope,page:S.handPage,size:50,sort:S.handSort,desc:S.desc,q:handQ,starred})
 rows=r.rows
 root.innerHTML=`<div class="row"><h1>${tr("手牌记录")}</h1>${heading()}<span class="spacer"></span>${btn('go',tr("返回曲线"),'/overview')}</div><form class="row fields-inline" id="hand-search"><input name="q" placeholder="${tr("#牌号、22、AKs、AsKh")}" value="${esc(handQ)}"><button class="btn">${tr("查找")}</button>${btn('star-filter',tr("只看收藏"),'',starred?'btn lit':'btn')}<span class="spacer"></span><small>${fmt(r.unique)} ${tr("手 · 每行一玩家手 ·")} ${scope.unit}</small>${btn('csv',tr("导出范围 CSV"))}</form>
 <div class="table-wrap"><table class="sheet"><thead><tr><th></th>${[['date',tr("时间 / 牌号")],['',tr("玩家")],['',tr("位置")],['',tr("底牌")],['',tr("公共牌")],['pot',S.meta.multi?(local('底池','Pot')):tr("底池 $")],['',tr("摊牌")],['net',tr("净额")],['','All-in EV']].map(([k,t])=>`<th>${k?btn('hand-sort',t+(k===S.handSort?(S.desc?' ↓':' ↑'):''),k,''):t}</th>`).join('')}</tr></thead><tbody>${rows.map((r,i)=>`<tr data-act="hand-row" data-v="${i}" class="${r.id===S.selectedHand?'selected':''}"><td>${ib('star','star',tr("切换收藏"),i,r.starred?'gold':'')}</td><td>${btn('hand-row',esc(r.date),i,'')}<small>${esc(r.site_id)}</small></td><td>${esc(r.player)}</td><td>${esc(r.position)}</td><td>${cards(r.cards)}</td><td>${cards(r.board)}</td><td>${r.currency?esc(r.currency)+' ':''}${fmt(r.pot,2)}</td><td>${r.showdown==null?'—':r.showdown?tr("是"):tr("否")}</td><td>${cell(r.net)}</td><td>${cell(r.ev)}</td></tr>`).join('')}</tbody></table></div>${!r.total?empty(tr("没有匹配的玩家手。")):''}${pager('hands-page',S.handPage,r.total)}`
 $('#hand-search').onsubmit=e=>{e.preventDefault();handQ=e.target.q.value.trim();resultsAction('hands-page',1)}
}
export async function openHand(id,pid,decision){
 const p=dialog(tr("手牌详情"),tr("读取中…"),'',true)
 try{
 const r=await api('hand',{id:+id,pid,scope:S.scope})
 if(!p.isConnected)return
 S.selectedHand=r.id
 const symbol=currencyMark(r.currency),unit=S.scope.unit
 const fixes={
  small_blind:local('按实际小盲注校正','Small blind corrected to the posted amount'),
  co_payment:local('恢复 CO 投入','CO contribution restored'),
  flop_payment:local('恢复翻牌投入','Flop contribution restored'),
  flop_bet:local('按跟注额恢复翻牌下注','Flop bet restored from a call'),
  flop_call:local('恢复翻牌跟注','Flop call restored'),
  flop_check_fold:local('恢复翻牌过牌弃牌','Flop check-fold restored'),
  flop_lead:local('恢复翻牌领打','Flop lead restored'),
  flop_raise:local('恢复翻牌加注','Flop raise restored'),
  co_price:local('按跟注差额恢复 CO 投入','CO price restored'),
  showdown_credit:local('按摊牌和边池复核派奖','Showdown award reconciled'),
  missing_co:local('保留空缺 CO','Vacant CO preserved'),
  flop_check:local('补齐翻牌过牌','Flop check restored'),
  flop_fold:local('补齐翻牌弃牌','Flop fold restored'),
  closing_call:local('修正全下后的跟注','Closing call corrected'),
  winner_show:local('赢家事后亮牌','Winner revealed after folds'),
  folded_show:local('弃牌者事后亮牌','Folded cards revealed')
 }
 const repaired=String(r.repairs||'').split(',').filter(Boolean).map(x=>{
  const [k,seat]=x.split(':')
  if(k==='pot_rebuilt')return local('已按核验后的行动与派奖重算底池','Pot reconciled with actions and awards')
  return (Object.hasOwn(fixes,k)?fixes[k]:esc(k))+(seat?' · '+local('座位 ','Seat ')+esc(seat):'')
 }).join(' / ')
 $('.drawbody',p).innerHTML=`<div class="fields"><div class="row"><h3>${esc(r.site_id)}</h3>${esc(r.date)} ${esc(r.zone||"")}<span class="spacer"></span>${esc(r.player)}</span></div>${r.mtt?`<strong>${esc(r.mtt.title)} · #${esc(r.mtt.tournament)}</strong><span>Lv. ${r.mtt.level} · ${fmt(r.mtt.sb)}/${fmt(r.mtt.bb)} · Ante ${fmt(r.mtt.ante)}</span>`:''}<small>${tr("牌桌")} ${r.currency?esc(r.source)+' · '+esc(r.currency)+' · ':''}${esc(r.table)} ${tr("· 大盲 $").replace("$",symbol)}${fmt(r.bb,2)}${r.straddle?' · ST '+symbol+fmt(r.straddle,2)+' ('+fmt(r.straddle/r.bb,2)+' BB)':''} · ${r.balanced?tr("账本已核平"):tr("金额未完全核平")}</small>

 ${repaired?note(local('导入校正 · ','Import notes · ')+repaired):''}
 <div class="rp"></div>
  ${r.mtt?'':feePanel(r.raw,r.feeShare,r)}
 <details><summary>${tr("显示终局牌面及事后底牌")}</summary><div class="row">${finalBoards(r,cards)}<small>${tr("终局牌面 · 底池 $").replace("$",symbol)}${fmt(r.pot,2)}</small></div>
 ${r.allin?.stage?note(({preflop:tr("翻前"),flop:tr("翻牌"),turn:tr("转牌")})[r.allin.stage]+tr("全下 · 扣费后可分 $").replace("$",symbol)+fmt(r.allin.netPot,2)+(r.allin.pots?` ${tr("· 分层计算，详见各池权益")}`:'')+` ${tr("· All-in EV 以")} `+S.scope.unit+` ${tr("显示")}`):r.participants.some(x=>x.showdown&&x.ev==null&&x.net!=null)?note(tr("这手牌的全下权益或边池分配无法可靠确认，相关座位的 EV 留空。")):''}
 ${(r.allin?.pots||[]).map((v,i)=>note((i?`${tr("边池")} `+i:tr("主池"))+' · '+symbol+fmt(v.netPot,2)+' · '+Object.entries(v.shares).map(([s,x])=>`${tr("座位")} `+s+' '+pct(100*x)).join(' / '))).join('')}
 <div class="table-wrap"><table class="sheet"><thead><tr><th>${tr("位置")}</th><th>${tr("全桌座位")}</th><th>${tr("已知底牌")}</th><th>${tr("筹码 $").replace("$",symbol)}</th><th>${tr("净额")} ${unit}</th><th>${tr("权益")}</th><th>All-in EV ${unit}</th></tr></thead><tbody>${r.participants.map(x=>`<tr><td>${esc(x.position)}</td><td>${esc(x.player)}</td><td>${cards(x.cards)}</td><td>${fmt(x.stack,2)}</td><td>${cell(x.net)}</td><td>${x.equity==null?'—':pct(x.equity*100)}</td><td>${cell(x.ev)}</td></tr>`).join('')}</tbody></table></div>
 </details><details><summary>${tr("查看原始牌谱")}</summary><pre>${esc(r.original||r.raw)}</pre></details></div>`
 mountReplay(p,r,decision,S.scope.unit)
 }catch(e){$('.drawbody',p).textContent=e.message}
}
async function positions({root,scope,api}){

 const r=await api('positions',{scope})
 const row=(x,y)=>`<tr><td>${x.hands?btn('position',esc(x.position),x.position,'btn'):esc(x.position)}</td><td>${fmt(x.hands)}</td><td>${fmt(x.known)}</td><td>${cell(x.net)}</td><td>${cell(x.bb100)}</td><td title="${fmt(x.vhits)} / ${fmt(x.vopp)}">${pct(x.vpip)}</td><td title="${fmt(x.phits)} / ${fmt(x.popp)}">${pct(x.pfr)}</td></tr>`
 root.innerHTML=`<div class="row"><h1>${tr("位置表现")}</h1>${heading()}</div>
 <div class="table-wrap"><table class="sheet"><thead><tr><th>${tr("位置")}</th><th>${tr("玩家手")}</th><th>${tr("已结算")}</th><th>${tr("净额")} ${scope.unit}</th><th>bb/100</th><th>VPIP</th><th>PFR</th></tr></thead><tbody>${r.rows.map(row).join('')}</tbody></table></div><p>${tr("点击位置查看手牌，悬停查看 VPIP、PFR 的命中数与机会数。")}</p>`
}
function download(blob,name){
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),20000)
}
export async function resultsAction(a,v){
 switch(a){
 case 'player-stats':return playerCard(S.scope)
 case 'curve-all':return curveTarget(null)
 case 'curve-hero':return curveTarget(defaultHero())
 case 'curve-groups':return curveGroups()
 case 'curve-group':{const g=group(v);return curveTarget({group:g.id},g.mode,g.source||'')}
 case 'hero-menu':return heroMenu()
 case 'hero-pin':case 'hero-unpin':{
  S.meta=await api('hero-set',{id:a==='hero-pin'?v:null})
  return curveTarget(defaultHero())
 }
 case 'series':{const left=S.visible.filter(k=>k!==v);if(!S.visible.includes(v))left.push(v);if(left.some(k=>data[k]!=null)){S.visible=left;persist();repaint()}return}
 case 'period':return apply({start:+v?dateAgo(+v):'',end:+v?S.meta.end.slice(0,10):''})
 case 'numbers':return numbers()
 case 'drawdown':return apply({lo:data.offset+data.drawdown.from+1,hi:data.offset+data.drawdown.to})
 case 'hand':return openHand(v)
 case 'hand-row':return openHand(rows[v].id,rows[v].pid)
 case 'hands-page':S.handPage=+v;S.scroll[S.page]=0;return go(S.page)
 case 'hand-sort':S.desc=S.handSort!==v||!S.desc;S.handSort=v;return resultsAction('hands-page',1)
 case 'star-filter':starred=!starred;return resultsAction('hands-page',1)
 case 'star':await api('star',{id:rows[v].id,starred:!rows[v].starred});return go(S.page)
 case 'position':if(S.scope.lo)return toast(tr("请先退出选区，再按位置筛选。"));handQ='';starred=false;return apply({positions:[v]},'/hands')
 case 'csv':{
 const r=await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scope:{...S.scope,generation:S.meta.generation},generation:S.meta.generation})})
 if(!r.ok)throw Error((await r.json()).error||tr("导出失败"))
 return download(await r.blob(),tr("Euboulia-范围玩家手.csv"))}
 default:return false
 }
}
