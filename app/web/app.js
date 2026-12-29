import {tr,brand,english,libraryLabel,macOS,macHome,local as L,locale,languages,numberLocale} from './i18n.js'
import {renderAnalysis} from './quick.js'
import {updateButton,showUpdates,startUpdates} from './updates.js'
import {resumeGuide,showGuide} from './guide.js'
import {themeOptions,installThemes} from './themes.js'
import {showModes} from './modes.js'
import {renderMTT} from './mtt.js'
import {showResults,resultsAction,openHand,curveTools} from './results.js'
import {players,pick,playerAction} from './players.js'
import {library,taskAction,watch} from './library.js'

export const $=(q,r=document)=>r.querySelector(q)
export const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
export const fmt=(x,d=0)=>x==null||!Number.isFinite(+x)?'—':Number(x).toLocaleString(numberLocale,{minimumFractionDigits:d,maximumFractionDigits:d})
export const money=x=>x==null?'—':(x>0?'+':'')+fmt(x,2)
export const pct=x=>x==null?'—':fmt(x,2)+'%'
export const tone=x=>x>0?'won':x<0?'lost':''
export const btn=(a,t,v='',cls='btn',attr='')=>`<button type="button" data-act="${a}" data-v="${esc(v)}" class="${cls}" ${attr}>${t}</button>`
export const ib=(a,i,t,v='',cls='')=>btn(a,icon(i),v,'ib '+cls,`title="${esc(t)}" aria-label="${esc(t)}"`)
export const options=(pairs,val)=>pairs.map(([k,t])=>`<option value="${esc(k)}" ${String(k)===String(val)?'selected':''}>${esc(t)}</option>`).join('')
export const dates=(a,b)=>`<div class="row dates"><label>${tr("开始日期")}<input name="start" type="date" value="${esc(a)}"></label><label>${tr("结束日期")}<input name="end" type="date" value="${esc(b)}"></label></div>`
export const note=t=>`<div class="notice">${t}</div>`
export const empty=(t,actions='')=>`<div class="blank">${icon('layers',27)}<p>${t}</p><div class="row">${actions}</div></div>`
export const pager=(a,p,n,size=50)=>`<div class="row pager"><small>${tr("共")} ${fmt(n)} ${tr("项")}</small><span class="spacer"></span>${btn(a,icon('left',15),p-1,'btn',p<=1?'disabled':'')}${p} / ${Math.max(1,Math.ceil(n/size))}${btn(a,icon('right',15),p+1,'btn',p*size>=n?'disabled':'')}</div>`
const nav=[['/overview',tr("盈利概览"),'chart'],['/hands',tr("手牌记录"),'cards'],['/players',tr("玩家与分组"),'layers'],['/research/lines',tr("线路分析"),'flow'],['/popup',tr("玩家统计 Popup"),'layout'],['/positions',tr("位置表现"),'bars']]
const mttNav=[['/mtt',L('赛事概览','Tournaments'),'trophy'],['/mtt-hud','MTT HUD','layout']]
const pageName=x=>[...nav,...mttNav].find(([k])=>k===x)?.[1]||''
const pots={'':tr("不限"),unraised:tr("未加注"),limped:tr("跛入"),single_raised:tr("单次加注"),three_bet:'3-Bet',four_bet_plus:tr("4-Bet 及以上"),straddled:tr("抓盲")}
const cashDefaults={currency:'',straddle:null}
const cashCurrencies=['CNY','USD','EUR','GBP','$']
const tournamentDefaults={tournament:'',level:null,mttSB:null,mttAnte:null}
const filterDefaults=()=>S.meta.mtt?{...gameDefaults,...tournamentDefaults}:S.meta.multi?{...gameDefaults,...cashDefaults}:gameDefaults
const gameDefaults={bb:null,minStack:null,maxStack:null,dealtMin:null,dealtMax:null,potType:''}
const positions=['UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB']
const positionName=p=>p==='未知'?tr('未知'):p
export const blankScope=()=>({...gameDefaults,subject:null,opponent:null,relation:'table',start:'',end:'',positions:[],showdown:null,lo:null,hi:null,unit:'BB',mode:'label',source:''})
const route=()=>pageName(location.hash.slice(1))?location.hash.slice(1):pageName(location.pathname)?location.pathname:'/overview'
export const S={page:route(),scope:blankScope(),meta:{},names:{},recent:[],saved:[],scroll:{},fold:innerWidth<1100,visible:['net','ev','showdown','nonshowdown'],back:'/overview',handPage:1,handSort:'date',desc:true}
const read=(k,d)=>{try{return JSON.parse(localStorage.getItem('euboulia.'+k)??localStorage.getItem('community.'+k))??d}catch{return d}}
const write=(k,x)=>{try{localStorage.setItem('euboulia.'+k,JSON.stringify(x))}catch{}}
const key=()=>S.meta.library+'.'+S.meta.generation
export function persist(){
 const {scope,names,recent,saved,visible}=S
 write(key(),{scope,names,recent,saved,visible})
 write('page',S.page)
}
let toastTimer,seq=0,controller,dialogStack=[],session=crypto.randomUUID(),scopeVersion=0
export function toast(text){
 const t=$('#toast');t.hidden=false;t.textContent=text
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,4200)
}
export async function api(op,body={},signal){
 const generation=S.meta.generation
 const requestId=session.slice(0,8)+"-"+(++seq)
 const cancel=()=>fetch("/api/cancel",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({requestId})}).catch(()=>{})
 signal?.addEventListener("abort",cancel,{once:true})
 try{
 const headers={'Content-Type':'application/json'}
 const r=await fetch('/api/'+op,{method:'POST',headers,cache:'no-store',signal,keepalive:op==='guide-seen'||op==='theme',body:JSON.stringify({...body,...(body.scope?{scope:{...body.scope,generation}}:{}),generation,session,scopeVersion,requestId})})
 const data=await r.json().catch(()=>({error:tr("本地服务响应格式异常")}))
 if(signal?.aborted||generation!==S.meta.generation)throw new DOMException(tr("已取消"),'AbortError')
 if(!r.ok&&[401,403,409].includes(r.status)&&op!=='meta'&&['overview','positions','players','player-names','hands','hand','bookmarks','quick','chart-fees','basic-stats','lines','mtt-stats'].includes(op)){
 controller?.abort();close(true);S.names={};S.saved=[];S.recent=[];S.meta.generation=null
 $('#root').innerHTML=empty(esc(data.error||tr("牌库已更新，请重新打开。")),btn('reload',tr("重新打开牌库")))
 }
 if(!r.ok||data.error)throw Object.assign(new Error(data.error||tr("查询失败")),{code:data.code})
 return data
 }finally{signal?.removeEventListener('abort',cancel)}
}
export function dialog(title,html,footer='',wide=false){
 // A narrow sidebar must not consume the first click inside the dialog.
 if(innerWidth<=760&&!S.fold){S.fold=true;$('.layout')?.classList.add('folded')}
 const p=document.createElement('div')
 p.className='shade'
 p.innerHTML=`<section class="drawer ${wide?'wide':''}" role="dialog" aria-modal="true" aria-label="${esc(title)}"><header>${dialogStack.length?ib('close','left',tr("返回上一层")):''}<h2>${esc(title)}</h2><span class="spacer"></span>${ib('close','close',tr("关闭"))}</header><div class="drawbody">${html}</div>${footer?`<footer class="row">${footer}</footer>`:''}</section>`
 p.onclick=e=>{if(e.target===p)close()}
 p.prev=document.activeElement
 if(dialogStack.length)dialogStack.at(-1).hidden=true
 dialogStack.push(p);$('#overlay').append(p);$('#root').inert=true
 ;($('[autofocus]',p)||$('button',p))?.focus()
 return p
}
export function close(all=false){
 do{const p=dialogStack.pop();if(!p)break;p.onDismiss?.();p.remove()
 if(dialogStack.length)dialogStack.at(-1).hidden=false
 else $('#root').inert=false
 p.prev?.focus({preventScroll:true})}while(all)
}
export const top=()=>dialogStack.at(-1)
export const group=id=>S.meta.groups?.find(g=>String(g.id)===String(id))
export function defaultHero(){
 const player=S.meta.heroPlayer
 if(!player)return S.meta.hasHero?{hero:true}:null
 S.names[player.id]=player.name+' · '+player.source
 return {ids:[player.id]}
}
export function label(x){
 if(!x)return tr("全池")
 if(x.hero)return 'Hero'
 if(x.group!=null){const g=group(x.group);return g?g.name+' v'+g.version+' · '+g.id.slice(0,6):tr("失效名单")}
 return x.ids.length===1?(S.names[x.ids[0]]||x.ids[0]):fmt(x.ids.length)+` ${tr("位玩家")}`
}
export const who=(s=S.scope)=>label(s.subject)+(s.opponent?' → '+label(s.opponent)+(s.relation==='vpip'?` ${tr("· 共同入池")}`:` ${tr("· 同桌")}`):'')
export const period=(s=S.scope)=>s.start||s.end?(s.start||tr("最早"))+' – '+(s.end||tr("最近")):tr("全部时间")
let previousScope
export function normalizeScope(raw){
 const defaults={...blankScope(),...filterDefaults()}
 if(!raw||typeof raw!=='object'||Array.isArray(raw)||Object.keys(raw).some(k=>!Object.hasOwn(defaults,k)))throw Error(tr("筛选字段不受支持"))
 const s={...defaults,...raw}
 if(!['label','verified'].includes(s.mode)||!['table','vpip'].includes(s.relation)||!['BB','USD'].includes(s.unit)||typeof s.source!=='string'||![null,true,false].includes(s.showdown))throw Error(tr("身份、对手关系、单位、来源或摊牌条件无效"))
 if(!Array.isArray(s.positions)||s.positions.some(k=>!(S.meta.positions||positions).includes(k)&&k!=='未知'))throw Error(tr("位置列表无效"))
 for(const x of [s.subject,s.opponent]){
  if(x===null)continue
  if(x===s.subject&&x.hero===true&&Object.keys(x).length===1&&s.mode==='label')continue
  if(typeof x!=='object'||Array.isArray(x)||Object.keys(x).length!==1||!(typeof x.group==='string'&&x.group.length||Array.isArray(x.ids)&&x.ids.every(id=>typeof id==='string'&&id.length)))throw Error(tr("玩家应为玩家标识列表或分组版本"))
 }
 for(const date of [s.start,s.end])if(typeof date!=='string'||date&&(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!Number.isFinite(Date.parse(date))||new Date(date).toISOString().slice(0,10)!==date))throw Error(tr("日期格式应为 YYYY-MM-DD"))
 if(s.start&&s.end&&s.start>s.end)throw Error(tr("结束日期不能早于开始日期"))
 for(const n of [s.lo,s.hi])if(n!==null&&(!Number.isSafeInteger(n)||n<1))throw Error(tr("手牌序号应为正整数"))
 if((s.lo===null)!==(s.hi===null)||s.lo!==null&&s.lo>s.hi)throw Error(tr("请提供完整且有序的手牌区间"))
 if(s.bb!==null&&(!Number.isFinite(s.bb)||s.bb<=0))throw Error(L('大盲金额必须大于零。','Big blind must be positive.'))
 if(S.meta.mtt&&(!/^[0-9]{0,30}$/.test(s.tournament)||typeof s.tournament!=='string'||[s.mttSB,s.mttAnte].some(n=>n!=null&&(!Number.isSafeInteger(n)||n<0||n>=1e12))||s.level!=null&&(!Number.isSafeInteger(s.level)||s.level<1||s.level>99999)))throw Error(L('请检查赛事编号和盲注级别。','Check tournament ID and level.'))
 if(S.meta.multi&&!S.meta.mtt&&(s.currency!==''&&!cashCurrencies.includes(s.currency)||s.straddle!=null&&(!Number.isFinite(s.straddle)||s.straddle<0)))throw Error(L('请检查币种和抓盲金额。','Check the currency and straddle amount.'))
 for(const n of [s.minStack,s.maxStack])if(n!==null&&(!Number.isFinite(n)||n<0))throw Error(tr("目标玩家开局筹码应为非负数"))
 for(const n of [s.dealtMin,s.dealtMax])if(n!==null&&(!Number.isInteger(n)||n<2||n>9))throw Error(tr("发牌人数应为 2 至 9 的整数"))
 if(s.maxStack!==null&&s.minStack>s.maxStack||s.dealtMax!==null&&s.dealtMin>s.dealtMax)throw Error(tr("筹码或人数的下限不能大于上限"))
 if(typeof s.potType!=='string'||!Object.hasOwn(pots,s.potType))throw Error(tr("不支持该底池类型"))
 return s
}
function gameTags(s){
 const range=(a,b)=>a==null&&b==null?'':a==null?'≤ '+b:b==null?'≥ '+a:a===b?String(a):a+'–'+b
 const chips=range(s.minStack,s.maxStack),seats=range(s.dealtMin,s.dealtMax)
 return {tournament:s.tournament?'MTT #'+s.tournament:'',level:s.level?'Lv. '+s.level:'',mttSB:s.mttSB!=null?'SB '+s.mttSB:'',mttAnte:s.mttAnte!=null?L('前注','Ante')+' '+s.mttAnte:'',currency:s.currency||'',bb:s.bb!=null?(S.meta.multi?'BB ':tr("大盲 $"))+s.bb:'',straddle:s.straddle!=null?(s.straddle===0?(L('无抓盲','No straddle')):'ST '+s.straddle):'',stack:chips?tr("开局")+' '+chips+' BB':'',dealt:seats?tr("发牌")+' '+seats+' '+tr("人"):'',potType:s.potType?tr("翻前底池")+' '+pots[s.potType]:''}
}
const gameText=s=>Object.values(gameTags(s)).filter(Boolean).join(' · ')
window.sandGameSummary=gameText
function gameFields(s){
 const field=(name,title,attrs)=>`<label>${title}<input name="${name}" type="number" ${attrs} placeholder="${tr("不限")}" value="${esc(s[name])}"></label>`
 const seats='min="2" max="9" step="1"',chips='min="0" step="any"'
 return `<details id="game-conditions"><summary>${tr("牌局条件")}${gameText(s)?` ${tr("· 已筛选")}`:''}</summary><div class="fields">
 ${S.meta.mtt?`<div class="row"><label>${L('赛事编号','Tournament ID')}<input name="tournament" inputmode="numeric" pattern="[0-9]{1,30}" maxlength="30" placeholder="${tr('不限')}" value="${esc(s.tournament||'')}"></label>${field('level',L('盲注级别','Level'),'min="1" max="99999" step="1"')}</div><div class="row">${field('mttSB','SB','min="0" step="1"')}${field('bb',L('大盲（筹码）','Big blind (chips)'),'min="1" step="1"')}${field('mttAnte',L('前注','Ante'),'min="0" step="1"')}</div>`:S.meta.multi?`<div class="row"><label>${L('币种','Currency')}<select name="currency">${options([['',tr('不限')],...cashCurrencies.map(x=>[x,x==='$'?(L('$ · 未声明币种','$ · Unspecified')):x])],s.currency||'')}</select></label>
 ${field('bb',L('大盲金额','Big blind'),chips)}${field('straddle',L('抓盲金额 · 0 表示无抓盲','Straddle · 0 for none'),chips)}</div>`:field('bb',tr("每手大盲（美元）"),chips)}
 <div class="row">${field('minStack',tr("开局筹码下限（BB）"),chips)}${field('maxStack',tr("开局筹码上限（BB）"),chips)}</div>
 <div class="row">${field('dealtMin',tr("最少发牌人数"),seats)}${field('dealtMax',tr("最多发牌人数"),seats)}</div>
 <label>${tr("翻前底池类型")}<select name="potType">${options(Object.entries(pots).filter(([k])=>!S.meta.mtt||k!=='straddled'),s.potType)}</select></label>
 <small>${tr("筹码取目标玩家开局值，人数按实际获发牌的座位计算。上下限均包含端点。底池按翻前结束时分类。")}</small>${btn('game-clear',tr("清空牌局条件"),'','quiet')}</div></details>`
}
const showdownText=s=>s.showdown===true?tr('摊牌'):s.showdown===false?tr('未摊牌'):''
const selectionText=s=>s.lo?tr('区间')+' '+fmt(s.lo)+' – '+fmt(s.hi)+' '+tr('手'):''
export const detail=(s=S.scope)=>[gameText(s),s.positions.map(positionName).join(' / '),showdownText(s),s.source,selectionText(s)].filter(Boolean).join(' · ')
const clearHint=L('右键移除此条件','Right-click to remove this filter')
function scopeTags(s){
 const tag=(key,text,value='')=>!text?'':`<span class="scope-tag" data-scope-key="${key}" data-scope-value="${esc(value)}">
  ${btn('filter',esc(text),'','scope-edit',`title="${esc(text+' · '+clearHint)}"`)}
  ${key==='range'?btn('unzoom',tr('退出选区'),'','quiet'):ib('clear-scope','close',tr('移除')+' '+text,'','scope-remove')}</span>`
 const items=s.positions.map(p=>tag('positions',tr('位置')+' '+positionName(p),p)).join('')+
  tag('showdown',showdownText(s))+Object.entries(gameTags(s)).map(([k,t])=>tag(k,t)).join('')+
  tag('source',s.source?tr('来源')+' '+s.source:'')+tag('range',selectionText(s))
 if(!items)return ''
 return `<div class="tags"><b>${L('全局筛选','Global filters')}</b>${items}
  ${s.lo?`<small>${L('更改筛选会退出曲线选区。','Changing filters clears the chart selection.')}</small>`:''}</div>`
}
function clearScope({scopeKey:key,scopeValue:value}){
 switch(key){
 case 'positions':return apply({positions:S.scope.positions.filter(p=>p!==value)})
 case 'subject':return apply({subject:null,opponent:null,mode:'label'})
 case 'dates':return apply({start:'',end:''})
 case 'stack':return apply({minStack:null,maxStack:null})
 case 'dealt':return apply({dealtMin:null,dealtMax:null})
 case 'range':return apply({lo:null,hi:null})
 case 'tournament':case 'level':case 'mttSB':case 'mttAnte':return apply({[key]:tournamentDefaults[key]})
 case 'currency':case 'straddle':return apply({[key]:cashDefaults[key]})
 case 'showdown':case 'bb':case 'source':case 'potType':return apply({[key]:blankScope()[key]})
 }
}
export function apply(change,page=S.page,retain=false,preset){
 const s=normalizeScope(retain?change:{...S.scope,lo:null,hi:null,...change})
 if(s.start&&s.end&&s.start>s.end)return toast(tr("结束日期不能早于开始日期"))
 if(!s.opponent)s.relation='table'
 if(s.opponent&&!s.subject)return toast(tr("请先指定我方玩家或分组"))
 if(JSON.stringify(s)!==JSON.stringify(S.scope))previousScope=S.scope
 if(s.mode!==S.scope.mode){S.recent=[]}
 S.scope=s;scopeVersion++;S.handPage=1;S.scroll={};S.selectedHand=null
 if(s.subject&&!s.subject.hero)S.recent=[s.subject,...S.recent.filter(x=>JSON.stringify(x)!==JSON.stringify(s.subject))].slice(0,4)
 go(page,preset)
}
export function go(page,preset){
 if(!S.meta.mtt&&mttNav.some(([p])=>p===page))page='/overview'
 if(!pageName(page))return
 if(innerWidth<=760)S.fold=true
 close(true)
 if(S.page!==page){
 S.scroll[S.page]=$('#content')?.scrollTop||0;S.back=S.page;S.page=page
 if(location.hash!=='#'+page)history.pushState(null,'','#'+page)
 }
 S.preset=preset;render()
}
function rail(){
 const settingsButton=btn('settings',icon('settings')+'<span>'+tr("设置")+'</span>','','import-nav settings-nav',`title="${tr("设置")}" aria-label="${tr("设置")}"`)
 const link=([p,t,i])=>btn('go',icon(i,19)+`<span>${t}</span>`,p,p===S.page?'chosen':'',`title="${t}" aria-label="${t}"${p===S.page?' aria-current="page"':''}`)
 return `<aside class="rail"><div class="brand-row"><span class="brand" title="${esc(S.meta.version)}">${emblem()}<b>Euboulia${locale==='zh-TW'?'<small>良謀</small>':english?'':'<small>良谋</small>'}</b></span>${ib('rail','window',tr("收起侧栏"))}</div>${ib('rail','window',tr("展开侧栏"),'','rail-toggle')}
 ${btn('modes',icon('layers',15)+`<span>${S.meta.mtt?'CASH ⇄ <strong>MTT</strong>':'<strong>CASH</strong> ⇄ MTT'}</span>`,'','import-nav mode-back',`title="${L('选择游戏模式','Choose a game mode')}" aria-label="CASH / MTT"`)}
 <nav class="main-nav">${(S.meta.mtt?[...mttNav,...nav]:nav).map(link).join('')}</nav>
 <div class="rail-presets"><div class="save-head"><small>${tr("常用筛选")}</small>${ib('save','plus',tr("保存当前筛选"))}</div>${S.saved.slice(0,3).map((x,i)=>`<div class="bookmark">${btn('saved',icon('bookmark',16)+`<span>${esc(x.name)}</span>`,i,'')}${ib('remove','close',tr("移除"),i)}</div>`).join('')||btn('save',tr("＋ 保存当前范围"),'','quiet')}${S.saved.length>3?btn('more',tr("查看全部"),'','quiet'):''}</div>
 <div class="rail-bottom">${updateButton()}${macOS?`<div class="mac-settings">${settingsButton}${ib('mac-quit','power',tr('退出 Euboulia'))}</div>`:settingsButton}
 ${btn('guide',icon('guide')+'<span>'+tr("使用教程")+'</span>','','import-nav guide-nav',`title="${tr("使用教程")}" aria-label="${tr("使用教程")}"`)}
 ${btn('library',icon('import')+`<span id="job-label">${tr("牌库管理与导入")}</span>`,'','import-nav',`title="${tr("切换、新建、删除牌库或导入手牌")}"`)}
 ${btn('info',`<span class="avatar">${icon('spade')}</span><span class="stack"><b>${tr("本地工作区")}</b><small>${esc(libraryLabel(S.meta.name)||tr("尚未开库"))}</small></span>${icon('chevs',15)}`,'','profile',`title="${tr("牌库信息")}"`)}</div></aside>`
}
function shell(){
 const s=S.scope
 const hasPlayer=s.subject||s.opponent||s.mode!=='label'
 const playerHint=tr('玩家 · Ctrl K').replace('Ctrl',macOS?'⌘':'Ctrl')+(hasPlayer?(L(' · 右键返回全池',' · Right-click to return to the pool')):'')
 $('#root').innerHTML=`<div class="sand layout ${S.fold?'folded':''}">${rail()}<main>
 <div class="topbar"><div class="crumb">${ib('rail','menu',tr("导航"),'','on-small')}<strong>${pageName(S.page)}</strong>${icon('right',14)}${btn('library',`<span>${esc(libraryLabel(S.meta.name)||tr("未开库"))}</span>`+icon('down',13),'','data-button')}</div>
 <div class="tools">
 ${btn('pick',`<span>${esc(who())}</span>`+icon('down',13),'','data-button subject',`title="${esc(playerHint)}" ${hasPlayer?'data-scope-key="subject"':''}`)}
 ${hasPlayer?ib('player-pool','close',tr("返回全池，清除玩家与对手"),'','pool-x'):''}
 ${btn('filter',icon('date',16)+`<span>${esc(period())}</span>`,'','data-button calendar',s.start||s.end?`data-scope-key="dates" title="${clearHint}"`:'')}
 ${btn('filter',icon('sliders',16)+`<span>${tr("筛选")}</span>`,'', 'btn filter-btn '+(detail()?'lit':''))}${ib('more','more',tr("更多操作"))}</div></div>
 ${scopeTags(s)}
 <div id="content" class="${S.page==='/overview'?'sand-content':'workspace'}"></div></main></div>`
 document.title=pageName(S.page)+' · '+(S.meta.version||'Euboulia').replace('Euboulia',brand)
 watch()
}
export async function render(){
 controller?.abort();controller=new AbortController()
 const signal=controller.signal
 persist();shell()
 const root=$('#content')
 const req=(op,body)=>api(op,body,signal)
 root.innerHTML=empty(tr("正在读取本地数据…"),btn('cancel',tr("取消查询")))
 const ctx={root,scope:S.scope,meta:S.meta,api:req,openHand,apiCancelable:api,go,apply,toast,esc,signal,preset:S.preset}
 S.preset=undefined
 try{

 if(S.page==='/research/lines')await renderAnalysis(ctx)
 else if(!S.meta.hands)root.innerHTML=`<section class="start-screen"><span class="edition">${brand}</span><h1>${tr("导入第一批手牌")}</h1><p>${S.meta.mtt?L('请选择 GG 锦标赛牌谱（TXT、ZIP 或文件夹）。','Choose GG tournament histories in TXT files, ZIPs or a folder.'):S.meta.multi?(L('选择 WPK、PMS 或 PokerStars 现金桌牌谱，支持文件夹和 ZIP。','Choose a WPK, PMS or PokerStars cash history. You can also import a folder or ZIP.')):(L('当前牌库支持 GG 现金桌。在牌库管理中可另建 WPK / PokerStars 库。','Import GG cash hands here. Create a separate WPK / PokerStars library for other rooms.'))}</p>${btn('library',tr("打开牌库管理与导入"),'','btn solid')}<small>${S.meta.mtt?'GG MTT · NLHE · TXT / ZIP':S.meta.multi?'WPK · PKNG / PMS · PokerStars · TXT / ZIP':tr("支持 TXT、含 raw 列的 CSV 和 ZIP，也可批量导入文件夹中的多个 ZIP")}</small></section>`
 else if(S.meta.mtt&&mttNav.some(([p])=>p===S.page)){
  root.innerHTML=curveTools(S.scope)+'<div class="mtt-mount"></div>'
  await renderMTT({...ctx,root:root.querySelector('.mtt-mount')},S.page==='/mtt'?'overview':'hud')
 }
 else if(S.page==='/players')await players(ctx)
 else await showResults(ctx)
 if(!signal.aborted)root.scrollTop=S.scroll[S.page]||0
 }catch(e){if(!signal.aborted)root.innerHTML=empty(esc(e.message),btn('retry',tr("重试"))+btn('filter',tr("调整条件"))+btn('reset',tr("重置范围")))}
}
function filters(){
 const s=S.scope
 dialog(tr("筛选结果"),`<form id="filters" class="fields">${dates(s.start,s.end)}
 <label>${tr("位置")}</label><div class="row">${[...new Set([...(S.meta.positions||positions),...s.positions])].map(p=>`<label class="choice" title="${L('右键可取消已选位置','Right-click a selected position to deselect it')}"><input type="checkbox" name="position" value="${esc(p)}" ${s.positions.includes(p)?'checked':''}>${esc(positionName(p))}</label>`).join('')}</div>
 <label>${tr("摊牌状态")}<select name="show">${options([['null',tr("全部")],['true',tr("摊牌")],['false',tr("未摊牌")]],s.showdown)}</select></label>
 <label>${tr("计价单位")}<select name="unit">${options(S.meta.multi?[['BB',S.meta.mtt?'BB · MTT':'BB · WPK / PokerStars']]:[['BB',tr("BB · 按当手大盲折算")],['USD',tr("USD · 美元")]],s.unit)}</select></label>
 <label>${tr("来源")}<select name="source">${options([['',tr("全部来源")],...(S.meta.sources||[]).map(x=>[x,x])],s.source)}</select></label>
 ${gameFields(s)}
 ${previousScope?btn('undo-scope',tr("撤销上一次范围变更")):''}
 ${s.lo?note(tr("修改筛选后会重新计算全时段内的手牌顺序，并退出当前选区。")):''}</form>`,btn('reset',tr("重置全部"))+'<span class="spacer"></span>'+btn('close',tr("取消"))+btn('apply',tr("应用筛选"),'','btn solid'))
}
function more(){

 dialog(tr("更多"),`<div class="fields">${btn('info',tr("牌库与身份覆盖"))}${btn('library',tr("管理牌库"))}${btn('save',tr("保存当前范围"))}<h3>${tr("常用筛选")}</h3>${S.saved.map((x,i)=>`<div class="row">${btn('saved',esc(x.name),i)}${ib('remove','erase',tr("移除"),i)}</div>`).join('')||`<small>${tr("尚未保存筛选")}</small>`}<p>${tr("按 Ctrl + K 选择玩家。拖动曲线框选区间，方向键浏览，回车查看手牌。").replace('Ctrl',macOS?'⌘':'Ctrl')}</p></div>`)
}
function macTools(){
 return `<p>${tr("本地工作区")} · ${macHome}</p><small>${tr("请先退出 Euboulia，再备份整个文件夹。")}</small>
 <div class="row">${btn('mac-folder',tr('在访达中显示'))}${btn('mac-quit',icon('power',16)+tr('退出 Euboulia'))}</div>`
}
function settings(){
 const language=locale
 const intro=L('εὐβουλία · 好的考虑','εὐβουλία · Good deliberation')
 dialog(tr("设置"),`<div class="fields">
 <div class="settings-brand">${emblem()}<strong>${brand}</strong><small>${intro}</small></div>
 ${themeOptions()}
 ${macOS?macTools():''}
 <label>${tr("界面语言")}<select id="language" autofocus>${options(languages,language)}</select></label>
 <small>${tr("保存后将刷新当前页面，所有牌库共用此设置。")}</small>
 <small>${esc(S.meta.version)}</small></div>`,btn('close',tr("取消"))+btn('save-settings',tr("保存设置"),'','btn solid'))
}
async function action(a,v,b){
 if(a==='updates')return showUpdates()
 if(macOS&&a==='mac-folder')return api('desktop',{action:'folder'})
 if(macOS&&a==='mac-quit'){
  if(!confirm(tr('退出 Euboulia 并断开所有标签页？')))return
  const result=await api('desktop',{action:'quit'})
  if(result.busy)return toast(tr('仍有任务正在运行，请在完成后退出。'))
  if(result.quitting){
   macChannel?.postMessage('quit')
   quitPage()
  }
  return
 }
 if(a==='clear-scope')return clearScope(b.closest('[data-scope-key]').dataset)
 if(a==='player-pool'&&b.classList.contains('pool-x'))return clearScope({scopeKey:'subject'})
 switch(a){
 case 'modes':
  controller?.abort()
  close(true)
  history.replaceState(null,'','/')
  location.reload()
  return
 case 'guide':
  if(innerWidth<=760){S.fold=true;$('.layout').classList.add('folded')}
  return showGuide()
 case 'settings':return settings()
 case 'save-settings':{
  const language=$('#language',top()).value
  if(language===document.documentElement.lang)return close()
  b.disabled=true
  try{await api('language',{language});persist();location.reload()}finally{b.disabled=false}
  return
 }
 case 'go':return go(v)
 case 'close':return close()
 case 'rail':S.fold=!S.fold;$('.layout').classList.toggle('folded',S.fold);write('fold',S.fold);return
 case 'retry':return render()
 case 'cancel':controller.abort();$('#content').innerHTML=empty(tr("查询已取消。"),btn('retry',tr("重新查询")));return
 case 'reset':return apply({...blankScope(),...filterDefaults(),mode:S.scope.mode,unit:S.scope.unit})
 case 'filter':return filters()
 case 'clearOpponent':return apply({opponent:null})
 case 'unzoom':return apply({lo:null,hi:null})
 case 'game-clear':{const form=$('#filters',top());for(const key of Object.keys(filterDefaults()))form.elements[key].value='';return}
 case 'undo-scope':if(previousScope){const s=previousScope;apply(s,S.page,true);previousScope=undefined}return
 case 'apply':{const form=$('#filters',top()),g=$('#game-conditions',form)
 if(g.querySelector('input:invalid'))g.open=true
 if(!form.reportValidity())return
 const f=new FormData(form),game={}
 for(const k of Object.keys(filterDefaults()))game[k]=k==='potType'||k==='currency'||k==='tournament'?f.get(k):f.get(k)===''?null:Number(f.get(k))
 try{normalizeScope(game)}catch(e){g.open=true;throw e}
 return apply({...game,start:f.get('start'),end:f.get('end'),positions:f.getAll('position'),showdown:JSON.parse(f.get('show')),unit:f.get('unit'),source:f.get('source')})}
 case 'more':return more()
 case 'pick':return pick()
 case 'save':return dialog(tr("保存常用筛选"),`<div class="fields"><label>${tr("名称")}<input id="saved-name" autofocus maxlength="50" value="${esc([who(),detail(),period()].filter(Boolean).join(' · '))}"></label><small>${tr("仅保存在本机当前牌库版本中。")}</small></div>`,btn('store',tr("保存"),'','btn solid'))
 case 'store':{const name=$('#saved-name').value.trim();if(!name)return toast(tr("请填写名称"));const names={}
 for(const part of [S.scope.subject,S.scope.opponent])for(const id of part?.ids||[])if(S.names[id])names[id]=S.names[id]
 const value={kind:'sand-scope',scope:S.scope,generation:S.meta.generation,names}
 b.disabled=true;try{const res=await api('bookmark-save',{name,value});S.saved.unshift({name,id:res.id,...value})}finally{b.disabled=false}
 close(true);return render()}
 case 'saved':{
 const saved=S.saved[+v]
 if(saved.generation&&saved.generation!==S.meta.generation)return dialog(tr("筛选来自旧版"),note(tr("已保存版本与当前数据不同。可在新版重新核验对象和名单，按日期重新计算。原手牌序号选区将被清除。")),btn('close',tr("取消"))+btn('reapply',tr("使用新版重算"),v,'btn solid'))
 S.names={...S.names,...saved.names};return apply(saved.scope,S.page,true)}
 case 'reapply':{const saved=S.saved[+v];S.names={...S.names,...saved.names};return apply({...saved.scope,lo:null,hi:null},S.page,true)}
 case 'remove':if(S.saved[+v].id)await api('bookmark-remove',{id:S.saved[+v].id});S.saved.splice(+v,1);close(true);return render()
 default:for(const fn of [resultsAction,playerAction,taskAction])if(await fn(a,v,b)!==false)return
 }
}
document.addEventListener('contextmenu',e=>{
 const choice=e.target.closest('#filters .choice')?.querySelector('input[name="position"]:checked')
 if(choice){e.preventDefault();choice.checked=false;return}
 const node=e.target.closest('[data-scope-key]')
 if(!node)return
 e.preventDefault()
 clearScope(node.dataset)
})
document.addEventListener('click',e=>{
 if(!S.fold&&innerWidth<=760&&!e.target.closest('.rail')){S.fold=true;$('.layout')?.classList.add('folded');return}
 const b=e.target.closest('[data-act]');if(!b||b.disabled)return
 action(b.dataset.act,b.dataset.v,b).catch(e=>{if(e.name!=='AbortError')toast(e.message)})
})
let heldKey
function releaseKey(){heldKey?.classList.remove('key-down');heldKey=null}
window.addEventListener('blur',releaseKey)
document.addEventListener('focusout',releaseKey)
document.addEventListener('keyup',e=>{if(e.key==='Enter'||e.key===' ')releaseKey()})
document.addEventListener('keydown',e=>{
 if(!e.repeat&&(e.key==='Enter'||e.key===' ')&&e.target.matches('button:enabled,[role="button"]')){
  releaseKey();heldKey=e.target;heldKey.classList.add('key-down')
 }
 if(e.key==='Escape'&&!top()&&innerWidth<=760){S.fold=true;$('.layout')?.classList.add('folded')}
 if(e.key==='Tab'&&top()){
 const els=[...top().querySelectorAll('button,input,textarea,select,summary')].filter(x=>!x.disabled&&x.getClientRects().length)
 if(els.length&&document.activeElement===(e.shiftKey?els[0]:els.at(-1))){e.preventDefault();(e.shiftKey?els.at(-1):els[0]).focus()}
 }
 if(e.key==='Escape'&&top()){e.preventDefault();close()}
 else if(!$('#mode-home')&&(e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();pick()}
})
window.addEventListener('popstate',()=>{
 if($('#mode-home')||(!location.hash&&location.pathname==='/'))return location.reload()
 go(route())
})
window.matchMedia('(max-width: 1099px)').addEventListener('change',e=>{S.fold=e.matches||read('fold',false);$('.layout')?.classList.toggle('folded',S.fold)})
async function boot(){
 $('#root').innerHTML='<div class="boot">'+emblem()+`<b>${brand}</b><p>${tr("正在核对本地牌库与身份范围…")}</p></div>`
 try{
 S.meta=await api('meta')
 if(S.meta.recovery){
  const backup=macOS?macTools():`${tr("已暂停本次会话中的读写和导入。请先退出Euboulia，备份整个 local 文件夹。")}<br>${tr("使用原来的工作台，或在另一个文件夹恢复一份完整备份后重新启动。")}`
  $('#root').innerHTML=empty(`<b>${tr('牌库保护模式')}</b><br>${esc(S.meta.recovery)}<br><br>${backup}<br>${tr('workspace.previous.json 只备份牌库清单，不包含任何手牌。')}`)
  return
 }
 if(!location.hash&&location.pathname==='/'&&!sessionStorage.getItem('lib-notice')&&S.meta.job?.state!=='running'){
  showModes($('#root'),S.meta)
  startUpdates()
  return
 }
 S.fold=innerWidth<1100||read('fold',false)
 const previous=read(key(),null)
 if(previous)Object.assign(S,previous,{scope:normalizeScope(previous.scope)})
 if(!S.meta.mtt&&mttNav.some(([p])=>p===S.page))S.page='/overview'
 if(sessionStorage.getItem('curve-default')||!location.hash&&location.pathname==='/')S.page=S.meta.mtt?'/mtt':'/overview'
 if(!previous||S.page==='/overview'&&(!location.hash||sessionStorage.getItem('curve-default'))){
  S.scope={...blankScope(),unit:S.scope.unit,subject:defaultHero()}
 }
 sessionStorage.removeItem('curve-default')
 sessionStorage.removeItem('reset-sample')
 const bookmarks=await api('bookmarks')
 if(bookmarks.rows)S.saved=bookmarks.rows.filter(x=>x.value?.kind==='sand-scope').map(x=>({id:x.id,name:x.name,...x.value}))
 history.replaceState(null,'','#'+S.page)
 startUpdates()
 const opening=render()
 const action=sessionStorage.getItem('lib-notice')
 if(!action&&S.meta.job?.state!=='running')resumeGuide()
 await opening
 if(action){
  sessionStorage.removeItem('lib-notice')
  library()
  const recent=$('#recent-libraries',top())
  if(action==='cash'||action==='mtt'){$('#file-path',top())?.focus();return}
  if(action==='cash-repair'&&S.meta.multi){
   await taskAction('cash-issues',1).catch(e=>toast(e.message))
   return
  }
  if(recent&&action!=='restore'){recent.open=true;recent.scrollIntoView({block:'nearest'})}
  toast(({trash:tr("已移入最近删除，可随时恢复"),restore:tr("已恢复到我的牌库"),purge:tr("本地牌库已永久删除")})[action])
 }
 }catch(e){$('#root').innerHTML=empty(tr("无法连接本地牌库。")+esc(e.message),btn('reload',tr("重新连接")));$('[data-act=reload]').onclick=()=>location.reload()}
}
let macChannel
function quitPage(){
 controller?.abort()
 close(true)
 document.title=brand
 $('#root').innerHTML='<div class="boot">'+emblem()+'<b>'+brand+'</b><p>'+tr('已退出，可关闭本标签页。')+'</p></div>'
}
if(macOS){
 // Keep normal navigation, library switches and browser back/forward cache safe.
 const tabRequest=action=>fetch('/api/desktop',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},
  body:JSON.stringify({action,tab:session})}).catch(()=>{})
 tabRequest('attach')
 window.addEventListener('pageshow',e=>{if(e.persisted)tabRequest('attach')})
 window.addEventListener('pagehide',()=>tabRequest('detach'))
 if('BroadcastChannel' in window){
  macChannel=new BroadcastChannel('euboulia')
  macChannel.onmessage=e=>{if(e.data==='quit')quitPage()}
 }
}
installThemes(api,toast)
boot()
