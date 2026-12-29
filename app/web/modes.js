import {brand,languages,locale,tr,local as L,libraryLabel,macOS} from './i18n.js'
import {esc,fmt,options,api,toast,btn} from './app.js'
import {themeOptions} from './themes.js'
import {updateButton} from './updates.js'

// The chooser is read-only until a card is activated. Display names never identify a library.
export function showModes(root,meta){
 const choices=new Map()
 const panel=mtt=>{
  const mode=mtt?'mtt':'cash',title=mtt?L('多桌锦标赛','Multi-table tournaments'):L('现金桌','Cash games')
  const libs=meta.libraries.filter(l=>!!l.mtt===mtt)
  const recent=libs.find(l=>l.active)||libs.find(l=>l.id===meta.lastModeLibrary?.[mode])||libs.find(l=>l.hands)||libs[0]
  const kinds=mtt?[['+mtt',L('新建 GG 锦标赛库','New GG MTT library')]]:
   [['+gg',L('新建 GG 现金桌库','New GG cash library')],['+stars',L('新建 WPK / PokerStars 库','New WPK / PokerStars library')]]
  const items=libs.map(l=>[l.id,libraryLabel(l.name)+(l.hands==null?'':' · '+fmt(l.hands)+' '+L('手牌','Hands'))])
  choices.set(mode,{libs,kinds})
  return `<section class="mode-panel mode-${mode}">
    <button class="mode-enter" type="button" data-mode="${mode}" aria-describedby="mode-${mode}-label">
     <img src="/mode-${mode}.svg" width="168" height="116" alt="">
     <strong>${mode.toUpperCase()}</strong>
     <span class="mode-name">${esc(title)}</span>
     <span class="mode-formats">${mtt?'GG · NLHE · MTT HUD':'GG · WPK · PokerStars'}</span>
     <span class="mode-arr">${icon('right',21)}</span>
    </button>
    <div class="mode-field">${icon('database',16)}
     <select id="mode-${mode}-label" aria-label="${mode.toUpperCase()} · ${L('牌库','Library')}" title="${L('牌库','Library')}">${options([...items,...kinds],recent?.id||kinds[0][0])}</select>
    </div>
   </section>`
 }
 root.innerHTML=`<div id="mode-home">
   <div class="mode-top"><div class="mode-logo">${emblem()}<b>${brand}</b></div>
   ${themeOptions(true)}
   <select id="mode-language" aria-label="${tr('界面语言')}">${options(languages,locale)}</select>
   ${macOS?btn('mac-quit',icon('power'),'','ib',`title="${tr('退出 Euboulia')}" aria-label="${tr('退出 Euboulia')}"`):''}</div>
   <section class="mode-stage">
    <h1>${L('选择游戏模式','Choose a game mode')}</h1>
    <div class="mode-options">${panel(false)}${panel(true)}</div>
    <p>${L('选择已有牌库，或在下拉菜单中新建牌库。','Choose a library or create one from the menu.')}</p>
   </section>
   <div class="mode-bottom"><small>${esc(meta.version)}</small>${updateButton()}</div>
  </div>`
 document.title=brand
 const home=root.querySelector('#mode-home')
 const language=home.querySelector('#mode-language')
 let busy=false
 async function exclusive(fn){
  if(busy)return
  busy=true
  const controls=home.querySelectorAll('button,select')
  controls.forEach(el=>el.disabled=true)
  try{await fn()}catch(err){
   controls.forEach(el=>el.disabled=false)
   language.value=locale
   busy=false
   toast(err.message)
  }
 }
 language.onchange=()=>exclusive(async()=>{
  await api('language',{language:language.value})
  location.reload()
 })
 for(const card of home.querySelectorAll('[data-mode]')){
  const mode=card.dataset.mode
  const field=home.querySelector('#mode-'+mode+'-label')
  const describe=()=>{field.title=field.selectedOptions[0].textContent}
  field.onchange=describe
  describe()
  card.onclick=()=>exclusive(async()=>{
   const target=field.value,mtt=mode==='mtt'
   const {libs,kinds}=choices.get(mode)
   const lib=libs.find(l=>l.id===target)
   if(lib){
    const active=lib.active?await api('meta'):await api('library-switch',{id:target})
    if(active.library!==target||!!active.mtt!==mtt){
     location.reload()
     return
    }
   }else{
    if(!kinds.some(([k])=>k===target))throw Error(tr('未找到牌库。'))
    const base=mtt?'GG · MTT':target==='+gg'?'GG · CASH':'WPK · PokerStars'
    let name=base
    for(let i=2;meta.libraries.some(l=>l.name===name);i++)name=base+' '+i
    await api('library-new',{name,multi:target!=='+gg',mtt})
    sessionStorage.setItem('lib-notice',mtt?'mtt':'cash')
   }
   history.replaceState(null,'',mtt?'/#/mtt':'/#/overview')
   location.reload()
  })
 }
}
