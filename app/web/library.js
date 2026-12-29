import {tr,english,libraryLabel,local as ixText,translate} from './i18n.js'
import {S,$,btn,esc,fmt,pct,note,dialog,api,top,close,toast} from './app.js'
import {openWpk} from './wpk.js'
let timer,job,watchSeq=0,repairPending=false,importChanged=false
const states={running:tr("进行中"),done:tr("完成"),failed:tr("失败"),cancelled:tr("已取消"),idle:tr("空闲")}
const indexSize=x=>x>=1e9?fmt(x/1e9,2)+' GB':x>=1e6?fmt(x/1e6,2)+' MB':fmt(x/1024,1)+' KB'
function quickStatus(m){
 const x=m.quickIndex
 if(!x||!x.total)return ''
 const line=ixText('快捷筛选索引','Quick filter index')+' · '+fmt(x.hands)+' / '+fmt(x.total)+' · '+indexSize(x.bytes)
 return `<div class="row"><small>${line}</small>${btn('quick-build',x.ready?ixText('重新构建','Rebuild'):ixText('补建快捷索引','Build quick index'),x.ready?'force':'')}</div>`
}
function status(j){
 if(!j||j.state==='idle')return tr("暂无任务")
 const running=j.state==='running',finished=j.state==='done',copy=running&&j.stage==='copy'
 const heading=running&&j.autoRepair?ixText('自动补建索引','Repairing indexes'):
  finished&&j.buildReady===false?ixText('手牌已保留 · 索引未完成','Hands saved · Indexing incomplete'):states[j.state]||j.state
 const duration=j.importSeconds||(running&&!j.committed?j.elapsed:0)
 const rate=j.seen&&duration>0?fmt(j.seen/duration)+` ${tr("手/秒")}`:''
 const pace=j.committed&&j.seen&&j.importSeconds?`${tr("导入")} `+fmt(j.importSeconds,1)+` ${tr("秒 ·")} `+rate:running&&rate?`${tr("平均")} `+rate:''
 const stage=running&&j.total&&(j.committed||copy)?(copy?tr("复制原库"):tr("当前阶段"))+' '+fmt(j.read*100/j.total,1)+'%':''
 const activity=running&&j.committed&&j.total?fmt(j.read||0)+' / '+fmt(j.total)+(j.workers?' · '+j.workers+ixText(' 个工作线程',' worker threads'):''):''
 const idle=running&&j.idleSeconds>=30?ixText('上次进度变化距今 ','Last progress change ')+fmt(j.idleSeconds)+ixText(' 秒。','s ago.'):''
 const detailIndex=j.quickBytes?ixText('快捷索引 ','Quick index ')+indexSize(j.quickBytes):''
 const time=[pace,stage,activity,idle,detailIndex,j.stopping?ixText('正在停止…','Stopping…'):'',j.buildSeconds?`${tr("构建")} `+fmt(j.buildSeconds,1)+` ${tr("秒")}`:''].filter(Boolean).join('　')
 const c=j.capacity,detail=finished&&c&&c.hands?`<details><summary>${tr("牌库与缓存 ·")} ${fmt(c.total/1e9,2)} GB</summary><small>${tr("主库")} ${fmt(c.main/1e9,3)} ${tr("GB　统计与索引")} ${fmt(c.cached/1e9,3)} ${tr("GB　共享 EV")} ${fmt(c.ev/1e9,3)} GB</small><br><small>${tr("每手约")} ${fmt(c.total/c.hands,1)} ${tr("字节，含共享 EV 全部占用。源文件与临时空间另计。")}</small></details>`:''
 const counts=j.seen||!j.committed?`${tr("读取")} ${fmt(j.seen)}　${tr("新增")} ${fmt(j.added)}　${tr("重复")} ${fmt(j.duplicates)}　${tr("异常")} ${fmt(j.errors)}　`:''
 return `<div class="fields"><strong>${esc(heading)} · ${esc(S.meta.multi?cashMessage(j.message):j.message)}</strong><small>${counts}${tr("用时")} ${fmt(j.elapsed,1)} ${tr("秒")}</small>${time?'<small>'+time+'</small>':''}${detail}${running?btn('stop-job',j.committed?tr("停止构建，保留手牌"):tr("取消任务")):finished?btn('reload',tr("查看已发布数据"),'','btn solid'):''}</div>`
}
function repairPanel(history=false){
 return `<section class="cash-repair">
  <div class="row"><h3>${ixText('异常牌谱检测','Check quarantined hands')}</h3>
   ${history?'':'<span class="spacer"></span>'+btn('cash-issues',ixText('异常与修复记录','Issues & repairs'),'','btn quiet')}</div>
  <small>${ixText('核对当前牌库全部批次的异常原文。只检测不保留更改，修复仅处理能核实的记录。','Review saved issues across all imports in this library. Checking leaves the library unchanged. Repairs apply only to verifiable records.')}</small>
  <div class="row">${btn('cash-check',ixText('只检测','Check only'))}${btn('cash-repair',ixText('修复可验证记录','Repair verified records'),'','btn lit')}${btn('stop-job',ixText('取消任务','Cancel task'),'','btn','hidden')}</div>
  <div class="cash-status" role="status" aria-live="polite"></div>
 </section>`
}
function repairTitle(j){
 if(j.state==='running')return j.stopping?ixText('正在停止…','Stopping…'):j.dryRun?ixText('正在检测异常','Checking issues'):ixText('正在核实并修复','Verifying and repairing')
 if(j.state==='done')return j.dryRun?ixText('检测完成 · 未写入','Check complete · No changes'):j.changed?ixText('修复完成 · 牌库已更新','Repair complete · Library updated'):ixText('核对完成 · 牌库无变化','Review complete · No changes')
 return (j.dryRun?ixText('检测','Check'):ixText('修复','Repair'))+' · '+(states[j.state]||j.state)
}
function repairStatus(j){
 const running=j.state==='running',dry=j.dryRun
 const seen=fmt(j.seen||0)+(j.total!=null?' / '+fmt(j.total):'')
 let html=`<div class="row"><strong>${esc(repairTitle(j))}</strong><span class="spacer"></span><small>${ixText('已检查','Checked')} ${seen} · ${fmt(j.elapsed||0,1)} s</small></div>`
 if(running){
  const matching=j.stage==='corroborate'
  const value=!matching&&j.total>0?`max="${+j.total}" value="${+(j.seen||0)}"`:''
  html+='<small>'+(matching?ixText('正在比对同手不同视角，核对冲突与缺失金额…','Comparing other views of each hand to verify conflicts and missing amounts…'):ixText('正在重新解析隔离原文…','Rechecking original records…'))+'</small>'
  return html+`<div class="row"><progress ${value} aria-label="${ixText('核对进度','Review progress')}"></progress></div>`
 }
 if(j.state!=='done')return html+(j.message?`<small>${esc(j.message)}</small>`:'')
 if(!j.total&&!j.seen)return html+'<small>'+ixText('当前没有需要处理的异常记录。','There are no quarantined records to review.')+'</small>'
 const cells=[
  [dry?ixText('可处理记录','Verifiable records'):ixText('已处理记录','Resolved records'),j.resolved],
  [dry?ixText('可新增手牌','Hands to add'):ixText('新增手牌','Hands added'),j.added],
  [ixText('去重或合并','Duplicates / merged'),j.duplicates],
  [dry?ixText('预计仍隔离','Would remain'):ixText('仍隔离','Still quarantined'),j.remaining]
 ]
 const reasons=Object.entries(j.reasons||{}).filter(([,n])=>n>0).sort((a,b)=>b[1]-a[1])
 html+='<div class="cash-counts">'+cells.map(([label,n])=>`<span><small>${label}</small><b>${fmt(n)}</b></span>`).join('')+'</div>'
 if(j.restored)html+='<small>'+(dry?ixText('其中可解除冲突','Conflicting hands that can be restored'):ixText('其中已解除冲突','Conflicting hands restored'))+' · '+fmt(j.restored)+'</small>'
 if(dry&&j.resolved)html+='<small>'+ixText('以上为预估。点击「修复可验证记录」确认写入。','These figures are estimates. Choose “Repair verified records” to apply them.')+'</small>'
 if(j.remaining){
  if(reasons.length)html+=`<details open><summary>${ixText('无法恢复的原因','Why records remain')}</summary>${reasons.map(([key,n])=>`<div class="cash-reason"><span>${esc(cashReason(key))}</span><b>${fmt(n)}</b></div>`).join('')}</details>`
  html+='<small>'+ixText('证据不足的记录继续隔离。可补充同一手的完整牌谱或其他视角后重试。','Unverified records stay quarantined. Import a complete history or another view of the same hand and try again.')+'</small>'
 }
 return html
}
function paintRepair(){
 const current=job?.cashRepair&&job.library===S.meta.library
 const busy=repairPending||job?.state==='running'
 for(const box of document.querySelectorAll('.cash-repair')){
  const result=$('.cash-status',box)
  const cancel=$('[data-act=stop-job]',box)
  cancel.hidden=!(current&&job.state==='running')
  cancel.disabled=!!job?.stopping
  result.innerHTML=importChanged?btn('cash-refresh',ixText('导入已更新牌库，刷新查看异常','Import complete · Refresh to review issues'),'','btn lit'):
   repairPending?ixText('正在启动任务…','Starting…'):current?repairStatus(job):''
  for(const b of box.querySelectorAll('[data-act=cash-check],[data-act=cash-repair]'))b.disabled=busy||importChanged
 }
 for(const b of document.querySelectorAll('[data-act=cash-issues],[data-act=cash-record]'))b.disabled=importChanged
 const input=$('#file-path')
 if(input&&S.meta.multi){
  const start=$('[data-act=start-job]',input.closest('.drawer'))
  if(start)start.disabled=busy
 }
}
function confirmRepair(){
 const label=ixText('修复可验证记录','Repair verified records')
 return dialog(label,`<div class="fields"><h3>${esc(S.meta.name)}</h3>
 <p>${ixText('将重新解析本库保存的异常原文，核对行动、底池与派彩，只写入可验证的结果。重复手牌不会重复计入统计，无法核实的记录会保留在异常列表。','This checks actions, pots and payouts against the saved records in this library. Only verified results will be written. Duplicate hands count once. Unverified records stay in the issues list.')}</p>
 <small>${ixText('写入后会刷新页面并重新打开异常记录。','After changes are saved, the app will refresh and reopen the issues list.')}</small></div>`,
 btn('close',ixText('返回','Back'))+btn('cash-apply',ixText('确认修复','Confirm repair'),'','btn solid'))
}
async function startRepair(dryRun){
 if(importChanged||repairPending||job?.state==='running')return
 if(!dryRun)close()
 repairPending=true
 paintRepair()
 try{
  const next=await api('cash-repair',{dryRun,generation:S.meta.generation,library:S.meta.library})
  repairPending=false
  watch(next)
 }finally{
  repairPending=false
  paintRepair()
 }
}
export function watch(next){
 const ticket=++watchSeq
 if(next)job=next
 job??=S.meta.job
 clearTimeout(timer)
 if(!job){if(S.meta.multi)paintRepair();return}
 if(next&&S.meta.multi&&job.state==='done'&&job.library===S.meta.library){
  // A committed change invalidates the previous generation and issue row IDs.
  if(job.cashRepair){if(!job.dryRun&&job.changed)return reopenIssues()}
  else if(job.added||job.enriched||job.conflicts||job.matched)importChanged=true
 }
 if(next&&job.state==='done'&&job.added>0&&job.tourPending&&!S.meta.tourSeen&&job.library===S.meta.library){
  sessionStorage.setItem('after-import','1')
  return location.reload()
 }
 const t=$('#job-label'),view=$('#task-status')
 if(t)t.textContent=job.state==='running'?(job.committed?tr("构建中 · 已入库"):`${tr("导入中 ·")} `+fmt(job.seen)):tr("牌库管理与导入")
 if(view){
  view.hidden=!!job.cashRepair
  if(!view.hidden)view.innerHTML=status(job)
 }
 if(t&&job.cashRepair&&job.state==='running')t.textContent=repairTitle(job)+' · '+fmt(job.seen||0)
 if(S.meta.multi)paintRepair()
 if(next&&job.state==='done'&&job.library===S.meta.library&&!job.added&&job.quickIndex){
  S.meta.quickIndex=job.quickIndex
  const index=$('#quick-index-status')
  if(index)index.innerHTML=quickStatus(S.meta)
 }
 for(const b of document.querySelectorAll('[data-act=quick-build],[data-act=prepare-stats]'))b.disabled=job.state==='running'
 if(job.state==='running')timer=setTimeout(async()=>{
  try{
   const r=await api('job')
   if(ticket!==watchSeq)return
   watch(r)
   if(r.state!=='running')toast(r.cashRepair?repairTitle(r):r.message||states[r.state])
  }catch(e){
   if(ticket!==watchSeq)return
   toast(e.message)
   timer=setTimeout(()=>watch(),3000)
  }
 },1100)
}
function info(){
 const m=S.meta,i=m.identity
 dialog(tr("牌库与身份覆盖"),`<div class="fields"><h2>${esc(libraryLabel(m.name))}</h2><p>${esc(m.source)} · ${esc(m.start)} ${tr("至")} ${esc(m.end)}</p><small>${esc(m.version)}<br>${tr("牌库版本")} ${esc(m.generation)}</small>
 ${[[tr("唯一手牌"),m.hands],[tr("全部玩家手"),i.player_hands],[tr("明确账号"),i.verified],[tr("明确账号玩家手"),i.confirmedHands],[tr("同源标签"),i.labels],[tr("同源标签玩家手"),i.labelHands],[tr("匿名玩家手"),i.anonymousHands]].map(([k,v])=>`<div class="row">${k}<span class="spacer"></span>${fmt(v)}</div>`).join('')}
 ${note(`${tr("明确账号覆盖率")} `+pct(i.player_hands?100*i.confirmedHands/i.player_hands:null)+tr("。本库按来源与显示名汇总，含匿名 ID。同来源同显示名视为同一账号，不同来源分开统计。"))}
 <details><summary>${tr("按来源查看覆盖")}</summary>${(m.coverageBySource||[]).map(x=>`<div class="notice"><b>${esc(x.source)}</b> · ${fmt(x.player_hands)} ${tr("玩家手")}<p>${tr("明确账号")} ${fmt(x.verified)} ${tr("个 ·")} ${fmt(x.confirmedHands)} ${tr("玩家手 · 覆盖")} ${pct(x.player_hands?100*x.confirmedHands/x.player_hands:null)}</p><p>${tr("按显示名")} ${fmt(x.labels)} ${tr("个 ·")} ${fmt(x.labelHands)} ${tr("玩家手")}<br>${tr("无标识")} ${fmt(x.anonymousHands)} ${tr("玩家手")}</p></div>`).join('')}</details>
 <details><summary>${tr("查询能力与格式版本")}</summary><pre>${esc(JSON.stringify({...m.capabilities,formats:m.formats},null,2))}</pre></details></div>`,btn('library',tr("数据管理"))+btn('pick',tr("选择玩家"),'','btn solid'))
}
const diskSize=n=>n==null?tr("大小未知"):n>=1073741824?fmt(n/1073741824,2)+' GiB':fmt(n/1048576,2)+' MiB'
function libraryRow(l,deleted=false){
 const open=deleted?btn('lib-restore',tr("恢复"),l.id):l.active?`<span class="lib-active">${tr("当前")}</span>`:btn('switch',tr("打开"),l.id)
 const remove=btn(deleted?'lib-purge':'lib-trash',deleted?tr("永久删除"):tr("删除"),l.id,'btn lib-remove',l.hands==null?`disabled title="${tr("无法读取此库，请先检查文件")}"`:'')
 return `<div class="lib-row"><div class="lib-description"><b>${esc(libraryLabel(l.name))}</b><small>${l.mtt?"GG MTT · ":l.multi?"WPK / Stars · ":""}${fmt(l.hands)} ${tr("手 ·")} ${diskSize(l.bytes)}${deleted?' · '+esc(l.at.slice(0,10)):''}</small></div>${open}${remove}</div>`
}
function confirmLibrary(id,purge){
 const m=S.meta,l=(purge?m.trash:m.libraries).find(x=>x.id===id)
 const next=m.libraries.find(x=>!x.active)
 const after=l.active?(next?tr("将切换至「")+esc(libraryLabel(next.name))+(english?'”. ':'」。'):tr("将自动新建一个空牌库。")):''
 const heading=purge?tr("永久删除牌库？"):tr("删除牌库？")
 const text=purge?tr("手牌、玩家组、收藏和已保存的筛选都会从本机删除，无法撤销。"):tr("牌库将移入「最近删除」，可随时恢复。")+after+tr("永久删除后才会释放磁盘空间。")
 const p=dialog(heading,`<div class="fields"><div class="lib-description"><h3>${esc(l.name)}</h3><small>${l.mtt?"GG MTT · ":l.multi?"WPK / Stars · ":""}${fmt(l.hands)} ${tr("手 ·")} ${diskSize(l.bytes)}</small></div><p>${text}</p>${note(tr("保留原始 TXT、ZIP、CSV。"))}${purge?`<label>${tr("输入完整牌库名称以确认")}<input id="lib-confirm" autocomplete="off" spellcheck="false"></label>`:''}</div>`,btn('close',tr("取消"))+btn('lib-submit',purge?tr("永久删除"):tr("移入最近删除"),id,'btn lib-danger',purge?'disabled':''))
 p.removal={l,purge}
 if(purge)$('#lib-confirm',p).oninput=e=>{$('[data-act=lib-submit]',p).disabled=e.target.value!==l.name}
}
async function changeLibrary(b,operation,l,extra={}){
 b.disabled=true
 try{
  await api('library-'+operation,{id:l.id,ticket:l.ticket,...extra})
  if(operation==='purge')try{
   for(const k of Object.keys(localStorage))if(['sand.','euboulia.','community.'].some(prefix=>k.startsWith(prefix+l.id+'.')))localStorage.removeItem(k)
  }catch{}
  try{sessionStorage.setItem('lib-notice',operation)}catch{}
  location.reload()
 }catch(e){b.disabled=false;throw e}
}
export function library(){
 const m=S.meta
 const panel=dialog(tr("牌库管理与导入"),`<div class="fields">
 <div class="row"><h3>${tr("我的牌库 ·")} ${m.libraries.length}</h3><span class="spacer"></span>${btn('info',tr("身份覆盖"))}</div>
 <div class="lib-list">${m.libraries.map(l=>libraryRow(l)).join('')}</div>
 ${m.trash?.length?`<details id="recent-libraries"><summary>${tr("最近删除 ·")} ${m.trash.length}　${diskSize(m.trash.reduce((n,l)=>n+(l.bytes||0),0))}</summary><small>${tr("仍占用磁盘空间，可恢复或永久删除。")}</small>${m.trash.map(l=>libraryRow(l,true)).join('')}</details>`:''}
 <div class="row"><input id="lib-name" placeholder="${tr("新牌库名称")}" maxlength="64">${btn('new',ixText('新建 GG 现金桌库','New GG cash library'))}${btn('mtt-new',ixText('新建 GG 锦标赛库','New GG MTT library'),'','btn lit')}${btn('cash-new',ixText('新建 WPK / PokerStars 库','New WPK / PokerStars library'),'','btn lit')}</div>
 ${m.mtt?` <hr><h3>GG · MTT</h3>
 <p>${ixText('选择 GG 锦标赛 TXT、ZIP 或文件夹。每手按当时大盲折算，前注计入底池。','Choose GG tournament TXT files, ZIPs or a folder. Each hand uses its own blind level. Antes count toward the pot.')}</p>
 <small>${ixText('本库只统计比赛筹码，无法从手牌推算奖金、赏金或投资回报率。','Tournament chips only. Hand histories cannot determine payouts, bounties or ROI.')}</small>
 <div class="row"><label>${tr('最多读取手数')}<input type="number" min="1" id="limit" placeholder="${tr('不限')}"></label></div>`:m.multi?` <hr><h3>WPK · PokerStars</h3>
 <p>${ixText('选择 TXT、ZIP 或文件夹，可混合读取 PKNG、PMS 和 PokerStars。按平台和牌号去重，保留原始币种，合计统一用 BB。','Choose TXT, ZIP or a folder. PKNG, PMS and PokerStars can share this library. Duplicates are checked by room and hand ID. Totals use BB.')}</p>
 <small>${ixText('1/2/4 桌按 2 元为 1 BB，抓盲 ST 为 2 BB，不算主动入池。多视角牌谱请在盈利概览指定 Hero。','At 1/2/4, BB = 2 and ST = 2 BB. Posting a straddle never counts as VPIP. Set Hero in Overview for shared histories.')}</small>
 <div class="row"><label>${ixText('牌谱格式','Format')}<select id="cash-format"><option value="all">${ixText('自动识别全部','Auto · all rooms')}</option><option value="PKNG">WPK · PKNG</option><option value="PMS">PMS</option><option value="PokerStars">PokerStars · Zoom / Cash</option></select></label><label>${tr("最多读取手数")}<input type="number" min="1" id="limit" placeholder="${tr("不限")}"></label></div>
 ${repairPanel()}`:` <hr><h3>${tr("导入本地手牌")}</h3><p>${tr("GG 可选单个文件，也可选文件夹批量导入多个 ZIP。软件会递归读取子文件夹和嵌套 ZIP 中的 GG Poker Hand 格式 TXT、UTF-8 CSV，自动去重并保留原文件。CSV 每行一手，raw 列须含完整牌谱，account_ids 可选填座位与账号的 JSON 映射。RAR 请先解压。")}</p>
 <div class="row"><label>${tr("来源名称")}<input id="source-name" value="GG"></label><label>${tr("最多读取手数")}<input type="number" min="1" id="limit" placeholder="${tr("不限")}"></label></div>
 <small>${tr("同来源的精确标签共用统计。请为不同来源指定不同名称。导入期间保留已发布数据，取消后可从头重试。")}</small>`}
 <div class="row"><input id="file-path" placeholder="${tr("文件或文件夹的完整路径")}">${btn('browse',tr("选择文件"),'file')}${btn('browse',tr("选择文件夹"),'folder')}</div>
 <details><summary>${ixText('旧试用库 · 单独查看','Earlier preview library')}</summary>${btn('wpk',ixText('打开原试用库','Open preview library'))}</details>
 ${btn('start-job',tr("开始导入"),'','btn solid')}
 ${m.formats?.sqlite===3 && m.hands?btn('prepare-stats',tr("补建统计索引")):''}
 <div id="quick-index-status">${quickStatus(m)}</div>
 <div class="notice" id="task-status">${tr("暂无任务")}</div>
 <details><summary>${tr("最近导入记录")}</summary><div id="batches">${tr("读取中…")}</div></details></div>`,'',true)
 watch()
 api('batches').then(r=>$('#batches',panel).innerHTML=r.rows.map(x=>`<div class="notice">${esc(x.filename)} · ${esc(x.started)}<br>${esc(states[x.status]||x.status)}　${tr("新增")} ${fmt(x.added)}　${tr("重复")} ${fmt(x.duplicates)}　${tr("异常")} ${fmt(x.errors)}<p>${esc(m.multi?cashMessage(x.message):x.message)}</p></div>`).join('')||tr("暂无导入记录")).catch(e=>$('#batches',panel).textContent=e.message)
}
export async function taskAction(a,v,b){
 const val=k=>$('#'+k,top())?.value.trim().replace(/^"|"$/g,'')
 switch(a){
 case 'library':return library()
 case 'mtt-new':case 'cash-new':{
  const mtt=a==='mtt-new',base=mtt?'GG · MTT':'WPK · PokerStars'
  let name=val('lib-name')
  if(!name){
   name=base
   for(let i=2;S.meta.libraries.some(l=>l.name===name);i++)name=base+' '+i
  }
  b.disabled=true
  try{
   await api('library-new',{name,multi:true,mtt})
   sessionStorage.setItem('lib-notice',mtt?'mtt':'cash')
   location.hash=mtt?'/mtt':'/overview'
   location.reload()
  }finally{b.disabled=false}
  return
 }
 case 'cash-issues':return cashIssues(+v||1)
 case 'cash-refresh':return reopenIssues()
 case 'cash-check':return startRepair(true)
 case 'cash-repair':return confirmRepair()
 case 'cash-apply':return startRepair(false)
 case 'cash-record':{
  const r=await api('cash-record',{id:+v})
  return dialog(esc(cashReason(r.reason)),'<small>'+esc([r.filename,r.member].filter((x,i,a)=>x&&!a.slice(0,i).includes(x)).join(' / '))+'</small><pre>'+esc(r.raw)+'</pre>')
 }
 case 'wpk':return openWpk()
 case 'info':return info()
 case 'reload':return location.reload()
 case 'lib-trash':case 'lib-purge':return confirmLibrary(v,a==='lib-purge')
 case 'lib-restore':return changeLibrary(b,'restore',S.meta.trash.find(l=>l.id===v))
 case 'lib-submit':{
 const {l,purge}=top().removal
 return changeLibrary(b,purge?'purge':'trash',l,purge?{confirm:$('#lib-confirm',top()).value}:{name:l.name,hands:l.hands})}
 case 'new':case 'switch':{
 const [op,body]=a==='new'?['library-new',{name:val('lib-name')}]:['library-switch',{id:v}]
 if(!Object.values(body)[0])return toast(tr("请先填写名称或路径"))
 await api(op,body);if(a==='switch')sessionStorage.setItem('curve-default','1');return location.reload()}
 case 'browse':{b.disabled=true;const p=top();try{const r=await api('pick',{kind:v});if(r.path)$('#file-path',p).value=r.path}finally{b.disabled=false}return}
 case 'confirm-import':{
 const panel=top(),{op,body}=panel.confirmed
 b.disabled=true
 try{
 const next=await api(op,body)
 if(top()===panel)close()
 watch(next)
 }finally{b.disabled=false}return}
 case 'start-job':{
 const panel=top(),multi=S.meta.multi
 const path=val('file-path'),source=S.meta.mtt?'GG MTT':multi?val('cash-format'):val('source-name')
 if(!path||!source)return toast(tr("请填写文件或文件夹路径和来源"))
 const field=$('#limit',panel),raw=field.value.trim()
 const limit=raw===''?undefined:Number(raw)
 if(field.validity.badInput||limit!==undefined&&(!/^\d+$/.test(raw)||!Number.isSafeInteger(limit)||limit<1)){
  field.focus()
  return toast(tr("读取上限应为正整数，留空则不限"))
 }
 const body={path,source,format:multi?source:undefined,limit}
 b.disabled=true
 try{
 const check=await api('preflight',body)
 if(top()!==panel)return
 const size=n=>fmt(n/1048576,2)+' MB'
 const p=dialog(tr("导入前检查"),`<div class="fields"><h3>${tr("导入至")} ${esc(libraryLabel(S.meta.name))}</h3><p>${esc(path)}</p><small>${tr("来源")} ${esc(source)} · ${limit?`${tr("最多")} `+fmt(limit)+` ${tr("手")}`:tr("读取全部")}</small>
 ${check.sample?`<div class="notice"><b>${ixText('试读','Sample')} · ${fmt(check.sample.selected)}</b><br>${S.meta.mtt?'GG MTT '+fmt(check.sample.mtt):`PKNG ${fmt(check.sample.wpk)}　PMS ${fmt(check.sample.pms)}　PokerStars ${fmt(check.sample.stars)}`} · ${ixText('通过','Valid')} ${fmt(check.sample.valid)}<br><small>${ixText('仅试读开头。文件夹与压缩包的空间估算可能偏低，写入时会检查磁盘。','Sample only. Folder and archive sizes may be underestimated. Space is monitored during import.')}</small></div>`:''}
 ${check.archiveCount>0?`<div class="notice"><b>${ixText('ZIP（含嵌套）','ZIPs including nested archives')} ${fmt(check.archiveCount)}</b> · ${ixText('最大层数','Max depth')} ${fmt(check.archiveDepth)}<br>${ixText('手牌文件','Hand history files')} ${fmt(check.handFiles)} · ${ixText('展开后','Expanded')} ${size(check.expandedBytes)}</div>`:
 check.directory?`<small>${tr("共")} ${fmt(check.handFiles)} ${tr("个手牌文件")}</small>`:''}
 ${note(`${tr("源文件")} ${size(check.sizeBytes)}<br>${tr("预计临时及新增占用")} ${size(check.estimatedBytes)}<br>${tr("可用空间")} ${size(check.freeBytes)}`)}
 <p>${check.enough?tr("空间估算通过，导入期间请保留源文件。"):`${tr("可用空间不足，预计还差")} `+size(check.estimatedBytes-check.freeBytes)+(english?'.':'。')}</p></div>`,btn('close',tr("返回"))+(check.enough?btn('confirm-import',tr("确认开始"),'','btn solid'):''))
 p.confirmed={op:'import',body:!multi&&check.sourceStamp!=null?{...body,sourceStamp:check.sourceStamp}:body}
 }finally{b.disabled=false}return}
 case 'quick-build':{
  b.disabled=true
  try{watch(await api('prepare-stats',{generation:S.meta.generation,quickOnly:true,rebuildQuick:v==='force'}))}
  finally{b.disabled=false}
  return
 }
 case 'prepare-stats':{const next=await api('prepare-stats',{generation:S.meta.generation});watch(next);return}
 case 'stop-job':{
  const ticket=++watchSeq
  clearTimeout(timer)
  b.disabled=true
  try{
   const update=await api('job-cancel')
   if(ticket===watchSeq)watch(update)
  }finally{if(ticket===watchSeq)watch()}
  return
 }
 default:return false
 }
}

const cashReasons={
 allin_mismatch:ixText('全下标记与剩余筹码不符','All-in marker and remaining stack disagree'),
 summary_fold:ixText('弃牌记录与结算摘要不符','Fold and summary disagree'),
 invalid_blinds:ixText('盲注金额或位置不完整','Missing or invalid blind posts'),
 invalid_amount:ixText('金额无效','Invalid amount'),
 invalid_street:ixText('街道或公共牌顺序错误','Street or board order is inconsistent'),
 invalid_show:ixText('亮牌记录不完整','Incomplete card reveal'),
 invalid_award:ixText('多笔派彩无法唯一归属','Unresolved pot awards'),
 ineligible_award:ixText('获奖者或边池资格不符','Payout is inconsistent with eligible winners'),
 unknown_action:ixText('无法识别行动','Unsupported action'),
 invalid_post:ixText('强制投入不符','Invalid forced contribution'),
 invalid_deal:ixText('发牌记录不符','Inconsistent deal'),
 summary_award:ixText('摘要与实际派彩不符','Summary and payout disagree'),
 summary_board:ixText('摘要与公共牌不符','Summary and board disagree'),
 ambiguous_price:ixText('缺失的下注尺寸有多种合法解，等待同手其他视角','Multiple bet sizes fit. Another view of this hand is needed.'),
 same_hand_alias_conflict:ixText('同桌两人已合并为一个玩家，请解除合并后重试','Two players share an alias at the same table. Unlink them and retry.'),
 conflict:ixText('同一手牌的底牌、行动或结算冲突','Inconsistent cards, action or settlement'),
 action_order:ixText('行动顺序不完整','Incomplete action order'),
 award_mismatch:ixText('派彩与底池无法核平','Payout does not match the pot'),
 unexpected_action:ixText('无法核对行动','Unverified action'),
 missing_action:ixText('缺少必要行动','Missing action'),
 invalid_showdown:ixText('摊牌记录不完整或相互矛盾','Incomplete or inconsistent showdown'),
 invalid_call:ixText('跟注金额与当前下注不符','Call amount does not match the bet'),
 invalid_check:ixText('面对下注不能过牌','Check while facing a bet'),
 invalid_raise:ixText('加注金额无效','Invalid raise amount'),
 card_conflict:ixText('牌张重复或存在冲突','Duplicate or conflicting cards'),
 pot_mismatch:ixText('底池金额与投入不符','Contributions do not match the pot'),
 refund_mismatch:ixText('退回金额不符','Unmatched refund'),
 missing_refund:ixText('缺少未跟注退回记录','Missing uncalled bet return'),
 cashout:ixText('提前兑现结算无法核实','Cashout settlement could not be verified'),
 over_stack:ixText('投入超过起始筹码','Contributions exceed the starting stack'),
 unsupported_post:ixText('无法识别强制下注','Unsupported blind or straddle'),
 missing_section:ixText('缺少牌谱段落','Missing hand history section'),
 missing_total:ixText('缺少底池总额','Missing pot total'),
 missing_rake:ixText('缺少抽水记录','Missing rake'),
 unknown_fee:ixText('含无法核实的费用','Unverified fee'),
 invalid_seat:ixText('座位记录有误','Invalid seat'),
 invalid_cards:ixText('牌张无效','Invalid cards'),
 invalid_summary:ixText('结算摘要无效','Invalid settlement summary'),
 invalid_record:ixText('无法识别完整手牌','Invalid hand record'),
 unsupported_table:ixText('暂不支持此牌桌','Unsupported table'),
 multiple_boards:ixText('多次发牌','Multiple boards'),
 tournament:ixText('暂不支持锦标赛','Unsupported tournament')
}
const cashReason=key=>Object.hasOwn(cashReasons,key)?cashReasons[key]:String(key||'').replaceAll('_',' ')
function cashMessage(s){
 if(!s?.startsWith('Matched ')&&!s?.startsWith('Added '))return s
 const labels={Matched:'其他视角补齐',Recovered:'恢复入库',Skipped:'格式未选或未识别',Conflicts:'冲突',Unreadable:'无法解码',ZeroFilled:'全零文件',RAR:'RAR 需解压',Added:'新增',Duplicates:'重复',Issues:'异常'}
 return s.split(' · ').filter(part=>!part.endsWith(' 0')||part.startsWith('Recovered ')).map(part=>{
  const [key,n]=part.split(' ')
  return (english?(key==='RAR'?translate('Extract RAR separately'):key==='ZeroFilled'?translate('Zero-filled files'):cashReason(key)):labels[key]||cashReason(key))+' '+n
 }).join(' · ')
}
function reopenIssues(){
 try{sessionStorage.setItem('lib-notice','cash-repair')}catch{}
 return location.reload()
}
async function cashIssues(page){
 const owner=top()
 const r=await api('cash-issues',{page})
 if(top()!==owner||importChanged)return
 if(owner?.cashList)close()
 const p=dialog(ixText('异常与修复记录','Issues & repairs'),`<div class="fields">
 ${repairPanel(true)}
 <div class="row"><strong>${ixText('隔离记录','Quarantined records')} · ${fmt(r.total)}</strong>
 <small>${ixText('含重复尝试','Includes retries')}</small><span class="spacer"></span>
 <small>${ixText('已恢复入库的手牌','Recovered hands')} · ${fmt(r.recovered)}</small></div>
 ${r.reasons.length?`<details open><summary>${ixText('当前隔离原因','Current issues')}</summary>${r.reasons.map(x=>`<div class="cash-reason"><span>${esc(cashReason(x.reason))}</span><b>${fmt(x.n)}</b></div>`).join('')}</details>`:''}
 <div class="cash-rows">${r.rows.map(x=>`<div class="lib-row">
 <div class="lib-description"><b>${esc(x.source)}${x.site?' #'+esc(x.site):''}</b><small>${esc(cashReason(x.reason))}</small></div>
 ${btn('cash-record',ixText('原文','Original'),x.id)}</div>`).join('')}</div>
 </div>`,r.total>20?(page>1?btn('cash-issues','←',page-1):'')+fmt(page)+' / '+fmt(Math.ceil(r.total/20))+(r.total>page*20?btn('cash-issues','→',page+1):''):'',true)
 p.cashList=true
 paintRepair()
}
