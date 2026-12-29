import {english} from './i18n.js'
import {dialog,esc,fmt,who,detail,period} from './app.js'
import {sizeText} from './line_sizes.js'

const L=(zh,en)=>english?en:zh
const bare=({street,actor,action})=>({street,actor,action})
export const betSize=x=>x.action==='bet'&&x.pot>0?fmt(100*x.paid/x.pot,2)+'%':''
const count=(hits,opps)=>fmt(hits)+' / '+fmt(opps)

// Keep the subject in the same role. Targeting a defender's intermediate
// action instead could silently switch the Hero filter to that defender.
function checkpoints(q,describe,restrictPot){
 const target=q.targetStep,actor=q.steps[target-1].actor
 const items=[]
 const add=(step,title,steps,requireEnd=false,compare=false)=>{
  const targetStep=Math.min(step,target)
  const branch=step>target||requireEnd?'fullLine':'target'
  const request={...q,targetStep,steps,requireEnd,groupBy:['position'],status:'hit',branch,bucket:null,page:1}
  delete request.observationStep
  delete request.profitStep
  items.push({title,request,compare})
 }
 for(let i=1;i<=q.steps.length;i++){
  const node=q.steps[i-1]
  if(i<target&&(node.actor!==actor||restrictPot&&node.street==='preflop'))continue
  const prefix=q.steps.slice(0,i)
  if(sizeText(node)){
   add(i,'#'+i+' '+describe(node,false)+L(' · 不限本步条件',' · no extra filters on this step'),[...prefix.slice(0,-1),bare(node)])
  }
  add(i,'#'+i+' '+describe(node),prefix)
 }
 if(q.requireEnd)add(q.steps.length,L('末步后无其他决策','No decisions after the last step'),q.steps,true)
 // Relax only one constraint at a time, retaining the original target and all other prefix steps.
 const prefix=q.steps.slice(0,target)
 const sized=prefix.filter(x=>x.potPct)
 if(sized.length>1){
  const without=x=>{const {potPct,...rest}=x;return rest}
  prefix.forEach((x,i)=>{
   if(x.potPct&&i+1<target)add(target,L('只放宽第 ','Ignore only step ')+(i+1)+L(' 步底池比例',' pot size'),prefix.map((s,j)=>i===j?without(s):s),false,true)
  })
  add(target,L('放宽全部底池比例','Ignore all pot percentages'),prefix.map(without),false,true)
 }
 return items
}

export async function auditLine(ctx,q,describe,verbs){
 const {apiCancelable,scope,signal,openHand,toast}=ctx
 const jobs=checkpoints(q,describe,scope.potType)
 const controller=new AbortController()
 const cancel=()=>controller.abort()
 const end=controller.signal
 const context=[who(scope),period(scope),detail(scope),q.openers&&'SRP · '+q.openers.join('/')+' vs '+q.callers.join('/')].filter(Boolean)
 const title=L('逐步核查','Check filters step by step')
 const box=dialog(title,`<div class="la-audit">
  <b>${esc(context.join(' · '))}</b>
  <p>${L('目标之前只列同一行动者的决策。中间对手的动作仍须匹配。分母为该步机会，目标后的分母为目标命中。','Before the target, only decisions by the target player are shown. Intervening actions still have to match. Counts use opportunities at each decision, then target hits for later steps.')}</p>
  <small>${L('展开查看最多 40 手，点击可回放。下注比例按行动前底池计算，区间包含两端。','Expand for up to 40 hands and select one to replay. Bet sizes use the pot before the bet. Both endpoints are included.')}</small>
  <section></section><p role="status"></p></div>`,'',true)
 signal.addEventListener('abort',cancel,{once:true})
 box.onDismiss=()=>{cancel();signal.removeEventListener('abort',cancel)}
 const root=box.querySelector('.la-audit section'),progress=box.querySelector('[role=status]')
 let comparing=false
 try{
  for(const [i,{title,request,compare}] of jobs.entries()){
   if(end.aborted)return
   progress.textContent=L('正在核查，关闭可取消','Checking, close to cancel')+' · '+(i+1)+' / '+jobs.length
   const r=await apiCancelable('lines',{request,scope},end)
   if(end.aborted)return
   if(compare&&!comparing){
    comparing=true
    root.insertAdjacentHTML('beforeend',`<h3>${L('尺寸对照 · 只看目标动作，不限后续','Sizing comparison · through the target only')}</h3>`)
   }
   const row=document.createElement('details')
   const d=r[request.branch].overall,t=r.target.overall
   const total=request.branch==='target'?d.opps:t.hits
   row.innerHTML=`<summary><span>${esc(title)}</span><b>${count(d.hits,total)}</b></summary>`
   const body=document.createElement('div')
   if(r.evidence.length){
    const step=request.targetStep
    body.innerHTML=`<small>${L('回放定位至','Replay starts at')} #${step} · ${esc(describe(request.steps[step-1]))}</small>`+r.evidence.map((x,j)=>`<button data-example="${j}"><span>▶ ${esc(x.site_id)}</span><b>${esc(x.position)} · ${verbs[x.action]} ${betSize(x)}</b></button>`).join('')
    body.onclick=e=>{
     const b=e.target.closest('[data-example]')
     if(!b||end.aborted)return
     const x=r.evidence[b.dataset.example]
     Promise.resolve(openHand(x.id,x.pid,x.decision)).catch(e=>toast(e.message))
    }
   }else body.textContent=L('没有命中。','No hits.')
   row.append(body)
   root.append(row)
  }
  progress.textContent=L('核查完成。原线路和筛选未更改。','Done. Your original line and filters are unchanged.')
  progress.dataset.done='true'
 }catch(err){if(!end.aborted)progress.textContent=err.message}
}
