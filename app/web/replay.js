import {local as L,english,translate} from './i18n.js'
import {esc,fmt,tone,money} from './app.js'
const suit={c:'♣',s:'♠',d:'♦',h:'♥'}
export function bigCards(text,hidden=false){
 const list=hidden?['?','?']:String(text||'').match(/[2-9TJQKA][cdhs]/g)||[]
 return `<span class="rp-cards">${list.map(c=>c==='?'?'<i class="rp-back"></i>':`<i class="rp-${c[1]}">${c[0]}<em>${suit[c[1]]}</em></i>`).join('')||'—'}</span>`
}
const streets={preflop:L('翻前','Preflop'),flop:L('翻牌','Flop'),turn:L('转牌','Turn'),river:L('河牌','River'),end:L('结算','Results')}
const verbs={sb:L('小盲','SB'),bb:L('大盲','BB'),ante:L('前注','Ante'),straddle:L('抓盲','Straddle'),check:L('过牌','Checks'),fold:L('弃牌','Folds'),call:L('跟注','Calls'),bet:L('下注','Bets'),raise:L('加注至','Raises to'),return:L('退回','Returned')}
const ranks={high_card:'高牌',one_pair:'一对',two_pair:'两对',three_of_a_kind:'三条',straight:'顺子',flush:'同花',full_house:'葫芦',four_of_a_kind:'四条',straight_flush:'同花顺'}
const rank=x=>x?(ranks[x]?L(ranks[x],x.replaceAll('_',' ')):x):''
const runLabel=i=>english?translate('Board ')+(i+1):'第 '+(i+1)+' 板'
const runouts=r=>(r.boards?.length?r.boards:[r.board]).map(b=>String(b||'').replace(/\s/g,''))
export function finalBoards(r,cards){
 const boards=runouts(r)
 if(boards.length===1)return cards(boards[0])
 return '<div class="rp-final-boards">'+boards.map((b,i)=>`<div class="row"><small>${runLabel(i)}</small>${cards(b)}</div>`).join('')+'</div>'
}
const control=(op,text,val='',cls='btn',off=false)=>`<button type="button" data-rp="${op}" data-value="${val}" class="${cls}" ${off?'disabled':''}>${text}</button>`
const round=n=>Math.round(n*100)/100
export const currencySymbol=code=>code==='CHIPS'?'':code==='CNY'?'¥':code==='EUR'?'€':code==='GBP'?'£':'$'
export function mountReplay(p,r,decision,unit){
 const host=p.querySelector('.rp'),people=r.participants,actions=r.actions||[],bb=r.bb
 p.classList.add('rp-open')
 const chip=v=>v==null?'—':Number((v/bb).toFixed(2))+' BB'
 const verb=x=>[verbs[x.action]||esc(x.action),x.amount?chip(x.action==='raise'?x.total:x.amount):'',x.allin?'All-in':''].filter(Boolean).join(' ')
 const boards=runouts(r),multi=boards.length>1
 const board=(s,i=0)=>boards[i].slice(0,({preflop:0,flop:6,turn:8,river:10,end:10})[s])
 const split=s=>multi&&s!=='end'&&boards.some((_,i)=>board(s,i)!==board(s))
 const heading=(s,i,compact=false)=>split(s)?(compact?['①','②','③'][i]+' ':runLabel(i)+' · ')+streets[s]:streets[s]
 function made(x){
  if(!multi)return esc(rank(x.made))
  const known=x.madeByBoard||[x.made]
  return boards.map((_,i)=>runLabel(i)+' · '+esc(rank(known[i])||'—')).join('<br>')
 }
 const player=x=>`<b class="${x.seat===r.seat?'rp-focus':''}">${esc(x.position)}　${esc(x.player)}</b>`
 const signed=x=>`<b class="${tone(x.net)}">${money(x.net)} ${unit}</b>`
 const frames=[],sections=[]
 let bets={}
 let pot=actions[0]?.potBefore??0
 const stacks=Object.fromEntries(people.map(x=>[x.seat,x.stack])),folded=new Set()
 const frame=(street,x=null,index=null,run=0)=>frames.push({street,x,index,run,pot,bets:{...bets},stacks:{...stacks},folded:new Set(folded)})
 for(const s of Object.keys(streets).slice(0,-1)){
  const moves=actions.map((x,i)=>[x,i]).filter(([x])=>x.street===s)
  if(s!=='preflop'&&!moves.length&&board(s).length<({flop:6,turn:8,river:10})[s])continue
  const section={s,pot,at:frames.length,count:people.length-folded.size,items:[]}
  bets={}
  sections.push(section)
  frame(s)
  for(const [x,i] of moves){
   const delta=x.amount*(x.action==='return'?-1:1)
   if(x.action==='fold'){
    folded.add(x.seat)
    delete bets[x.seat]
   }else if(x.action!=='ante'&&delta){
    bets[x.seat]=Math.max(0,round((bets[x.seat]||0)+delta))
   }
   if(stacks[x.seat]!=null)stacks[x.seat]=round(stacks[x.seat]-delta)
   pot=round(x.potBefore+delta)
   if(['ante','sb','bb','straddle'].includes(x.action))section.pot=pot
   section.items.push({x,at:frames.length})
   frame(s,x,i+1)
  }
 }
 // A runout adds cards after the betting closes. Replay the shared streets,
 // bets, refunds and payouts once, even when the pot runs three times.
 for(let run=1;run<boards.length;run++){
  bets={}
  for(const s of ['flop','turn','river']){
   if(!split(s))continue
   sections.push({s,run,pot,at:frames.length,count:people.length-folded.size,items:[]})
   frame(s,null,null,run)
  }
 }
 frame('end',null,null,boards.length-1)
 const final=frames.length-1,anchor=decision?frames.findIndex(x=>x.index===decision):-1
 const currency=currencySymbol(r.currency)
 const perspective=people.find(x=>x.dealt)
 const openingCards=perspective?.dealt||r.dealt||r.cards
 const focus=Math.max(0,people.findIndex(x=>x.seat===r.seat))
 const modeButtons=mode=>`<div class="row rp-modes">${control('summary',L('逐街牌谱','Hand history'),'','btn '+(mode?'':'lit'))}${control('video','▶ '+L('牌桌回放','Table replay'),'','btn '+(mode?'lit':''))}<span class="spacer"></span>${anchor>0?control('jump',L('定位目标动作','Target action'),anchor):''}</div>`
 function actionText(items){
  const out=[]
  for(let i=0;i<items.length;i++){
   const {x,at}=items[i]
   if(['sb','bb','ante'].includes(x.action))continue
   if(x.action==='fold'&&x.seat!==r.seat&&at!==anchor){
    let n=1
    while(items[i+n]?.x.action==='fold'&&items[i+n].x.seat!==r.seat&&items[i+n].at!==anchor)n++
    if(n>1){
     out.push(control('jump',n+L(' 人弃牌',' folds'),at,'rp-event'))
     i+=n-1
     continue
    }
   }
   out.push(control('jump',esc(x.name)+' '+verb(x),at,'rp-event '+(x.seat===r.seat?'rp-focus ':'')+(anchor===at?'lit':'')))
  }
  return out.join('<span>·</span>')
 }
 function summary(){
  host.classList.remove('playing')
  const sd=people.filter(x=>x.showdown)
  host.innerHTML=modeButtons(false)+`<div class="rp-players">${people.map(x=>`<div>${player(x)}<span>${x.stack==null?'—':currency+fmt(x.stack,2)}</span><strong>${chip(x.stack)}</strong></div>`).join('')}</div>
  ${sections.map(({s,pot,at,count,items,run=0})=>`<section class="rp-section">
   <div class="row"><div class="rp-street"><h3>${heading(s,run)}</h3><small>${count} ${L('人','players')} · ${chip(pot)}</small></div>
   ${s==='preflop'?bigCards(openingCards,!openingCards)+(perspective&&perspective.seat!==r.seat?'<small>'+esc(perspective.player)+'</small>':''):bigCards(board(s,run))}
   <span class="spacer"></span>${control('jump','▶',at,'btn')}</div>
   <div class="rp-moves">${actionText(items)||L('无后续动作','No betting actions')}</div></section>`).join('')}
  <section class="rp-section"><h3>${sd.length?L('摊牌','Showdown'):L('结算','Results')}</h3>
  ${multi?'<small>'+L('按牌面显示牌力，净额为各板合计。','Ranks per board. Net results include all boards.')+'</small>':''}
  <div class="rp-show">${(sd.length?sd:people.filter(x=>x.seat===r.seat||x.net>0)).map(x=>`<div class="row">${bigCards(x.cards,!x.cards)}<div>${player(x)}<small>${made(x)}</small>${signed(x)}</div></div>`).join('')}</div></section>`
 }
 let at=Math.max(0,anchor),timer,speed=1,video=anchor>0
 function stop(){clearTimeout(timer);timer=null}
 function schedule(){
  stop()
  if(at>=final||!p.isConnected)return
  // Keep the last decision visible before replacing stacks with payouts.
  const delay=at===final-1?Math.max(2900,2000/speed):1200/speed
  timer=setTimeout(()=>{at++;schedule();draw()},delay)
 }
 function table(){
  host.innerHTML=modeButtons(true)+`<div class="rp-table"><div class="rp-felt"></div><div class="rp-stage"></div></div>
   <div class="rp-caption" aria-live="polite"></div>
   <div class="row rp-timeline"><input aria-label="${L('回放进度','Replay progress')}" type="range" min="0" max="${final}" step="1"><output></output></div>
   <div class="row rp-controls">${control('jump','↺',0)}${control('prev',L('上一步','Back'))}${control('play','▶','','btn solid')}${control('next',L('下一步','Next'))}
   <select aria-label="${L('播放速度','Speed')}">${[.25,.5,1,1.5,2,3,4].map(v=>`<option value="${v}" ${speed===v?'selected':''}>${v}×</option>`).join('')}</select></div>
   <div class="row rp-controls rp-streets">${[...sections,{at:final,s:'end'}].map(({at,s,run=0})=>control('jump',heading(s,run,true),at,'rp-street-btn')).join('')}</div>`
  host.querySelector('input').oninput=e=>{stop();at=+e.target.value;draw()}
  host.querySelector('select').onchange=e=>{speed=+e.target.value;if(timer)schedule()}
  draw()
 }
 function draw(){
  const f=frames[at],end=at===final,x=f.x
  host.classList.toggle('playing',!end)
  const el=s=>host.querySelector(s)
  const title=heading(f.street,f.run)
  // Reveal only the current street. Completed boards stay visible when the
  // second or third board is dealt. Scrubbing backwards hides later cards.
  const face=f.run===0?bigCards(board(f.street)):`<div class="rp-runs">${boards.slice(0,f.run+1).map((b,i)=>
   `<div aria-label="${runLabel(i)}"><span>${i+1}</span>${bigCards(i===f.run?board(f.street,i):b)}</div>`).join('')}</div>`
  el('.rp-stage').innerHTML=`<div class="rp-center"><small>${title}</small><strong>${L('底池','Pot')}　${chip(f.pot)}</strong>${face}</div>`+people.map((a,i)=>{
   const angle=2*Math.PI*(i-focus)/people.length
   const show=end?a.cards:a.dealt
   const active=x?.seat===a.seat
   const amount=!end&&f.bets[a.seat]
   const compact=host.clientWidth<650||people.length>6
   const side=Math.abs(Math.sin(angle))>.3
   const label=amount?`<span class="rp-bet${active?' current':''}${compact?' inline':''}"
    ${compact?'':`style="left:${50-(side?20:0)*Math.sin(angle)}%;top:${50+(side?39:20)*Math.cos(angle)}%"`}
    aria-label="${esc(a.position)} ${chip(amount)}">${chip(amount)}</span>`:''
   return `<div class="rp-seat ${active?'active':''} ${f.folded.has(a.seat)?'folded':''}" style="left:${50-39*Math.sin(angle)}%;top:${50+37*Math.cos(angle)}%">
   ${bigCards(show,!show)}${player(a)}<span>${end?signed(a):f.folded.has(a.seat)?verbs.fold:chip(f.stacks[a.seat])}</span>${compact?label:''}</div>${compact?'':label}`
  }).join('')
  if(timer&&x?.amount){
   const token=document.createElement('i')
   token.className='rp-chip'
   const seat=el('.rp-seat.active')
   if(seat){
    token.style.setProperty('--startX',seat.style.left)
    token.style.setProperty('--startY',seat.style.top)
    token.style.animationDirection=x.action==='return'?'reverse':'normal'
    token.style.animationDuration=Math.min(480,900/speed)+'ms'
    el('.rp-stage').append(token)
   }
  }
  el('.rp-caption').innerHTML=x?`<b>${esc(x.name)}　${verb(x)}</b> ${x.potPct!=null?' · '+fmt(x.potPct,1)+'%':''}<small>${L('行动前底池','Pot before')} ${chip(x.potBefore)}</small>`:end?people.filter(a=>a.net>0).map(a=>esc(a.player)+' '+signed(a)).join('　')||streets.end:title
  el('input').value=at
  el('output').textContent=at+' / '+final
  el('[data-rp=play]').textContent=timer?L('Ⅱ 暂停','Ⅱ Pause'):end?L('↺ 重播','↺ Replay'):L('▶ 播放','▶ Play')
  el('[data-rp=prev]').disabled=at===0
  el('[data-rp=next]').disabled=end
  for(const b of host.querySelectorAll('.rp-street-btn')){
   const step=frames[+b.dataset.value]
   b.classList.toggle('lit',step.street===f.street&&step.run===f.run)
  }
 }
 function move(op,v){
  if(op==='summary'){video=false;stop();summary();return}
  if(!video){video=true;table()}
  if(op==='play'){if(timer)stop();else{if(at===final)at=0;schedule()}}
  else{
   stop()
   if(op==='jump')at=+v
   if(op==='next')at=Math.min(at+1,final)
   if(op==='prev')at=Math.max(at-1,0)
   if(op==='video'){if(at===final)at=0;schedule()}
  }
  draw()
  if(op==='jump'||op==='video')host.scrollIntoView({block:'start'})
 }
 host.onclick=e=>{const b=e.target.closest('[data-rp]');if(b)move(b.dataset.rp,b.dataset.value)}
 function hotkey(e){
  if(!video||p.hidden||e.target.matches('input,select,textarea')||e.altKey||e.ctrlKey||e.metaKey)return
  const op={' ':'play',ArrowLeft:'prev',ArrowRight:'next'}[e.key]
  if(op){e.preventDefault();move(op)}
 }
 document.addEventListener('keydown',hotkey)
 p.onDismiss=()=>{stop();document.removeEventListener('keydown',hotkey)}
 if(video)table();else summary()
}
