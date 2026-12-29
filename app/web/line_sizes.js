import {english} from './i18n.js'
import {dialog,close,esc,options} from './app.js'

const L=(zh,en)=>english?en:zh
const max=4294967295
const names={
 potPct:L('行动前底池 %','% of pot before action'),
 raiseX:L('加注到 · 倍','Raise to · ×'),
 raiseBB:L('加注到 · BB','Raise to · BB'),
 sizeDelta:L('较上一街 · 百分点','Change from previous street · pp'),
 spr:L('行动后 SPR','SPR after action')
}
const units={potPct:'%',raiseX:'×',raiseBB:' BB',sizeDelta:L(' 点',' pp'),spr:' SPR'}
const allInLabels={'':L('不限','Any'),yes:L('仅全下','All-in only'),no:L('排除全下','Exclude all-ins')}
const canAllIn=x=>['bet','raise','call'].includes(x.action)
const fields=x=>Object.keys(names).filter(k=>{
 if(k==='spr')return true
 if(k==='raiseBB'||k==='raiseX')return x.action==='raise'
 if(k==='sizeDelta'&&x.street==='preflop')return false
 return x.action==='bet'||x.action==='raise'
})
const ranges=p=>!p?[]:Array.isArray(p[0])?p:[p]
const interval=([lo,hi])=>lo===hi?String(lo):lo+'–'+hi

export function sizeText(x){
 const parts=fields(x).filter(k=>x[k]).map(k=>
  (k==='sizeDelta'?'Δ ':'')+ranges(x[k]).map(interval).join(' / ')+units[k])
 if(x.allIn!=null)parts.push(allInLabels[x.allIn?'yes':'no'])
 return parts.join(' · ')
}
export function trimSizes(x){
 const accepted=fields(x)
 for(const k of Object.keys(names))if(!accepted.includes(k))delete x[k]
 if(!canAllIn(x))delete x.allIn
}
export function validateSizes(x,i){
 for(const k of fields(x)){
  if(!x[k])continue
  const min=k==='sizeDelta'?-max:0
  if(!ranges(x[k]).length||ranges(x[k]).some(p=>!Array.isArray(p)||p.length!==2||
   p.some(n=>!Number.isFinite(n)||n<min||n>max)||p[0]>p[1])){
   throw Error('#'+(i+1)+' · '+names[k]+L(' 请填写完整区间，下限不能超过上限。',' Enter both bounds in ascending order.'))
  }
 }
}

// Keep unfinished intervals local to the drawer. Closing it never changes the line.
export function openSizing(x,i,heading,onApply){
 const hints={
  potPct:x.action==='raise'?L('按本街加注到的总额计算。','Use the total raise-to amount on this street.'):L('按本次下注额计算。','Use the size of this bet.'),
  raiseX:L('本街加注到的总额 ÷ 面对的下注或加注总额。','Total raise-to amount divided by the current highest wager.'),
  raiseBB:L('本街累计加注到多少个大盲。','Total amount raised to on this street in big blinds.'),
  sizeDelta:L('本次底池百分比减去上一街最后一次下注或加注的底池百分比。33% 到 75% 为 +42，变小填负数。','Subtract the last bet or raise as % of pot on the previous street. From 33% to 75% is +42. Use negative values for smaller bets.'),
  spr:L('行动后本人剩余筹码 ÷ 行动后底池。','Own remaining stack divided by the pot, both after acting.')
 }
 const presets=[[25,40],[45,55],[65,85],[90,110],[125,200]]
 const action=(op,t,cls='btn',v='')=>`<button type="button" class="${cls}" data-size="${op}" value="${v}">${t}</button>`
 const rangeRow=(k,[lo,hi]=[])=>{
  const input=(n,v)=>`<input type="number" min="${k==='sizeDelta'?-max:0}" max="${max}" step="any" value="${esc(v)}" placeholder="${n}" aria-label="${names[k]} · ${n}">`
  return `<div class="la-interval">${input(L('下限','Min'),lo)}<span>–</span>${input(L('上限','Max'),hi)}
   <button type="button" class="la-num" data-size="remove" aria-label="${L('移除区间','Remove range')}">×</button></div>`
 }
 function body(step){
  return `<div class="fields la-sizes">
   <div><b>${esc(heading)}</b><p>${L('区间含两端，可填小数。留空不限。同行条件满足任一区间即可，不同条件需同时满足。','Ranges include both bounds and accept decimals. Leave blank for any size. Match any range within a field and all fields together.')}</p></div>
   ${fields(x).map(k=>`<section data-size-field="${k}">
    <div class="row"><h3>${names[k]}</h3><span class="spacer"></span>${action('add',L('＋ 区间','＋ Range'),'la-link')}</div>
    <small>${hints[k]}</small>
    ${k==='potPct'?`<div class="la-presets">${presets.map((p,n)=>action('preset',interval(p)+'%','la-chip',n)).join('')}</div>`:''}
    <div class="la-intervals">${step[k]?ranges(step[k]).map(p=>rangeRow(k,p)).join(''):rangeRow(k)}</div>
   </section>`).join('')}
   ${canAllIn(x)?`<label>${L('是否全下','All-in')}<select name="allIn">${options(Object.entries(allInLabels),step.allIn==null?'':step.allIn?'yes':'no')}</select></label>`:''}
  </div>`
 }
 const p=dialog(L('动作条件','Action filters')+' · #'+(i+1),body(x),
  `<span class="la-size-error lost" role="alert"></span>${action('reset',L('清空','Clear'),'quiet')}<span class="spacer"></span>${action('cancel',L('取消','Cancel'))}${action('apply',L('应用条件','Apply filters'),'btn solid')}`)
 p.classList.add('la-size-drawer')
 const error=p.querySelector('.la-size-error')
 const read=row=>Array.from(row.querySelectorAll('input'),el=>el.value===''&&!el.validity.badInput?null:el.valueAsNumber)
 const empty=row=>read(row).every(v=>v===null)
 function save(){
  const next={...x}
  for(const section of p.querySelectorAll('[data-size-field]')){
   const k=section.dataset.sizeField
   const pairs=[]
   delete next[k]
   for(const row of section.querySelectorAll('.la-interval')){
    if(empty(row))continue
    const pair=read(row)
    try{validateSizes({...x,[k]:pair},i)}
    catch(e){
     error.textContent=e.message
     const inputs=row.querySelectorAll('input')
     ;([...inputs].find(el=>el.value===''||!el.validity.valid)||inputs[1]).focus()
     return
    }
    pairs.push(pair)
   }
   if(pairs.length)next[k]=pairs.length===1?pairs[0]:pairs
  }
  const allIn=p.querySelector('[name=allIn]')?.value
  if(allIn)next.allIn=allIn==='yes'
  else delete next.allIn
  close()
  onApply(next)
 }
 p.addEventListener('input',()=>error.textContent='')
 p.addEventListener('contextmenu',e=>{
  const row=e.target.closest('.la-interval')
  if(!row||e.target.closest('input'))return
  e.preventDefault()
  row.querySelector('[data-size=remove]').click()
 })
 p.addEventListener('click',e=>{
  const b=e.target.closest('[data-size]')
  if(!b)return
  error.textContent=''
  const op=b.dataset.size
  if(op==='cancel')return close()
  if(op==='reset'){p.querySelector('.drawbody').innerHTML=body({});return}
  if(op==='apply')return save()
  const section=b.closest('[data-size-field]'),k=section.dataset.sizeField
  const list=section.querySelector('.la-intervals')
  if(op==='remove'){
   b.closest('.la-interval').remove()
   if(!list.childElementCount)list.innerHTML=rangeRow(k)
   return
  }
  if(op==='preset'){
   const pair=presets[Number(b.value)]
   if([...list.children].some(row=>read(row).every((v,j)=>v===pair[j])))return
   const spare=[...list.children].find(empty)
   if(spare)spare.outerHTML=rangeRow(k,pair)
   else list.insertAdjacentHTML('beforeend',rangeRow(k,pair))
   return
  }
  list.insertAdjacentHTML('beforeend',rangeRow(k))
  list.lastElementChild.querySelector('input').focus()
 })
}
