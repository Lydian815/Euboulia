import {local as L} from './i18n.js'
import {esc,fmt,tone} from './app.js'

const labels={
  vpip:'VPIP',pfr:'PFR',rfi:'RFI',three:'3-Bet',
  openJam:L('开推','Open shove'),rejam:L('再推','Reshove'),
  callJam:L('跟推','Call shove'),foldJam:L('面对推弃牌','Fold to shove'),
  wtsd:'WTSD',wsd:'W$SD',n:L('玩家手','Player hands'),hands:L('手牌','Hands'),
  depth:L('平均深度','Avg. stack'),chips:L('净筹码','Net chips'),chipEV:'Chip EV',
  bb:L('净赢 BB','Net BB'),bb100:'bb/100',ev100:'EV bb/100',first:L('开始日期','Start date'),
  positions:L('位置','Positions'),depths:L('开局深度','Starting stack'),
  tournaments:L('赛事','Tournaments'),levels:L('盲注级别','Blind levels')
}
const rules={
  vpip:L('翻前有决策时，自愿投入筹码的比例。盲注和前注不计入。','Voluntarily put chips in preflop when able to act. Blinds and antes are excluded.'),
  pfr:L('翻前有决策时，至少加注一次的比例。','Raised at least once when able to act preflop.'),
  rfi:L('无人入池且有加注权时率先加注，含开推。','Raised first in when raising was legal, including open shoves.'),
  three:L('直接面对一次足额开池且仍可加注，统计再次加注。不含挤压。','Reraised when directly facing a full open with legal raising rights. Excludes squeezes.'),
  openJam:L('无人入池且有加注权时，直接全下开池。','Shoved first in when the pot was unopened and a raise was legal.'),
  rejam:L('直接面对一次非全下的足额开池且有加注权时，全下再加注。','Shoved when directly facing a full, non-all-in open with legal raising rights.'),
  callJam:L('面对翻前全下加注且需要补筹码时，选择跟注。包括筹码不足的跟注。','Called a preflop shove, including calls for less.'),
  foldJam:L('面对翻前全下加注且需要补筹码时，选择弃牌。其余行动可能是再加注。','Folded when facing a preflop shove. Other responses include calls and raises.'),
  wtsd:L('看到翻牌的玩家手中，进入摊牌的比例。','Reached showdown after seeing the flop.'),
  wsd:L('看到翻牌且摊牌、结果已知时，整手净赢的比例。','Finished ahead on settled showdowns after seeing the flop.')
}
const signed=(value,digits=0)=>value==null?'—':Math.abs(value)<.5*10**-digits?fmt(0,digits):(value>0?'+':'')+fmt(value,digits)
const samples=([hits,n])=>fmt(hits)+' / '+fmt(n)
const rate=([hits,n])=>n?fmt(100*hits/n,1)+'%':'—'
const depthName=r=>r.lo==null?'—':r.hi==null?r.lo+'+ BB':!r.lo?'&lt; '+r.hi+' BB':r.lo+'–'+r.hi+' BB'
const date=r=>esc((r||'').slice(0,10))
const overviewKeys=['hands','n','depth','chips','chipEV','bb','bb100','ev100','vpip','pfr','three']
const hudKeys=['n','vpip','pfr','rfi','three','openJam','rejam','callJam','foldJam','wtsd','wsd','bb100','ev100']
const hint=L('命中 / 机会','Hits / opportunities')

function metric(k,r,full=false){
  const pair=r.stats[k],v=r[k]
  if(pair)return `<span class="mt-frequency">${rate(pair)}</span><small>${samples(pair)}</small>`
  if(k==='depth')return fmt(v,1)+' BB'
  if(k==='first')return date(v)
  if(k==='n'||k==='hands')return fmt(v)
  const count=k==='chipEV'||k==='ev100'?r.evKnown:r.known
  const detail=(full||count<r.n)?`<small>${L('已知','Known')} ${samples([count,r.n])}</small>`:''
  return `<span class="${tone(v)}">${signed(v,k==='chips'?0:k==='chipEV'?1:2)}</span>${detail}`
}

function definitions(overview,hasRival){
  const base=L('筹码深度按发牌前的个人筹码除以本手大盲计算，含随后支付的前注和盲注。深度区间含下限、不含上限。','Stack depth is the starting stack before posting, divided by the big blind. Each band includes its lower bound only.')
  const money=L('每手先换算成 BB。实际和全下调整赢率分别按有结算和有 EV 的玩家手计算。','Each hand is converted to BB first. Actual and adjusted rates use their respective known player hands.')
  const opp=L('指定对手时，3-Bet、再推和面对全下的指标要求下注者是选中的对手。','With an opponent selected, 3-bets, reshoves and shove responses require that opponent as the aggressor.')
  return `<details class="mt-help"><summary>${L('统计口径','How it’s counted')}</summary>
    <p>${base} ${money} ${hasRival?opp:''}</p>
    ${overview?'':`<dl>${Object.entries(rules).map(([k,v])=>`<div><dt>${labels[k]}</dt><dd>${v}</dd></div>`).join('')}</dl>`}
    </details>`
}

function headline(r,overview){
  const keys=overview?['chips','chipEV','bb100','ev100','depth']:['vpip','pfr','three','rfi','openJam','rejam','callJam','foldJam']
  return `<div class="mt-strip ${overview?'mt-results':''}">${keys.map(k=>
    `<div title="${esc(rules[k]||labels[k])}"><span>${labels[k]}</span><strong>${metric(k,r,true)}</strong></div>`
  ).join('')}</div>`
}

function chart(host,data){
  const points=data.curve,n=data.summary.hands
  const series=[1,2].filter(i=>i===1?data.summary.known:data.summary.evKnown)
  if(!series.length)return
  const values=points.flatMap(p=>series.map(i=>p[i])).filter(Number.isFinite)
  const min=Math.min(...values),max=Math.max(...values),span=max-min||2
  const lo=min-.08*span,hi=max+.08*span
  const x=p=>p[0]/n*1000,y=v=>(hi-v)/(hi-lo)*240
  const lines=series.map(i=>{
    let move=true,d=''
    for(const p of points){
      if(p[i]==null){move=true;continue}
      d+=(move?'M':'L')+x(p).toFixed(2)+' '+y(p[i]).toFixed(2)
      move=false
    }
    return `<path class="mt-series-${i}" d="${d}" vector-effect="non-scaling-stroke"/>`
  }).join('')
  const ticks=[max,0,min].filter((v,i,arr)=>arr.indexOf(v)===i&&(!v||Math.abs(v)/span>.13))
  const guides=ticks.map(v=>`<span style="top:${y(v)/2.4}%"><b>${fmt(v,0)}</b></span>`).join('')
  const last=points.length-1
  host.innerHTML=`<div class="mt-legend"><strong>${L('累计筹码','Cumulative chips')}</strong>
    <output></output></div>
    <div class="mt-plot" tabindex="0" role="slider" aria-label="${L('累计筹码，左右键浏览','Cumulative chips. Use left and right arrows to explore.')}" aria-valuemin="0" aria-valuemax="${last}">
    ${guides}<svg viewBox="0 0 1000 240" preserveAspectRatio="none" aria-hidden="true">${lines}</svg><i hidden></i></div>
    <div class="mt-axis"><span>0</span><span>${fmt(n)} ${labels.hands}</span></div>`
  const plot=host.querySelector('.mt-plot'),output=host.querySelector('output'),cursor=plot.querySelector('i')
  let at=last
  function show(i,track=true){
    at=Math.min(last,Math.max(0,i))
    const p=points[at]
    output.innerHTML=`<span>${fmt(p[0])} ${labels.hands}</span>`+series.map(j=>
      `<span class="mt-series-${j}">${j===1?labels.chips:labels.chipEV} <b>${signed(p[j],j===1?0:1)}</b></span>`).join('')
    plot.setAttribute('aria-valuenow',at)
    plot.setAttribute('aria-valuetext',output.textContent)
    cursor.hidden=!track
    cursor.style.left=(x(p)/10)+'%'
  }
  plot.onpointermove=e=>{
    const bounds=plot.getBoundingClientRect(),hand=(e.clientX-bounds.left)/bounds.width*n
    const i=points.findIndex(p=>p[0]>=hand)
    show(i<0?last:i&&hand-points[i-1][0]<points[i][0]-hand?i-1:i)
  }
  plot.onpointerleave=plot.onblur=()=>show(last,false)
  plot.onkeydown=e=>{
    if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){
      e.preventDefault()
      show(e.key==='Home'?0:e.key==='End'?last:at+(e.key==='ArrowLeft'?-1:1))
    }
  }
  show(last,false)
}

function rowName(group,r){
  if(group==='tournaments')return `<button data-tournament="${esc(r.tournament)}" title="${esc(r.title)}"><b>${esc(r.title)||L('锦标赛','Tournament')}</b><small>#${esc(r.tournament)}</small></button>`
  if(group==='levels')return `<button data-level="${esc(r.level)}" data-sb="${r.sb}" data-bb="${r.blind}" data-ante="${r.ante}" title="${L('筛选同级别的全部手牌','Filter all hands at this level')}"><b>${r.level==null?'':L('级别','Level')+' '+fmt(r.level)+' · '}${fmt(r.sb)} / ${fmt(r.blind)}</b><small>${L('前注','Ante')} ${fmt(r.ante)}</small></button>`
  return group==='positions'?esc(r.position):depthName(r)
}

function report(host,data,overview,apply){
  const groups=overview?['tournaments','levels']:['positions','depths']
  let tab=groups[0],selected=-1,sort='',desc=true,page=0
  const size=40,all=data.summary
  function render(focus){
    const current=selected<0?all:data.depths[selected]
    const detail=tab==='positions'&&selected>=0
    const rows=[...(detail?current.positions:data[tab])]
    const keys=overview?(tab==='tournaments'?['first',...overviewKeys]:overviewKeys):hudKeys
    if(sort){
      const value=r=>{
        const p=r.stats[sort]
        return p?(p[1]?p[0]/p[1]:null):r[sort]
      }
      rows.sort((a,b)=>{
        const x=value(a),y=value(b)
        if(x==null||y==null)return Number(x==null)-Number(y==null)
        return (x>y?1:x<y?-1:0)*(desc?-1:1)
      })
    }
    const tabs=groups.map(g=>`<button data-tab="${g}" aria-pressed="${g===tab}">${labels[g]}</button>`).join('')
    const bands=overview?'':`<div class="mt-bands">${[all,...data.depths].map((r,i)=>
      `<button data-band="${i-1}" aria-pressed="${i-1===selected}"><b>${i?depthName(r):L('全部深度','All stacks')}</b>
        <small>${fmt(r.n)}</small><i style="width:${100*r.n/all.n}%"></i></button>`).join('')}</div>`
    const heading=keys.map(k=>`<th scope="col" aria-sort="${sort===k?(desc?'descending':'ascending'):'none'}">
       <button data-sort="${k}" title="${esc(rules[k]||labels[k])}">${labels[k]}${sort===k?(desc?' ↓':' ↑'):''}</button></th>`).join('')
    const row=(r,total=false)=>`<tr><th scope="row">${total?L('合计','Total'):rowName(tab,r)}</th>
      ${keys.map(k=>`<td>${metric(k,r)}</td>`).join('')}</tr>`
    const pages=Math.ceil(rows.length/size)
    const nav=pages<2?'':`<div class="mt-pager"><button class="btn" data-step="-1" ${page?'':'disabled'}>${L('上一页','Previous')}</button>
      ${page+1} / ${pages}<button class="btn" data-step="1" ${page+1<pages?'':'disabled'}>${L('下一页','Next')}</button></div>`
    const left=host.querySelector('.mt-scroll')?.scrollLeft||0
    host.innerHTML=`${bands}${overview?'':headline(current,false)}
      <div class="mt-tabs">${tabs}<small>${detail?depthName(current)+' · ':''}${hint}</small></div>
      <div class="mt-scroll" tabindex="0"><table><thead><tr><th scope="col">${labels[tab]}</th>${heading}</tr></thead>
      <tbody>${rows.slice(page*size,(page+1)*size).map(r=>row(r)).join('')}</tbody>
      <tfoot>${row(detail?current:all,true)}</tfoot></table></div>${nav}`
    if(focus)host.querySelector(focus)?.focus({preventScroll:true})
    host.querySelector('.mt-scroll').scrollLeft=left
  }
  host.onclick=e=>{
    const b=e.target.closest('button')
    if(!b)return
    const {tab:next,step,sort:k,band,tournament,level}=b.dataset
    if(tournament)return apply({tournament})
    if(level)return apply({level:+level,mttSB:+b.dataset.sb,bb:+b.dataset.bb,mttAnte:+b.dataset.ante})
    if(band!=null){selected=+band;tab='positions';page=0}
    else if(next){tab=next;page=0;sort='';selected=-1}
    else if(k){desc=k===sort?!desc:true;sort=k;page=0}
    else if(step){page+=+step}
    else return
    const [key,val]=Object.entries(b.dataset)[0]
    render(`[data-${key}="${val}"]`)
  }
  render()
}

export async function renderMTT({root,scope,api,signal,apply,go},view='hud'){
  const data=await api('mtt-stats',{scope})
  if(signal.aborted)return
  const r=data.summary,overview=view==='overview'
  if(!r.n){
    root.innerHTML=`<div class="blank"><p>${L('当前范围内没有锦标赛手牌。','No tournament hands in this selection.')}</p>
      <button class="btn" data-act="reset">${L('重置范围','Reset filters')}</button></div>`
    return
  }
  const title=overview?L('锦标赛概览','Tournament overview'):'MTT HUD'
  const subtitle=[fmt(data.tournaments.length)+' '+labels.tournaments,fmt(r.hands)+' '+labels.hands,
    fmt(r.n)+' '+labels.n,date(r.first)+(date(r.first)===date(r.last)?'':' – '+date(r.last))].join(' · ')
  root.innerHTML=`<section class="mt-report">
    <header><div><h1>${title}</h1><p>${subtitle}</p></div>
      <button class="btn mt-switch">${overview?'MTT HUD':L('锦标赛概览','Tournament overview')} →</button></header>
    ${overview?`${headline(r,true)}<p class="mt-prize">${L('只统计牌局筹码和全下调整结果。牌谱没有实际奖金，无法计算 ROI。','Results are in tournament chips. Hand histories do not include verified payouts, so ROI is unavailable.')}</p>
       <div class="mt-chart"></div>`:''}
    <div class="mt-breakdown"></div>
    ${definitions(overview,scope.opponent)}
    </section>`
  if(overview)chart(root.querySelector('.mt-chart'),data)
  root.querySelector('.mt-switch').onclick=()=>go(overview?'/mtt-hud':'/mtt')
  report(root.querySelector('.mt-breakdown'),data,overview,apply)
}
