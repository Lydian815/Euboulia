import {english} from './i18n.js'
import {S,btn,esc,fmt,money,tone,options,dialog,close,top} from './app.js'
import {bigCards} from './replay.js'
import {cardLabel,cardViews,cardOrder} from './line_cards.js'
import {openSizing,sizeText,trimSizes,validateSizes} from './line_sizes.js'
import {auditLine,betSize} from './line_audit.js'
import {metrics,pivot} from './line_pivot.js'

const L=(zh,en)=>english?en:zh
const lineSeats=['UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB']
const seatOptions=()=>S.meta.multi?S.meta.positions:lineSeats
const streets={preflop:L('翻前','Preflop'),flop:L('翻牌','Flop'),turn:L('转牌','Turn'),river:L('河牌','River')}
const verbs={check:L('过牌','Check'),bet:L('下注','Bet'),call:L('跟注','Call'),raise:L('加注','Raise'),fold:L('弃牌','Fold')}
const roles={opener:L('开池者','Opener'),caller:L('跟注者','Caller')}
const views={...cardViews,board_texture:L('牌面标签','Board tags'),made_hand:L('传统牌型','Traditional hand ranks'),draw:L('听牌标签','Draw tags'),position:L('位置','Positions'),next_action:L('下一步行动','Next actions'),month:L('月份','Month'),starting_class:L('翻前范围','Preflop range'),in_position:L('相对位置','IP / OOP'),pot_type:L('底池类型','Pot type'),combo:L('底牌组合','Combos')}
const holeViews=['starting_class','combo','hand_detail','hand_profile','draw_class','made_hand','draw']
const targetViews=['runout','straight_change']
const observedViews=['hand_detail','hand_profile','draw_class','made_hand','draw','board_texture','straight_run','straight_density','straight_combos']
const resetView={page:1,bucket:null,show:false,groupPage:0,rowPage:0,colPage:0,status:'hit'}
const cross=['hand_profile','runout']
const statuses={hit:L('命中','Hits'),miss:L('未命中','Misses'),unknown:L('未知','Unknown'),all:L('全部','All')}
// The branch selects both the report and its evidence. Later actions qualify
// completed lines, but cannot change whether the target decision was available.
const hasTail=q=>q.targetStep<q.steps.length||q.requireEnd
const branchFor=(q,choice)=>hasTail(q)&&choice!=='target'?'fullLine':'target'
const branches={target:L('目标动作','Target action'),fullLine:L('完整线路','Full line')}
const labels={unknown:'未知',none:'无',ip:'有位置',oop:'无位置',paired:'对子面',double_paired:'双对面',trips_board:'三条面',monotone:'单色',two_tone:'双色',rainbow:'彩虹',disconnected:'离散',semi_connected:'半连张',connected:'连张',straight_heavy:'顺子密集',flush_heavy:'同花密集',high_card:'高牌',one_pair:'一对',two_pair:'两对',three_of_a_kind:'三条',straight:'顺子',flush:'同花',full_house:'葫芦',four_of_a_kind:'四条',straight_flush:'同花顺',flush_draw:'同花听牌',open_ended:'两头顺',double_gutshot:'双卡顺',gutshot:'卡顺',one_ended:'单头顺',combo_draw:'组合听牌',backdoor_straight_draw:'后门顺',backdoor_flush_draw:'后门同花',single_raised:'单次加注',unraised:'未加注',limped:'跛入',three_bet:'三下注',four_bet_plus:'四下注以上',straddled:'跨注',hit:'命中',miss:'未命中'}
function label(k){
 const name=cardLabel(k)
 if(name)return name
 if(k.includes('.'))return k.split('.').map(v=>streets[v]||verbs[v]||v).join(' · ')
 if(k==='end')return L('行动结束','End of action')
 if(['ip','oop'].includes(k)&&english)return k.toUpperCase()
 return english?k.replaceAll('_',' '):labels[k]||k
}
const rate=(a,b)=>b?fmt(a/b*100,2)+'%':'—'
const button=(op,text,v='',cls='btn',off=false,title='')=>`<button type="button" data-line="${op}" data-val="${esc(v)}" class="${cls}" ${off?'disabled':''} ${title?'title="'+esc(title)+'" aria-label="'+esc(title)+'"':''}>${text}</button>`
const select=(key,items,value,name,i='')=>`<select data-field="${key}" data-i="${i}" aria-label="${esc(name)}">${options(Object.entries(items),value)}</select>`
const removeTip=L('右键移除此步','Right-click to remove step')
const sizeTip=L('右键清除此步的附加条件','Right-click to clear filters on this step')
const seatTip=L('右键取消此位置','Right-click to deselect this seat')
const check=(key,on,text)=>`<label><input type="checkbox" data-field="${key}" ${on?'checked':''}> ${text}</label>`
const node=(street,actor,action,potPct)=>({street,actor,action,...(potPct?{potPct}:{})})
function example(mode){
 const base={perspectiveRef:'observer',groupBy:['position'],observationBasis:'decision_time'}
 if(mode==='position')return {...base,skipPreflopFolds:true,targetStep:2,steps:[node('preflop','BTN','raise'),node('preflop','BB','raise')]}
 const start={...base,openers:['UTG','HJ','CO','BTN'],callers:['BB'],roles:{},steps:[node('flop','caller','check'),node('flop','opener','bet')],targetStep:2}
 if(mode==='donk'){
  start.steps[1].action='check'
  start.steps.push(node('turn','caller','check'),node('turn','opener','bet',[25,40]),node('turn','caller','call'),node('river','caller','bet',[65,85]))
  return {...start,observationStep:4,profitStep:5,targetStep:6,groupBy:cross,observationBasis:'retrospective_known_hole_cards'}
 }
 if(mode==='st'){
  start.openers=['UTG','LJ','HJ','CO','BTN']
  start.callers=['ST']
  return start
 }
 if(mode==='flop')return start
 start.steps[1].potPct=[25,40]
 start.steps.push(node('flop','caller','call'),node('turn','caller','check'),node('turn','opener','check'),node('river','caller','check'),node('river','opener','bet',[61,80]),node('river','caller','call'))
 return {...start,targetStep:7}
}
function describe(x,sized=true){
 return [streets[x.street],roles[x.actor]||x.actor,verbs[x.action],sized&&sizeText(x)].filter(Boolean).join(' ')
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
 const {root,scope,meta,apiCancelable,signal,openHand,toast,preset,apply}=ctx
 const key=JSON.stringify([meta.generation,scope]),prev=cache.get(meta.library)
 const {metric:displayMetric,branch:savedBranch,...savedQuery}=preset||{}
 const draft=savedQuery.steps?savedQuery:prev?.q||example(S.meta.multi&&S.meta.straddled?'st':'river')
 const state=!preset&&prev?.key===key?prev:{key,q:draft,branch:branchFor(draft,savedBranch),metric:Object.hasOwn(metrics,displayMetric)?displayMetric:'perDecision',open:true,...resetView}
 cache.clear()
 cache.set(meta.library,state)
 let q=state.q,busy,error='',rows=[]
 const wrap=document.createElement('section')
 wrap.className='la'
 root.replaceChildren(wrap)
 const isRole=()=>Array.isArray(q.openers)
 const number=k=>q[k]??q.targetStep
 const at=k=>q.steps[number(k)-1]
 function syncSteps(){
  for(const k of ['observationStep','profitStep']){
   if(!at(k)||number(k)>=q.targetStep||k==='profitStep'&&at(k).actor!==at('targetStep').actor)delete q[k]
  }
  if(!q.groupBy?.length||q.groupBy.length>2||q.groupBy.some(k=>!Object.hasOwn(views,k)))q.groupBy=['position']
 }
 syncSteps()
 const stop=()=>{busy?.abort();busy=null}
 signal.addEventListener('abort',stop,{once:true})
 function clear(choice){
  stop()
  syncSteps()
  Object.assign(state,{q,branch:branchFor(q,choice),result:null,open:true,...resetView})
  error=''
 }
 function role(k){
  const group=q.roles?.[k]?.group||q.roles?.[k]||''
  const groups={'':L('不限分组','All groups'),...Object.fromEntries((meta.groups||[]).map(g=>[g.id,g.name+' · v'+g.version]))}
  if(group&&!groups[group])groups[group]=L('原分组不可用','Group unavailable')
  return `<div class="la-role"><b>${roles[k]}</b>${seatOptions().map(x=>button('seat',x,k+'s:'+x,'la-chip '+(q[k+'s'].includes(x)?'on':''),false,q[k+'s'].includes(x)?x+' · '+seatTip:'')).join('')}${select(k,groups,group,roles[k])}</div>`
 }
 function step(x,i){
  const active=i+1===q.targetStep,summary=sizeText(x)
  const hint=x.action==='raise'?L('尺寸 / 倍数 / BB','Size / × / BB'):x.action==='bet'?L('尺寸 / SPR','Size / SPR'):x.action==='call'?L('全下 / SPR','All-in / SPR'):'SPR'
  return `<div class="la-step ${active?'target':''}">${button('target',i+1,i,'la-num',false,L('设为目标','Set target')+' '+(i+1)+(q.steps.length>1?' · '+removeTip:''))}
   ${select('street',isRole()?Object.fromEntries(Object.entries(streets).slice(1)):streets,x.street,L('街道','Street'),i)}
   ${select('actor',isRole()?roles:Object.fromEntries(seatOptions().map(s=>[s,s])),x.actor,L('行动者','Actor'),i)}
   ${select('action',verbs,x.action,L('动作','Action'),i)}
   ${button('size','<span>'+esc(summary||hint)+'</span> ›',i,'la-size'+(summary?' set':''),false,'#'+(i+1)+' '+L('动作条件','Action filters')+' · '+(summary||hint)+(summary?' · '+sizeTip:''))}
   ${button('add','＋',i,'la-num',q.steps.length>=64,L('在后面插入','Insert after'))}${button('remove','×',i,'la-num',q.steps.length===1,L('移除动作','Remove step'))}</div>`
 }
 function anchors(){
  const actor=at('targetStep').actor
  const anchor=(k,title)=>{
   const choices={}
   q.steps.forEach((x,i)=>{
    if(k!=='targetStep'&&i+1>q.targetStep||k==='profitStep'&&x.actor!==actor)return
    choices[i+1]='#'+(i+1)+' · '+describe(x)
   })
   return `<label>${title}${select(k,choices,number(k),title)}</label>`
  }
  return `<section class="la-anchors">
   <div class="la-controls">${anchor('targetStep',L('目标行为','Target action'))}${anchor('observationStep',L('观察牌力与牌面','Observe hand & board'))}${anchor('profitStep',L('收益起算 · AP','AP starts at'))}</div>
   <small>${L('始终看目标玩家的牌。可在对手行动时观察，AP 从目标玩家所选动作前算起。观察与起算均可早于目标。','Always study the target player. You can observe at an opponent’s action. AP starts just before the chosen action by the target player. Both points can precede the target.')}</small>
  </section>`
 }
 function endWarning(){
  if(!q.requireEnd||!['bet','raise'].includes(q.steps.at(-1).action))return ''
  return `<div class="la-warning">${L('末步下注或加注通常还需对手回应。要求此处结束可能得到 0 手。','A final bet or raise usually needs a response. Requiring action to end here may leave no hands.')} ${button('allow',L('允许后续行动','Allow later actions'),'','la-link')}</div>`
 }
 function path(){
  const seatsFor=k=>{
   const id=q.roles?.[k]?.group||q.roles?.[k]
   const group=id&&(meta.groups||[]).find(g=>String(g.id)===String(id))
   return roles[k]+' '+esc(q[k+'s'].join(' / '))+(id?' · '+esc(group?.name||L('分组不可用','Unavailable group')):'')
  }
  const context=isRole()?seatsFor('opener')+'　vs　'+seatsFor('caller'):L('指定位置','By position')+(q.skipPreflopFolds?' · '+L('跳过无关翻前弃牌','Skip intervening preflop folds'):'')
  return `<div class="la-path"><b>${context}</b>${q.steps.map((x,i)=>`<span data-remove-step="${i}" title="${q.steps.length>1?removeTip:''}" class="${i===q.targetStep-1?'on':i>=q.targetStep?(state.branch==='target'?'ignored':'tail'):''}">#${i+1}　${esc(describe(x))}</span>`).join('')}${q.requireEnd?`<span data-remove-end title="${L('右键取消严格结束','Right-click to allow later actions')}" class="${state.branch==='target'?'ignored':'tail'}">${L('末步后无其他决策','No later decisions')}</span>`:''}</div>`
 }
 function editor(){
  return `<div class="la-editor">
   <div class="row">${button('role',L('单挑 · 单次加注池','Heads-up · SRP'),'','la-chip '+(isRole()?'on':''))}${button('positions',L('指定位置','By position'),'','la-chip '+(!isRole()?'on':''))}
   <span class="spacer"></span><small>${L('载入示例','Load example')}</small>${button('sample',L('转牌跟注 → 河牌领打','Turn call → river donk')+' · X-XC33-D75','donk','la-chip la-example')}${button('sample',L('翻牌持续下注','Flop c-bet'),'flop','quiet')}${button('sample',L('河牌下注 → 跟注','River bet → call'),'river','quiet')}${button('sample','BB 3-bet','position','quiet')}${S.meta.multi&&S.meta.straddled?button('sample',L('对抓盲位持续下注','C-bet vs ST'),'st','quiet'):''}</div>
   ${isRole()?role('opener')+role('caller'):check('skipPreflopFolds',q.skipPreflopFolds,L('跳过无关的翻前弃牌','Skip intervening preflop folds'))}
   <div class="row"><h3>${L('行动顺序','Action sequence')}</h3><small>${L('点序号设目标，右键移除该步。点动作右侧设置尺寸、全下或 SPR，右键清除该步条件。','Click a number to set the target, right-click to remove the step. Click its filters for size, all-in or SPR. Right-click to clear them.')}</small></div>
   <div class="la-steps">${q.steps.map(step).join('')}</div>
   <div class="row la-edit-footer">${button('add',L('＋ 添加动作','＋ Add step'),q.steps.length-1,'btn',q.steps.length>=64)}
   ${check('requireEnd',q.requireEnd,L('严格结束 · 末步后无其他决策','Exact ending · no later decisions'))}
   <span class="spacer"></span>${select('observationBasis',{decision_time:L('决策时可见底牌','Cards visible at decision'),retrospective_known_hole_cards:L('复盘已知底牌','Known cards in hindsight')},q.observationBasis,L('底牌口径','Hole cards'))}</div>
   ${endWarning()}${anchors()}
   ${!state.result?breakdown():''}
   </div>`
 }
 function axis(k){
  const street=targetViews.includes(k)?at('targetStep').street:observedViews.includes(k)?at('observationStep').street:null
  return (street?streets[street]+' · ':'')+views[k]
 }
 function breakdown(){
  const [row,col]=q.groupBy
  const axisOptions=Object.fromEntries(Object.keys(views).map(k=>[k,axis(k)]))
  const columns={'':L('无 · 单维明细','None · single view'),...axisOptions}
  delete columns[row]
  const field=(k,title,items,value)=>`<label>${title}${select(k,items,value,title)}</label>`
  return `<div class="la-breakdown">
   <div class="row"><h3>${L('分组与交叉表','Breakdowns & cross table')}</h3>
    ${button('cross',L('牌力 × 牌面变化','Hand × runout'),'','la-chip '+(row===cross[0]&&col===cross[1]?'on':''))}
    ${col?button('single',L('查看单维明细','Single view'),'','quiet'):''}
   </div>
   <div class="la-controls">
    ${field('rowAxis',L('行','Rows'),axisOptions,row)}
    ${button('swap','⇄','','la-num la-swap',!col,L('互换行列','Swap axes'))}
    ${field('colAxis',L('列','Columns'),columns,col||'')}
    ${col?field('metric',L('格内指标','Cell metric'),metrics,state.metric):`<small>${L('任选一列即可交叉比较，留空看各行完整指标。','Choose a column for a cross table. Leave it blank for all metrics by row.')}</small>`}
   </div>
  </div>`
 }
 function notes(){
  const using=list=>q.groupBy.some(k=>list.includes(k))
  const observed=at('observationStep').street,target=at('targetStep').street
  const notes=[]
  if(using(observedViews)&&observed==='preflop')notes.push(L('翻前暂无公共牌。可改看翻前范围，或改到翻后观察。','No board preflop. Select preflop range or observe after the flop.'))
  if(using(targetViews)&&!['turn','river'].includes(target))notes.push(L('需以转牌或河牌为目标，才能比较上一街。','Select a turn or river target to compare with the previous street.'))
  if(using(['draw','draw_class'])&&observed==='river')notes.push(L('河牌已无下一张公共牌。把观察步改到翻牌或转牌即可查看听牌。','There are no draws on the river. Observe the flop or turn to study draws.'))
  if(using(['hand_profile']))notes.push(L('每手只归一类，成牌优先。弱对包括中对至底对和低于顶对的口袋对，可在「成牌细分」拆看。空气仍可能有赢牌机会。','Each hand has one profile, with made hands first. Weak pairs include middle to bottom pairs and pocket pairs below top pair. See Made hand detail for the split. Air can still win.'))
  if(using(['runout']))notes.push(L('目标街与上一街比较。若同时满足多项，按同花完成、公共牌成对、顺子完成、砖牌的顺序归类。','Compare the target with the previous street. If changes overlap, priority is flush, paired board, straight, then brick.'))
  if(using(['straight_run','straight_density','straight_combos','straight_change']))notes.push(L('连张看最长连续点数，密度看任意五连张中已有的点数。成顺组合按实际两张底牌去重，变化比较目标街与上一街。','Run length counts consecutive ranks. Density counts ranks in the fullest five-rank window. Straight combos count distinct hole-card combinations. Changes compare the target to the previous street.'))
  if(using(['draw','board_texture']))notes.push(L('同一手可有多个标签，分组不可相加。','Tags overlap. Group totals may exceed the sample.'))
  if(using(['next_action']))notes.push(L('下一步指目标后的第一个决策，可能发生在下一街。','Next action means the first decision after the target, including later streets.'))
  const visible=q.observationBasis!=='retrospective_known_hole_cards'
  return `${using(holeViews)?`<div class="row"><small>${L('未知底牌单列。','Missing cards are listed separately.')} ${visible?L('仅用决策时可见底牌。','Only cards visible at decision time.'):L('包含事后亮牌，有选择偏差。','Revealed cards are subject to selection bias.')}</small>${button('basis',visible?L('查看事后已知底牌','Include revealed cards'):L('仅看决策时','Decision time only'),'','btn')}</div>`:''}
   ${notes.length?`<small>${notes.join(' ')}</small>`:''}`
 }
 function funnel(r){
  const t=r.target.overall,f=r.fullLine.overall,full=state.branch==='fullLine'
  const end=q.steps.length,idx=q.targetStep,tail=end>idx
  const suffix=tail?(end>idx+1?'#'+(idx+1)+' → ':'')+'#'+end+' '+describe(q.steps.at(-1)):''
  const last=[suffix,q.requireEnd?L('严格结束','Exact ending'):''].filter(Boolean).join(' · ')
  const phase=(key,label,desc,hits,base)=>`<button type="button" data-line="branch" data-val="${key}" aria-pressed="${key===state.branch}" class="la-stage ${key===state.branch?'on':''}">
   <span><b>${label}</b><small>${esc(desc)}</small></span><strong>${fmt(hits)} <small>/ ${fmt(base)}</small></strong><b>${rate(hits,base)}</b></button>`
  const hint=full?L('收益、分组和明细按完整线路。完成率以目标命中为分母。','Profit, breakdowns and hands use the full line. Completion is measured among target hits.'):
    hasTail(q)?L('只看目标动作，未应用后续步骤或严格结束。','Target only. Later steps and exact ending are ignored.'):
    L('目标之后不限行动。','Any action may follow the target.')
  const pos=isRole()?q[at('targetStep').actor+'s']:[at('targetStep').actor]
  const conflict=scope.positions?.length&&!pos.some(p=>scope.positions.includes(p))
  return `<div class="la-flow ${hasTail(q)?'':'single'}">
    <div class="la-base"><small>${L('目标机会','Target opportunities')} · #${idx}</small><strong>${fmt(t.opps)}</strong></div>
    ${phase('target',branches.target,'#'+idx+' '+describe(at('targetStep')),t.hits,t.opps)}
    ${hasTail(q)?phase('fullLine',branches.fullLine,last,f.hits,t.hits):''}
   </div>
   <div class="row la-caption">${button('audit',L('逐步核查','Check filters'),'','la-chip')}<small>${hint}</small>${t.hits?button('responses',L('查看目标后全部行动','All responses to target'),'','la-link'):''}<span class="spacer"></span><small>${L('查询范围','Scope')} · ${fmt(r.scanned)} ${L('手牌','hands')} · ${fmt(state.ms,0)} ms</small></div>
   ${conflict?`<div class="la-warning">${L('全局位置与目标位置没有交集，调整顶部位置筛选后重试。','The global position filter excludes the target. Change the position filter above.')}</div>`:''}
   ${!state.open&&full?endWarning():''}
   ${t.opps&&!t.hits?`<div class="row la-warning">${L('到达目标决策的手牌均未命中。请核对目标动作和尺寸。','No target hits. Check the action and size.')} ${button('misses',L('查看未命中','View misses'),'','la-link')}</div>`:''}
   ${full&&t.hits&&!f.hits?`<div class="row la-warning">${L('已有目标命中，但没有手牌符合全部后续条件。','Target hits exist, but none match all later conditions.')} ${button('branch',L('只看目标','Show target only'),'target','la-link')}</div>`:''}`
 }
 function report(){
  const {result:r,branch,show,bucket,status}=state
  const [tab,col]=q.groupBy
  const d=r[branch].overall,full=branch==='fullLine',t=r.target.overall
  const targetCounts=new Map(full&&!col?r.target.buckets.map(x=>[x.key[tab],x.data.hits]):[])
  rows=r[branch].buckets
  if(!col)rows=rows.slice().sort((a,b)=>tab==='month'?b.key.month.localeCompare(a.key.month):
    cardOrder(tab,a.key[tab])-cardOrder(tab,b.key[tab])||b.data.hits-a.data.hits||b.data.opps-a.data.opps)
  const metric=(name,v,num)=>`<div><small>${name}</small><strong class="${tone(num)}">${v}</strong></div>`
  const partial=d.known<d.hits?' *':''
  const groupPage=state.groupPage||0
  const nav=(op,page,n)=>`<div class="row">${button(op,'‹',page-1,'btn',page<=1)}${page} / ${Math.max(1,n)}${button(op,'›',page+1,'btn',page>=n)}</div>`
  const th=[axis(tab),L('命中','Hits'),tab==='next_action'?L('占命中','Share'):full?L('目标命中','Target hits'):L('目标机会','Target opps'),tab==='next_action'?L('已结算','Settled'):full?L('完成率','Completion'):L('目标频率','Target rate'),'AP BB',metrics.perDecision,L('净盈利 BB','Net BB'),L('盈利手','Won'),L('摊牌率','Showdown'),'W$SD','EV BB','EV bb/100']
  const row=(x,i)=>{
   const s=x.data,base=full?(targetCounts.get(x.key[tab])||0):s.opps
   return `<tr><td>${button('bucket',esc(label(x.key[tab]||'unknown')),i,'la-link')}</td><td>${fmt(s.hits)}</td>
    ${tab==='next_action'?`<td>${rate(s.hits,d.hits)}</td><td>${fmt(s.known)}</td>`:`<td>${fmt(base)}</td><td>${rate(s.hits,base)}</td>`}
    ${[s.known?s.profit:null,s.perDecision,s.known?s.net:null].map(v=>`<td class="${tone(v)}">${money(v)}</td>`).join('')}
    <td>${rate(s.won,s.known)}</td><td>${rate(s.shown,s.hits)}</td><td>${rate(s.shownWon,s.shownKnown)}</td><td class="${tone(s.ev)}">${money(s.ev)}</td><td>${s.evKnown?money(s.ev*100/s.evKnown):'—'}</td></tr>`
  }
  return `<div class="la-report">
   ${funnel(r)}
   <div class="la-kpis">
   ${metric(full?L('完整线路命中','Full line hits'):L('目标命中','Target hits'),fmt(d.hits))}${metric(full?L('目标命中','Target hits'):L('目标机会','Target opportunities'),fmt(full?t.hits:t.opps))}${metric(full?L('完成率 · 占目标命中','Completion per hit'):L('目标频率','Target frequency'),rate(d.hits,full?t.hits:t.opps))}
   ${metric(L('动作收益 AP · BB','Action profit · BB')+partial,money(d.known?d.profit:null),d.profit)}
   ${metric(metrics.perDecision,money(d.perDecision),d.perDecision)}
   ${metric(L('整手净盈利 BB','Net BB')+partial,money(d.known?d.net:null),d.net)}</div>
   <details class="la-more" ${(col?state.moreCross:state.moreSingle!==false)?'open':''}><summary>${L('摊牌、净赢率与 EV 等指标','Showdown, win rate, EV & more')}</summary><div class="la-kpis secondary">
   ${metric(L('盈利手占比','Positive net'),rate(d.won,d.known))}${metric(L('摊牌率','Showdown'),rate(d.shown,d.hits))}${metric('W$SD',rate(d.shownWon,d.shownKnown))}
   ${metric(L('净赢率 bb/100','Net bb/100'),d.known?money(d.net*100/d.known):'—',d.net)}
   ${metric(L('平均行动前底池 BB','Avg pot before BB'),fmt(d.meanPot,2))}${metric(L('净额标准差 BB','Net SD in BB'),fmt(d.deviation,2))}
   ${metric('All-in EV BB',money(d.ev),d.ev)}${metric('EV bb/100',d.evKnown?money(d.ev*100/d.evKnown):'—',d.ev)}
   ${metric(L('净额 − EV BB','Net − EV BB'),money(d.evDiff),d.evDiff)}
   ${metric(L('EV 已知手数','EV sample'),fmt(d.evKnown))}
   ${metric(L('摊牌净赢手数','Winning showdowns'),fmt(d.shownWon)+' / '+fmt(d.shownKnown))}
   ${metric(full?L('完整线路 / 目标机会','Full line / target opps'):L('已结算命中','Settled hits'),full?rate(d.hits,t.opps):fmt(d.known))}</div></details>
   <small>${L('AP = 整手净盈利 + 起算动作前已投入。每次 AP 以已结算命中为分母。EV 差值使用相同样本。','AP = net + chips committed before the starting action. AP per hit uses settled hits. EV differences use matched hands.')}
    ${partial} ${fmt(d.known)} / ${fmt(d.hits)} ${L('已结算','settled')} · ${fmt(d.unknown)} ${L('未知','unknown')}</small>
   <div class="la-tabs">${['position','next_action','month','starting_class','hand_profile','hand_detail','draw_class','board_texture','made_hand'].map(k=>button('view',k==='month'?L('盈亏曲线','Graph'):views[k],k,!col&&tab===k?'on':'')).join('')}</div>
   ${breakdown()}
   ${notes()}
   ${!col&&tab==='month'?chart(rows):''}
   ${!col&&tab==='starting_class'?matrix(rows):''}
   ${!rows.length?`<p>${L('没有符合线路的机会，可调整位置、尺度或目标步。','No opportunities. Check positions, bet sizes or target step.')}</p>`:
    col?pivot({rows,overall:d,state,groups:q.groupBy,axis,label,button}):
    `<div class="la-scroll"><table class="la-table"><thead><tr>${th.map(v=>`<th>${v}</th>`).join('')}</tr></thead>
    <tbody>${rows.slice(groupPage*16,groupPage*16+16).map((x,i)=>row(x,i+groupPage*16)).join('')}</tbody></table></div>${rows.length>16?nav('groups',groupPage+1,Math.ceil(rows.length/16)):''}`}
   <div class="la-hands"><div class="row">${button('hands',(show?'▾ ':'▸ ')+L('手牌明细','Hand list')+' · '+branches[branch]+' · '+statuses[status]+'　'+fmt(r.total),'','la-link')}
   ${bucket?button('all',esc(q.groupBy.map(k=>label(bucket[k])).join(' × '))+' ×','','la-chip on',false,L('清除分组筛选','Remove bucket filter')):''}<span class="spacer"></span>
   ${show?select('status',statuses,status,L('命中状态','Result'))+nav('page',r.page,Math.ceil(r.total/40)):''}</div>
   ${show?`<small>${L('此处的分组和命中状态只筛选手牌明细。','These filters apply only to the hand list.')}</small>`:''}
   ${show?r.evidence.map((x,i)=>`<button class="la-evidence" data-line="hand" data-val="${i}"><span>▶　${esc(x.site_id)}<small>${esc(x.date)}</small></span><b>${esc(x.position)} · ${verbs[x.action]} ${betSize(x)}</b>${bigCards(x.board)}<span>${statuses[x.status]}</span><b class="${tone(x.profit)}">AP ${money(x.profit)} BB</b></button>`).join('')||`<p>${status==='hit'?L('此项没有命中。可切换到「未命中」核查。','No hits here. Select Misses to inspect the other hands.'):L('这一项暂无记录。','No records for this selection.')}</p>`:''}</div>
   </div>`
 }
 function paint(resetAxes=false){
  const target=q.steps[q.targetStep-1]
  const scroll=wrap.querySelector('.la-steps')?.scrollTop||0
  const oldPivot=wrap.querySelector('.la-pivot')
  const pivotScroll=oldPivot&&[oldPivot.scrollLeft,oldPivot.scrollTop]
  const tabScroll=wrap.querySelector('.la-tabs')?.scrollLeft||0
  wrap.innerHTML=`<div class="row la-heading"><h2>${L('线路分析','Line Analysis')}</h2><span class="spacer"></span>
  ${button('saved',L('已存线路','Saved lines'))}${button('save',L('保存线路','Save line'))}</div>
  ${!meta.hands?btn('library',L('导入手牌后可运行分析','Import hands to run analysis')):scope.lo?btn('unzoom',L('退出曲线选区后分析','Clear chart selection to analyze')):meta.lineUpgrade?`<div class="row"><small>${L('可补建线路索引加速旧牌库。','Upgrade the index for faster analysis of older libraries.')}</small>${btn('prepare-stats',L('补建统计索引','Build stats index'))}</div>`:''}
  ${state.open?editor():path()}
  <div class="row la-run"><div><b>${branches[state.branch]} · ${L('目标','Target')} #${q.targetStep}　${esc(describe(target))}</b>
   <small>${L('观察','Observe')} #${number('observationStep')} · ${esc(describe(at('observationStep'),false))}　${L('AP 起算','AP from')} #${number('profitStep')} · ${esc(describe(at('profitStep'),false))}</small></div><span class="spacer"></span>
  ${state.result?button('edit',state.open?L('收起编辑器','Collapse editor'):L('编辑线路','Edit line')):''}
  ${busy?button('stop',L('分析中 · 取消','Running · Cancel')):button('run',L('运行分析','Run analysis'),'','btn solid',!meta.hands||!!scope.lo)}</div>
  ${error?`<p class="lost" role="alert">${esc(error)}</p>`:''}
  ${state.result?report():''}`
  if(scroll&&wrap.querySelector('.la-steps'))wrap.querySelector('.la-steps').scrollTop=scroll
  if(tabScroll&&wrap.querySelector('.la-tabs'))wrap.querySelector('.la-tabs').scrollLeft=tabScroll
  const extra=wrap.querySelector('.la-more')
  if(extra)extra.ontoggle=()=>{if(extra.isConnected)state[q.groupBy[1]?'moreCross':'moreSingle']=extra.open}
  if(!resetAxes&&pivotScroll)wrap.querySelector('.la-pivot')?.scrollTo(...pivotScroll)
  if(busy)wrap.querySelectorAll('button:not([data-line=stop]),input,select').forEach(el=>el.disabled=true)
 }
 function validate(){
  if(isRole()&&(!q.openers.length||!q.callers.length||new Set([...q.openers,...q.callers]).size<2))throw Error(L('请为开池者、跟注者选择不同位置。','Select distinct opener and caller positions.'))
  let last=0
  for(const [i,x] of q.steps.entries()){
   const street=Object.keys(streets).indexOf(x.street)
   if(street<last)throw Error(L('请按街道顺序排列动作。','Actions must follow street order.'))
   last=street
   validateSizes(x,i)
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
  const {page,status,branch,bucket}=next
  const request={...next.q,page,status,branch,bucket:bucket||null}
  const t=performance.now()
  try{
   const result=await apiCancelable('lines',{request,scope},controller.signal)
   if(busy!==controller)return
   Object.assign(state,change,{result,open:false,ms:performance.now()-t})
   q=state.q
  }catch(e){if(busy===controller&&!controller.signal.aborted&&e.name!=='AbortError')error=e.message}
  finally{if(busy===controller){busy=null;paint(!change.show)
   if(error)wrap.querySelector('[role=alert]')?.scrollIntoView({block:'nearest'})
   else if(change.show)wrap.querySelector('.la-hands')?.scrollIntoView({block:'start'})
   else if(change.q)wrap.querySelector('.la-breakdown')?.scrollIntoView({block:'nearest'})
   else wrap.closest('.workspace')?.scrollTo(0,0)
  }}
 }
 async function regroup(...groups){
  const groupBy=groups.filter(Boolean)
  if(groupBy.join()===q.groupBy.join())return
  if(groupBy.length===2&&groupBy[0]===q.groupBy[1]&&groupBy[1]===q.groupBy[0]){
   // Bucket keys are named, so transposing needs no scan and preserves the drill-down.
   q.groupBy=groupBy
   state.rowPage=state.colPage=0
   return paint(true)
  }
  if(!state.result){q.groupBy=groupBy;return paint()}
  return query({...resetView,q:{...q,groupBy}})
 }
 async function saved(save){
  const list=save?[]:(await apiCancelable('bookmarks',{},signal)).rows.filter(x=>x.value?.kind==='action-line'&&x.value.request?.steps?.length)
  if(signal.aborted||top())return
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
     await apiCancelable('bookmark-save',{name,value:{kind:'action-line',request:q,metric:state.metric,branch:state.branch,scope,generation:meta.generation}},signal)
    }else if(op==='delete'){
     await apiCancelable('bookmark-remove',{id:x.id},signal)
     b.parentElement.remove()
     return
    }else{
     const metric=Object.hasOwn(metrics,x.value.metric)?x.value.metric:'perDecision'
     const branch=branchFor(x.value.request,x.value.branch)
     if(op==='restore')return apply(x.value.scope,'/research/lines',true,{...x.value.request,metric,branch})
     q=structuredClone(x.value.request)
     state.metric=metric
     clear(branch);paint()
    }
    if(top()===p&&!signal.aborted)close()
   }catch(err){if(top()===p&&!signal.aborted){b.disabled=false;toast(err.message)}}
  }
 }
 async function act(op,v){
  const i=Number(v),target=q.targetStep-1
  if(op==='stop'){stop();return paint()}
  if(busy)return
  if(op==='run')return query(resetView)
  if(op==='save'||op==='saved')return saved(op==='save')
  if(op==='view')return regroup(v)
  if(op==='cross')return regroup(...cross)
  if(op==='single')return regroup(q.groupBy[0])
  if(op==='swap')return regroup(q.groupBy[1],q.groupBy[0])
  if(op==='branch')return v===state.branch?undefined:query({...resetView,branch:v})
  if(op==='audit')return auditLine(ctx,q,describe,verbs)
  if(op==='responses')return query({...resetView,q:{...q,groupBy:['next_action']},branch:'target'})
  if(op==='misses')return query({status:'miss',bucket:null,page:1,show:true})
  if(op==='allow'){
   const run=!state.open
   q.requireEnd=false
   clear()
   return run?query():paint()
  }
  if(op==='rowPage'||op==='colPage'){state[op]=i;return paint(true)}
  if(op==='size')return openSizing(q.steps[i],i,describe(q.steps[i],false),step=>{
   q.steps[i]=step
   clear();paint()
   wrap.querySelector(`[data-line=size][data-val="${i}"]`)?.focus({preventScroll:true})
  })
  if(op==='bucket')return query({bucket:rows[i].key,page:1,show:true,status:'hit'})
  if(op==='all')return query({bucket:null,page:1,show:true,status:'hit'})
  if(op==='page')return query({page:i,show:true})
  if(op==='hand'){
   const x=state.result.evidence[i]
   return openHand(x.id,x.pid,x.decision)
  }
  if(op==='groups'){state.groupPage=i-1;return paint()}
  if(op==='hands'){state.show=!state.show;paint();if(state.show)wrap.querySelector('.la-hands').scrollIntoView();return}
  if(op==='edit'){state.open=!state.open;paint();wrap.closest('.workspace')?.scrollTo(0,0);return}
  if(op==='basis'){
   const observationBasis=q.observationBasis==='retrospective_known_hole_cards'?'decision_time':'retrospective_known_hole_cards'
   return query({...resetView,q:{...q,observationBasis}})
  }
  if(op==='seat'){
   const [k,s]=v.split(':')
   q[k]=q[k].includes(s)?q[k].filter(x=>x!==s):[...q[k],s]
  }
  if(op==='sample'){
   q=example(v)
   state.metric='perDecision'
  }
  if(op==='positions'&&isRole()){
   if(q.openers.length!==1||q.callers.length!==1||Object.values(q.roles||{}).some(Boolean)){
    toast(L('指定位置模式每个角色只用一个位置，不保留分组。请核对行动者。','By position uses one seat per role and clears role groups. Check the actors.'))
   }
   const opener=q.openers.find(s=>q.callers.some(c=>s!==c))||q.openers[0]||'BTN'
   const names={opener,caller:q.callers.find(s=>s!==opener)||(opener==='BB'?'BTN':'BB')}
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
   if(i===q.steps.length-1&&q.requireEnd){
    q.requireEnd=false
    toast(L('已移除末步并取消严格结束，允许后续行动。','Last step removed. Later actions are now allowed.'))
   }
   q.steps.splice(i,1)
   if(i<target||q.targetStep>q.steps.length)q.targetStep--
   for(const k of ['profitStep','observationStep']){
    if(q[k]===i+1)delete q[k]
    else if(q[k]>i+1)q[k]--
   }
  }
  if(op==='add'){
   const x=q.steps[i],actor=isRole()?(x.actor==='caller'?'opener':'caller'):x.actor
   q.steps.splice(i+1,0,node(x.street,actor,['bet','raise'].includes(x.action)?'call':'check'))
   if(i<target)q.targetStep++
   for(const k of ['profitStep','observationStep'])if(q[k]>i+1)q[k]++
  }
  clear();paint()
  if(op==='add')wrap.querySelectorAll('.la-step')[i+1]?.scrollIntoView({block:'nearest'})
  if(op==='sample')wrap.querySelector('.la-steps')?.scrollTo(0,0)
 }
 // Route right-clicks through the same state transitions as the visible controls.
 // Do not consume the native menu on text inputs or on unrelated areas.
 wrap.oncontextmenu=e=>{
  if(busy||signal.aborted)return
  const b=e.target.closest('[data-line]'),op=b?.dataset.line,v=b?.dataset.val
  const pathStep=e.target.closest('[data-remove-step]')
  const field=e.target.closest('[data-field]')?.dataset.field
  const run=(op,v)=>{e.preventDefault();act(op,v).catch(err=>{if(!signal.aborted)toast(err.message)})}
  if(op==='seat'&&b.classList.contains('on'))return run(op,v)
  if((pathStep||op==='target')&&q.steps.length>1)return run('remove',pathStep?.dataset.removeStep??v)
  if(op==='size'&&b.classList.contains('set')){
   e.preventDefault()
   const {street,actor,action}=q.steps[v]
   q.steps[v]=node(street,actor,action)
   clear();paint();return
  }
  if(e.target.closest('[data-remove-end]')||field==='requireEnd'&&q.requireEnd)return run('allow')
  if(op==='all'&&state.bucket)return run(op)
  if((op==='cross'||field==='colAxis'||e.target.closest('.la-cell.picked'))&&q.groupBy.length===2){
   if(e.target.closest('.la-cell.picked'))return run('all')
   if(op!=='cross'||b.classList.contains('on'))return run('single')
  }
  if(field==='status'&&state.status!=='hit'){
   e.preventDefault()
   query({status:'hit',page:1,show:true}).catch(err=>toast(err.message))
   return
  }
  if((field==='profitStep'||field==='observationStep')&&number(field)!==q.targetStep){
   e.preventDefault();delete q[field];clear();paint();return
  }
  if((field==='opener'||field==='caller')&&q.roles?.[field]){
   e.preventDefault();delete q.roles[field];clear();paint()
  }
 }
 wrap.onclick=e=>{
  const b=e.target.closest('[data-line]')
  if(b)act(b.dataset.line,b.dataset.val).catch(err=>{if(!signal.aborted&&err.name!=='AbortError')toast(err.message)})
 }
 wrap.onchange=e=>{
  const {field:k,i}=e.target.dataset,v=e.target.value
  if(!k||busy)return
  const [row,col]=q.groupBy
  if(k==='rowAxis')return regroup(v,v===col?row:col).catch(err=>toast(err.message))
  if(k==='colAxis')return regroup(row,v).catch(err=>toast(err.message))
  if(k==='metric'){state.metric=v;return paint()}
  if(k==='status')return query({status:v,page:1,show:true}).catch(err=>toast(err.message))
  if(k in roles){q.roles??={};q.roles[k]=v}
  else if(i!==undefined&&i!==''){
   q.steps[i][k]=v
   trimSizes(q.steps[i])
  }else if(['targetStep','profitStep','observationStep'].includes(k))q[k]=Number(v)
  else q[k]=e.target.type==='checkbox'?e.target.checked:v
  clear();paint()
 }
 paint()
}
