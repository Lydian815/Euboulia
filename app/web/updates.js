import {btn,esc,dialog,toast} from './app.js'
import {macOS,macHome} from './i18n.js'
const L=(zh,en)=>document.documentElement.lang==='en'?en:zh
let state={},drawer,started=false,seen='',timer,sequence=0,closing=false
const label=()=>state.state==='downloading'?L('正在下载','Downloading')+' '+percent()+'%':
 state.available?(state.private?L('公开版 ','Public '):L('发现新版 ','Update '))+state.latest:
 L('检查更新','Check for updates')
const percent=()=>Math.min(100,Math.floor(100*state.done/Math.max(1,state.size)))
export function updateButton(){
 return btn('updates',icon('download')+'<span>'+esc(label())+'</span>','','import-nav'+(state.available?' lit':''),'title="'+esc(label())+'" aria-label="'+esc(label())+'"')
}
function reason(code){
 return ({
  network:L('无法连接 GitHub。请检查网络后重试，本地功能仍可使用。','Could not reach GitHub. Local analysis remains available.'),
  invalid:L('发布信息或安装包格式不符合要求，已停止。','Invalid release or package. Installation stopped.'),
  digest:L('缺少校验值或 SHA-256 不匹配，已停止安装。','Missing or mismatched SHA-256. Installation stopped.'),
  space:L('磁盘空间不足，请预留 1 GB。','Free at least 1 GB of disk space.'),
  busy:L('正在导入或生成索引。任务结束后再试。','An import or index build is running. Retry when it finishes.'),
  locked:L('上次安装未完成。请关闭其他窗口，确认目录可写后重试。','The last installation failed. Close other windows and check write access.'),
  exists:L('目标目录已存在，请保留或移走该目录。','The target directory already exists.'),
  failed:L('下载或安装未完成。检查网络及目录权限后重试。','Could not complete the download or installation. Check the connection and folder permissions.')
 })[code]||String(code)
}
function macDownload(s){
 const root='https://github.com/Lydian815/Euboulia/releases/'
 const arch=['arm64','x86_64'].includes(s.arch)?s.arch:''
 const direct=s.available&&s.download&&arch&&/^\d{1,6}\.\d{1,6}\.\d{1,6}$/.test(s.latest)
 const path=direct?'download/v'+s.latest+'/Euboulia-macOS-'+arch+'.zip':'latest'
 const label=direct?L('下载 macOS 版','Download for macOS')+' · '+(arch==='arm64'?'Apple silicon':'Intel'):
  L('GitHub 发行页','GitHub Releases')
 return `<a class="btn mac-download ${direct?'solid':''}" href="${root+path}" target="_blank" rel="noopener noreferrer">${icon('arrowout',15)}${label}</a>`
}
function draw(){
 const button=document.querySelector('[data-act=updates]')
 if(button){
  button.querySelector('span').textContent=label()
  button.classList.toggle('lit',!!state.available)
  button.title=label()
  button.setAttribute('aria-label',label())
 }
 if(!drawer?.isConnected)return
 const s=state,pro=s.private,pending=['downloading','checking','installing'].includes(s.state)
 const available=s.available&&!pending&&s.supported
 const status=s.error?reason(s.error):s.state==='checking'?L('正在检查 GitHub…','Checking GitHub…'):
  s.state==='downloading'?L('下载并验证安装包','Download and verify')+' · '+percent()+'%':
  s.state==='installing'?L('校验成功，正在重启并安装…','Verified. Restarting to install…'):
  s.state==='installed'?L('公开版已单独安装。','Public build installed separately.'):
  !s.latest?L('尚未检查','Not checked yet'):s.available?(pro?L('可单独安装公开版','Public release available'):L('发现新版本','Update available')):
  pro?L('已安装该公开版本','This public release is already installed'):L('已是最新版本','Up to date')
 const action=(op,name,solid=false,disabled=false)=>`<button type="button" data-update="${op}" class="btn ${solid?'solid':''}" ${disabled?'disabled':''}>${name}</button>`
 drawer.querySelector('.drawbody').innerHTML=`<div class="fields">
 <h2>Euboulia · ${esc(s.current||'—')}</h2>
 <div class="notice" role="status"><strong>${esc(status)}</strong>
 ${s.state==='downloading'?`<progress value="${percent()}" max="100" style="width:100%"></progress>`:''}
 ${s.latest?`<p>GitHub · Lydian815/Euboulia · v${esc(s.latest)} ${s.size?' · '+(s.size/1e6).toFixed(1)+' MB':''}</p>`:''}</div>
 ${s.installed?' <p style="overflow-wrap:anywhere">'+esc(s.installed)+'</p>':''}
 <p>${macOS?L('从 GitHub 下载适合这台 Mac 的 ZIP。解压后退出 Euboulia，再替换「应用程序」中的 Euboulia.app。牌库单独保存在 ','Download the ZIP for this Mac from GitHub. Unzip it, quit Euboulia and replace Euboulia.app in Applications. Your libraries stay in ')+macHome:
 pro?L('此处仅检查公开免费版。新版本会安装到独立目录，不会覆盖当前程序或共用牌库。','Public releases install side by side, with a separate library. This copy stays intact.'):
 L('只下载官方稳定版并核对 SHA-256。安装时自动退出并重启，保留 local 牌库和旧版程序备份。','Only official stable releases are downloaded and verified with SHA-256. Installation restarts the app, keeps local data and backs up the previous program files.')}</p>
 ${!macOS&&s.supported===false?'<small>'+L('请通过桌面程序 Euboulia.exe 安装。','Open Euboulia.exe to install updates.')+'</small>':''}
 <div class="row">${action('check',L('重新检查','Check now'),!s.available,pending)}
 ${macOS?macDownload(s):available?action('install',pro?L('单独安装免费版','Install separately'):L('安装并重启','Install and restart'),true):''}
 ${s.installed?action('show',L('打开安装目录','Open folder')):''}</div>
 <label style="display:flex;align-items:center;gap:9px"><input type="checkbox" style="width:16px;height:16px;margin:0;accent-color:var(--accent)" data-update-auto ${s.auto?'checked':''} ${pending?'disabled':''}>${L('每日自动检查一次','Check automatically once a day')}</label>
 <small>${L('仅向 GitHub 请求公开版本信息，不上传牌谱、统计或玩家数据。','Checks only request public release information. No hands, stats or player data are sent.')}</small>
 ${s.checked?'<small>'+L('上次检查 ','Last checked ')+esc(new Date(s.checked*1000).toLocaleString())+'</small>':''}
 </div>`
}
async function request(action,params={}){
 clearTimeout(timer)
 const id=++sequence
 try{
  const r=await fetch('/api/updates',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...params})})
  const next=await r.json()
  if(id!==sequence)return
  if(!r.ok)throw Error(next.error)
  state=next
  draw()
  if(['checking','downloading'].includes(state.state))timer=setTimeout(()=>request('status'),750)
  else if(state.state==='installing'&&!closing){
   closing=true
   window.chrome?.webview?.postMessage('euboulia:update')
  }
  else if(!drawer?.isConnected&&state.available&&state.latest!==seen&&state.auto&&!state.error){
   seen=state.latest
   toast(label()+' · '+L('点击左下角更新','Open updates in the sidebar'))
  }
 }catch(e){
  if(id===sequence&&drawer?.isConnected){draw();toast(e.message)}
  if(id===sequence&&['checking','downloading'].includes(state.state))timer=setTimeout(()=>request('status'),3000)
 }
}
export function startUpdates(){
 if(started)return
 started=true
 setTimeout(()=>request('auto'),3000)
 setInterval(()=>{if(!document.hidden&&!drawer?.isConnected&&state.auto&&state.state==='idle')request('auto')},3600000)
}
export function showUpdates(){
 drawer=dialog(L('版本更新','Software updates'),'')
 drawer.addEventListener('click',e=>{
  const b=e.target.closest('[data-update]')
  if(!b||b.disabled)return
  const op=b.dataset.update
  if(op==='install'&&!confirm(state.private?L('在当前程序旁单独安装公开版？','Install the public release in a separate folder?'):L('保存好当前工作后，安装并自动重启？','Ready to install and restart Euboulia?')))return
  b.disabled=true
  request(op,{version:state.latest})
 })
 drawer.addEventListener('change',e=>{
  if(e.target.matches('[data-update-auto]'))request('preference',{automatic:e.target.checked})
 })
 draw()
 request('status')
}
