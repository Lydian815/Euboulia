import {local as L} from './i18n.js'

const themes=[
 ['sand',L('暖砂','Warm sand')],
 ['forest',L('雾松绿','Pine mist')],
 ['rose',L('浅玫瑰','Soft rose')],
 ['midnight',L('深夜蓝','Midnight blue')],
 ['graphite',L('石墨紫','Graphite violet')],
 ['carbon',L('炭灰黑','Carbon black')]
]
const root=document.documentElement
export function themeOptions(compact=false){
 const title=L('外观','Appearance')
 return `<div class="theme-picker${compact?' mini':''}" role="group" aria-label="${title}">
  ${compact?'':`<strong>${title}</strong>`}
  <div class="theme-options">${themes.map(([key,name])=>`<button type="button" data-theme-choice="${key}" aria-pressed="${key===root.dataset.theme}" title="${name}" aria-label="${name}">
   <span class="theme-dot" aria-hidden="true"></span>${compact?'':`<span>${name}</span>`}
  </button>`).join('')}</div>
 </div>`
}
function paint(theme){
 root.dataset.theme=theme
 root.toggleAttribute('data-dark',['midnight','graphite','carbon'].includes(theme))
 for(const b of document.querySelectorAll('[data-theme-choice]'))
  b.setAttribute('aria-pressed',String(theme===b.dataset.themeChoice))
}
// Paint immediately. Serialize writes so rapid changes cannot restore an earlier choice.
export function installThemes(api,toast){
 let saved=root.dataset.theme,chain=Promise.resolve(),seq=0
 document.addEventListener('click',e=>{
  const b=e.target.closest('[data-theme-choice]')
  if(!b||b.disabled||b.dataset.themeChoice===root.dataset.theme)return
  const selected=b.dataset.themeChoice,id=++seq
  paint(selected)
  chain=chain.then(async()=>{
   try{
    await api('theme',{theme:selected})
    saved=selected
   }catch(err){
    if(seq===id){paint(saved);toast(err.message)}
   }
  })
 })
}
