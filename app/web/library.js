import {tr,english,libraryLabel} from './i18n.js'
import {S,$,btn,esc,fmt,pct,note,dialog,api,top,close,toast} from './app.js'
let timer,job
const states={running:tr("进行中"),done:tr("完成"),failed:tr("失败"),cancelled:tr("已取消"),idle:tr("空闲")}
const ixText=(zh,en)=>english?en:zh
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
 return `<div class="fields"><strong>${esc(heading)} · ${esc(j.message)}</strong><small>${counts}${tr("用时")} ${fmt(j.elapsed,1)} ${tr("秒")}</small>${time?'<small>'+time+'</small>':''}${detail}${running?btn('stop-job',j.committed?tr("停止构建，保留手牌"):tr("取消任务")):finished?btn('reload',tr("查看已发布数据"),'','btn solid'):''}</div>`
}
export function watch(next){
 if(next)job=next
 job??=S.meta.job
 clearTimeout(timer)
 if(!job)return
 if(next&&job.state==='done'&&job.added>0&&job.tourPending&&!S.meta.tourSeen&&job.library===S.meta.library){
  sessionStorage.setItem('after-import','1')
  return location.reload()
 }
 const t=$('#job-label'),view=$('#task-status')
 if(t)t.textContent=job.state==='running'?(job.committed?tr("构建中 · 已入库"):`${tr("导入中 ·")} `+fmt(job.seen)):tr("牌库管理与导入")
 if(view)view.innerHTML=status(job)
 if(next&&job.state==='done'&&job.library===S.meta.library&&!job.added&&job.quickIndex){
  S.meta.quickIndex=job.quickIndex
  const index=$('#quick-index-status')
  if(index)index.innerHTML=quickStatus(S.meta)
 }
 for(const b of document.querySelectorAll('[data-act=quick-build],[data-act=prepare-stats]'))b.disabled=job.state==='running'
 if(job.state==='running')timer=setTimeout(async()=>{try{const r=await api('job');watch(r);if(r.state!=='running')toast(r.message||states[r.state])}catch(e){toast(e.message);timer=setTimeout(()=>watch(),3000)}},1100)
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
 return `<div class="lib-row"><div class="lib-description"><b>${esc(libraryLabel(l.name))}</b><small>${fmt(l.hands)} ${tr("手 ·")} ${diskSize(l.bytes)}${deleted?' · '+esc(l.at.slice(0,10)):''}</small></div>${open}${remove}</div>`
}
function confirmLibrary(id,purge){
 const m=S.meta,l=(purge?m.trash:m.libraries).find(x=>x.id===id)
 const next=m.libraries.find(x=>!x.active)
 const after=l.active?(next?tr("将切换至「")+esc(libraryLabel(next.name))+(english?'”. ':'」。'):tr("将自动新建一个空牌库。")):''
 const heading=purge?tr("永久删除牌库？"):tr("删除牌库？")
 const text=purge?tr("手牌、玩家组、收藏和已保存的筛选都会从本机删除，无法撤销。"):tr("牌库将移入「最近删除」，可随时恢复。")+after+tr("永久删除后才会释放磁盘空间。")
 const p=dialog(heading,`<div class="fields"><div class="lib-description"><h3>${esc(l.name)}</h3><small>${fmt(l.hands)} ${tr("手 ·")} ${diskSize(l.bytes)}</small></div><p>${text}</p>${note(tr("保留原始 TXT、ZIP、CSV。"))}${purge?`<label>${tr("输入完整牌库名称以确认")}<input id="lib-confirm" autocomplete="off" spellcheck="false"></label>`:''}</div>`,btn('close',tr("取消"))+btn('lib-submit',purge?tr("永久删除"):tr("移入最近删除"),id,'btn lib-danger',purge?'disabled':''))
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
 <div class="row"><input id="lib-name" placeholder="${tr("新牌库名称")}" maxlength="64">${btn('new',tr("新建空库"))}</div>
 <hr><h3>${tr("导入本地手牌")}</h3><p>${tr("可直接选择文件夹递归导入 TXT、CSV。单文件支持 GG Poker Hand 格式的 TXT、UTF-8 CSV 或多层 ZIP。选择最外层 ZIP 即可，软件会自动读取各层手牌并去重，保留源文件。CSV 每行一手，raw 为完整牌谱，account_ids 为可选的座位与稳定账号 JSON 映射。")}</p>
 <div class="row"><input id="file-path" placeholder="${tr("本机文件的完整路径")}">${btn('browse',tr("选择文件"),'file')}${btn('browse',tr("选择文件夹"),'folder')}</div>
 <div class="row"><label>${tr("来源名称")}<input id="source-name" value="GG"></label><label>${tr("最多读取手数")}<input type="number" min="1" id="limit" placeholder="${tr("不限")}"></label></div>
 <small>${tr("同来源的精确标签共用统计。请为不同来源指定不同名称。导入期间保留已发布数据，取消后可从头重试。")}</small>
 ${btn('start-job',tr("开始导入"),'','btn solid')}
 ${m.formats?.sqlite===3 && m.hands?btn('prepare-stats',tr("补建统计索引")):''}
 <div id="quick-index-status">${quickStatus(m)}</div>
 <div class="notice" id="task-status">${tr("暂无任务")}</div>
 <details><summary>${tr("最近导入记录")}</summary><div id="batches">${tr("读取中…")}</div></details></div>`,'',true)
 watch()
 api('batches').then(r=>$('#batches',panel).innerHTML=r.rows.map(x=>`<div class="notice">${esc(x.filename)} · ${esc(x.started)}<br>${esc(states[x.status]||x.status)}　${tr("新增")} ${fmt(x.added)}　${tr("重复")} ${fmt(x.duplicates)}　${tr("异常")} ${fmt(x.errors)}<p>${esc(x.message)}</p></div>`).join('')||tr("暂无导入记录")).catch(e=>$('#batches',panel).textContent=e.message)
}
export async function taskAction(a,v,b){
 const val=k=>$('#'+k,top())?.value.trim().replace(/^"|"$/g,'')
 switch(a){
 case 'library':return library()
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
 case 'confirm-import':{const {op,body}=top().confirmed;b.disabled=true;try{const next=await api(op,body);close();watch(next)}finally{b.disabled=false}return}
 case 'start-job':{
 const path=val('file-path'),source=val('source-name'),limit=+val('limit')
 if(!path||!source)return toast(tr("请填写文件路径和来源"))
 if(limit<0||!Number.isInteger(limit))return toast(tr("读取上限应为正整数，留空则不限"))
 const body={path,source,limit:limit||undefined}
 b.disabled=true
 try{
 const check=await api('preflight',body)
 const size=n=>fmt(n/1048576,2)+' MB'
 const p=dialog(tr("导入前检查"),`<div class="fields"><h3>${tr("导入至")} ${esc(libraryLabel(S.meta.name))}</h3><p>${esc(path)}</p><small>${tr("来源")} ${esc(source)} · ${limit?`${tr("最多")} `+fmt(limit)+` ${tr("手")}`:tr("读取全部")}</small>
 ${check.directory?`<small>${tr("共")} `+fmt(check.handFiles)+` ${tr("个手牌文件")}</small>`:''}
 ${check.archiveCount?`<small>${tr("共")} ${fmt(check.archiveCount)} ${tr("个 ZIP · 最深")} ${check.archiveDepth} ${tr("层 ·")} ${fmt(check.handFiles)} ${tr("个手牌文件 · 展开")} ${size(check.expandedBytes)}</small>`:''}
 ${note(`${tr("源文件")} ${size(check.sizeBytes)}<br>${tr("预计临时及新增占用")} ${size(check.estimatedBytes)}<br>${tr("可用空间")} ${size(check.freeBytes)}`)}
 <p>${check.enough?tr("空间估算通过，导入期间请保留源文件。"):`${tr("可用空间不足，预计还差")} `+size(check.estimatedBytes-check.freeBytes)+(english?'.':'。')}</p></div>`,btn('close',tr("返回"))+(check.enough?btn('confirm-import',tr("确认开始"),'','btn solid'):''))
 p.confirmed={op:'import',body}
 }finally{b.disabled=false}return}
 case 'quick-build':{
  b.disabled=true
  try{watch(await api('prepare-stats',{generation:S.meta.generation,quickOnly:true,rebuildQuick:v==='force'}))}
  finally{b.disabled=false}
  return
 }
 case 'prepare-stats':{const next=await api('prepare-stats',{generation:S.meta.generation});watch(next);return}
 case 'stop-job':await api('job-cancel');return watch(await api('job'))
 default:return false
 }
}
