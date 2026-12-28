import {S, $, api, btn, close, dialog, go, toast, top} from './app.js'
import {brand, english, tr} from './i18n.js'
import {library} from './library.js'

const pick=(zh,en)=>english?en:zh
const chapters=[
 {
  icon:'import', label:pick('导入手牌','Import hands'),
  title:pick('从一份 GG 牌谱开始','Start with a GG hand history'),
  text:pick('打开左下角「牌库管理与导入」，选择 GG 英文现金桌牌谱。多份 TXT 可以直接选文件夹，压缩包请选择最外层 ZIP。','Open Libraries & Import at the bottom left. Choose a folder of English GG cash game TXT files, or select the outermost ZIP file.'),
  action:pick('保留来源名 GG，点「开始导入」。核对手牌文件和磁盘空间后确认，等统计完成再点「查看已发布数据」。','Keep GG as the source and select Start import. Check the files and free space, confirm, then choose View imported data when indexing finishes.'),
  note:pick('牌谱保存在本机。CSV 每行一手，raw 列需要包含完整牌谱。','Hands stay on this device. For CSV, put one complete hand per row in the raw column.'),
  route:'library'
 },
 {
  icon:'sliders',label:pick('选择玩家','Choose players'),
  title:pick('先确认你在看谁的牌','Choose whose hands to review'),
  text:pick('「盈利概览」默认按牌谱中的 Hero 标记汇总。要看指定账号，点「设置 Hero」搜索昵称，或点「选玩家」临时切换。','Overview uses the Hero tags in your hands by default. Use Set Hero to choose an account, or Select player to switch temporarily.'),
  action:pick('点右上角「筛选」，选日期、位置或大盲级别。常用条件可以存到左侧「常用筛选」。','Use Filters at the top right to narrow the dates, positions or stake. Save selections you use often under Saved Filters.'),
  note:pick('全体合计会把同桌输赢相抵。看自己的赢率时，选 Hero 或单个玩家。','At the same table, opposing results cancel out. Choose Hero or a single player for an individual win rate.'),
  route:'/overview'
 },
 {
  icon:'chart',label:tr('盈利概览'),
  title:pick('读懂四条盈利曲线','Read the four graph lines'),
  text:pick('绿线是净盈利，蓝线和红线分别是摊牌与非摊牌盈利，橙线是 All-in EV。点图例可以隐藏或恢复对应曲线。','Green shows net winnings, blue shows showdown winnings, red shows non-showdown winnings and orange shows all-in EV. Click a legend item to toggle its line.'),
  action:pick('点净盈利数字，查看赢率、有效时长和抽水明细。拖动曲线框选一段手牌，再进入「手牌记录」逐手复盘。','Click net winnings for rates, active time and rake. Drag across the graph to select a range, then open Hand History to review those hands.'),
  note:pick('基础和 Extra 按个人净出资占比分摊。净盈利已扣除抽水。','Base and Extra rake are allocated by net contribution. Net winnings already include rake.'),
  route:'/overview'
 },
 {
  icon:'layout',label:pick('玩家统计','Player stats'),
  title:pick('从数据找到值得复盘的行动','Inspect decisions by street'),
  text:pick('左侧「玩家统计 Popup」沿用当前筛选。要单看一位对手的全库数据，在「玩家与分组」点他的名字。','Player Stats Popup uses the current filters. For one opponent’s full history, click their name in Players & Groups.'),
  action:pick('点数字看定义和样本。切换到「行动线」，选 SRP 或 3Bet Pot。比如 B → X → B 就是翻牌下注、转牌过牌、河牌再下注。','Click a number for its definition and sample. Under Action lines, choose SRP or 3Bet Pot. B → X → B means bet the flop, check the turn, then bet the river.'),
  note:pick('小字是机会数。橙色小字表示不足 30 次，横线表示没有适用机会。','Small numbers count opportunities. Orange means fewer than 30. A dash means no eligible opportunity.'),
  route:'/popup'
 },
 {
  icon:'cards',label:pick('逐手复盘','Review hands'),
  title:pick('找到一手牌，按街回放','Replay a hand street by street'),
  text:pick('在「手牌记录」输入 # 加完整牌号，或输入 AKs、22 等起手牌。点击结果，依次查看翻前、翻牌、转牌和河牌的行动。','Search Hand History with # followed by a full hand ID, or enter a starting hand such as AKs or 22. Open a result and step through each street.'),
  action:pick('点「牌桌回放」播放或暂停，也可拖动进度或直接跳街。在「线路分析」点步骤序号设定目标，运行后展开「手牌明细」，可直接回到目标动作。','Use Table replay to play, pause, seek or jump streets. In Line Analysis, click a step number to set your target. Run the line and expand Hand list to replay that decision.'),
  note:pick('左下角「使用教程」可随时重看。换电脑时先退出软件，再备份整个 local 文件夹。','Reopen this guide at the bottom left. Before moving computers, quit the app and back up the entire local folder.'),
  route:'/hands'
 }
]
const guideKey='guide-step'
export function resumeGuide(){
 const saved=sessionStorage.getItem(guideKey)
 sessionStorage.removeItem(guideKey)
 if(saved!==null||!S.meta.guideSeen)showGuide(Number(saved)||0)
}

function illustration(step){
 const chip=(key,label)=>`<span class="guide-chip">${icon(key,18)}${label}</span>`
 const arrow=icon('right',16)
 switch(step){
 case 0:return chip('cards','TXT / ZIP / CSV')+arrow+chip('database',tr('本地牌库'))+arrow+chip('chart',tr('盈利概览'))
 case 1:return chip('spade','Hero')+chip('date',tr('全部时间'))+chip('sliders',tr('筛选'))
 case 2:return `<svg viewBox="0 0 320 78" fill="none" stroke-width="2" stroke-linejoin="round">
 <path d="M4 16H316M4 38H316M4 60H316" stroke="var(--stroke)" stroke-width="1" stroke-dasharray="3 4"/>
 <path stroke="var(--sd)" d="M4 48L43 38 82 42 121 21 160 24 199 13 238 22 277 10 316 5"/>
 <path stroke="var(--ns)" d="M4 48L43 50 82 55 121 53 160 59 199 64 238 60 277 66 316 68"/>
 <path stroke="var(--net)" d="M4 48L43 40 82 49 121 26 160 35 199 29 238 34 277 28 316 25"/>
 <path stroke="var(--ev)" stroke-dasharray="5 3" d="M4 48L43 40 82 43 121 32 160 30 199 34 238 28 277 22 316 16"/></svg>`
 case 3:return ['B','X','B'].map((code,i)=>`<span class="guide-move"><strong>${code}</strong>${['Flop','Turn','River'][i]}</span>`).join(arrow)
 case 4:return chip('search','AKs')+arrow+'<span class="guide-cards"><b>A♠</b><b>K♠</b></span>'+arrow+chip('star',tr('只看收藏'))
 }
}

export function showGuide(start=0){
 if(top())return
 const panel=dialog(tr('使用教程'),'')
 panel.classList.add('guide-shade')
 const box=$('.drawer',panel)
 box.classList.add('guide')
 let step=chapters[start]?start:0
 const jump=btn('guide-language',english?'简体中文':'English','','quiet')
 box.innerHTML=`<header>${emblem()}<strong>${brand}</strong><span class="spacer"></span>${jump}
 ${btn('close',icon('close'),'','ib',`aria-label="${tr('关闭')}"`)}</header>
 <div class="guide-body"><nav aria-label="${tr('使用教程')}"><h2>${tr('使用教程')}</h2>
 ${chapters.map((c,i)=>btn('guide-step',icon(c.icon,17)+'<span>'+c.label+'</span>',i,'guide-step',`aria-label="${c.label}"`)).join('')}</nav>
 <article aria-live="polite" aria-atomic="true"></article></div>
 <footer>${btn('close',pick('跳过教程','Skip guide'),'','quiet guide-skip')}<span class="spacer"></span>
 ${btn('guide-back',pick('上一步','Back'))}${btn('guide-next','','','btn solid')}</footer>`
 panel.onDismiss=()=>{
  if(!S.meta.guideSeen)api('guide-seen').then(()=>{S.meta.guideSeen=true}).catch(e=>toast(e.message))
 }
 const next=$('[data-act=guide-next]',box),back=$('[data-act=guide-back]',box)
 function paint(){
  const c=chapters[step],last=step===chapters.length-1
  box.querySelectorAll('.guide-step').forEach((b,i)=>b.setAttribute('aria-current',i===step?'step':'false'))
  const action=step===0?pick('去导入','Import hands'):pick('打开此页','Open page')
  const link=(step===0||S.meta.hands)&&!last?btn('guide-open',action+icon('arrowout',14),'','quiet'):''
  $('article',box).innerHTML=`<div class="guide-preview" aria-hidden="true">${illustration(step)}</div>
   <div class="guide-caption"><span>${step+1} / ${chapters.length}　·　${c.label}</span>${link}</div>
   <h2>${c.title}</h2><p>${c.text}</p><p>${c.action}</p><div class="guide-tip">${icon('info',15)}<span>${c.note}</span></div>`
  back.disabled=step===0
  $('.guide-skip',box).textContent=last?tr('关闭'):pick('跳过教程','Skip guide')
  next.innerHTML=last?(S.meta.hands?pick('查看手牌','View hands'):pick('去导入手牌','Import hands')):pick('下一步','Next')+icon('next',16)
  $('.guide-body',box).scrollTop=0
 }
 function open(){
  close()
  if(!S.meta.hands||step===0)library()
  else go(chapters[step].route)
 }
 function move(n){
  if(!chapters[n])return
  step=n
  paint()
  if(document.activeElement===document.body||document.activeElement===back&&back.disabled)next.focus()
 }
 box.addEventListener('click',async e=>{
  const b=e.target.closest('button')
  if(!b||b.disabled||!b.dataset.act?.startsWith('guide-'))return
  e.stopPropagation()
  switch(b.dataset.act){
  case 'guide-step':move(Number(b.dataset.v));break
  case 'guide-back':move(step-1);break
  case 'guide-open':open();break
  case 'guide-next':step===chapters.length-1?open():move(step+1);break
  case 'guide-language':
   b.disabled=true
   try{
    await api('language',{language:english?'zh-CN':'en'})
    if(panel.isConnected)sessionStorage.setItem(guideKey,String(step))
    location.reload()
   }catch(err){b.disabled=false;toast(err.message)}
   break
  default:return
  }
 })
 box.addEventListener('keydown',e=>{
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
   e.preventDefault()
   move(step+(e.key==='ArrowRight'?1:-1))
   $('.guide-step[aria-current=step]',box).focus()
  }
 })
 paint()
 next.focus({preventScroll:true})
}
