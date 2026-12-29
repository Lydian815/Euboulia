import {tr,brand,english} from './i18n.js'
import {api,dialog,close,esc,who,apply} from './app.js'
const settings={samples:true,light:false}
export function playerCard(scope,name=who(scope),onCurve=null){
 const panel=dialog(tr("玩家统计"),'')
 panel.classList.add('card-shade')
 const host=panel.querySelector('.drawer')
 host.replaceChildren()
 host.className='player-card'
 host.tabIndex=-1
 host.focus()
 const life=new AbortController()
 panel.onDismiss=()=>life.abort()
 return mountStats(host,scope,life.signal,{name,onCurve})
}
export function mountStats(host,scope,lifetime,modal=null){
 const {name=who(scope),onCurve}=modal||{}
 const dismiss=modal?`<button data-set="close">${tr("关闭")}</button>`:''
 host.classList.toggle('light',!!modal&&settings.light)
 const root=host.attachShadow({mode:'open'})
 root.innerHTML='<link rel="stylesheet" href="/player-card.css"><main></main><div id="tooltip" hidden role="tooltip"></div>'
 const el=root.querySelector('main'),tip=root.querySelector('#tooltip')
 const L=(zh,en)=>english?en:zh
 const initialScope=scope
 let data,request
 lifetime.addEventListener('abort',()=>request?.abort(),{once:true})
 function batchControls(d){
  if(d.batches.length<2)return ''
  if(d.batches.length<=3&&d.batches.every(x=>x.name.length<=8)){
   const items={0:tr("全部")}
   for(const x of d.batches)items[x.id]=esc(x.name)
   return seg('batch',items)
  }
  return `<select aria-label="${tr("导入批次")}"><option value="0">${tr("全部批次")}</option>`+d.batches.map(x=>'<option value="'+x.id+'" '+(state.batch===x.id?'selected':'')+'>'+esc(x.name)+' · #'+x.id+'</option>').join('')+'</select>'
 }
 async function loadBatch(batch){
  hide()
  request?.abort()
  request=new AbortController()
  const signal=request.signal
  state.batch=batch
  el.innerHTML=`<div class="notice" role="status">${tr("正在读取")} `+esc(name)+` ${tr("的行动统计…")}`+dismiss+'</div>'
  try{
   data=await api('basic-stats',{scope,batch},signal)
   if(signal.aborted)return
   render()
   if(modal)root.querySelector('[data-set="close"]').focus({preventScroll:true})
  }catch(e){
   if(!signal.aborted)el.innerHTML='<div class="notice">'+esc(e.message)+(dismiss||`<button data-set="retry">${tr("重试")}</button>`)+'</div>'
  }
 }
 const icons={
  pre:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M10 4v16M15 4v16"/>',
  eye:'<path d="M2 12Q12 -4 22 12Q12 28 2 12Z"/><circle cx="12" cy="12" r="3"/>',
  blind:'<path d="M12 2l8 3v6q0 7-8 11-8-4-8-11V5zM8 12l3 3 5-6"/>',
  street:'<path d="M4 20V9m5 11V4m5 16v-7m5 7V7"/>',
  line:'<circle cx="5" cy="5" r="2"/><circle cx="19" cy="19" r="2"/><path d="M7 5h8a3.5 3.5 0 0 1 0 7H9a3.5 3.5 0 0 0 0 7h8"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
  moon:'<path d="M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11z"/>',
  info:'<circle cx="12" cy="12" r="9"/><path d="M12 16v-5m0-3h.1"/>'
 }
 const icon=k=>'<svg aria-hidden="true" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.8">'+icons[k]+'</svg>'
 const seatColors={Total:'ink',UTG:'red','UTG+1':'red','UTG+2':'gold',LJ:'gold',HJ:'gold',CO:'green',BTN:'cyan',SB:'blue',BB:'violet'}
 const streets=['Flop','Turn','River'],sc=['green','blue','violet']
 const labels={
  vpip:['VPIP',tr("翻前主动入池。做出翻前决策的手牌中，主动跟注或加注的比例。")],
  pfr:['PFR',tr("翻前加注率。做出翻前决策的手牌中，至少加注一次的比例。")],
  rfi:['RFI',tr("六人桌、无前注和抓盲，前面所有玩家弃牌时率先加注。")],
  cold:['Cold Call',tr("六人桌直接面对 2 至不足 3.3 BB 的开池时冷跟，排除大盲位。")],
  three:['3Bet',tr("六人桌直接面对 2 至不足 3.3 BB 的开池时再加注，排除挤压。")],
  sqz:['Squeeze',tr("六人桌面对开池与恰好一名冷跟者时再加注。")],
  f3:['Fold to 3Bet',tr("六人桌率先开池后，直接面对非挤压 3Bet 选择弃牌。")],
  c3:['Call 3Bet',tr("六人桌率先开池后，直接面对非挤压 3Bet 选择跟注。")],
  four:['4Bet',tr("六人桌率先开池后，直接面对非挤压 3Bet 选择再加注。")],
  f4:['Fold to 4Bet',tr("六人桌自己直接 3Bet 后，面对开池者 4Bet 时弃牌。")],
  wtsd:['WTSD',tr("单挑 SRP 和 3BP 中，进入摊牌的比例。")],
  wsd:['W$SD',tr("单挑 SRP 和 3BP 中，已结算摊牌手牌净盈利大于零的比例。")],
  wwsf:['WWSF',tr("单挑 SRP 和 3BP 中，看过翻牌且已结算的手牌净盈利大于零的比例。")],
  af:['AF',tr("翻后激进因子。下注和加注次数之和除以跟注次数，不以百分比计。")],
  steal:['Steal',tr("CO、BTN 或 SB 前面全部弃牌，自己率先加注的比例。")],
  bet:['Bet',tr("本街尚无人下注，轮到自己时主动下注。")],
  afq:['Agg%',tr("所有翻后决策中下注或加注的比例。分母包含过牌、跟注和弃牌。")],
  cbet:['CBet',tr("翻前最后加注者在无人先下注时持续下注。转牌、河牌要求此前各街均由其持续下注且未遭加注。")],
  xr:['Check Raise',tr("本街先过牌，之后面对首次下注且有权加注时加注。")],
  donk:['Donk Bet',tr("单挑时，抢在有持续下注权的对手行动之前下注。")],
  probe:['Bet vs Miss',tr("翻前跟注者在有位置时，面对翻前最后加注者放弃持续下注而过牌，随后下注。转牌和河牌要求此前各街的持续下注均被跟注，且未遭加注。")],
  fold:['Fold to Bet',tr("面对本街首次下注，在尚无其他加注时弃牌。")],
  foldcb:['Fold to CBet',tr("面对持续下注，尚无其他加注时弃牌。")],
  callcb:['Call CBet',tr("面对持续下注，尚无其他加注时跟注。")],
  raisecb:['Raise CBet',tr("面对持续下注且有权加注时加注。")],
  fraise:['Bet / Fold',tr("本街自己先下注，面对第一次加注时弃牌。")]
 }
 const pots={any:'SRP + 3BP',srp:'SRP', '3bp':'3Bet Pot'}
 const fmt=n=>n.toLocaleString('en-US'),compact=n=>n<1000?n:n<100000?(n/1000).toFixed(1)+'k':Math.round(n/1000)+'k'
 const state={batch:0,pot:'any',tab:'post',samples:settings.samples}
 let active=null,pin=null,stats={},info=[]
 function seg(name,items){
  return '<div class="seg">'+Object.entries(items).map(([k,v])=>'<button data-set="'+name+'" data-value="'+k+'" class="'+(String(state[name])===k?'on':'')+'" aria-pressed="'+(String(state[name])===k)+'">'+v+'</button>').join('')+'</div>'
 }
 const color=c=>'style="--c:var(--'+c+')"'
 function metric(key,title,desc,style='num',c='ink'){
  const [a,n]=stats[key]||[0,0],ratio=key.endsWith('.af.all')||key.includes('.af.')
  const val=n?(a*(ratio?1:100)/n).toFixed(ratio?2:1):'—'
  const idx=info.push({title,desc,a,n,val,ratio})-1
  const pct=n?(a*100/n).toFixed(3):0
  const open='<button class="'+(style==='kpi'?'':style==='steal'?'steal':'num')+'" data-key="'+idx+'" aria-label="'+title+' '+val+'，'+a+' / '+n+'" '+color(c)+'>'
  const bar='<span class="meter"><i style="--pct:'+pct+'%"></i></span>'
  if(style==='kpi')return open+'<label>'+title+'</label><span class="value">'+val+(!ratio&&n?'<em>%</em>':'')+'</span><small>'+fmt(a)+' / '+fmt(n)+'</small></button>'
  if(style==='steal')return open+'<span>'+title.split(' ')[0]+'<b>'+val+(n?'%':'')+'</b></span>'+bar+'</button>'
  if(!n)return '<span class="none" title="'+tr("无适用机会")+'">—</span>'
  return open+(style==='bar'?bar:'')+'<b>'+val+'</b><small class="'+(n<30?'warn':'')+'">'+compact(n)+'</small></button>'
 }
 function table(cls,head,cols,colors,body){
  return '<table class="'+cls+'"><thead><tr><th>'+head+'</th>'+cols.map((v,i)=>'<th scope="col" '+color(colors[i])+'>'+v+'</th>').join('')+'</tr></thead><tbody>'+body+'</tbody></table>'
 }
 function row(label,items,split=false){
  return '<tr class="'+(split?'split':'')+'"><th scope="row">'+label+'</th>'+items.map(x=>'<td>'+x+'</td>').join('')+'</tr>'
 }
 function scopeBar(){
  if(!initialScope.positions?.length)return ''
  const filtered=!!scope.positions?.length
  const seats=initialScope.positions.map(p=>p==='未知'?tr('未知'):p).join(' / ')
  const title=filtered?L('仅统计 ','Showing only ')+seats:L('本卡显示全部位置','All positions on this card')
  const note=filtered?L('合计、盲位和翻后也受此限制。','Totals, blind play and postflop stats use this filter too.'):L('全局筛选仍为 ','Global filter remains ')+seats
  const action=filtered?L('查看全部位置','Show all positions'):L('恢复位置筛选','Restore positions')
  return `<div class="seat-scope"><b>${esc(title)}</b><span>${esc(note)}</span><button data-set="positions" title="${L('右键也可切换位置范围','Right-click also toggles position scope')}">${action}</button></div>`
 }
 function togglePositions(){
  if(!modal)return apply({positions:[]})
  scope=scope.positions?.length?{...scope,positions:[],lo:null,hi:null}:initialScope
  return loadBatch(state.batch)
 }
 function preflop(){
  const pos=Object.keys(seatColors).filter(p=>!['UTG+1','UTG+2','LJ'].includes(p)||scope.positions?.includes(p)||stats['vpip.'+p]?.[1])
  const pc=pos.map(p=>seatColors[p])
  return table('pre',tr("指标 %"),pos,pc,['vpip','pfr','rfi','cold','three','sqz','f3','c3','four','f4'].map(k=>row(labels[k][0],pos.map((p,i)=>metric(k+(i?'.'+p:''),labels[k][0]+' · '+p,labels[k][1],'num',pc[i])),k==='f3'||k==='rfi')).join(''))
 }
 function blinds(){
  const action=['Fold','Call','3Bet'],colors=['red','blue','green']
  return table('blind',tr("防守方"),action,colors,['SB.CO','SB.BTN','BB.CO','BB.BTN','BB.SB'].map(p=>row(p.replace('.',' <span>vs</span> '),['fold','call','raise'].map((k,i)=>metric('blind.'+p+'.'+k,p.replace('.',' vs ')+' · '+action[i],tr("六人桌面对该位置 2 至不足 3.3 BB 的率先开池，行动到自己时尚无人跟注或再加注，选择")+[tr("弃牌"),tr("跟注"),tr("再加注")][i]+tr("的比例。"),'num',colors[i])),p==='BB.CO')).join(''))+
  `<div class="stealTitle"><b>${tr("偷盲率 · Steal")}</b><span class="mini">${tr("无人入池时率先加注")}</span></div><div class="blindRates">`+['CO','BTN','SB'].map(p=>metric('steal.'+p,p+' · Steal',labels.steal[1],'steal',seatColors[p])).join('')+'</div>'
 }
 const descPot=()=>({any:tr("单挑 SRP 或 3BP。"),srp:tr("单挑开池跟注。"),'3bp':tr("单挑开池、3Bet、开池者跟注。")})[state.pot]
 function postflop(){
  return [[tr("进攻 %"),'bet','cbet','probe','donk','xr','afq'],[tr("防守与反击 %"),'fold','foldcb','callcb','raisecb','fraise','af']].map(([name,...keys])=>table('post',name,streets,sc,keys.map(k=>row(labels[k][0],streets.map((st,i)=>metric(state.pot+'.'+k+'.'+st.toLowerCase(),labels[k][0]+' · '+st,descPot()+labels[k][1],k==='af'?'num':'bar',sc[i])),k==='af'||k==='afq')).join(''))).join('')
 }
 const acts={B:tr("下注"),X:tr("过牌"),C:tr("跟注"),F:tr("弃牌"),R:tr("加注"),XC:tr("过牌跟注"),XR:tr("过牌加注"),XF:tr("过牌弃牌")}
 const badge=k=>'<b style="color:var(--'+({B:'green',C:'blue',F:'red',X:'muted',R:'gold'})[k.at(-1)]+')">'+k+'</b>'
 function lines(){
  return [[tr("主动线路"),'B.B.B','B.X.B','X.B.B','X.X.B','XR.B.B','XC.B.B'],[tr("应对线路"),'C.C.C','C.C.F','XC.XC.XC','XC.XC.XF','XC.XR.B','B.X.C']].map(([name,...list])=>table('post lines',name,streets,sc,list.map(s=>{
   const seq=s.split('.')
   return row('<span class="combo">'+seq.map(badge).join('<em>›</em>')+'</span>',streets.map((st,i)=>{
    const path=seq.slice(0,i+1)
    const last=path.at(-1),when=last.length>1?tr("先过牌再面对下注"):('BX'.includes(last)?tr("尚无人下注"):tr("首次行动面对下注"))
    return metric(state.pot+'.line.'+path.join('.'),path.join(' → ')+' · '+st,descPot()+(i?tr("此前各街依次为")+path.slice(0,-1).map(x=>acts[x]).join(english?', ':'、')+(english?'. ':'。'):'')+tr("本街")+when+tr("时，选择")+acts[last]+tr("的比例。只记录所选玩家的行动，加注只统计可加注机会。"),'bar',sc[i])
   }))
  }).join(''))).join('')
 }
 function render(){
  hide();info=[]
  const d=data
  stats=d.stats
  el.className=state.samples?'':'noSamples'
  const rate=d.known?d.profit*100/d.known:null
  el.innerHTML=`<header>${modal?'<div class="brand"><img src="/emblem.svg" alt=""></div>':''}<div class="who"><h1 title="${esc(name)}">${esc(name)}</h1><small>${d.six===d.n&&d.n?"6-MAX":tr("玩家统计")} · ${fmt(d.players)} ${tr("玩家手")}</small></div>
  <div class="meta"><span><b>${fmt(d.n)}</b> ${tr("手")}</span><span><b style="color:var(--${rate<0?'red':'green'})">${rate==null?"—":rate.toFixed(2)}</b> bb/100</span><span class="date">${d.first}　–　${d.last}</span></div>
  <div class="tools">${batchControls(d)}${onCurve?`<button class="tool curve" data-set="curve">${tr("盈利曲线")}</button>`:""}<button class="tool samples ${state.samples?'on':''}" data-set="samples" aria-pressed="${state.samples}" title="${tr("显示或隐藏样本量")}">${icon('eye')}${tr("样本")}</button>
  ${modal?`<button class="tool" data-set="theme" title="${tr("切换浅色或深色")}" aria-label="${tr("切换主题")}">${icon(host.classList.contains('light')?'moon':'sun')}</button><button class="tool close" data-set="close" aria-label="${tr("关闭")}">×</button>`:''}</div></header>
  ${scopeBar()}
  ${d.n?"":`<div class="notice">${tr("当前范围没有手牌，可切换导入批次或调整筛选。")}</div>`}
  <div class="kpi">${['vpip','pfr','three','f3','wtsd','wsd','wwsf','af'].map((k,i)=>metric(k==='af'?'any.af.all':k,labels[k][0],labels[k][1],'kpi',['green','green','gold','gold','blue','blue','blue','violet'][i])).join('')}</div>
  <div class="topGrid"><section class="section"><div class="statHead"><h2 class="title">${icon('pre')}${tr("翻前行动")} ${english?'':'<span>PREFLOP</span>'}</h2><span class="mini">${state.samples?tr("频率 %　·　小字为机会数"):tr("按位置显示频率 %")}</span></div><div class="pre-wrap">${preflop()}</div></section>
  <aside class="section"><div class="statHead"><h2 class="title">${icon('blind')}${tr("盲位防守")} ${english?'':'<span>VS STEAL</span>'}</h2><span class="mini">${tr("面对首加")}</span></div>${blinds()}</aside></div>
  <section class="lower"><div class="statHead"><div class="tabs">${['post','line'].map((t,i)=>'<button data-set="tab" data-value="'+t+'" aria-pressed="'+(t===state.tab)+'" class="'+(t===state.tab?'on':'')+'">'+icon(i?'line':'street')+(i?tr("行动线"):tr("翻后数据"))+'</button>').join('')}</div>
  <div class="tools"><span class="mini">${state.tab==='post'?tr("按街统计　·　AF 为倍数"):tr("B 下注　X 过牌　C 跟注　R 加注　F 弃牌")}</span>${seg('pot',pots)}</div></div>
  <div class="double">${state.tab==='post'?postflop():lines()}</div></section>
  <footer>${icon('info')}<span>${state.tab==='post'?tr("点击数字查看定义和样本"):tr("各街按前序行动筛选，显示当前决策频率 %")}　${tr("·　翻后单挑 SRP / 3BP")} <strong>${fmt(d.hu)}</strong> ${tr("玩家手 · 净赢计胜")}${d.skipped?' · '+fmt(d.skipped)+` ${tr("手行动缺失")}`:''}${state.samples?`　·　<span style="color:var(--gold)">${tr("橙色样本 &lt; 30")}</span>`:''}</span>${modal?'<span class="brandname">'+brand+'</span>':''}</footer>`
 }
 function hide(){if(pin)pin.classList.remove('pinned');pin=active=null;tip.hidden=true}
 function show(node){
  if(!node||pin)return
  const m=info[node.dataset.key]
  tip.innerHTML='<strong>'+m.title+'</strong><div class="descr">'+m.desc+'</div><div class="counts"><span>'+fmt(m.a)+' / '+fmt(m.n)+(m.ratio?` ${tr("次跟注")}`:` ${tr("次机会")}`)+'</span><b>'+m.val+(m.ratio||!m.n?'':'%')+'</b></div>'+(m.n<30?`<div class="low">${tr("样本较少，请谨慎解读")}</div>`:'')
  tip.hidden=false;active=node
  const r=node.getBoundingClientRect(),h=tip.offsetHeight
  tip.style.left=Math.max(6,Math.min(innerWidth-tip.offsetWidth-6,r.x+r.width/2-tip.offsetWidth/2))+'px'
  tip.style.top=(r.top>h+10?r.top-h-7:r.bottom+7)+'px'
 }
 el.addEventListener('pointerover',e=>{if(!pin&&e.pointerType!=='touch'){const n=e.target.closest('[data-key]');if(n!==active)n?show(n):hide()}})
 el.addEventListener('pointerleave',()=>{if(!pin)hide()})
 el.addEventListener('focusin',e=>{if(e.target.matches(':focus-visible'))show(e.target.closest('[data-key]'))})
 el.addEventListener('focusout',()=>{if(!pin)hide()})
 root.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&pin){e.stopPropagation();hide()}
  if(modal&&e.key==='Tab'){
   const focus=[...root.querySelectorAll('button:not(:disabled),select')]
   if(root.activeElement===(e.shiftKey?focus[0]:focus.at(-1))){
    e.preventDefault();(e.shiftKey?focus.at(-1):focus[0]).focus()
   }
  }
 })
 root.addEventListener('click',e=>{
  const btn=e.target.closest('button'),p=pin;hide()
  if(!btn)return
  if(btn.hasAttribute('data-key')){if(btn!==p){show(btn);pin=btn;pin.classList.add('pinned')}return}
  const k=btn.dataset.set
  if(k==='close')return close()
  if(k==='positions')return togglePositions()
  if(k==='retry')return loadBatch(state.batch)
  if(k==='curve')return onCurve?.()
  if(k==='batch')return loadBatch(Number(btn.dataset.value))
  if(k==='theme')settings.light=host.classList.toggle('light')
  else if(k==='samples')settings.samples=state.samples=!state.samples
  else state[k]=btn.dataset.value
  const scroll=host.scrollTop
  render()
  host.scrollTop=scroll
  root.querySelector('[data-set="'+k+'"]'+(btn.dataset.value?'[data-value="'+btn.dataset.value+'"]':''))?.focus({preventScroll:true})
 })
 root.addEventListener('contextmenu',e=>{
  const b=e.target.closest('[data-set].on')
  if(e.target.closest('.seat-scope')){
   e.preventDefault();hide();return togglePositions()
  }
  if(state.batch&&(b?.dataset.set==='batch'||e.target.matches('select'))){
   e.preventDefault();return loadBatch(0)
  }
  if(state.pot!=='any'&&b?.dataset.set==='pot'){
   e.preventDefault();root.querySelector('[data-set=pot][data-value=any]').click();return
  }
  if(pin&&e.target.closest('[data-key],#tooltip')){e.preventDefault();hide()}
 })
 root.addEventListener('change',e=>{if(e.target.matches('select'))loadBatch(Number(e.target.value))})
 window.addEventListener('resize',hide,{signal:lifetime})
 window.addEventListener('scroll',hide,{capture:true,signal:lifetime})
 return loadBatch(0)
}
