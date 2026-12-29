import {S, $, api, btn, close, dialog, go, toast, top, options} from './app.js'
import {brand, tr, macOS, macHome,local as pick,languages,locale} from './i18n.js'
import {library} from './library.js'

const intro=[
 {
  icon:'import', label:pick('导入手牌','Import hands'),
  title:pick('选择牌库和牌谱格式','Choose a library for your hands'),
  text:pick('打开左下角「牌库管理与导入」。GG 现金桌、GG 锦标赛和 WPK / PokerStars 分别建库。导入比赛牌谱时请选择「新建 GG 锦标赛库」。','Open Libraries & Import. Use separate libraries for GG cash, GG tournaments and WPK / PokerStars. For tournament histories, choose New GG MTT library.'),
  action:pick('选择 TXT、文件夹或最外层 ZIP，点「开始导入」。核对文件和磁盘空间后确认，完成后点「查看已发布数据」。','Choose a TXT file, folder or outermost ZIP. Select Start import, check the files and disk space, then confirm. Choose View imported data when ready.'),
  note:pick('GG 现金桌可选整个文件夹，一次导入多个 ZIP、TXT 和含完整牌谱 raw 列的 CSV。RAR 请先解压。牌谱保存在本机。','For GG cash, select a folder to import multiple ZIPs, TXT files and CSVs with full histories in the raw column. Extract RAR files first. Hands stay on this device.'),
  route:'library'
 },
 {
  icon:'sliders',label:pick('选择玩家','Choose players'),
  title:pick('先确认你在看谁的牌','Choose whose hands to review'),
  text:pick('共享牌谱里可能有多个导出视角。请在「盈利概览」点「设置 Hero」指定自己的昵称，也可点「选玩家」临时切换。','Shared histories can contain several viewpoints. Use Set Hero in Overview to choose your account, or Select player to switch temporarily.'),
  action:pick('点右上角「筛选」，选日期、位置或大盲级别。常用条件可以存到左侧「常用筛选」。','Use Filters at the top right to narrow the dates, positions or stake. Save selections you use often under Saved Filters.'),
  note:pick('全体合计会把同桌输赢相抵。看自己的赢率时，选 Hero 或单个玩家。','At the same table, opposing results cancel out. Choose Hero or a single player for an individual win rate.'),
  route:'/overview'
 },
 {
  icon:'chart',label:tr('盈利概览'),
  title:pick('读懂四条盈利曲线','Read the four graph lines'),
  text:pick('绿线是净盈利，蓝线和红线分别是摊牌与非摊牌盈利，橙线是 All-in EV。点图例可以隐藏或恢复对应曲线。','Green shows net winnings, blue shows showdown winnings, red shows non-showdown winnings and orange shows all-in EV. Click a legend item to toggle its line.'),
  action:pick('曲线下方可按级别、位置、月份和平台查看明细。点某行筛选，也可拖动曲线选区复盘。','Compare stakes, positions, months and rooms under the chart. Select a row to filter or drag on the chart to review a range.'),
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
  note:macOS?pick('可在左下角重看教程。迁移前点「设置」旁的电源键退出，再备份整个 ','Reopen the guide at the bottom left. Use the power button next to Settings to quit before backing up ')+macHome:
   pick('左下角「使用教程」可随时重看。换电脑时先退出软件，再备份整个 local 文件夹。','Reopen this guide at the bottom left. Before moving computers, quit the app and back up the entire local folder.'),
  route:'/hands'
 }
]
function example(step){
 const examples=[
  ['TXT / ZIP','import','library'],['Hero','layers','group'],['BB','chart','EV'],['Base + Extra','date','bb/100'],
  ['Hero','sliders','BB'],['BB','flow','BTN · 3-Bet'],['X · B','flow','C · X'],['VPIP','layout','PFR'],
  ['CO','bars','BTN'],['A♠ K♠','cards','▶'],[macOS?'Euboulia':'local','database','backup']
 ]
 const [a,i,b]=examples[step]
 const label=x=>({library:pick('本地牌库','Library'),group:pick('分组','Group'),backup:pick('备份','Backup')})[x]||x
 return '<span class="guide-chip">'+label(a)+'</span>'+icon(i,22)+'<span class="guide-chip">'+label(b)+'</span>'
}
const tour=[
 ['database','/overview','核对数据','Check import','先核对牌库和样本','Check the library and sample',
  '左上角的牌库名决定当前数据来源。在左下角打开「牌库管理与导入」，查看本批新增、重复和异常手数。若统计索引未完成，先补建再分析。','The library name at the top identifies your data. Open Libraries & Import to check new hands, duplicates and errors. Finish any pending index build before analysis.',
  '回到盈利概览，先选 Hero 和全部时间。没有 Hero 标记时，改用「选玩家」找到自己的显示名。','On Overview, start with Hero and All time. If the histories lack Hero tags, select your screen name instead.',
  '切换牌库会改变分析范围。按右上角的玩家和日期核对结果。','Changing libraries changes the sample. Check the player and dates at the top.'],
 ['layers','/players','玩家与分组','Players & groups','区分账号、分组与全池','Choose an account, a group or the pool',
  '打开「玩家与分组」，搜索昵称。点名字看单人统计，或把多名玩家加入同一组，再从顶部玩家选择器切换到该组。','Search Players & Groups by name. Click a name for individual stats, or group players and choose the group in the top selector.',
  '用 Hero 管理自己的账号。选择全体合计可以研究整个牌池，选单人则只统计该玩家的结果。','Use Hero for your own accounts. Select the pool for population analysis, or one player to isolate their results.',
  '同桌玩家的输赢会相抵。匿名显示名可能无法唯一识别真人。','Opposing results can cancel out. Anonymous labels may not identify unique people.'],
 ['chart','/overview','盈利与 EV','Profit & EV','把四条曲线放在一起读','Read all four lines together',
  '绿线为净盈利，蓝线为摊牌，红线为非摊牌，橙线为 All-in EV。点图例可隐藏单条曲线。','Green is net winnings, blue is showdown, red is non-showdown and orange is all-in EV. Toggle a legend item to hide a line.',
  '拖动框选波动大的区间，再看手牌记录。比较不同级别时切换到 BB，核对 bb/100 和已知样本。','Drag over a swing and open Hand History. Use BB to compare stakes. Check bb/100 alongside the number of known results.',
  'EV 反映全下后的权益调整。缺少结算信息时注意小计标记。','EV adjusts all-in outcomes for equity. Look for subtotal labels when results are incomplete.'],
 ['date','/overview','抽水与手速','Rake & pace','看自己承担的费用和有效时长','Review your rake and pace',
  '点净盈利数字查看明细。基础和 Extra 按每人对底池的净出资占比分摊。全池的 bb/100 以玩家手数为分母。','Open the net winnings details. Base and Extra rake are split by each player’s net contribution. Pool rates use player-hands.',
  '选择个人和日期，对照有效时长与每小时手数。多桌同时打的时间不会按桌数重复累加。','Choose a player and dates to compare active time with hands per hour. Simultaneous tables do not multiply playing time.',
  '净盈利已经扣除了抽水，无需再减一次。','Net results already include rake. Do not subtract it twice.'],
 ['sliders','/overview','筛选与收藏','Saved filters','先定范围，再选决策','Start with the sample',
  '用顶部筛选限制日期、级别、位置、筹码和摊牌条件。把经常看的范围保存到左侧「常用筛选」。','Use the top filters to narrow dates, stakes, positions, stacks and showdown status. Save frequent selections in the sidebar.',
  '在线路分析里还能保存快捷组合。它保存场景和动作，应用时沿用顶部玩家和日期。','Line Analysis also saves quick presets. These store spots and actions while retaining the current player and dates.',
  '结果为空时，先检查顶部条件是否和当前场景冲突。','For empty results, check for conflicting global filters.'],
 ['flow','/research/lines','快捷筛选','Quick filters','试一次 BB 对 BTN 的 3-Bet','Try BB vs BTN 3-bets',
  '在「快捷筛选」选盲位预设，或手动选我方 BB、开池 BTN、翻前 3-Bet。先看机会数，再看命中和频率。','Choose a blind preset, or set our seat to BB, opener to BTN and select 3-Bet preflop. Compare opportunities with hits and frequency.',
  '选择「全部」取消场景限制。翻后试试 vs C-Bet，限定 IP 或 OOP，再按下注前底池百分比自定义区间。大库选好后点查询。','All clears the spot. Try vs C-Bet postflop, select IP or OOP and enter a range as a percentage of the pot before the bet. Run the query explicitly on large libraries.',
  'GG 支持六人桌，WPK / PokerStars 支持 2–9 人。ST 是抓盲，翻前最后行动。翻后限加注后单挑，按翻后顺序判断 IP/OOP。','GG covers six-handed games. WPK / PokerStars covers 2–9 seats. ST closes preflop. Postflop uses raised heads-up pots. IP/OOP follows postflop order.','quick'],
 ['sliders','/research/lines','手动线路','Manual lines','逐街搭出一条行动线','Build a decision sequence',
  '在「手动线路」载入 X-XC33-D75。目标是河牌领打，观察转牌面对下注时的牌力，从转牌跟注开始计算动作收益。','Load X-XC33-D75 in Manual lines. Target the river lead, observe the hand facing the turn bet and count action profit from the turn call.',
  '运行分析，查看转牌牌力与河牌变化的交叉表。切换格内指标，点格子核对手牌。编辑步骤时可设置多个尺寸区间、加注倍数、剩余 SPR 和全下。','Run the line to compare turn hands by river change. Switch metrics and click any populated cell for hands. Edit a step to set multiple ranges, raise multiples, remaining SPR or all-in status.',
  '示例包含事后亮牌。添加后续动作时默认看完整线路，点「逐步核查」看每步样本。右键可移除条件或步骤。','This example includes later reveals. Adding a response selects Full line. Use Check filters to inspect each step. Right-click a filter or step number to remove it.','manual'],
 ['layout','/popup','玩家统计','Player stats','用机会数判断百分比','Read percentages in context',
  '先看 VPIP、PFR 和 3-Bet，再看 WTSD、W$SD 与 WWSF，分别了解入池、加注、摊牌和见翻牌后的赢牌情况。','Start with VPIP, PFR and 3-Bet. WTSD tracks showdown frequency after seeing a flop, W$SD tracks wins at showdown, and WWSF tracks wins after seeing a flop.',
  '在位置表和翻后行动线之间比较。观察单加注底池和 3-Bet 底池时，注意分母不同。','Compare seats and postflop lines. Single-raised and 3-bet pots use different sets of opportunities.',
  '小字是机会数，橙色提示样本不足 30 次。横线表示没有适用机会。','Small numbers show opportunities. Orange flags fewer than 30. A dash means no eligible opportunity.'],
 ['bars','/positions','位置表现','Positions','从输赢找到要复盘的位置','Find a seat to investigate',
  '用同一时间和级别比较各位置的手数、净盈利与赢率。先看样本量，再判断差异。','Compare hands, winnings and rates by seat at the same stakes and dates. Check sample sizes first.',
  '例如大盲损失较多，可以回到快捷筛选，比较 BB 对 BTN 和 BB 对 SB，分别查看跟注与再加注。','For a large big-blind loss, compare BB vs BTN with BB vs SB in Quick filters and separate calls from raises.',
  '盲位有强制投入，直接和按钮位比较盈利容易误判。','Blinds are forced bets. Compare like positions before drawing conclusions.'],
 ['cards','/hands','手牌与回放','Hands & replay','从统计回到一手牌','Replay a decision',
  '在手牌记录用 # 加完整牌号定位，或输入 AKs、22 等起手牌。打开一手，查看筹码、每街底池、公共牌与结算。','In Hand History, enter # and a full hand ID or a class like AKs or 22. Open a hand to review stacks, pots, boards and results.',
  '切到牌桌回放，播放、暂停、拖动进度或跳街。从快捷筛选的「命中手牌」进入，会直接定位到目标动作。','Use Table replay to play, pause, seek or jump streets. Open a hit in Quick filters to jump directly to that decision.',
  '收藏关键手牌，之后可以只看收藏。','Star interesting hands and filter to favorites later.'],
 ['settings','/hands','导出与备份','Export & backup','留好牌库，随时回来复盘','Keep your data and return to review',
  '在手牌记录里核对范围后导出。导出的记录可能含有牌号和玩家名，分享前请检查。','Check the sample before exporting hands. Review exports for player names and hand IDs before sharing.',
  macOS?'左下角「设置」可切换语言、在访达中打开工作区和退出。升级前退出软件并备份整个工作区。在「检查更新」可关闭每日检查。':'左下角「设置」切换中英文。在「检查更新」可关闭每日检查。升级前备份整个 local 文件夹。旧库可在导入页补建快捷索引。',
  macOS?'Settings lets you change languages, open your workspace in Finder and quit. Quit before backing up the workspace. Disable daily checks in Check for updates.':'Switch languages in Settings. Disable daily checks in Check for updates. Back up local before upgrading. For older libraries, build the quick index in Libraries & Import.',
  '导出结果不能替代完整牌库备份。','Keep a full library backup in addition to exports.']
].map(([icon,route,zh,en,a,b,c,d,e,f,g,h,mode])=>({icon,route,label:pick(zh,en),title:pick(a,b),text:pick(c,d),action:pick(e,f),note:pick(g,h),mode}))
const guideKey='guide-step'
export function resumeGuide(){
 const saved=sessionStorage.getItem(guideKey)
 sessionStorage.removeItem(guideKey)
 const after=sessionStorage.getItem('after-import')
 sessionStorage.removeItem('after-import')
 if(!S.meta.tourSeen&&(after||S.meta.tourPending)&&S.meta.hands)return showGuide(0,2,true)
 if(saved!==null||!S.meta.guideSeen)showGuide(Number(saved)%100||0,Number(saved)>=100?2:1)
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

function guideChapters(part){
 const chapters=(part===2?tour:intro).map((chapter,index)=>({...chapter,index}))
 if(!S.meta.mtt)return chapters
 const preview=(a,key,b)=>`<span class="guide-chip">${a}</span>${icon(key,22)}<span class="guide-chip">${b}</span>`
 const importMTT={...intro[0],preview:preview('TXT / ZIP','import','GG · MTT'),
  text:pick('选择 GG 锦标赛 TXT、ZIP 或文件夹。每手按当时大盲折算，前注计入底池。','Choose GG tournament TXT files, ZIPs or a folder. Each hand uses its own blind level. Antes count toward the pot.'),
  note:pick('本库只统计比赛筹码，无法从手牌推算奖金、赏金或投资回报率。','Tournament chips only. Hand histories cannot determine payouts, bounties or ROI.')}
 const overview={icon:'trophy',route:'/mtt',label:pick('赛事概览','Tournaments'),title:pick('锦标赛概览','Tournament overview'),
  preview:preview('GG · MTT','chart','Chip EV'),
  text:pick('选 Hero 或单个玩家查看筹码盈亏。每手按该级别的大盲折算为 BB。','Choose Hero or one player to review chip results. Each hand uses the big blind at that level.'),
  action:pick('点击赛事名称或盲注级别，再打开手牌记录或 MTT HUD，只看对应范围。','Select a tournament or blind level to filter Hand History and MTT HUD.'),
  note:importMTT.note}
 const hud={icon:'layout',route:'/mtt-hud',label:'MTT HUD',title:tour[7].title,
  preview:preview('BB','bars','MTT HUD'),
  text:pick('选择开局筹码深度（BB），再按位置比较开推、再推和跟推。','Choose a starting stack in BB, then compare open shoves, reshoves and calls by position.'),
  action:pick('先看百分比下方的命中数和机会数。点「全部深度」返回完整样本。','Check hits and opportunities under each percentage. Select All stacks to restore the full sample.'),
  note:tour[4].note}
 if(part===1)return [importMTT,overview,hud,chapters[4]]
 return [overview,hud,chapters[1],{...chapters[4],route:'/mtt'},
  {...chapters[5],note:chapters[4].note},chapters[6],chapters[9],chapters[10]]
}

export function showGuide(start=0,part=1,automatic=false){
 if(top())return
 const chapters=guideChapters(part)
 if(automatic){
  S.meta.tourSeen=true
  api('guide-seen',{part:2}).then(()=>{S.meta.guideSeen=true}).catch(e=>{S.meta.tourSeen=false;toast(e.message)})
 }
 const panel=dialog(tr('使用教程'),'')
 panel.classList.add('guide-shade')
 const box=$('.drawer',panel)
 box.classList.add('guide')
 if(part===2)box.classList.add('tour')
 let step=chapters[start]?start:0
 const jump=`<select id="guide-language" aria-label="${tr('界面语言')}" class="quiet">${options(languages,locale)}</select>`
 box.innerHTML=`<header>${emblem()}<strong>${brand}</strong><span class="spacer"></span>${jump}
 ${btn('close',icon('close'),'','ib',`aria-label="${tr('关闭')}"`)}</header>
 <div class="guide-body"><nav aria-label="${tr('使用教程')}"><div class="guide-parts">${[pick('入门','Start'),pick('导入后','Review')].map((label,i)=>btn('guide-part',(i+1)+' · '+label,i+1,i+1===part?'btn lit':'quiet')).join('')}</div>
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
  const action=c.route==='library'?pick('去导入','Import hands'):pick('打开此页','Open page')
  const link=(step===0||S.meta.hands)&&!last?btn('guide-open',action+icon('arrowout',14),'','quiet'):''
  $('article',box).innerHTML=`<div class="guide-preview" aria-hidden="true">${c.preview||(part===2?example(c.index):illustration(c.index))}</div>
   <div class="guide-caption"><span>${step+1} / ${chapters.length}　·　${c.label}</span>${link}</div>
   <h2>${c.title}</h2><p>${c.text}</p><p>${c.action}</p><div class="guide-tip">${icon('info',15)}<span>${c.note}</span></div>`
  $('article',box).scrollTop=0
  $('.guide-step[aria-current=step]',box).scrollIntoView({block:'nearest',inline:'nearest'})
  back.disabled=step===0
  $('.guide-skip',box).textContent=last?tr('关闭'):pick('跳过教程','Skip guide')
  next.innerHTML=last?(S.meta.hands?pick('查看手牌','View hands'):pick('去导入手牌','Import hands')):pick('下一步','Next')+icon('next',16)
  $('.guide-body',box).scrollTop=0
 }
 function open(){
  close()
  const c=chapters[step]
  if(!S.meta.hands||c.route==='library')library()
  else{
   if(c.mode)sessionStorage.setItem('lesson-mode',c.mode)
   go(c.route)
  }
 }
 function move(n){
  if(!chapters[n])return
  step=n
  paint()
  if(document.activeElement===document.body||document.activeElement===back&&back.disabled)next.focus()
 }
 $('#guide-language',box).addEventListener('change',async e=>{
  const select=e.currentTarget
  select.disabled=true
  try{
   await api('language',{language:select.value})
   if(panel.isConnected)sessionStorage.setItem(guideKey,String(step+(part===2?100:0)))
   location.reload()
  }catch(err){select.value=locale;select.disabled=false;toast(err.message)}
 })
 box.addEventListener('click',async e=>{
  const b=e.target.closest('button')
  if(!b||b.disabled||!b.dataset.act?.startsWith('guide-'))return
  e.stopPropagation()
  switch(b.dataset.act){
  case 'guide-part':if(Number(b.dataset.v)!==part){close();showGuide(0,Number(b.dataset.v))}break
  case 'guide-step':move(Number(b.dataset.v));break
  case 'guide-back':move(step-1);break
  case 'guide-open':open();break
  case 'guide-next':step===chapters.length-1?open():move(step+1);break
  default:return
  }
 })
 box.addEventListener('keydown',e=>{
  if(e.target.tagName==='SELECT')return
  if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
   e.preventDefault()
   move(step+(e.key==='ArrowRight'?1:-1))
   $('.guide-step[aria-current=step]',box).focus()
  }
 })
 paint()
 next.focus({preventScroll:true})
}
