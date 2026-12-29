import {tr} from './i18n.js'
// Read the original table charges, including for libraries built before this panel.
export function tableFees(raw){
 const parts=(raw||'').split('*** SUMMARY ***')
 const lines=parts.length===2?parts[1].split(/\r?\n/).filter(x=>/^Total pot /.test(x)):[]
 const fields=lines.length===1?lines[0].split('|').map(x=>x.trim()):[]
 function cents(key){
  const cells=fields.filter(x=>x.startsWith(key+' '))
  if(cells.length!==1)return null
  const m=/^\$([0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.(\d{1,2}))?$/.exec(cells[0].slice(key.length+1))
  if(!m)return null
  const amount=Number(m[1].replaceAll(',',''))*100+Number((m[2]||'').padEnd(2,'0'))
  return Number.isSafeInteger(amount)?amount:null
 }
 const base=cents('Rake'),extra=cents('Jackpot')
 const other=['Bingo','Fortune','Tax'].map(cents)
 return {base,extra,rake:base==null||extra==null?null:base+extra,
         other:other.includes(null)?null:other.reduce((a,b)=>a+b,0)}
}
export const currencyMark=code=>({USD:'$',CNY:'¥',EUR:'€',GBP:'£','$':'$'})[code||'USD']||''
export function feePanel(raw,share,detail={}){
 const prefix=currencyMark(detail.currency)
 const f=tableFees(raw)
 if(detail.currency){
  f.base=detail.rake==null?null:Math.round(detail.rake*100)
  f.extra=detail.extra==null?null:Math.round(detail.extra*100)
  f.rake=f.base==null||f.extra==null?null:f.base+f.extra
  f.other=detail.fees==null||f.rake==null?null:Math.round(detail.fees*100)-f.rake
 }
 const usd=v=>v==null?tr("未知"):prefix+(v/100).toFixed(2)
 const part=v=>v==null?tr("未知"):prefix+(v/100).toFixed(4).replace(/(\.\d{2}\d?)0$/,'$1').replace(/(\.\d{2})0$/,'$1')
 return `<section aria-label="${tr("个人分摊抽水")}">
 <div class="row"><strong>${tr("个人分摊")} ${share?part(share.base+share.extra):tr("未知")}</strong>
 <span>${tr("基础")} ${part(share?.base)}</span><span>Extra ${part(share?.extra)}</span>
 ${share?.fraction!=null?`<small>${tr("净出资占比")} `+(share.fraction*100).toFixed(2)+'%</small>':''}</div>
 ${share?.mismatch?`<small>${tr("摘要底池与动作合计不符，按可见净出资比例估算。")}</small>`:''}
 <div class="row"><strong>${tr("整桌抽水")} ${usd(f.rake)}</strong>
 <span>${tr("基础（非 Extra · Rake）")} ${usd(f.base)}</span>
 <span>Extra（Jackpot） ${usd(f.extra)}</span></div>
 <small>${tr("其他费用（Bingo、Fortune、Tax）")} ${usd(f.other)} ${tr("· 单独列示，未计入抽水。个人分摊为估算，净盈利无需再扣。")}</small>
 ${Object.values(f).includes(null)?`<small>${tr("原文缺项或格式异常，相关金额标为未知。")}</small>`:''}
 </section>`
}
