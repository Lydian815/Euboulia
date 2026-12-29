import {english,tr} from './i18n.js'
import {$,api,btn,dialog,esc,fmt,pager,toast} from './app.js'
import {currencySymbol,mountReplay} from './replay.js'

const L=(zh,en)=>english?en:zh
const amount=(x,currency)=>x==null?'—':currencySymbol(currency)+fmt(x,2)
const time=r=>r.ts?esc(r.ts)+' '+(r.zone?esc(r.zone):L('时区未标明','No time zone')):''
const candidates=r=>(r.wpk||0)+(r.pms||0)+(r.stars||0)
const formats=label=>`<option value="all">${label}</option><option value="PKNG">WPK · PKNG</option><option value="PMS">PMS</option><option value="PokerStars">PokerStars</option>`
const pageSize=25
const reasonNames={
 invalid_amount:'金额无效',unknown_player:'未知玩家',invalid_cards:'牌面无效',card_conflict:'底牌冲突',
 over_stack:'投入超过筹码',allin_mismatch:'全下金额不符',invalid_post:'强制下注无效',invalid_ante:'前注无效',
 invalid_blinds:'盲注无效',unsupported_post:'不支持的强制下注',street_after_fold:'弃牌结束后仍有后续牌街',
 unexpected_action:'意外动作',action_order:'行动顺序有误',invalid_action:'动作无效',invalid_check:'过牌无效',
 invalid_call:'跟注无效',invalid_raise:'加注无效',missing_action:'缺少动作',refund_mismatch:'退回金额不符',
 missing_refund:'缺少退回记录',pot_mismatch:'底池金额不符',award_mismatch:'派彩金额不符',folded_winner:'弃牌玩家获奖',
 ineligible_award:'派彩超出可赢金额',conflict:'同一牌号内容冲突',missing_total:'缺少总额',board_mismatch:'公共牌不符',
 invalid_summary:'摘要无效',summary_seat:'摘要座位不符',summary_fold:'摘要弃牌记录不符',summary_award:'摘要派彩不符',
 invalid_format:'格式无效',unsupported_header:'不支持的牌谱标题',invalid_time:'时间无效',unsupported_table:'不支持的牌桌',
 missing_section:'缺少牌谱段落',invalid_seat:'座位无效',invalid_street:'牌街无效',invalid_deal:'发牌记录无效',
 invalid_show:'亮牌无效',unknown_action:'未知动作',invalid_showdown:'摊牌无效',canonical_record:'牌谱转换失败',
 multiple_boards:'多次发牌',cashout:'提前兑现',currency_mismatch:'币种不符',ambiguous_source:'无法唯一识别来源',
 unsupported_pms:'不支持的 PMS 格式',missing_rake:'缺少抽水记录',unknown_fee:'未知费用',summary_board:'摘要公共牌不符',
 oversize_hand:'单手记录过大',tournament:'暂不支持锦标赛',invalid_record:'牌谱无效'
}
const reason=code=>esc(english?String(code).replaceAll('_',' '):Object.hasOwn(reasonNames,code)?reasonNames[code]:code)
const handNumber=site=>site?'#'+esc(String(site).replace(/^#/,'')):'—'

function report(r,preview){
 const reasons=Object.entries(r.reasons||{}).map(([k,n])=>reason(k)+' × '+fmt(n))
 const counts=[[L('候选手数','Candidates'),candidates(r)],[L('符合所选格式','Matched'),r.selected]]
 if(preview)counts.push([L('试解析通过','Parsed'),r.valid])
 else counts.push([tr('新增'),r.added],[tr('重复'),r.duplicates],[L('冲突','Conflicts'),r.conflicts])
 counts.push([tr('异常'),r.errors])
 const title=preview?L('预检完成 · 未写入牌库','Preview complete · Nothing saved'):L('导入完成','Import complete')+' · '+fmt(r.elapsed,1)+' s'
 const limit=preview?L('仅预检部分内容','Partial preview'):L('已达读取上限','Hand limit reached')
 const noMatch=preview&&r.truncated?L('预检样本中未找到所选格式，仍可设置手数上限后导入。','No matches in this sample. You can still import with a hand limit.'):L('未找到匹配的手牌，请检查文件和所选格式。','No matching hands found. Check the file and selected format.')
 return `<div class="notice wpk-result">
  <b>${title}${r.truncated?' · '+limit:''}</b>
  <div class="row">${counts.map(([label,n])=>`<span>${label} <b>${fmt(n)}</b></span>`).join('')}</div>
  <small>${L('文件','Files')} ${fmt(r.files)} · ZIP ${fmt(r.archives)} · ${fmt(r.bytes/1048576,2)} MiB · ${L('跳过','Skipped')} ${fmt(r.skipped)}<br>
  PKNG ${fmt(r.wpk)} · PMS ${fmt(r.pms)} · PokerStars ${fmt(r.stars)} · GG ${fmt(r.gg)} · ${L('未知格式','Unknown')} ${fmt(r.unknown)}</small>
  ${r.rar?`<p class="lost">RAR × ${fmt(r.rar)} · ${L('请先解压 RAR，再选择解压后的文件或文件夹。','Extract RAR archives first, then select the extracted files or folder.')}</p>`:''}
  ${!r.selected?`<p>${noMatch}</p>`:''}
  ${!preview&&r.readyDelta!=null&&r.readyDelta!==r.added?`<p>${L('净增可回放 ','Net change in replayable hands ')}${fmt(r.readyDelta)}${L(' 手。同号冲突的双方均进入异常。','. Both records with a conflicting hand number appear under Issues.')}</p>`:''}
  ${reasons.length?`<details><summary>${L('异常原因','Issue breakdown')}</summary>${reasons.join(' · ')}</details>`:''}
 </div>`
}

async function openHand(issues,row){
 const p=dialog(issues?L('异常原文','Original record'):tr('手牌详情'),tr('读取中…'),'',true)
 const body=$('.drawbody',p),request=new AbortController()
 p.onDismiss=()=>request.abort()
 try{
  const r=await api('wpk-hand',{issues,id:row.id},request.signal)
  if(!p.isConnected)return
  const header=`<div class="row"><h3>${handNumber(r.site||row.site)}</h3>${time(row)}<span class="spacer"></span>${esc([r.platform,r.currency].filter(Boolean).join(' · '))}</div>`
  const source=`<small>${esc(r.member||row.member)}</small>`
  const raw=`<pre>${esc(r.raw)}</pre>`
  if(r.reason||issues){
   body.innerHTML=`<div class="fields wpk-detail">${header}<div class="notice">${reason(r.reason||row.reason)}</div>${source}${raw}</div>`
   return
  }
  const view=r.participants.find(x=>x.dealt)
  body.innerHTML=`<div class="fields wpk-detail">${header}
   <small>${tr('大盲')} ${amount(r.bb,r.currency)} · ${L('视角','Perspective')} ${view?esc(view.player):L('未记录','Not recorded')} · ${L('净额以 BB 显示','Net in BB')}</small>
   <div class="rp"></div>
   <details><summary>${tr('查看原始牌谱')}</summary>${source}${raw}</details></div>`
  // Only an explicit deal identifies opening cards. Showdown cards stay with each participant.
  mountReplay(p,{...r,seat:view?.seat,cards:null,dealt:null},null,'BB')
 }catch(e){body.textContent=e.message}
}

function handList(rows,issues,page,total,filtered){
 if(!rows.length&&filtered)return `<div class="wpk-empty">${L('没有匹配的记录，请更换格式或清空牌号。','No matches. Try another format or clear the hand number.')}</div>`
 if(!rows.length)return `<div class="wpk-empty">${icon('cards',24)}${issues?L('暂无异常记录','No issues recorded'):L('导入后，可在这里逐手回放。','Import hands to replay them here.')}</div>`
 const head=issues?L('异常原因','Reason'):L('牌号 / 牌谱时间','Hand / Recorded time')
 const values=issues?`<span>${L('原文','Source')}</span>`:`<span>${tr('大盲')}</span><span>${L('底池','Pot')}</span>`
 const items=rows.map((r,i)=>{
  const hand=esc(r.platform)+' '+handNumber(r.site)
  const text=issues?`<span><b>${reason(r.reason)}</b><small>${hand} · ${esc(r.member)}</small></span><span>${L('查看','View')}</span>`:
   `<span><b>${hand}</b><small>${time(r)}</small></span><span>${amount(r.bb,r.currency)}</span><span>${amount(r.pot,r.currency)}</span>`
  return btn('wpk-hand',text+icon('right',14),i,'wpk-line',`title="${esc(r.member)}"`)
 }).join('')
 return `<div class="wpk-rows ${issues?'wpk-issues':''}"><div class="wpk-line"><span>${head}</span>${values}</div>${items}</div>`+
  (total>pageSize?pager('wpk-page',page,total,pageSize):'')
}

export function openWpk(){
 const p=dialog(L('WPK · PokerStars 试用','WPK · PokerStars preview'),`<div class="fields wpk">
  <div class="wpk-info">
   <div class="row">${icon('database',17)}<b>${L('独立本地库','Separate local library')}</b>${L('暂不计入常规 GG 统计','Excluded from GG statistics')}</div>
   <p>${L('Dealt to 仅表示牌谱视角，不会自动设为 Hero。','Dealt to identifies the recorded perspective and does not assign Hero.')}</p>
   <small>WPK · PKNG (CNY, UTC)  /  PMS · ${L('币种、时区按原文','Currency and time zone as recorded')}<br>
    PokerStars · ${L('英文 NLHE 常规桌和 Zoom · USD / EUR / GBP · 按牌谱时间显示','English NLHE cash & Zoom · USD / EUR / GBP · Time as recorded')}</small>
  </div>
  <div class="row wpk-pick">
   <label>${L('本机路径 · TXT、ZIP 或文件夹','Local path · TXT, ZIP or folder')}
    <input id="wpk-path" placeholder="${L('粘贴完整路径','Paste the full path')}" spellcheck="false" autocomplete="off" autofocus></label>
   ${btn('wpk-pick',tr('选择文件'),'file')}${btn('wpk-pick',tr('选择文件夹'),'folder')}
  </div>
  <div class="row wpk-run">
   <label>${L('导入格式','Import format')}<select id="wpk-format">${formats(L('自动识别全部','Auto-detect all'))}</select></label>
   <label>${L('最多读取手数 · 留空不限','Hand limit · Blank for all')}<input type="number" min="1" step="1" id="wpk-limit" value="10000" placeholder="${tr('读取全部')}"></label>
   ${btn('wpk-preview',L('预检','Preview'))}${btn('wpk-import',tr('开始导入'),'','btn solid')}
  </div>
  <div class="row notice" id="wpk-progress" hidden><div role="status"></div><span class="spacer"></span>${btn('wpk-cancel',tr('取消任务'))}</div>
  <div id="wpk-output" role="status" hidden></div>
  <div class="row wpk-tabs">
   <div class="periods">${btn('wpk-tab',L('可回放','Replay')+' <b>—</b>','ready','sel','aria-pressed="true"')}
   ${btn('wpk-tab',L('异常与冲突','Issues')+' <b>—</b>','issues','','aria-pressed="false"')}</div>
   <span class="spacer"></span>${btn('wpk-refresh',icon('reset',14)+L('刷新','Refresh'),'','quiet')}
  </div>
  <form class="row wpk-search">
   <select id="wpk-filter" aria-label="${L('筛选已导入的格式','Filter imported hands')}">${formats(L('全部格式','All formats'))}</select>
   <input id="wpk-site" type="search" inputmode="numeric" aria-label="${L('完整牌号','Hand number')}" placeholder="${L('输入完整牌号','Exact hand number')}" autocomplete="off">
   <button type="submit" class="btn">${icon('search',15)}${tr('查找')}</button><small id="wpk-total"></small>
  </form>
  <div id="wpk-list" aria-live="polite">${tr('读取中…')}</div>
 </div>`,'',true)
 const el=q=>$(q,p),path=el('#wpk-path'),format=el('#wpk-format'),limit=el('#wpk-limit'),out=el('#wpk-output')
 const list=el('#wpk-list'),progress=el('#wpk-progress'),cancel=el('[data-act=wpk-cancel]')
 const filter=el('#wpk-filter'),site=el('#wpk-site'),total=el('#wpk-total')
 const tabs=p.querySelectorAll('[data-act=wpk-tab]')
 let issues=false,page=1,rows=[],timer,poll,listing,job,picking,running=false
 p.onDismiss=()=>{
  clearTimeout(timer)
  for(const req of [job,poll,listing,picking])req?.abort()
 }
 function controls(){
  for(const b of p.querySelectorAll(':is(.wpk-pick,.wpk-run) :is(input,select,button)'))b.disabled=!!(job||running||picking)
  progress.hidden=!job&&!running
  cancel.hidden=!job
 }
 async function loadList(){
  listing?.abort()
  total.textContent=''
  const number=site.value.trim().replace(/^#/,'')
  if(site.value.trim()&&!/^\d{1,64}$/.test(number)){
   list.textContent=L('请输入 1 至 64 位数字牌号。','Enter a hand number of 1 to 64 digits.')
   site.focus()
   return
  }
  const {signal}=listing=new AbortController()
  list.textContent=tr('读取中…')
  try{
   const data=await api('wpk-list',{issues,format:filter.value,site:number,offset:(page-1)*pageSize},signal)
   if(page>1&&!data.rows.length){page=1;return loadList()}
   rows=data.rows
   list.innerHTML=handList(rows,issues,page,data.total,filter.value!=='all'||number)
   total.textContent=tr('共')+' '+fmt(data.total)+' '+tr('项')
  }catch(e){if(!signal.aborted)list.textContent=e.message}
 }
 async function refresh(load=false){
  clearTimeout(timer)
  poll?.abort()
  const {signal}=poll=new AbortController()
  try{
   const state=await api('wpk-status',{},signal)
   const finished=running&&!state.running
   running=state.running
   for(const tab of tabs)$('b',tab).textContent=fmt(state[tab.dataset.v])
   if(running){
    const r=state.progress
    el('#wpk-progress div').textContent=r?`${L('候选','Candidates')} ${fmt(candidates(r))} · ${L('匹配','Matched')} ${fmt(r.selected)} · ${tr('新增')} ${fmt(r.added)} · ${tr('异常')} ${fmt(r.errors)}`:tr('进行中')
   }
   if(load||finished)loadList()
  }catch(e){
   if(!signal.aborted&&load){toast(e.message);loadList()}
  }finally{
   if(!signal.aborted){
    controls()
    if(job||running)timer=setTimeout(refresh,1000)
   }
  }
 }
 async function pick(kind){
  picking=new AbortController()
  controls()
  try{
   const r=await api('pick',{kind},picking.signal)
   if(r.path){path.value=r.path;out.hidden=true}
  }catch(e){if(!picking.signal.aborted)toast(e.message)}
  finally{picking=null;controls()}
 }
 async function run(preview){
  const file=path.value.trim().replace(/^"|"$/g,'')
  if(!file){path.focus();return toast(L('请选择文件、文件夹或粘贴路径。','Choose a file or folder, or paste its path.'))}
  const max=limit.value===''?null:+limit.value
  if(!preview&&(limit.validity.badInput||max!==null&&(!Number.isSafeInteger(max)||max<1))){
   limit.focus();return toast(tr('读取上限应为正整数，留空则不限'))
  }
  const {signal}=job=new AbortController()
  out.hidden=true
  el('#wpk-progress div').textContent=preview?L('正在预检…','Previewing…'):L('正在导入…','Importing…')
  controls()
  clearTimeout(timer)
  timer=setTimeout(refresh,1000)
  try{
   const body={path:file,format:format.value}
   const r=preview?await api('wpk-preview',body,signal):await api('wpk-import',{...body,limit:max},signal)
   out.innerHTML=report(r,preview)
  }catch(e){out.textContent=signal.aborted?tr('已取消'):e.message}
  finally{
   job=null
   if(p.isConnected){
    out.hidden=false
    if(!preview)page=1
    refresh(!preview)
   }
  }
 }
 path.oninput=format.onchange=()=>out.hidden=true
 el('.wpk-search').onsubmit=e=>{e.preventDefault();page=1;loadList()}
 filter.onchange=()=>{page=1;loadList()}
 site.oninput=()=>{if(!site.value){page=1;loadList()}}
 p.addEventListener('click',e=>{
  const b=e.target.closest('[data-act^="wpk-"]')
  if(!b||b.disabled)return
  e.stopPropagation()
  const {act,v}=b.dataset
  switch(act){
   case 'wpk-pick':return pick(v)
   case 'wpk-preview':case 'wpk-import':return run(act==='wpk-preview')
   case 'wpk-cancel':return job?.abort()
   case 'wpk-refresh':return refresh(true)
   case 'wpk-hand':return openHand(issues,rows[+v])
   case 'wpk-tab':
    issues=v==='issues'
    for(const tab of tabs){
     tab.classList.toggle('sel',tab===b)
     tab.setAttribute('aria-pressed',String(tab===b))
    }
    page=1
    return loadList()
   case 'wpk-page':
    page=+v
    el('.wpk-tabs').scrollIntoView({block:'start'})
    return loadList()
  }
 })
 refresh(true)
}
