import {cardViews,cardLabel,cardOrder} from './line_cards.js'
import {english,local as L,translate as textLabel,numberLocale} from './i18n.js'
import {renderLines} from './lines.js'
let manual=false
const drafts=new Map()
export function renderAnalysis(ctx){
 const {root,signal}=ctx
 const modes=document.createElement('div'),content=document.createElement('div')
 modes.className='q-modes'
 root.replaceChildren(modes,content)
 if(sessionStorage.getItem('lesson-mode')){
  manual=sessionStorage.getItem('lesson-mode')==='manual'
  sessionStorage.removeItem('lesson-mode')
 }
 if(ctx.scope.relation==='direct'||ctx.preset)manual=true
 let ctrl
 signal.addEventListener('abort',()=>ctrl?.abort(),{once:true})
 function mount(preset){
  ctrl?.abort()
  ctrl=new AbortController()
  const body=document.createElement('div')
  content.replaceChildren(body)
  modes.innerHTML=[L('快捷筛选','Quick filters'),L('手动线路','Manual lines')].map((v,i)=>`<button type="button" aria-pressed="${Number(manual)===i}">${v}</button>`).join('')
  modes.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{if(manual!==!!i){manual=!!i;mount()}})
  const view={...ctx,root:body,signal:ctrl.signal,preset}
  if(manual)return renderLines(view)
  renderQuick(view)
 }
 // Restore once. Later mode switches resume the edited line, including its target.
 return mount(ctx.preset&&structuredClone(ctx.preset))
}
function renderQuick({root,scope,meta,apiCancelable,signal,openHand,toast:notify}){
 const favKey='euboulia.'+meta.library+'.quick.v1'
 const toast=t=>notify(en(t))
 root.className='quick'
 const panel=document.createElement('div'),dlg=document.createElement('dialog')
 root.append(panel,dlg)
const copy={
 '全部翻牌':'All flop spots','全部转牌':'All turn spots','全部河牌':'All river spots','全部手牌':'All hands',
 '加注至':'Raise to','面对回加':'Facing a raise','。':'.',
 '前面全部弃牌，轮到我方率先入池。此时还没有明确对手。':'Folded to us. No specific opponent yet.',
 '直接面对开池，中间无人跟注或再加注。开池尺度按加注到多少 BB 计算。':'Facing the opener directly. Size is the raise-to amount in BB.',
 '我方率先开池，直接面对一名对手的非挤压 3-Bet。':'We opened and now face a direct 3-bet, excluding squeezes.',
 '我方直接 3-Bet 后，面对原开池者的 4-Bet。':'We 3-bet and face a 4-bet by the original opener.',
 '一人开池且恰好一人冷跟，位置和有效筹码以原开池者为参照。':'One open and one cold call. Position and stacks refer to the opener.',
 '我方开池后有人冷跟，随后面对第三人的挤压加注。':'We opened, received a cold call and now face a squeeze.',
 '前面全部弃牌，轮到 CO、BTN 或 SB 首次行动。此时还没有明确对手。':'Folded to the CO, BTN or SB. No specific opponent yet.',
 '我方在 SB 或 BB，直接面对 CO、BTN 或 SB 的开池。':'SB or BB facing an open from CO, BTN or SB.',
 '前面一人跛入，无人加注。大盲可以过牌，其余位置可以弃牌或跟入。':'One limper and no raise. BB can check.',
 '本街首次决策。限定面对下注的尺度时，改看面对首次下注的回应。':'First decision this street. Adding a size selects responses to the first bet.',
 '首次翻前决策。选择 IP / OOP 仅保留已有明确对手的机会。':'First decision preflop. IP / OOP requires an identifiable opponent.',
 '我方翻前最后加注，翻牌有持续下注机会。':'We were the last raiser preflop and can c-bet.',
 '我方从翻牌连续下注，当前街仍有继续开火机会。':'Uninterrupted c-bet sequence with a chance to barrel again.',
 '面对对手的 ':' vs ', '，统计我方的首次回应。':' · first response.',
 '我方在前位过牌，随后面对对手下注。':'We checked OOP and now face a bet.',
 '对手过牌，我方下注，随后面对对手加注。位置以加注者为参照。':'Our bet was check-raised. Position is relative to the raiser.',
 '我方上一街跟注，本街在前位先行动。':'We called on the previous street and act first.',
 '我方上一街掌握主动权，本街面对对手领打。':'We had the initiative and now face a lead.',
 '对手放弃持续下注后，我方在后位获得下注机会。':'Opponent checked to us in position after taking the initiative.',
 '面对本街首次下注，包括持续下注、领打和其他主动下注，不含面对加注。':'First bet on this street, including c-bets and leads. Excludes raises.',
 '对手上一街在后位过牌，我方本街在前位主动下注。':'We act OOP after the aggressor checked back.',
 '我方上一街在后位过牌，本街面对对手主动下注。':'We checked back and face a lead.',
 '我方上一街放弃持续下注并过牌到底，本街重新获得下注机会。':'The preflop aggressor can bet again after checking through.',
 '对手上一街放弃持续下注，本街重新下注。':'The preflop aggressor bet after checking through.',
 '开池后面对 3-Bet':'Open vs 3-Bet','面对 3-Bet 弃牌':'Fold vs 3-Bet','3-Bet 后面对 4-Bet':'3-Bet vs 4-Bet','挤压 · Squeeze':'Squeeze','开池后被挤压':'Open vs squeeze','隔离 Limp':'Isolate limper','盲位防守':'Blind defense','大盲跟注偷盲':'BB call vs steal','对盲位的 3-Bet':'vs blind 3-Bet','单挑':'Heads-up','防守':'Defense','被 3-Bet':'vs 3-Bet','偷盲':'Steal','跟注 3-Bet':'Call 3-Bet','面对二枪弃牌':'Fold vs double barrel','面对三枪跟注':'Call vs triple barrel','河牌跟注超池下注':'River call vs overbet','后位持续下注':'IP c-bet','前位持续下注':'OOP c-bet','对手示弱后下注':'Stab','过牌后面对下注':'Checked vs bet','延迟持续下注':'Delayed c-bet','过牌加注':'Check-raise','超池下注':'Overbet','主动领打机会':'Lead opportunity','持续下注':'C-bet','领打':'Donk','二枪':'Double barrel','三枪':'Triple barrel','面对任意下注':'Facing a bet','再加注':'Re-raise','小注':'Small bet','跟注':'Call','未开池':'Unopened','挤压机会':'Squeeze spot','偷盲机会':'Steal spot',
 '我方位置':'Our seat','开池位置':'Opener seat','3-Bet 位置':'3-bettor','4-Bet 位置':'4-bettor','对手位置':'Opponent','挤压位置':'Squeezer','偷盲位置':'Stealer','跛入位置':'Limper','下注位置':'Bettor','加注位置':'Raiser','关键对手':'Opponent','相对位置':'Relative seat','尚无明确对手，不判断相对位置':'No specific opponent yet','按翻后顺序':'postflop order','原开池者':'Opener','开池者':'Opener','3-Bet 者':'3-bettor','4-Bet 者':'4-bettor','挤压者':'Squeezer','偷盲者':'Stealer','跛入者':'Limper','当前关键对手':'opponent','本手对手':'opponent','下注者':'bettor','加注者':'raiser','相对 ':'vs ',
 '翻前':'Preflop ','盲位':'Blinds','翻牌':'Flop ','转牌':'Turn ','河牌':'River ','我的':'Mine',' 对 ':' vs ','不限':'Any','全部动作':'All actions','全部':'All ','我方动作':'Our action','常用场景':'Spots','底池类型':'Pot type','面对下注':'Facing bet','面对开池':'Open size','面对加注':'Raise size','面对':'vs ','下注':'Bet','机会':'spot','加注至 · BB':'Raise to · BB','占下注前底池比例':'% of pot before bet','自定义…':'Custom…','可多选':'Multi-select','对调':'Swap','统计口径':'Definitions','开局筹码':'Starting stack','有效筹码':'Effective stack','BB · 含下限，不含上限':'BB · upper bound excluded','已选条件':'Filters','收起筛选':'Collapse','展开筛选':'Expand','常用筛选':'Presets','搜索全部预设':'Search all presets','移除快捷入口':'Remove preset','换个关键词试试。':'Try another search.','点击「保存组合」收藏自己的筛选。':'Select Save filters to add a preset.','所选位置与该场景不符，请调整位置。':'Seats do not fit this spot.','清除位置':'Clear seats','该组合无法匹配 ':'No match for ','取消相对位置限制':'Clear IP / OOP','我方 ':'Us ','有效 ':'Effective ','全位置':'All seats',
 '保存为常用筛选':'Save preset','保存位置、筹码、场景和动作。切换组合时保留页面当前的时间范围。':'Save seats, stacks, spot and action. Your current dates are preserved.','已保存到左侧「常用筛选」':'Preset saved','保存':'Save','取消':'Cancel','知道了':'Got it','自定义筹码深度':'Custom stack','取我方与关键对手开局筹码的较小值。':'Smaller starting stack of the two players. ','按我方开局筹码筛选。':'Our starting stack. ','区间包含下限，不含上限。留空上限表示不封顶。':'Upper bound excluded. Leave blank for no maximum.','上限需要大于下限':'Maximum must exceed minimum','应用区间':'Apply range','自定义面对下注':'Custom bet size','自定义面对加注':'Custom raise size','按对手下注额占下注前底池的百分比筛选。':'Bet as a percentage of the pot before the bet.','按对手加注到的总额筛选，单位为 BB。':'Total raise-to size in BB.','支持两位小数。':'Up to two decimals.','只匹配填写的数值。比如 33% 和 33.33% 分开计算。':'Exact amount only. 33% differs from 33.33%.','自定义区间包含两端。可留空一端，例如只填下限 125。':'Both bounds included. Leave one blank for an open range.','请输入大于零的尺度。':'Enter a positive size.','请填写至少一端，上限需大于零且不能小于下限。':'Enter a valid range with at least one bound.','此时还没有对手，已解除对手相关条件。可撤销。':'No opponent yet. Opponent filters cleared. Undo is available.','区间':'Range','精确值':'Exact','应用筛选':'Apply','下限':'Min','上限':'Max'
}
const phrases=Object.keys(copy).sort((a,b)=>b.length-a.length)
// Match each original fragment once. Translated text (including Japanese and
// Traditional Chinese) must never become input to subsequent replacements.
const phrasePattern=new RegExp(phrases.map(k=>k.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'g')
function en(t){
 if(!english||!/[\u4e00-\u9fff]/.test(t))return t
 return t.replace(phrasePattern,k=>L(k,copy[k]))
}
function translate(node){
 if(!english)return
 const it=document.createTreeWalker(node,NodeFilter.SHOW_TEXT)
 while(it.nextNode())if(!it.currentNode.parentElement.closest('[data-k=fav]'))it.currentNode.nodeValue=en(it.currentNode.nodeValue)
 for(const el of node.querySelectorAll('[title],[placeholder],[aria-label]')){
  if(el.closest('[data-k=fav]'))continue
  for(const attr of ['title','placeholder','aria-label'])if(el.hasAttribute(attr))el.setAttribute(attr,en(el.getAttribute(attr)))
 }
}
const paths={
line:'M5 4v15M5 12h7a6 6 0 0 0 6-6M8 4a3 3 0 1 1-6 0 3 3 0 0 1 6 0M8 19a3 3 0 1 1-6 0 3 3 0 0 1 6 0M21 5a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
graph:'M3 4v16h18M6 15l4-5 4 2 6-8',
hands:'M8 6l11 2-2 13-11-2zM5 16l-2-12 11-2 1 4',
save:'M6 3h12v18l-6-4-6 4z',down:'M6 9l6 6 6-6',up:'M6 15l6-6 6 6',
info:'M12 11v6m0-10v.5M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0',
sliders:'M3 6h5m4 0h9M3 18h10m4 0h4M10 4a2 2 0 1 1 0 4 2 2 0 1 1 0-4M15 16a2 2 0 1 1 0 4 2 2 0 1 1 0-4',
undo:'M4 4v6h6M4 10a9 9 0 1 1 2 8',right:'M9 6l6 6-6 6',plus:'M5 12h14M12 5v14'}
const icon=(k,n=17)=>`<svg width="${n}" height="${n}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[k]}"/></svg>`
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const fmt=(v,d=0)=>v==null?'—':v.toLocaleString(numberLocale,{minimumFractionDigits:d,maximumFractionDigits:d})
const rate=(a,n)=>n?fmt(a/n*100,1)+'%':'—'
const money=n=>n==null?'—':(n>0?'+':'')+fmt(n,2)
const color=n=>n>0?'good':n<0?'bad':''
const btn=(k,v,t,c='',disabled=false,extra='')=>`<button type="button" data-k="${k}" data-v="${esc(v)}" class="${c}" ${disabled?'disabled':''} ${extra}>${t}</button>`
function clearAttrs(k,index=''){
 const hint=k==='spot'?L('右键取消场景及不再适用的条件','Right-click to clear this spot and incompatible filters'):L('右键取消此条件','Right-click to remove this filter')
 return `data-quick-clear="${k}" data-index="${index}" title="${hint}"`
}
function chipClear(k,v){
 if(k==='customSize')return clearAttrs('size')
 if(k==='custom')return clearAttrs('depth',s.depth.findIndex(d=>!isStandard(d)))
 if(v===''||v==='不限'||v==='any')return ''
 if(k==='me'||k==='opp')return clearAttrs(k,s[k].indexOf(v))
 if(k==='depth')return clearAttrs(k,s.depth.findIndex(d=>String(d)===String(depths[v])))
 return clearAttrs(k)
}
const chip=(k,v,t,on,disabled=false)=>btn(k,v,t,'chip'+(on?' active':''),disabled,`aria-pressed="${on}" ${on?chipClear(k,v):''}`)
const opt=(k,items,value)=>`<select aria-label="${k}" data-choice="${k}" ${k==='stack'&&value==='eff'?clearAttrs('effective'):''}>${Object.entries(items).map(([v,t])=>`<option value="${v}" ${value===v?'selected':''}>${t}</option>`).join('')}</select>`
const multi=!!meta.multi
const seats=meta.mtt?meta.positions:multi?['UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB','ST','BTN/ST']:['UTG','HJ','CO','BTN','SB','BB']
const liveLabels={any:L('不限','Any'),normal:L('无抓盲','No straddle'),straddle:L('有抓盲','Straddled')}
const formatHint=meta.mtt?L('MTT 按当手大盲折算。前注不算主动入池。','MTT amounts use the big blind for each hand. Antes do not count as voluntary bets.'):multi?L('2–9 人桌，可含前注或抓盲。1/2/4 按 2 为 1 BB。抓盲不计开池或自愿入池，BB 可率先加注，ST 翻前最后行动。翻后从 SB、BB、ST 开始，三人桌的 BTN/ST 翻后最后行动。翻后限加注后单挑入池，4BP 含更高次加注。','2–9 players with or without antes and straddles. At 1/2/4, one BB is 2. Posting a straddle is neither an open nor VPIP. BB can open and ST closes preflop. Postflop starts with SB, BB, ST. Three-handed BTN/ST acts last postflop. Postflop uses raised pots heads-up from the flop. 4BP includes higher raises.'):L('标准六人桌，不含前注、抓盲和额外注入底池。翻后取翻前有加注且单挑进入翻牌的牌，4BP 含更高次加注。','Six dealt, without antes, straddles or cash drops. Postflop uses raised pots heads-up from the flop. 4BP includes higher raises.')
const stages=['翻前','翻牌','转牌','河牌']
const depths=[[0,40],[40,80],[80,120],[120,200],[200,null]]
const depthName=([l,h])=>h===null?l+'+':(l?l+'–'+h:'< '+h)
const scenes={
 open:['未开池','对手位置',['Fold','Limp','RFI'],'前面全部弃牌，轮到我方率先入池。此时还没有明确对手。'],
 vs:['vs Open','开池位置',['Fold','Call','3-Bet'],'直接面对开池，中间无人跟注或再加注。开池尺度按加注到多少 BB 计算。'],
 vs3:['vs 3-Bet','3-Bet 位置',['Fold','Call','4-Bet'],'我方率先开池，直接面对一名对手的非挤压 3-Bet。'],
 vs4:['vs 4-Bet','4-Bet 位置',['Fold','Call','5-Bet'],'我方直接 3-Bet 后，面对原开池者的 4-Bet。'],
 sq:['挤压机会','开池位置',['Fold','Call','Squeeze'],'一人开池且恰好一人冷跟，位置和有效筹码以原开池者为参照。'],
 vsq:['vs Squeeze','挤压位置',['Fold','Call','4-Bet'],'我方开池后有人冷跟，随后面对第三人的挤压加注。'],
 steal:['偷盲机会','对手位置',['Fold','Limp','Steal'],'前面全部弃牌，轮到 CO、BTN 或 SB 首次行动。此时还没有明确对手。'],
 blind:['盲位防守','偷盲位置',['Fold','Call','3-Bet'],'我方在 SB 或 BB，直接面对 CO、BTN 或 SB 的开池。'],
 iso:['面对 Limp','跛入位置',['Fold','Check','Overlimp','Iso Raise'],'前面一人跛入，无人加注。大盲可以过牌，其余位置可以弃牌或跟入。'],
 all:['全部手牌','关键对手',['Fold','Check','Call','Raise'],'首次翻前决策。选择 IP / OOP 仅保留已有明确对手的机会。']
}
if(multi&&!meta.mtt){
 scenes.blind[1]=L('开池位置','Opener seat')
 scenes.blind[3]=L('SB、BB 或抓盲位直接面对 CO、BTN、SB 或 BB 的开池。','SB, BB or the straddler facing a direct CO, BTN, SB or BB open.')
 scenes.iso[3]=L('前面一人跛入，无人加注。无抓盲时 BB 可过牌，有抓盲时 ST 可过牌。','One limper and no raise. The last live blind can check.')
}
const allKey=i=>i?'any'+i:'all'
const pre=[['Open / RFI','open','RFI'],['vs Open','vs'],['3-Bet','vs','3-Bet'],['vs 3-Bet','vs3'],['4-Bet','vs3','4-Bet'],['vs 4-Bet','vs4'],['Squeeze','sq','Squeeze'],['vs Squeeze','vsq'],['Steal','steal','Steal'],['盲位防守','blind'],['Iso Raise','iso','Iso Raise']]
const post=[null]
for(let i=1;i<4;i++){
 const street=stages[i],name=['','C-Bet','二枪','三枪'][i]
 const add=(id,title,acts,info,who='下注位置')=>scenes[id+i]=[title,who,acts,info]
 const face=['Fold','Call','Raise']
 add('any','全部'+street,['Check','Bet','Fold','Call','Raise'],'本街首次决策。限定面对下注的尺度时，改看面对首次下注的回应。','关键对手')
 add('c',name+' 机会',['Check',name],i===1?'我方翻前最后加注，翻牌有持续下注机会。':'我方从翻牌连续下注，当前街仍有继续开火机会。','对手位置')
 add('v','vs '+name,face,street+'面对对手的 '+name+'，统计我方的首次回应。')
 add('x','过牌后面对下注',['Fold','Call','Check-Raise'],'我方在前位过牌，随后面对对手下注。')
 add('xr','vs Check-Raise',['Fold','Call','再加注'],'对手过牌，我方下注，随后面对对手加注。位置以加注者为参照。','加注位置')
 add('d','主动领打机会',['Check','Donk'],'我方上一街跟注，本街在前位先行动。','对手位置')
 add('vd','vs Donk',face,'我方上一街掌握主动权，本街面对对手领打。')
 add('stab','对手示弱后下注',['Check','Stab'],'对手放弃持续下注后，我方在后位获得下注机会。','对手位置')
 add('bet','面对任意下注',face,'面对本街首次下注，包括持续下注、领打和其他主动下注，不含面对加注。')
 const a=[[name,'c'+i,name],['vs '+name,'v'+i],['vs Bet','bet'+i],['Check-Raise','x'+i,'Check-Raise'],['vs Check-Raise','xr'+i],['Donk','d'+i,'Donk'],['vs Donk','vd'+i],['Stab','stab'+i,'Stab']]
 if(i>1){
  add('probe','Probe 机会',['Check','Probe'],'对手上一街在后位过牌，我方本街在前位主动下注。','对手位置')
  add('vp','vs Probe',face,'我方上一街在后位过牌，本街面对对手主动下注。')
  add('del','延迟持续下注',['Check','Delayed C-Bet'],'我方上一街放弃持续下注并过牌到底，本街重新获得下注机会。','对手位置')
  add('vl','vs Delayed C-Bet',face,'对手上一街放弃持续下注，本街重新下注。')
  a.push(['Probe','probe'+i,'Probe'],['vs Probe','vp'+i],['Delayed C-Bet','del'+i,'Delayed C-Bet'],['vs Delayed','vl'+i])
 }
 post[i]=a
}
const shortcuts=i=>i?post[i]:pre
const clean=()=>({liveBlind:'any',me:[],opp:[],depth:[],stage:0,spot:'all',action:'',pot:'不限',size:null,relative:'不限',effective:false})
let s=structuredClone(drafts.get(meta.library)||clean()),expanded=true,tab='me',undo=null
const noOpp=k=>['open','steal'].includes(k)
const postOrder=['SB','BB','ST','UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','BTN/ST']
const order=i=>postOrder.indexOf(seats[i])
const relative=(a,b)=>b<0?'—':order(a)>order(b)?'IP':'OOP'
function valid(k,a,b){
 const me=seats[a],opp=seats[b],straddler=p=>p==='ST'||p==='BTN/ST'
 if(s.liveBlind==='normal'&&(straddler(me)||straddler(opp)))return false
 if((me==='BTN/ST'&&!['SB','BB',undefined].includes(opp))||(opp==='BTN/ST'&&!['SB','BB'].includes(me)))return false
 if(k==='all')return b<0||a>b
 if(k==='open')return b===-1&&!straddler(me)&&(me!=='BB'||(multi&&!meta.mtt&&s.liveBlind!=='normal'))
 if(k==='steal')return ['CO','BTN','SB'].includes(me)&&b===-1
 if(b<0||a===b)return false
 if(k==='vs3')return a<b
 if(k==='sq')return a>b+1
 if(k==='vsq')return b>a+1
 if(k==='blind')return ['SB','BB','ST','BTN/ST'].includes(me)&&['CO','BTN','SB','BB'].includes(opp)&&a>b
 if(['vs','vs4','iso'].includes(k))return a>b
 if(/^(x|d|probe)\d/.test(k))return order(a)<order(b)
 if(/^(xr|vd|stab|vp)\d/.test(k))return order(a)>order(b)
 return true
}
const refText=k=>({vs:'开池者',vs3:'3-Bet 者',vs4:'4-Bet 者',sq:'原开池者',vsq:'挤压者',blind:multi&&!meta.mtt?'开池者':'偷盲者',iso:'跛入者',all:'当前关键对手'}[k]||({下注位置:'下注者',加注位置:'加注者'}[scenes[k][1]]||'本手对手'))
const sizeMode=k=>['vs','blind','sq'].includes(k)?'open':['vs3','vsq'].includes(k)?'three':k==='vs4'?'four':/^(any|v|x|vd|vp|vl|bet)\d$/.test(k)?'pct':''
const sizeSets={
 pct:[['< 33%',0,33],['33–50%',33,50],['50–75%',50,75],['75–100%',75,100],['100%+',100,null]],
 open:[['2 BB',2,2],['2.2 BB',2.2,2.2],['2.5 BB',2.5,2.5],['3 BB',3,3],['3.5 BB+',3.5,null]],
 three:[['< 7 BB',0,7],['7–9',7,9],['9–11',9,11],['11–13',11,13],['13 BB+',13,null]],
 four:[['< 18 BB',0,18],['18–22',18,22],['22–26',22,26],['26–30',26,30],['30 BB+',30,null]]
}
if(multi)sizeSets.open.splice(-1,1,['3.5 BB',3.5,3.5],['4 BB',4,4],['5 BB',5,5],['6 BB',6,6],['7 BB+',7,null])
const sizeText=sz=>{
 if(!sz)return '不限'
 const {lo,hi,unit}=sz
 if(unit==='pct'&&lo===100.01&&hi==null)return '> 100%'
 return (lo===hi?lo:hi==null?lo+'+':lo+'–'+hi)+(unit==='pct'?'%':' BB')
}
const presetSize=(unit,i)=>{
 const [label,lo,hi]=sizeSets[unit][i]
 return {unit,lo,hi,inclusive:lo===hi,preset:i}
}
const pct=(lo,hi)=>({unit:'pct',lo,hi,inclusive:true})
const groups=['翻前','盲位','翻牌','转牌','河牌','我的']
const library=[]
function preset(group,name,spot,action='',me='',opp='',options={}){
 const stage=group<2?0:group-1
 library.push({group,name,q:{...clean(),me:me?me.split(' '):[],opp:opp?opp.split(' '):[],stage,spot,action,...options}})
}
preset(0,'BTN · Open / RFI','open','RFI','BTN')
preset(0,'CO · Open / RFI','open','RFI','CO')
preset(0,'BTN 对 CO · 3-Bet','vs','3-Bet','BTN','CO')
preset(0,'开池后面对 3-Bet','vs3')
preset(0,'跟注 3-Bet · IP','vs3','Call','','',{relative:'IP'})
preset(0,'面对 3-Bet 弃牌','vs3','Fold')
preset(0,'3-Bet 后面对 4-Bet','vs4')
preset(0,'挤压 · Squeeze','sq','Squeeze')
preset(0,'开池后被挤压','vsq')
preset(0,'隔离 Limp','iso','Iso Raise')
if(multi&&!meta.mtt){
 preset(1,'ST 对 BTN · 防守','blind','','ST','BTN')
 preset(1,'ST 对 BB · 防守','blind','','ST','BB')
 preset(1,'ST 对 UTG · 3-Bet','vs','3-Bet','ST','UTG')
 preset(1,'BB · Open / RFI vs ST','open','RFI','BB','',{liveBlind:'straddle'})
 preset(1,'BTN 对 ST · 被 3-Bet','vs3','','BTN','ST')
}
preset(1,'BB 对 BTN · 3-Bet · 80–120','vs','3-Bet','BB','BTN',{depth:[[80,120]]})
preset(1,'BB 对 BTN · 防守','blind','','BB','BTN')
preset(1,'BB 对 SB · 单挑','vs','','BB','SB')
preset(1,'SB 对 BTN · 3-Bet','vs','3-Bet','SB','BTN')
preset(1,'SB 对 BB · 被 3-Bet','vs3','','SB','BB')
preset(1,'BTN 对盲位的 3-Bet','vs3','','BTN','SB BB')
preset(1,'大盲跟注偷盲','blind','Call','BB')
preset(1,'盲位防守 · 80–120','blind','','','',{depth:[[80,120]]})
preset(1,'CO / BTN / SB 偷盲','steal','Steal')
preset(2,'翻牌面对持续下注','v1')
preset(2,'BB 对 BTN · 小注','v1','','BB','BTN',{pot:'SRP',size:pct(25,40)})
preset(2,'SRP · 后位持续下注','c1','C-Bet','','',{pot:'SRP',relative:'IP'})
preset(2,'3BP · 前位持续下注','c1','C-Bet','','',{pot:'3BP',relative:'OOP'})
preset(2,'BB · Check-Raise','x1','Check-Raise','BB')
preset(2,'面对过牌加注','xr1')
preset(2,'对手示弱后下注','stab1','Stab')
preset(2,'翻牌面对领打','vd1')
preset(3,'转牌二枪','c2','二枪')
preset(3,'面对二枪弃牌','v2','Fold')
preset(3,'转牌延迟持续下注','del2','Delayed C-Bet')
preset(3,'转牌 Probe','probe2','Probe')
preset(3,'面对转牌 Probe','vp2')
preset(3,'转牌面对超池下注','bet2','','','',{size:pct(100.01,null)})
preset(3,'转牌过牌加注','x2','Check-Raise')
preset(4,'河牌三枪','c3','三枪')
preset(4,'面对三枪跟注','v3','Call')
preset(4,'河牌面对下注','bet3')
preset(4,'河牌跟注超池下注','bet3','Call','','',{size:pct(100.01,null)})
preset(4,'河牌面对小注','bet3','','','',{size:pct(0,33)})
preset(4,'河牌面对过牌加注','xr3')
preset(4,'河牌 Probe','probe3','Probe')
preset(4,'河牌跟注 · 3BP','bet3','Call','','',{pot:'3BP'})
let fav=[],groupIndex=0,search=''
try{
 const list=JSON.parse(localStorage.getItem(favKey)||'[]')
 fav=list.filter(([name,q])=>typeof name==='string'&&scenes[q.spot]&&Object.hasOwn(liveLabels,q.liveBlind||'any')&&
   [...q.me,...q.opp].every(x=>seats.includes(x))&&(!q.action||scenes[q.spot][2].includes(q.action))&&
   q.depth.flat().every(n=>n===null||Number.isFinite(n))&&(!q.size||[q.size.lo,q.size.hi].every(n=>n===null||Number.isFinite(n)))&&
   ['不限','IP','OOP'].includes(q.relative)&&['不限','SRP','3BP','4BP'].includes(q.pot))
}catch{}
const persist=()=>{
 try{localStorage.setItem(favKey,JSON.stringify(fav));return true}
 catch{notify(L('无法写入收藏，当前窗口仍可用。','Could not persist presets. They remain available in this window.'));return false}
}
function favoriteList(){
 const match=(g,label)=>search?(groups[g]+' '+label+' '+en(label)+' '+en(groups[g])).toLowerCase().includes(search.toLowerCase()):g===groupIndex
 const item=(name,k,i,g)=>`<div class="fav">${btn(k,i,icon('save',14)+'<span>'+esc(name)+'</span>','','',`title="${esc(groups[g]+' · '+name)}"`)}${k==='fav'?btn('delete',i,'×','','','aria-label="移除快捷入口"'):''}</div>`
 return fav.map(([name],i)=>match(5,name)?item(name,'fav',i,5):'').join('')+library.map(({name,group},i)=>match(group,name)?item(name,'preset',i,group):'').join('')||`<p class="note">${search?'换个关键词试试。':'点击「保存组合」收藏自己的筛选。'}</p>`
}
function sidebar(){return `<div class="favs"><header>常用筛选 <small>${library.length}</small><span class="grow"></span>${btn('save','',icon('plus',16))}</header>
<input type="search" id="search" aria-label="搜索全部预设" placeholder="搜索全部预设" value="${esc(search)}">
<div class="fav-tabs">${groups.map((g,i)=>btn('group',i,i===5&&fav.length?'我的 '+fav.length:g,groupIndex===i&&!search?'active':'')).join('')}</div>
<div id="shortlist">${favoriteList()}</div></div>`}
const matches=(a,v)=>!a.length||a.includes(v)
function positions(k){
 const opp=k==='opp',sel=s[k]
 function can(p){
  const i=seats.indexOf(p)
  if(!opp)return seats.some((_,j)=>valid(s.spot,i,j))||valid(s.spot,i,-1)
  return seats.some((x,j)=>matches(s.me,x)&&valid(s.spot,j,i))
 }
 return chip(k,'','不限',!sel.length)+seats.map(x=>chip(k,x,x,sel.includes(x),!can(x)&&!sel.includes(x))).join('')
}
function field(name,controls,hint=''){
 return `<div class="frow"><div class="label">${name}</div><div class="controls">${controls}${hint?`<span class="tip">${hint}</span>`:''}</div></div>`
}
function choose(k,items){return items.map(x=>chip(k,x,x,s[k]===x)).join('')}
const isStandard=d=>depths.some(x=>String(x)===String(d))
const current=()=>scenes[s.spot]
const spotName=()=>s.spot==='open'?'未开池':current()[0]
function sizeField(){
 const unit=sizeMode(s.spot)
 if(!unit)return ''
 const label={pct:'面对下注',open:'面对开池',three:'面对加注',four:'面对 4-Bet'}[unit]
 const custom=s.size&&s.size.preset==null
 const items=chip('size','','不限',!s.size)+sizeSets[unit].map(([name],i)=>chip('size',i,name,s.size?.preset===i)).join('')+chip('customSize','',custom?sizeText(s.size)+' ✎':'自定义…',!!custom)
 return field(label,items,unit==='pct'?'占下注前底池比例':'加注至 · BB')
}
function filters(){
 const k=s.spot,keys=shortcuts(s.stage),ref=noOpp(k)?null:refText(k)
 const shortcut=chip('all','','全部',k===allKey(s.stage))+keys.map(([t,id,a],i)=>chip('spot',i,t,k===id&&(a?s.action===a||!keys.some(([u,v,w])=>v===id&&!w):!keys.some(([u,v,w])=>v===id&&w&&s.action===w)))).join('')
 const action=chip('action','','全部动作',!s.action)+(/^any/.test(k)&&s.size?['Fold','Call','Raise']:current()[2]).map(a=>chip('action',a,a,s.action===a)).join('')
 const depth=chip('depth','','不限',!s.depth.length)+depths.map((d,i)=>chip('depth',i,depthName(d),s.depth.some(x=>String(x)===String(d)))).join('')+chip('custom','',s.depth.some(d=>!isStandard(d))?depthName(s.depth[0])+' BB  ✎':'自定义…',s.depth.some(d=>!isStandard(d)))
 const available=seats.flatMap((a,i)=>!matches(s.me,a)?[]:[...seats,''].filter(b=>matches(s.opp,b)&&valid(k,i,seats.indexOf(b))).map(b=>relative(i,seats.indexOf(b))))
 const conflict=!available.length
 const wrong=!conflict&&s.relative!=='不限'&&!available.includes(s.relative)
 const ip=chip('relative','不限','不限',s.relative==='不限')+['IP','OOP'].map(p=>chip('relative',p,p,s.relative===p,!available.includes(p)&&s.relative!==p)).join('')
 const hint=!ref?'尚无明确对手，不判断相对位置':('相对 '+ref+' · 按翻后顺序')+(available.length===1?' · '+available[0]:'')
 const stack=opt('stack',ref?{own:'开局筹码',eff:'有效筹码'}:{own:'开局筹码'},s.effective?'eff':'own')
 return `<div class="filter">
 ${multi&&!meta.mtt?field(L('抓盲','Straddle'),Object.entries(liveLabels).map(([v,t])=>chip('liveBlind',v,t,s.liveBlind===v)).join(''),L('1/2/4 以 2 为 1 BB · ST 为抓盲位','1/2/4 uses a BB of 2 · ST is the live straddle')):''}
 ${field('我方位置',positions('me'),'可多选')}
 ${!ref?'':field(current()[1],positions('opp')+(s.me.length&&s.opp.length?btn('swap','','⇅ 对调','subtle'):''),'可多选')}
 ${field('相对位置',ip,hint)}
 ${field(stack,depth,'BB · 含下限，不含上限')}
 <div class="street">${stages.map((t,i)=>btn('stage',i,t,i===s.stage?'active':'')).join('')}<span class="grow"></span>${btn('help','',icon('info',15)+' 统计口径','subtle')}</div>
 ${field('常用场景',shortcut)}
 ${field('我方动作',action)}
 ${s.stage?field('底池类型',choose('pot',['不限','SRP','3BP','4BP'])):''}
 ${sizeField()}
 <div class="rule">${icon('info',14)}<span>${current()[3]}</span></div>
 ${conflict?`<div class="rule"><b class="bad">所选位置与该场景不符，请调整位置。</b>${btn('clearpos','','清除位置','outline')}</div>`:wrong?`<div class="rule"><b class="bad">该组合无法匹配 ${s.relative}。</b>${btn('relative','不限','取消相对位置限制','outline')}</div>`:''}
 </div>`
}
function tags(){
 const tag=(k,t,i)=>btn('remove',k,t+' <span>×</span>','tag',false,clearAttrs(k,i))
 return `<div class="selected"><span class="caption">已选条件</span>${s.me.map((x,i)=>tag('me','我方 '+x,i)).join('')}${s.opp.map((x,i)=>tag('opp',current()[1]+' '+x,i)).join('')}
 ${multi&&s.liveBlind!=='any'?tag('liveBlind',liveLabels[s.liveBlind]):''}${s.effective?tag('effective','有效筹码'):''}${s.depth.map((d,i)=>tag('depth',depthName(d)+' BB',i)).join('')}
 ${btn('sceneEdit','',stages[s.stage]+' · '+spotName()+' '+icon('down',12),'tag',false,s.spot!==allKey(s.stage)?clearAttrs('spot'):'')}${s.action?tag('action',s.action):''}
 ${['relative','pot'].map(k=>s[k]!=='不限'?tag(k,s[k]):'').join('')}${s.size?tag('size','面对 '+sizeText(s.size)):''}<span class="grow"></span>${btn('expand','',icon(expanded?'up':'down',15)+(expanded?'收起筛选':'展开筛选'),'subtle')}</div>`
}
let elapsed=0
let data=null,key='',pending=null,timer,page=0,err='',previous=''
const tabs=()=>({me:L('我方位置','Position'),opp:L('对手位置','Opponent'),ip:'IP / OOP',depth:L('筹码','Stack'),time:L('月度','Monthly'),cards:L('翻前范围','Range'),...(s.stage?{hand_profile:cardViews.hand_profile,hand_detail:cardViews.hand_detail,...(s.stage<3?{draw_class:cardViews.draw_class}:{}),made:L('传统牌型','Classic ranks')}:{}),hands:L('命中手牌','Hands')})
function report(){
 if(!meta.hands)return L('请先导入手牌。','Import hands first.')
 if(!data){
  if(pending||timer)return `<div class="q-status">${L('正在统计所选决策…','Counting decisions…')} ${btn('cancel','',L('取消','Cancel'))}</div>`
  return `<div class="q-status">${esc(err||L('选好条件后，点击查询。','Choose filters, then run the query.'))} ${btn('run','',L('查询','Run query'),'primary')}</div>`
 }
 const g=data.groups,z=g[0][0],n=z?.n||0,h=z?.hits||0
 const value=(v,d=2)=>v==null?'—':fmt(v,d)
 const metric=(a,b,c='')=>`<div><small>${a}</small><strong class="${c}">${b}</strong></div>`
 const metrics=metric(L('命中 / 机会','Hits / opportunities'),fmt(h)+' / '+fmt(n))+metric(L('命中率','Frequency'),rate(h,n))+
  metric(L('命中净盈利 · BB','Net on hits · BB'),z?.known?money(z.net):'—',color(z?.net))+
  metric('bb/100',z?.known?money(100*z.net/z.known):'—',color(z?.net))+
  metric('EV bb/100',z?.evKnown?money(100*z.ev/z.evKnown):'—',color(z?.ev))+
  metric(L('决策收益 · BB/次','Action BB / hit'),z?.known?money(z.profit/z.known):'—',color(z?.profit))+
  metric('W$SD',rate(z?.sdWon,z?.sdKnown))
 const labels=tabs()
 const madeLabels={unknown:'未知',high_card:'高牌',one_pair:'一对',two_pair:'两对',three_of_a_kind:'三条',straight:'顺子',flush:'同花',full_house:'葫芦',four_of_a_kind:'四条',straight_flush:'同花顺'}
 if(!labels[tab])tab='me'
 const bar=Object.entries(labels).map(([id,label])=>btn('tab',id,label,tab===id?'active':'')).join('')
 const mix=n?`<small>${L('全部机会的动作分布','Action mix across all opportunities')}</small>`+Object.entries(g[6]).map(([a,r])=>`<span>${esc(textLabel(a))} <b>${rate(r.n,n)}</b> · ${fmt(r.n)}</span>`).join(''):''
 let body=''
 if(!n)body=`<p>${L('当前范围内没有匹配的机会。可放宽位置、尺寸或全局筛选。','No matching opportunities. Try wider positions, sizes or global filters.')}</p>`
 else if(tab==='hands'){
  const rows=data.hands.slice((page%10)*40,(page%10+1)*40).map((x,i)=>`<tr><td>${btn('hand',i+(page%10)*40,'▶ '+esc((x.source?x.source+' · ':'')+(x.site||x.id)),'q-link')}</td><td>${esc(x.date)}</td><td>${x.pos}</td><td>${x.action}</td><td>${x.size<0?'—':fmt(x.size,2)+(s.stage?'%':' BB')}</td><td>${esc(x.board||'—')}</td><td class="${color(x.net)}">${money(x.net)}</td></tr>`).join('')
  body=h?`<div class="q-scroll"><table><thead><tr>${[L('回放','Replay'),L('时间','Date'),L('位置','Seat'),L('动作','Action'),L('面对','Facing'),L('公共牌','Board'),'BB'].map(t=>'<th>'+t+'</th>').join('')}</tr></thead><tbody>${rows}</tbody></table></div><div class="q-bar">${btn('more',-1,'←','',!page)} ${page+1} / ${Math.ceil(h/40)} ${btn('more',1,'→','',40*(page+1)>=h)}</div>`:L('无命中','No hits')
 }else if(tab==='cards'){
  const ranks='AKQJT98765432',max=Math.max(1,...Object.entries(g[7]).filter(([k])=>k!=='unknown').map(([,r])=>r.hits))
  body='<div class="q-range">'+[...ranks].map((a,i)=>[...ranks].map((b,j)=>{
   const name=i===j?a+b:i<j?a+b+'s':b+a+'o',r=g[7][name]
   return `<div style="--weight:${Math.round(56*Math.sqrt((r?.hits||0)/max))}%" title="${rate(r?.hits,r?.n)}">${name}<small>${r?fmt(r.hits)+'/'+fmt(r.n):'–'}</small></div>`
  }).join('')).join('')+'</div>'+L('命中 / 机会 · 底牌未知 ','Hits / opportunities · Unknown cards ')+fmt(g[7].unknown?.hits||0)
 }else{
  const group=g[{me:1,opp:2,ip:3,depth:4,time:5,made:8,hand_detail:9,hand_profile:10,draw_class:11}[tab]]
  const row=(label,r)=>`<tr><td>${label}</td><td>${fmt(r.hits)}</td><td>${fmt(r.n)}</td><td>${rate(r.hits,r.n)}</td><td class="${color(r.net)}">${r.known?money(r.net):'—'}</td><td>${r.known?money(100*r.net/r.known):'—'}</td><td>${r.evKnown?money(100*r.ev/r.evKnown):'—'}</td><td>${r.hits?value(r.pot/r.hits):'—'}</td><td>${rate(r.sdWon,r.sdKnown)}</td></tr>`
  const rows=Object.entries(group).sort(([a],[b])=>cardOrder(tab,a)-cardOrder(tab,b)).map(([k,r])=>row((k==='—'||!['me','opp','ip','depth'].includes(tab))?esc(cardViews[tab]?(cardLabel(k)||k):tab==='made'&&Object.hasOwn(madeLabels,k)?L(madeLabels[k],k.replaceAll('_',' ')):k.replaceAll('_',' ')):btn('narrow',tab==='depth'?depths.findIndex(d=>depthName(d)===k):k,esc(k),'q-link'),r)).join('')
  body=`<div class="q-scroll"><table><thead><tr>${[labels[tab],L('命中','Hits'),L('机会','Opps'),L('频率','Freq.'),L('净 BB','Net BB'),'bb/100','EV bb/100',L('行动前 BB','Pot BB'),'W$SD'].map(t=>'<th>'+t+'</th>').join('')}</tr></thead><tbody>${rows}</tbody><tfoot>${row(L('合计','Total'),z)}</tfoot></table></div>`
 }
 return `<div class="q-metrics">${metrics}</div><div class="q-mix">${mix}</div><div class="q-tabs">${bar}</div>${body}<p class="q-foot">${data.indexed?L('快捷索引','Quick index'):L('逐手扫描','Hand scan')} · ${fmt(elapsed,3)} s · ${multi?L('范围内手牌','Hands in scope'):L('六人桌','6-handed')} ${fmt(data.scanned)} · ${L('已知盈亏','Known net')} ${fmt(z?.known||0)} / ${fmt(h)} · EV ${fmt(z?.evKnown||0)} / ${fmt(h)}${data.skipped?' · '+L('解析跳过 ','Skipped ')+fmt(data.skipped):''}${['made','cards','hand_profile','hand_detail','draw_class'].includes(tab)?L(' · 按已知底牌回看，含摊牌后才公开的牌。',' · Retrospective, including cards revealed later.'):''}</p>`
}
function cancel(){
 clearTimeout(timer);timer=null;pending?.abort();pending=null
}
signal.addEventListener('abort',cancel,{once:true})
function update(){
 if(signal.aborted)return
 panel.querySelector('.q-results').innerHTML=report()
}
async function run(){
 cancel()
 const ctl=pending=new AbortController()
 data=null;err='';update()
 try{
  const started=performance.now()
  const result=await apiCancelable('quick',{scope,request:{...s,page:page-page%10,prefetch:true}},ctl.signal)
  if(!ctl.signal.aborted){data=result;elapsed=(performance.now()-started)/1000}
 }catch(e){if(!ctl.signal.aborted)err=e.message}
 finally{if(ctl===pending){pending=null;update()}}
}
function draw(){
 const next=JSON.stringify(s)
 if(next!==previous){page=0;previous=next;drafts.set(meta.library,structuredClone(s))}
 if(key!==next+':'+Math.floor(page/10)){
  cancel();key=next+':'+Math.floor(page/10);data=null;err=''
  if(meta.hands&&(meta.hands<=1000000||page)&&(multi||meta.quickIndex?.ready||meta.hands<50000))timer=setTimeout(run,260)
 }
 const scroll=panel.querySelector('#shortlist')?.scrollTop||0
 panel.innerHTML=`<div class="q-grid">${sidebar()}<div class="q-main">${!multi&&meta.quickIndex&&!meta.quickIndex.ready?`<div class="q-setup">${L('此库还没有完整的快捷索引，直接查询需要逐手扫描。','Build the quick index to avoid scanning the original histories.')} <button data-act="library">${L('牌库管理 → 补建快捷索引','Libraries → Build quick index')}</button></div>`:''}<div class="q-bar"><b>${multi?L('2–9 人桌 · 翻后单挑','2–9 players · Heads-up postflop'):L('六人桌 · 翻后单挑','6-handed · Heads-up postflop')}</b><span class="grow"></span>${btn('undo','',L('撤销','Undo'),'',!undo)}${btn('reset','',L('重置','Reset'))}${btn('save','',L('保存组合','Save filters'))}${meta.hands>1000000?btn('run','',L('查询','Run query'),'primary'):''}</div>${tags()}${expanded?filters():''}<section class="q-results" aria-live="polite"></section></div></div>`
 panel.querySelector('#shortlist').scrollTop=scroll
 translate(panel);update()
}
function modal(title,html,ok='',submit=null){
 dlg.innerHTML=`<form><h2>${title}</h2>${html}<div class="row"><div class="grow"></div>${btn('close','',ok?'取消':'知道了','outline')}${ok?`<button class="primary" type="submit">${ok}</button>`:''}</div></form>`
 dlg.querySelector('form').onsubmit=e=>{e.preventDefault();if(submit&&submit(new FormData(e.target))===false)return;dlg.close();draw()}
 translate(dlg);dlg.showModal()
}
function save(){
 const name=[s.me.join('/')||'全位置',s.opp.length?'vs '+s.opp.join('/'):'','·',s.action?(spotName()+' → '+s.action):spotName()].filter(Boolean).join(' ')
 modal('保存为常用筛选',`<p>保存位置、筹码、场景和动作。切换组合时保留页面当前的时间范围。</p><div class="row"><input name="name" maxlength="38" autofocus required value="${esc(en(name))}"></div>`,'保存',form=>{
  const t=form.get('name').trim()
  if(!t)return false
  fav.unshift([t,structuredClone(s)]);search='';groupIndex=5;if(persist())toast('已保存到左侧「常用筛选」')
 })
}
function depthEdit(){
 const [l,h]=s.depth[0]||[80,120]
 modal('自定义筹码深度',`<p>${s.effective?'取我方与关键对手开局筹码的较小值。':'按我方开局筹码筛选。'}区间包含下限，不含上限。留空上限表示不封顶。</p><div class="row"><label>下限 BB<input name="lo" type="number" required min="0" max="100000" step="0.1" value="${l}"></label><label>上限 BB<input name="hi" type="number" min="0" max="100000" step="0.1" value="${h??''}"></label></div><p class="bad" id="warn"></p>`,'应用区间',f=>{
  const a=+f.get('lo'),b=f.get('hi')===''?null:+f.get('hi')
  if(b!==null&&a>=b){dlg.querySelector('#warn').textContent=en('上限需要大于下限');return false}
  undo=structuredClone(s);s.depth=[[a,b]]
 })
}
function sizeEdit(){
 const unit=sizeMode(s.spot),u=unit==='pct'?'%':' BB',old=s.size
 const single=old&&old.lo===old.hi
 const lo=old?.lo??({pct:25,open:2,three:7,four:18})[unit],hi=old?(old.hi??''):({pct:40,open:3,three:11,four:25})[unit]
 const input=(k,n)=>`<input type="number" name="${k}" min="0" max="100000" step="0.01" value="${n}" placeholder="不限">`
 modal(unit==='pct'?'自定义面对下注':'自定义面对加注',`<p>${unit==='pct'?'按对手下注额占下注前底池的百分比筛选。':'按对手加注到的总额筛选，单位为 BB。'} 支持两位小数。</p>
 <div class="row"><div class="seg">${btn('rangeMode','range','区间',single?'':'active')}${btn('rangeMode','exact','精确值',single?'active':'')}</div></div>
 <div class="row"><label><span id="lowTitle">下限</span>${u}${input('lo',lo)}</label><label id="highBox">上限${u}${input('hi',hi)}</label></div>
 <p class="note" id="rangeHint"></p><p class="bad" id="warn"></p>`,'应用筛选',f=>{
  const exact=dlg.dataset.rangeMode==='exact',l=f.get('lo'),h=f.get('hi')
  const a=l===''?0:+l,b=exact?a:h===''?null:+h
  if(exact&&(!a||l==='')||!exact&&l===''&&h===''||b!==null&&(b<a||b<=0)){
   dlg.querySelector('#warn').textContent=en(exact?'请输入大于零的尺度。':'请填写至少一端，上限需大于零且不能小于下限。')
   return false
  }
  undo=structuredClone(s);s.size={unit,lo:a,hi:b,inclusive:true};if(/^any/.test(s.spot)&&['Check','Bet'].includes(s.action))s.action=''
 })
 setRangeMode(single?'exact':'range')
}
function setRangeMode(v){
 dlg.dataset.rangeMode=v
 const exact=v==='exact'
 dlg.querySelectorAll('[data-k=rangeMode]').forEach(b=>b.classList.toggle('active',b.dataset.v===v))
 dlg.querySelector('#lowTitle').textContent=en(exact?'精确值':'下限')
 dlg.querySelector('#highBox').hidden=exact
 dlg.querySelector('[name=hi]').disabled=exact
 dlg.querySelector('#rangeHint').textContent=en(exact?'只匹配填写的数值。比如 33% 和 33.33% 分开计算。':'自定义区间包含两端。可留空一端，例如只填下限 125。')
 dlg.querySelector('#warn').textContent=''
 dlg.querySelector('[name=lo]').focus()
}
function scene(k,a){
 const old=sizeMode(s.spot)
 s.spot=k;s.action=a||''
 if(noOpp(k)){
  if(s.opp.length||s.relative!=='不限'||s.effective)toast('此时还没有对手，已解除对手相关条件。可撤销。')
  s.opp=[];s.relative='不限';if(s.effective)s.depth=[]
  s.effective=false
 }
 if(!sizeMode(k)||old!==sizeMode(k))s.size=null
 if(!s.stage)s.pot='不限'
 if(['opp','ip'].includes(tab)&&noOpp(k))tab='me'
}
function toggle(list,v){return v===''?[]:list.includes(v)?list.filter(x=>x!==v):[...list,v].sort((a,b)=>seats.indexOf(a)-seats.indexOf(b))}
function action(k,v,index){
 switch(k){
 case 'close':return dlg.close()
 case 'save':return save()
 case 'custom':return depthEdit()
 case 'customSize':return sizeEdit()
 case 'rangeMode':return setRangeMode(v)
 case 'group':groupIndex=+v;search='';return draw()
 case 'help':return modal(L('快捷筛选口径','Quick filter definitions'),`<p><b>${spotName()}</b>　${current()[3]}</p><p>${formatHint}</p><p>${L('相对位置按翻后行动顺序判断。有效筹码取双方开局筹码较小值。筹码和预设区间含下限，不含上限。自定义下注区间包含两端。','IP acts later postflop. Effective stack uses the smaller starting stack. Stack and preset bands exclude the upper bound. Custom bet ranges include both bounds.')}</p><p>${L('同一行取并集，行间取交集。频率为所选动作命中数除以场景机会数。筛选加注时，扣除只能弃牌或跟注的机会。行动分布覆盖全部机会。赢率按已知净结果的命中计算，决策收益为净盈利加行动前已投入。','Selections within a row are alternatives. Rows combine. Frequency is hits divided by opportunities. Raise filters exclude forced call or fold decisions. Action mix covers all opportunities. Rates use known hits. Action profit adds back chips already invested.')}</p>`)
 case 'delete':fav.splice(+v,1);persist();return draw()
 case 'undo':if(undo){s=undo;undo=null}return draw()
 case 'expand':expanded=!expanded;return draw()
 case 'sceneEdit':expanded=true;return draw()
 case 'tab':tab=v;return draw()
 }
 undo=structuredClone(s)
 switch(k){
 case 'reset':s={...clean(),spot:'all'};expanded=true;break
 case 'all':scene(allKey(s.stage),'');break
 case 'preset':s=structuredClone(library[+v].q);expanded=true;break
 case 'stack':s.effective=v==='eff';break
 case 'fav':s={...clean(),...structuredClone(fav[+v][1])};expanded=true;break
 case 'swap':{const x=s.me;s.me=s.opp;s.opp=x;s.relative='不限';break}
 case 'clearpos':s.me=[];s.opp=[];break
 case 'me':case 'opp':s[k]=toggle(s[k],v);break
 case 'depth':{
  s.depth=s.depth.filter(isStandard)
  const found=s.depth.some(x=>String(x)===String(depths[v]))
  s.depth=v===''?[]:found?s.depth.filter(x=>String(x)!==String(depths[v])):[...s.depth,depths[v]].sort((a,b)=>a[0]-b[0]);break
 }
 case 'stage':if(s.stage!==+v){s.stage=+v;scene(allKey(+v),'')}break
 case 'spot':{const [_,spot,act]=shortcuts(s.stage)[v];scene(spot,act);break}
 case 'liveBlind':case 'action':case 'pot':case 'relative':s[k]=v;break
 case 'size':s.size=v===''?null:presetSize(sizeMode(s.spot),+v);if(s.size&&/^any/.test(s.spot)&&['Check','Bet'].includes(s.action))s.action='';break
 case 'remove':
  if(v==='spot'){
   const spot=allKey(s.stage)
   scene(spot,scenes[spot][2].includes(s.action)?s.action:'')
  }else if(Array.isArray(s[v]))s[v]=s[v].filter((_,i)=>i!==Number(index))
  else s[v]=clean()[v]
  break
 case 'narrow':if(tab==='ip'){s.relative=v;break}if(tab==='depth'){const [l,h]=depths[v];s.depth=s.depth.length?s.depth.filter(d=>d[0]<(h??Infinity)&&(d[1]??Infinity)>l).map(d=>[Math.max(l,d[0]),Math.min(h??Infinity,d[1]??Infinity)===Infinity?null:Math.min(h??Infinity,d[1]??Infinity)]):[[l,h]]}else s[tab]=[v];break
 }
 draw()
}
panel.addEventListener('input',e=>{
 if(e.target.id!=='search')return
 search=e.target.value
 const list=panel.querySelector('#shortlist')
 list.innerHTML=favoriteList()
 translate(list)
 panel.querySelectorAll('[data-k=group]').forEach(b=>b.classList.toggle('active',!search&&groupIndex===+b.dataset.v))
})
root.oncontextmenu=e=>{
 const b=e.target.closest('[data-quick-clear]')
 if(!b||b.disabled)return
 e.preventDefault()
 action('remove',b.dataset.quickClear,b.dataset.index)
}
root.onclick=e=>{
 const b=e.target.closest('[data-k]')
 if(!b||b.disabled)return
 const {k,v}=b.dataset
 if(k==='hand'){
  const x=data.hands[+v]
  return openHand(x.id,x.pid,x.decision)
 }
 if(k==='more'){page+=Number(v);draw();if(!data&&!pending&&!timer)run();return}
 if(k==='run'){if(meta.hands&&!pending)run();return}
 if(k==='cancel'){cancel();update();return}
 action(k,v,b.dataset.index)
}
panel.onchange=e=>{if(e.target.dataset.choice==='stack')action('stack',e.target.value)}
dlg.onkeydown=e=>e.stopPropagation()
draw()
}
