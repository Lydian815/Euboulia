import {english} from './i18n.js'
import {btn,esc,fmt,money,tone,options,dialog,close} from './app.js'
import {bigCards} from './replay.js'

const L=(zh,en)=>english?en:zh
const seats=['UTG','HJ','CO','BTN','SB','BB']
const streets={preflop:L('翻前','Preflop'),flop:L('翻牌','Flop'),turn:L('转牌','Turn'),river:L('河牌','River')}
const verbs={check:L('过牌','Check'),bet:L('下注','Bet'),call:L('跟注','Call'),raise:L('加注','Raise'),fold:L('弃牌','Fold')}
const roles={opener:L('开池者','Opener'),caller:L('跟注者','Caller')}
const views={position:L('位置','Positions'),next_action:L('下一步行动','Next actions'),month:L('盈亏曲线','Graph'),starting_class:L('翻前范围','Preflop range'),made_hand:L('牌力','Hand strength'),draw:L('听牌','Draws'),board_texture:L('牌面','Board texture'),in_position:L('相对位置','IP / OOP'),pot_type:L('底池类型','Pot type'),combo:L('底牌组合','Combos')}
const statuses={hit:L('命中','Hits'),miss:L('未命中','Misses'),unknown:L('未知','Unknown'),all:L('全部','All')}
const branches={target:L('目标动作','Target action'),fullLine:L('完整线路','Full line')}
const labels={unknown:'未知',none:'无',ip:'有位置',oop:'无位置',paired:'对子面',double_paired:'双对面',trips_board:'三条面',monotone:'单色',two_tone:'双色',rainbow:'彩虹',disconnected:'离散',semi_connected:'半连张',connected:'连张',straight_heavy:'顺子密集',flush_heavy:'同花密集',high_card:'高牌',one_pair:'一对',two_pair:'两对',three_of_a_kind:'三条',straight:'顺子',flush:'同花',full_house:'葫芦',four_of_a_kind:'四条',straight_flush:'同花顺',flush_draw:'同花听牌',open_ended:'两头顺',double_gutshot:'双卡顺',gutshot:'卡顺',one_ended:'单头顺',combo_draw:'组合听牌',backdoor_straight_draw:'后门顺',backdoor_flush_draw:'后门同花',single_raised:'单次加注',unraised:'未加注',limped:'跛入',three_bet:'三下注',four_bet_plus:'四下注以上',straddled:'跨注',hit:'命中',miss:'未命中'}
function label(k){
 if(k.includes('.'))return k.split('.').map(v=>streets[v]||verbs[v]||v).join(' · ')
 if(k==='end')return L('行动结束','End of action')
 if(['ip','oop'].includes(k)&&english)return k.toUpperCase()
 return english?k.replaceAll('_',' '):labels[k]||k
}
const rate=(a,b)=>b?fmt(a/b*100,2)+'%':'—'
const button=(op,text,v='',cls='btn',off=false,title='')=>`<button type="button" data-line="${op}" data-val="${esc(v)}" class="${cls}" ${off?'disabled':''} ${title?'title="'+esc(title)+'" aria-label="'+esc(title)+'"':''}>${text}</button>`
const select=(key,items,value,name,i='')=>`<select data-field="${key}" data-i="${i}" aria-label="${esc(name)}">${options(Object.entries(items),value)}</select>`
const check=(key,on,text)=>`<label><input type="checkbox" data-field="${key}" ${on?'checked':''}> ${text}</label>`
const node=(street,actor,action,potPct)=>({street,actor,action,...(potPct?{potPct}:{})})
function example(mode){
 const base={perspectiveRef:'observer',groupBy:['position'],observationBasis:'decision_time'}
 if(mode==='position')return {...base,skipPreflopFolds:true,targetStep:2,steps:[node('preflop','BTN','raise'),node('preflop','BB','raise')]}
 const start={...base,openers:['UTG','HJ','CO','BTN'],callers:['BB'],roles:{},steps:[node('flop','caller','check'),node('flop','opener','bet')],targetStep:2}
 if(mode==='flop')return start
 start.steps[1].potPct=[25,40]
 start.steps.push(node('flop','caller','call'),node('turn','caller','check'),node('turn','opener','check'),node('river','caller','check'),node('river','opener','bet',[61,80]),node('river','caller','call'))
 return {...start,targetStep:7,requireEnd:true}
}
function describe(x){
 return [streets[x.street],roles[x.actor]||x.actor,verbs[x.action],x.potPct?x.potPct.join('–')+'%':''].join(' ')
}
function chart(rows){
 const series=rows.filter(x=>x.key.month!=='unknown'&&x.data.known).sort((a,b)=>a.key.month.localeCompare(b.key.month))
 if(!series.length)return ''
 let net=0,profit=0
 const points=[{net,profit},...series.map(({data})=>({net:net+=data.net,profit:profit+=data.profit}))]
 const values=points.flatMap(p=>[p.net,p.profit]),min=Math.min(...values),max=Math.max(...values)
 const y=v=>172-158*(v-min)/(max-min||1)
 return `<div class="la-graph"><div class="row"><b>${L('整手净盈利','Net')} ${money(net)} BB</b><b>${L('动作收益','Action profit')} ${money(profit)} BB</b><small>${L('按月累计 · 已知结算','Monthly cumulative · known results')}</small></div>
 <svg viewBox="0 0 850 190" role="img" aria-label="${views.month}">${[...new Set([min,0,max])].map(a=>`<text x="0" y="${y(a)+4}">${fmt(a)}</text><path d="M100 ${y(a)} H844" stroke="var(--line)"/>`).join('')}
 ${['net','profit'].map((k,i)=>`<polyline fill="none" stroke-width="2.5" stroke="${i?'var(--accent)':'var(--profit)'}" points="${points.map((p,j)=>[100+j*744/series.length,y(p[k])].join(',')).join(' ')}"/>`).join('')}</svg>
 <div class="row"><small>${series[0].key.month}</small><span class="spacer"></span><small>${series.at(-1).key.month}</small></div></div>`
}
function matrix(rows){
 const ranks=[...'AKQJT98765432'],map=new Map(rows.map((x,i)=>[x.key.starting_class,i]))
 const max=Math.max(1,...rows.filter(x=>x.key.starting_class!=='unknown').map(x=>x.data.hits))
 return `<div class="la-grid">${ranks.flatMap((a,i)=>ranks.map((b,j)=>{
  const code=i===j?a+b:i<j?a+b+'s':b+a+'o',k=map.get(code),d=rows[k]?.data
  return `<button type="button" data-line="bucket" data-val="${k}" ${d?'':'disabled'} style="--heat:${Math.sqrt((d?.hits||0)/max)*.75}" title="${code} · ${fmt(d?.hits)} / ${fmt(d?.opps)} · ${rate(d?.hits,d?.opps)}"><b>${code}</b><span>${d?fmt(d.hits):'·'}</span></button>`
 })).join('')}</div>`
}
const cache=new Map()
export function renderLines(ctx){
 const {root,scope,meta,api,apiCancelable,signal,openHand,toast,preset,apply}=ctx
 const key=JSON.stringify([meta.generation,scope]),prev=cache.get(meta.library)
 const state=!preset&&prev?.key===key?prev:{key,q:preset?.steps?preset:prev?.q||example('river'),branch:'target',status:'hit',page:1,tab:'position',open:true}
 cache.clear()
 cache.set(meta.library,state)
 let q=state.q,busy,error='',rows=[]
 const wrap=document.createElement('section')
 wrap.className='la'
 root.replaceChildren(wrap)
 const isRole=()=>Array.isArray(q.openers)
 const stop=()=>{busy?.abort();busy=null}
 signal.addEventListener('abort',stop,{once:true})
 function clear(){
  stop()
  Object.assign(state,{q,result:null,open:true,page:1,bucket:null,show:false,groupPage:0,status:'hit'})
  error=''
 }
 function role(k){
  const group=q.roles?.[k]?.group||q.roles?.[k]||''
  const groups={'':L('不限分组','All groups'),...Object.fromEntries((meta.groups||[]).map(g=>[g.id,g.name+' · v'+g.version]))}
  if(group&&!groups[group])groups[group]=L('原分组不可用','Group unavailable')
  return `<div class="la-role"><b>${roles[k]}</b>${seats.map(x=>button('seat',x,k+'s:'+x,'la-chip '+(q[k+'s'].includes(x)?'on':''))).join('')}${select(k,groups,group,roles[k])}</div>`
 }
 function step(x,i){
  const size=(n,k)=>`<input type="number" aria-label="${i+1} · ${n} %" data-field="${k}" data-i="${i}" value="${esc(x.potPct?.[k==='min'?0:1])}" placeholder="${n}" min="0" step="1">`
  const active=i+1===q.targetStep
  return `<div class="la-step ${active?'target':''}">${button('target',i+1,i,'la-num',false,L('设为目标','Set target')+' '+(i+1))}
  ${select('street',isRole()?Object.fromEntries(Object.entries(streets).slice(1)):streets,x.street,L('街道','Street'),i)}
  ${select('actor',isRole()?roles:Object.fromEntries(seats.map(s=>[s,s])),x.actor,L('行动者','Actor'),i)}
  ${select('action',verbs,x.action,L('动作','Action'),i)}
  <div class="la-size">${x.action==='bet'?size(L('下限','Min'),'min')+' – '+size(L('上限','Max'),'max')+' %':active?branches.target:''}</div>
  ${button('add','＋',i,'la-num',q.steps.length>=64,L('在后面插入','Insert after'))}${button('remove','×',i,'la-num',q.steps.length===1,L('移除动作','Remove step'))}</div>`
 }
 function editor(){
  return `<div class="la-editor">
   <div class="row">${button('role',L('单挑 · 单次加注池','Heads-up · SRP'),'','la-chip '+(isRole()?'on':''))}${button('positions',L('指定位置','By position'),'','la-chip '+(!isRole()?'on':''))}
   <span class="spacer"></span><small>${L('载入示例','Load example')}</small>${button('sample',L('翻牌持续下注','Flop c-bet'),'flop','quiet')}${button('sample',L('河牌下注','River bet'),'river','quiet')}${button('sample','BB 3-bet','position','quiet')}</div>
   ${isRole()?role('opener')+role('caller'):check('skipPreflopFolds',q.skipPreflopFolds,L('跳过无关的翻前弃牌','Skip intervening preflop folds'))}
   <div class="row"><h3>${L('行动顺序','Action sequence')}</h3><small>${L('点序号选择目标动作。下注尺度按行动前底池百分比填写，留空不限。','Select a step number to set the target. Bet sizes use % of pot before acting. Leave blank for any size.')}</small></div>
   <div class="la-scroll"><div class="la-steps">${q.steps.map(step).join('')}</div></div>
   <div class="row">${button('add',L('＋ 添加动作','＋ Add step'),q.steps.length-1,'btn',q.steps.length>=64)}
   ${check('requireEnd',q.requireEnd,L('线路后无其他决策','No decisions after the line'))}
   <span class="spacer"></span>${select('observationBasis',{decision_time:L('决策时可见底牌','Cards visible at decision'),retrospective_known_hole_cards:L('复盘已知底牌','Known cards in hindsight')},q.observationBasis,L('底牌口径','Hole cards'))}</div>
   </div>`
 }
 function report(){
  const {result:r,branch,tab,show,bucket,status}=state
  const d=r[branch].overall
  rows=r[branch].buckets.slice().sort((a,b)=>tab==='month'?b.key.month.localeCompare(a.key.month):b.data.hits-a.data.hits||b.data.opps-a.data.opps)
  const metric=(name,v,num)=>`<div><small>${name}</small><strong class="${tone(num)}">${v}</strong></div>`
  const partial=d.known<d.hits?' *':''
  const groupPage=state.groupPage||0
  const nav=(op,page,n)=>`<div class="row">${button(op,'‹',page-1,'btn',page<=1)}${page} / ${Math.max(1,n)}${button(op,'›',page+1,'btn',page>=n)}</div>`
  const th=[views[tab],L('命中','Hits'),tab==='next_action'?L('占命中','Share'):L('机会','Opps'),tab==='next_action'?L('已结算','Settled'):L('频率','Frequency'),L('动作收益 BB','Action BB'),L('BB / 次','BB / hit'),L('净盈利 BB','Net BB'),L('盈利手','Won'),L('摊牌率','Showdown'),'W$SD','EV BB','EV bb/100']
  const row=(x,i)=>{
   const s=x.data
   return `<tr><td>${button('bucket',esc(label(x.key[tab]||'unknown')),i,'la-link')}</td><td>${fmt(s.hits)}</td>
    ${tab==='next_action'?`<td>${rate(s.hits,d.hits)}</td><td>${fmt(s.known)}</td>`:`<td>${fmt(s.opps)}</td><td>${rate(s.hits,s.opps)}</td>`}
    ${[s.profit,s.perDecision,s.net].map(v=>`<td class="${tone(v)}">${money(v)}</td>`).join('')}
    <td>${rate(s.won,s.known)}</td><td>${rate(s.shown,s.hits)}</td><td>${rate(s.shownWon,s.shownKnown)}</td><td class="${tone(s.ev)}">${money(s.ev)}</td><td>${s.evKnown?money(s.ev*100/s.evKnown):'—'}</td></tr>`
  }
  return `<div class="la-report">
   <div class="row">${Object.entries(branches).map(([k,t])=>button('branch',t+'　'+fmt(r[k].overall.hits),k,'la-chip '+(branch===k?'on':''))).join('')}
   <span class="spacer"></span><small>${L('查询范围','Scope')} · ${fmt(r.scanned)} ${L('手牌','hands in scope')} · ${fmt(state.ms,0)} ms</small></div>
   <div class="la-kpis">
   ${metric(L('命中手牌','Hands hit'),fmt(d.hits))}${metric(L('机会数','Opportunities'),fmt(d.opps))}${metric(L('频率','Frequency'),rate(d.hits,d.opps))}
   ${metric(L('动作收益 BB','Action profit BB')+partial,money(d.profit),d.profit)}
   ${metric(L('每次收益 BB','BB per hit'),money(d.perDecision),d.perDecision)}
   ${metric(L('整手净盈利 BB','Net BB')+partial,money(d.net),d.net)}</div>
   <div class="la-kpis secondary">
   ${metric(L('盈利手占比','Positive net'),rate(d.won,d.known))}${metric(L('摊牌率','Showdown'),rate(d.shown,d.hits))}${metric('W$SD',rate(d.shownWon,d.shownKnown))}
   ${metric(L('净赢率 bb/100','Net bb/100'),d.known?money(d.net*100/d.known):'—',d.net)}
   ${metric(L('平均行动前底池 BB','Avg pot before BB'),fmt(d.meanPot,2))}${metric(L('净额标准差 BB','Net SD in BB'),fmt(d.deviation,2))}
   ${metric('All-in EV BB',money(d.ev),d.ev)}${metric('EV bb/100',d.evKnown?money(d.ev*100/d.evKnown):'—',d.ev)}
   ${metric(L('净额 − EV BB','Net − EV BB'),money(d.evDiff),d.evDiff)}
   ${metric(L('EV 已知手数','EV sample'),fmt(d.evKnown))}
   ${metric(L('摊牌净赢手数','Winning showdowns'),fmt(d.shownWon)+' / '+fmt(d.shownKnown))}
   ${metric(L('目标后完成率','Completion after hit'),rate(r.fullLine.overall.hits,r.target.overall.hits))}</div>
   <small>${L('动作收益 = 整手净盈利 + 目标动作前已投入。收益只计已知结算，EV 差值使用相同样本。','Action profit = hand net + chips already committed. Profit uses settled hits. EV differences use matched hands.')}
    ${partial} ${fmt(d.known)} / ${fmt(d.hits)} ${L('已结算','settled')} · ${fmt(d.unknown)} ${L('未知','unknown')}</small>
   <div class="la-tabs">${Object.entries(views).map(([k,t])=>button('view',t,k,tab===k?'on':'')).join('')}</div>
   ${tab==='month'?chart(rows):''}
   ${['starting_class','combo','made_hand','draw'].includes(tab)?`<div class="row"><small>${L('仅统计有底牌记录的样本，未知底牌单列。','Unrecorded cards are listed separately.')} ${q.observationBasis==='decision_time'?L('当前仅使用行动时可见底牌。','Only cards visible at decision time.'):L('当前包含事后亮牌，有选择偏差。','Includes revealed cards with selection bias.')}</small>${button('basis',q.observationBasis==='decision_time'?L('查看事后已知底牌','Include revealed cards'):L('仅看决策时','Decision time only'),'','btn')}</div>`:''}
   ${['draw','board_texture'].includes(tab)?`<small>${L('同一手可以有多个标签，各行不可相加。','Tags overlap. Row totals may exceed the sample.')}</small>`:''}
   ${tab==='next_action'?`<small>${L('目标动作之后的第一个决策，可能发生在下一街。','First decision after the target, including later streets.')}</small>`:''}
   ${tab==='starting_class'?matrix(rows):''}
   ${rows.length?`<div class="la-scroll"><table class="la-table"><thead><tr>${th.map(v=>`<th>${v}</th>`).join('')}</tr></thead>
   <tbody>${rows.slice(groupPage*16,groupPage*16+16).map((x,i)=>row(x,i+groupPage*16)).join('')}</tbody></table></div>${rows.length>16?nav('groups',groupPage+1,Math.ceil(rows.length/16)):''}`:`<p>${L('没有符合线路的机会，可调整位置、尺度或目标步。','No opportunities. Check positions, bet sizes or target step.')}</p>`}
   <div class="la-hands"><div class="row">${button('hands',(show?'▾ ':'▸ ')+L('手牌明细','Hand list')+'　'+fmt(r.total),'','la-link')}
   ${bucket?button('all',esc(label(bucket[tab]))+' ×','','la-chip on'):''}<span class="spacer"></span>
   ${show?select('status',statuses,status,L('命中状态','Result'))+nav('page',r.page,Math.ceil(r.total/40)):''}</div>
   ${show?r.evidence.map((x,i)=>`<button class="la-evidence" data-line="hand" data-val="${i}"><span>▶　${esc(x.site_id)}<small>${esc(x.date)}</small></span><b>${esc(x.position)} · ${verbs[x.action]}</b>${bigCards(x.board)}<span>${statuses[x.status]}</span><b class="${tone(x.profit)}">${money(x.profit)} BB</b></button>`).join('')||`<p>${L('这一项暂无记录。','No records for this selection.')}</p>`:''}</div>
   </div>`
 }
 function paint(){
  const target=q.steps[q.targetStep-1]
  const scroll=wrap.querySelector('.la-steps')?.scrollTop||0
  wrap.innerHTML=`<div class="row la-heading"><h2>${L('线路分析','Line Analysis')}</h2><span class="spacer"></span>
  ${button('saved',L('已存线路','Saved lines'))}${button('save',L('保存线路','Save line'))}</div>
  ${!meta.hands?btn('library',L('导入手牌后可运行分析','Import hands to run analysis')):scope.lo?btn('unzoom',L('退出曲线选区后分析','Clear chart selection to analyze')):meta.lineUpgrade?`<div class="row"><small>${L('可补建线路索引加速旧牌库。','Upgrade the index for faster analysis of older libraries.')}</small>${btn('prepare-stats',L('补建统计索引','Build stats index'))}</div>`:''}
  ${state.open?editor():`<div class="la-path">${q.steps.map((x,i)=>`<span class="${i===q.targetStep-1?'on':''}">${esc(describe(x))}</span>`).join('')}</div>`}
  <div class="row la-run"><b>${L('目标','Target')} ${q.targetStep}　${esc(describe(target))}</b><span class="spacer"></span>
  ${state.result?button('edit',state.open?L('收起编辑器','Collapse editor'):L('编辑线路','Edit line')):''}
  ${busy?button('stop',L('分析中 · 取消','Running · Cancel')):button('run',L('运行分析','Run analysis'),'','btn solid',!meta.hands||!!scope.lo)}</div>
  ${error?`<p class="lost" role="alert">${esc(error)}</p>`:''}
  ${state.result?report():''}`
  if(scroll&&wrap.querySelector('.la-steps'))wrap.querySelector('.la-steps').scrollTop=scroll
  if(busy)wrap.querySelectorAll('button:not([data-line=stop]),input,select').forEach(el=>el.disabled=true)
 }
 function validate(){
  if(isRole()&&(!q.openers.length||!q.callers.length||new Set([...q.openers,...q.callers]).size<2))throw Error(L('请为开池者、跟注者选择不同位置。','Select distinct opener and caller positions.'))
  let last=0
  for(const [i,x] of q.steps.entries()){
   const street=Object.keys(streets).indexOf(x.street)
   if(street<last)throw Error(L('请按街道顺序排列动作。','Actions must follow street order.'))
   last=street
   if(x.potPct&&(x.potPct.some(n=>!Number.isInteger(n)||n<0||n>4294967295)||x.potPct[0]>x.potPct[1]))throw Error('#'+(i+1)+L(' 请填写完整有效的整数下注范围。',' Enter both limits in ascending order as whole percentages.'))
  }
  if(scope.potType&&q.steps[q.targetStep-1].street==='preflop')throw Error(L('翻前目标请先清除底池类型。','Clear the pot type filter for a preflop target.'))
 }
 async function query(change={}){
  stop()
  validate()
  const next={...state,...change},controller=new AbortController()
  busy=controller
  error=''
  paint()
  const {page,status,branch,tab,bucket}=next
  const request={...q,groupBy:[tab],page,status,branch,bucket:bucket||null}
  const t=performance.now()
  try{
   const result=await apiCancelable('lines',{request,scope},controller.signal)
   if(busy!==controller)return
   Object.assign(state,change,{result,open:false,ms:performance.now()-t})
  }catch(e){if(e.name!=='AbortError')error=e.message}
  finally{if(busy===controller){busy=null;paint()
   if(change.show)wrap.querySelector('.la-hands')?.scrollIntoView({block:'start'})
   else if(!state.show)root.scrollTop=0
  }}
 }
 async function saved(save){
  const list=save?[]:(await api('bookmarks')).rows.filter(x=>x.value?.kind==='action-line'&&x.value.request?.steps?.length)
  if(save)validate()
  const p=dialog(save?L('保存线路','Save line'):L('已存线路','Saved lines'),save?
   `<div class="fields"><input maxlength="100" autofocus value="${esc(describe(q.steps[q.targetStep-1]))}">${button('confirm',L('保存','Save'),'','btn solid')}</div>`:
   list.map((x,i)=>`<div class="row"><b>${esc(x.name)}</b>${button('load',L('载入','Load'),i)}${x.value.generation===meta.generation?button('restore',L('连同筛选恢复','Restore filters too'),i):''}${button('delete',L('移除','Remove'),i,'quiet')}</div>`).join('')||L('本库还没有保存的线路。','No saved lines in this library.'))
  p.querySelector('.drawbody').onclick=async e=>{
   const b=e.target.closest('[data-line]')
   if(!b)return
   const op=b.dataset.line,x=list[b.dataset.val]
   try{
    if(op==='confirm'){
     const name=p.querySelector('input').value.trim()
     if(!name)return
     b.disabled=true
     await api('bookmark-save',{name,value:{kind:'action-line',request:q,scope,generation:meta.generation}})
    }else if(op==='delete'){
     await api('bookmark-remove',{id:x.id})
     b.parentElement.remove()
     return
    }else if(op==='restore')return apply(x.value.scope,'/research/lines',true,x.value.request)
    else{q=x.value.request;clear();paint()}
    close()
   }catch(err){b.disabled=false;toast(err.message)}
  }
 }
 async function act(op,v){
  const i=Number(v),target=q.targetStep-1
  if(op==='stop'){stop();return paint()}
  if(busy)return
  if(op==='run')return query({page:1,bucket:null,show:false,status:'hit',groupPage:0})
  if(op==='save'||op==='saved')return saved(op==='save')
  if(op==='view')return query({tab:v,bucket:null,page:1,groupPage:0,show:false,status:'hit'})
  if(op==='branch')return query({branch:v,bucket:null,page:1,groupPage:0,show:false,status:'hit'})
  if(op==='bucket')return query({bucket:rows[i].key,page:1,show:true,status:rows[i].data.hits?'hit':'all'})
  if(op==='all')return query({bucket:null,page:1,show:true})
  if(op==='page')return query({page:i,show:true})
  if(op==='hand'){
   const x=state.result.evidence[i]
   return openHand(x.id,x.pid,x.decision)
  }
  if(op==='groups'){state.groupPage=i-1;return paint()}
  if(op==='hands'){state.show=!state.show;paint();if(state.show)wrap.querySelector('.la-hands').scrollIntoView();return}
  if(op==='edit'){state.open=!state.open;paint();root.scrollTop=0;return}
  if(op==='basis'){
   q.observationBasis=q.observationBasis==='decision_time'?'retrospective_known_hole_cards':'decision_time'
   clear()
   return query()
  }
  if(op==='seat'){
   const [k,s]=v.split(':')
   q[k]=q[k].includes(s)?q[k].filter(x=>x!==s):[...q[k],s]
  }
  if(op==='sample')q=example(v)
  if(op==='positions'&&isRole()){
   const names={opener:q.openers[0]||'BTN',caller:q.callers[0]||'BB'}
   q.steps.forEach(x=>x.actor=names[x.actor])
   delete q.openers;delete q.callers;delete q.roles
  }
  if(op==='role'&&!isRole()){
   if(q.steps.some(x=>x.street==='preflop'))q=example('flop')
   else{
    const actors=[...new Set(q.steps.map(x=>x.actor))]
    if(actors.length>2)throw Error(L('请选择单挑线路示例。','Load a heads-up example to switch modes.'))
    const caller=actors.includes('BB')?'BB':actors[0]
    q.callers=[caller];q.openers=[actors.find(x=>x!==caller)||(caller==='BTN'?'CO':'BTN')]
    q.steps.forEach(x=>x.actor=x.actor===caller?'caller':'opener')
    delete q.skipPreflopFolds
   }
  }
  if(op==='target')q.targetStep=i+1
  if(op==='remove'){
   q.steps.splice(i,1)
   if(i<target||q.targetStep>q.steps.length)q.targetStep--
  }
  if(op==='add'){
   const x=q.steps[i],actor=isRole()?(x.actor==='caller'?'opener':'caller'):x.actor
   q.steps.splice(i+1,0,node(x.street,actor,['bet','raise'].includes(x.action)?'call':'check'))
   if(i<target)q.targetStep++
  }
  clear();paint()
  if(op==='add')wrap.querySelectorAll('.la-step')[i+1]?.scrollIntoView({block:'nearest'})
 }
 wrap.onclick=e=>{
  const b=e.target.closest('[data-line]')
  if(b)act(b.dataset.line,b.dataset.val).catch(err=>toast(err.message))
 }
 wrap.oninput=e=>{
  const {field:k,i}=e.target.dataset
  if(!['min','max'].includes(k))return
  const x=q.steps[i]
  x.potPct??=[null,null]
  x.potPct[k==='min'?0:1]=e.target.value===''?null:Number(e.target.value)
  if(x.potPct.every(n=>n==null))delete x.potPct
  clear()
  wrap.querySelector('.la-report')?.remove()
  wrap.querySelector('[data-line=edit]')?.remove()
  wrap.querySelector('.la-run b').textContent=L('目标','Target')+' '+q.targetStep+'　'+describe(q.steps[q.targetStep-1])
 }
 wrap.onchange=e=>{
  const {field:k,i}=e.target.dataset,v=e.target.value
  if(!k||['min','max'].includes(k))return
  if(k==='status'){query({status:v,page:1,show:true}).catch(err=>toast(err.message));return}
  if(k in roles){q.roles??={};q.roles[k]=v}
  else if(i!==undefined&&i!==''){
   q.steps[i][k]=v
   if(k==='action'&&v!=='bet')delete q.steps[i].potPct
  }else q[k]=e.target.type==='checkbox'?e.target.checked:v
  clear();paint()
 }
 paint()
}
