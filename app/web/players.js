import {tr} from './i18n.js'
import {playerCard} from './player-card.js'
import {S,$,btn,esc,fmt,pct,money,api,dialog,close,toast,apply,pager,go,group,blankScope} from './app.js'
const marked=new Map()
let page=1,q='',order='hands',desc=true,libraryId
const directory=()=>S.meta.mtt?{scope:{...S.scope,subject:null,opponent:null,lo:null,hi:null}}:{}
function reset(){
 const key=S.meta.library+JSON.stringify(directory())
 if(libraryId!==key){marked.clear();libraryId=key;page=1;q=''}
}
function select(ids){
 const names=ids.map(id=>S.names[id]||id)
 if(!names.length)return toast(tr("请先选择玩家"))
 return apply({mode:'label',source:'',subject:{ids},opponent:null},['/popup','/research/lines','/mtt','/mtt-hud'].includes(S.page)?S.page:'/overview')
}
export function pick(){
 reset()
 const p=dialog(tr("选择玩家"),`<div class="fields"><input autofocus id="quick-search" placeholder="${tr("搜索昵称或 ID")}"><div class="row">${btn('player-pool',tr("全体合计"))}${btn('go',tr("玩家与分组"),'/players')}</div>${S.page==='/research/lines'?`<div class="row">${S.meta.hasHero?btn('line-hero','Hero'):''}${(S.meta.groups||[]).map(g=>btn('line-group',esc(g.name)+' · v'+g.version,g.id)).join('')}</div>`:''}<div id="hits"></div></div>`)
 const search=$('#quick-search',p),out=$('#hits',p)
 let seq=0,timer
 async function find(){
  const token=++seq
  try{
   const r=await api('players',{...directory(),mode:'label',q:search.value.trim(),page:1,size:24,sort:'hands'})
   if(token!==seq||!p.isConnected)return
   out.innerHTML=r.rows.map(x=>{S.names[x.id]=x.name;return btn('show-player',`<b>${esc(x.name)}</b><small>${esc(x.source)} · ${fmt(x.hands)} ${tr("手")}</small>`,x.id,'candidate')}).join('')||`<p>${tr("没有找到玩家")}</p>`
  }catch(err){out.textContent=err.message}
 }
 search.oninput=()=>{clearTimeout(timer);timer=setTimeout(find,180)}
 find()
}
export async function players({root,api,signal}){
 reset()
 const r=await api('players',{...directory(),mode:'label',page,size:50,q,sort:order,desc})
 if(signal.aborted)return
 const col=(k,name)=>`<th>${btn('players-sort',name+(order===k?(desc?' ↓':' ↑'):''),k,'quiet')}</th>`
 root.innerHTML=`<div class="row"><h1>${tr("玩家与分组")}</h1><small>${fmt(r.total)} ${tr("人")}</small><span class="spacer"></span>${btn('player-pool',tr("全体合计"))}</div>
 <div class="row"><form id="player-search" class="row"><input placeholder="${tr("昵称或 ID")}" value="${esc(q)}">${btn('do-search',tr("搜索"))}</form><span class="spacer"></span><span id="n-picked">${tr("已选")} ${marked.size}</span>${btn('clear-picked',tr("清空"))}${btn('show-picked',tr("一起看"))}${btn('save-picked',tr("保存分组"),'','btn solid')}</div>
 <div class="row">${S.meta.groups.map(g=>`<span>${btn('curve-group',esc(g.name)+' · '+g.count,g.id)}${btn('ask-delete',tr("移除"),g.id,'quiet')}</span>`).join('')}</div>
 <div class="table-wrap"><table class="sheet"><thead><tr><th>${tr("选择")}</th>${col('name',tr("玩家"))}<th>${tr("来源")}</th>${col('hands',tr("手数"))}${col('vpip','VPIP')}${col('pfr','PFR')}${col('net',tr("净盈利 BB"))}${col('bb100','bb/100')}</tr></thead><tbody>
 ${r.rows.map(x=>{S.names[x.id]=x.name;return `<tr><td><input type="checkbox" data-id="${esc(x.id)}" aria-label="${tr("选择")} ${esc(x.name)}" ${marked.has(x.id)?'checked':''}></td><td>${btn('player-card',esc(x.name),x.id,'quiet player-name')}</td><td>${esc(x.source)}</td><td>${fmt(x.hands)}</td><td>${pct(x.vpip)}</td><td>${pct(x.pfr)}</td><td>${money(x.net)}</td><td>${money(x.bb100)}</td></tr>`}).join('')}</tbody></table></div>${pager('players-page',page,r.total)}`
 const f=$('#player-search',root)
 f.onsubmit=e=>{e.preventDefault();q=$('input',f).value.trim();page=1;go('/players')}
 root.querySelectorAll('[data-id]').forEach(el=>el.onchange=()=>{const id=el.dataset.id;if(el.checked)marked.set(id,true);else marked.delete(id);$('#n-picked').textContent=`${tr("已选")} `+marked.size})
}
export async function playerAction(a,v){
 switch(a){
 case 'line-group':case 'line-hero':return apply({subject:a==='line-hero'?{hero:true}:{group:v},opponent:null,mode:'label',source:''},'/research/lines')
 case 'player-pool':return apply({subject:null,opponent:null,mode:'label',source:''},['/popup','/research/lines','/mtt','/mtt-hud'].includes(S.page)?S.page:'/overview')
 case 'player-card':{
  const scope={...(directory().scope||blankScope()),subject:{ids:[v]}}
  return playerCard(scope,S.names[v],()=>apply(scope,'/overview',true))
 }
 case 'show-player':return select([v])
 case 'players-page':page=+v;return go('/players')
 case 'players-sort':desc=v!==order||!desc;order=v;page=1;return go('/players')
 case 'do-search':return $('#player-search').requestSubmit()
 case 'show-picked':return select([...marked.keys()])
 case 'clear-picked':marked.clear();return go('/players')
 case 'save-picked':if(!marked.size)return toast(tr("请先勾选成员"));return dialog(tr("手动分组"),`<label>${tr("组名")}<input id="group-name" maxlength="80" autofocus></label>`,btn('confirm-save',`${tr("保存")} `+marked.size+` ${tr("人")}`,'','btn solid'))
 case 'confirm-save':await api('save-group',{name:$('#group-name').value,ids:[...marked.keys()]});marked.clear();S.meta=await api('meta');return go('/players')
 case 'ask-delete':return dialog(tr("移除分组"),tr("仅移除分组「")+esc(group(v).name)+tr("」，保留手牌。"),btn('close',tr("取消"))+btn('confirm-delete',tr("移除"),v,'btn solid'))
 case 'confirm-delete':await api('delete-group',{id:v});S.meta=await api('meta');if(S.scope.subject?.group===v)S.scope.subject=null;return go('/players')
 default:return false
 }
}
