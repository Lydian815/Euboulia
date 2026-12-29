"""Windows installation and macOS release discovery. No hand data goes to GitHub."""
import ctypes,hashlib,json,os,re,shutil,stat,subprocess,sys,threading,time,uuid,zipfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler

ROOT=Path(__file__).resolve().parent
REPO='Lydian815/Euboulia'
API=f'https://api.github.com/repos/{REPO}/releases/latest'
ASSET='Euboulia-Win64.zip'
MAC=sys.platform=='darwin'
if MAC:
    import platform
    ARCH=platform.machine()
    MAC_ASSET=f'Euboulia-macOS-{ARCH}.zip' if ARCH in ('arm64','x86_64') else ''
MAX_ZIP=200<<20
MAX_INSTALL=600<<20
REQUIRED={'Euboulia.exe','runtime/python.exe','web/index.html','web/app.js','release_info.py',
          'launch.py','workspace.py','server.py'}
HOSTS={'github.com','api.github.com','release-assets.githubusercontent.com',
       'objects.githubusercontent.com','github-releases.githubusercontent.com'}

class UpdateError(ValueError):pass

def check(ok,reason='invalid'):
    if not ok:raise UpdateError(reason)

def version(value):
    check(isinstance(value,str) and re.fullmatch(r'(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}',value,re.ASCII))
    return tuple(map(int,value.split('.')))

def public_url(url):
    parts=urlsplit(url)
    check(parts.scheme=='https' and parts.netloc in HOSTS and not parts.fragment)
    return url

class Redirects(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,public_url(newurl))

def fetch(url):
    req=Request(public_url(url),headers={'User-Agent':'Euboulia-Desktop-Updater',
                                         'Accept':'application/vnd.github+json' if url==API else 'application/octet-stream'})
    return build_opener(Redirects()).open(req,timeout=25 if url!=API else 10)

def latest():
    with fetch(API) as response:
        check(response.status==200,'network')
        data=response.read(1048577)
    check(len(data)<=1048576)
    rel=json.loads(data)
    check(rel['draft'] is False and rel['prerelease'] is False)
    tag=rel['tag_name']
    check(tag.startswith('v'))
    version(tag[1:])
    if MAC:
        # Manual download only. Build the URL from our own repository and architecture.
        url=f'https://github.com/{REPO}/releases/download/{tag}/{MAC_ASSET}'
        assets=[x for x in rel['assets'] if x['name']==MAC_ASSET and x['state']=='uploaded']
        if not MAC_ASSET or not assets:return dict(tag=tag[1:],url='',size=0)
        check(len(assets)==1 and assets[0]['browser_download_url']==url and assets[0]['size']>0)
        return dict(tag=tag[1:],url=url,size=assets[0]['size'])
    assets=[x for x in rel['assets'] if x['name']==ASSET and x['state']=='uploaded']
    check(len(assets)==1)
    asset=assets[0]
    url=f'https://github.com/{REPO}/releases/download/{tag}/{ASSET}'
    check(asset['browser_download_url']==url and 0<asset['size']<=MAX_ZIP)
    check(re.fullmatch('sha256:[a-f0-9]{64}',asset.get('digest') or ''),'digest')
    return dict(tag=tag[1:],url=url,size=asset['size'],sha=asset['digest'][7:])

def download(release,path,progress):
    h=hashlib.sha256();total=0
    deadline=time.monotonic()+1800
    with fetch(release['url']) as response,path.open('xb') as out:
        check(response.status==200,'network')
        while buf:=response.read(128<<10):
            total+=len(buf)
            check(total<=release['size'] and time.monotonic()<deadline,'network')
            h.update(buf);out.write(buf);progress(total)
        out.flush();os.fsync(out.fileno())
    check(total==release['size'] and h.hexdigest()==release['sha'],'digest')

def entry(info):
    name=info.orig_filename.replace('\\','/')
    check(name==info.filename.replace('\\','/') and name.startswith('Euboulia/'))
    parts=name.rstrip('/').split('/')[1:]
    check(not info.flag_bits&1 and stat.S_IFMT(info.external_attr>>16) in (0,stat.S_IFREG,stat.S_IFDIR))
    check(not info.external_attr&0x400)
    for part in parts:
        check(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_. -]{0,160}',part) and part==part.rstrip('. '))
        check(not re.fullmatch(r'CON|PRN|AUX|NUL|COM\d|LPT\d',part.split('.')[0],re.I))
    if not parts:
        check(info.is_dir())
        return ''
    top=parts[0]
    if len(parts)>1 or info.is_dir():
        check(top in ('runtime','web','posters'))
    else:
        check(top.lower().endswith(('.py','.dll','.ico','.md','.txt','.eqt','.cs','.ps1')) or top in ('LICENSE','Euboulia.exe'))
    return '/'.join(parts)

def extract(path,target,sha,tag):
    # Validate the exact file handle subsequently passed to ZipFile.
    with path.open('rb') as f:
        check(hashlib.file_digest(f,'sha256').hexdigest()==sha,'digest')
        with zipfile.ZipFile(f) as z:
            names=set();entries=[]
            check(len(z.infolist())<=6000 and sum(x.file_size for x in z.infolist())<=MAX_INSTALL)
            for obj in z.infolist():
                name=entry(obj)
                check(name.lower() not in names)
                names.add(name.lower())
                if not obj.is_dir():entries.append((obj,name))
            check(REQUIRED.issubset({name for obj,name in entries}))
            info=next(obj for obj,name in entries if name=='release_info.py')
            check(info.file_size<=16384)
            check(re.search(r"""(?m)^SEMVER\s*=\s*['"]"""+re.escape(tag)+r"""['"]\s*$""",z.read(info).decode('utf-8-sig')))
            target.mkdir()
            for obj,name in entries:
                dest=target/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                with z.open(obj) as src,dest.open('xb') as out:shutil.copyfileobj(src,out,128<<10)

def swap(root,payload,backup):
    """Replace only release files. Move each previous item into a recovery directory."""
    names=sorted(p.name for p in payload.iterdir())
    check('local' not in {n.lower() for n in names} and 'Euboulia.exe' in names)
    check(not (root/'installed.mode').exists() and not (root/'ai_hub.py').exists())
    backup.mkdir()
    changed=[]
    try:
        # Remove the entry point first and re-enable it last.
        names.remove('Euboulia.exe')
        names.insert(0,'Euboulia.exe')
        for name in names:
            dest=root/name
            check(not dest.is_symlink() and dest.resolve()==dest)
            if dest.exists():dest.rename(backup/name)
            changed.append(name)
        for name in reversed(names):(payload/name).rename(root/name)
    except Exception:
        for name in reversed(changed):
            if not (payload/name).exists():(root/name).rename(payload/name)
            if (backup/name).exists():(backup/name).rename(root/name)
        raise

def wait_exit(pid):
    # Wait for the desktop and bundled interpreter to release executable files.
    from ctypes import wintypes as w
    win=ctypes.WinDLL('kernel32',use_last_error=True)
    win.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD]
    win.OpenProcess.restype=w.HANDLE
    win.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD]
    win.CloseHandle.argtypes=[w.HANDLE]
    handle=win.OpenProcess(0x100000,False,pid)
    if handle:
        try:check(win.WaitForSingleObject(handle,120000)==0,'locked')
        finally:win.CloseHandle(handle)
    else:check(ctypes.get_last_error()==87,'locked')

def apply(pid,tag,digest):
    # This helper runs from a copy of the current interpreter in a unique folder.
    import msvcrt
    check(re.fullmatch(r'update-[0-9a-f]{32}',ROOT.name) and ROOT.parent.name=='local')
    version(tag)
    root=ROOT.parent.parent
    wait_exit(int(pid))
    time.sleep(.6)
    with (root/'local/session.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        payload=ROOT/'payload'
        extract(ROOT/ASSET,payload,digest,tag)
        backup=root/('backup-'+ROOT.name[7:])
        swap(root,payload,backup)
        (root/'local/update-result').write_text('ok '+ROOT.name,'ascii')
    subprocess.Popen([str(root/'Euboulia.exe')],cwd=root)

def discard(stage):
    if stage and stage.parent==ROOT/'local' and re.fullmatch(r'update-[0-9a-f]{32}',stage.name):
        if stage.resolve()==stage:shutil.rmtree(stage,ignore_errors=True)

class Manager:
    def __init__(self,home,workspace,managed):
        from release_info import SEMVER
        self.home=home
        self.ws=workspace
        self.private=not MAC and ('-' in SEMVER or (ROOT/'ai_hub.py').exists() or (ROOT/'installed.mode').exists())
        self.current=SEMVER
        self.supported=not MAC and (self.private or (managed and os.getenv('EUBOULIA_DESKTOP_UPDATES')=='1' and home==ROOT/'local' and home.resolve()==home))
        self.lock=threading.RLock()
        self.state='idle'
        self.problem=''
        self.release=None
        self.stage=None
        self.done=0
        self.checked=0
        self.latest=''
        self.installed=''
        self.auto=not (home/'skip-update-check').exists()
        try:
            tag,when=(home/'update-check').read_text('ascii').split()
            version(tag)
            if 0<=time.time()-int(when)<86400:
                self.checked=int(when)
                self.latest=tag
        except (ValueError,OSError):pass
        result=home/'update-result'
        if not MAC and not self.private and result.exists() and home.resolve()==ROOT/'local':
            try:
                status,name=result.read_text('ascii').split()
                if status=='ok':discard(home/name)
                else:self.problem='locked'
                result.unlink()
            except (ValueError,OSError):pass

    def newer(self):
        if not self.latest:return False
        if self.private:return not self.sibling().exists()
        return version(self.latest)>version(self.current)

    def sibling(self):
        return ROOT.parent/('Euboulia-Free-'+self.latest)

    def snapshot(self,error=''):
        result=dict(state=self.state,private=self.private,current=self.current,latest=self.latest,
                    available=self.newer(),checked=self.checked,auto=self.auto,supported=self.supported,
                    error=error or self.problem,size=self.release['size'] if self.release else 0,
                    done=self.done,installed=self.installed)
        if MAC:
            result.update(platform='mac',arch=ARCH,download=bool(self.release and self.release['url']))
        return result

    def progress(self,n):
        with self.lock:self.done=n

    def worker(self,install):
        stage=None
        try:
            release=latest()
            with self.lock:
                if install and release['tag']!=self.latest:install=False
                self.release=release
                self.latest=release['tag']
                self.checked=int(time.time())
                try:(self.home/'update-check').write_text(self.latest+' '+str(self.checked),'ascii')
                except OSError:pass
                if MAC or not install or not self.newer():
                    self.state='idle'
                    return
            check(shutil.disk_usage(self.home).free>release['size']+800*1024**2,'space')
            stage=(ROOT.parent if self.private else self.home)/('update-'+uuid.uuid4().hex)
            stage.mkdir()
            download(release,stage/ASSET,self.progress)
            if self.private:
                extract(stage/ASSET,stage/'payload',release['sha'],release['tag'])
            else:
                shutil.copytree(ROOT/'runtime',stage/'runtime')
                shutil.copy2(__file__,stage/'updater.py')
            with self.lock,self.ws.gate:
                check(self.ws.job()['state']!='running','busy')
                if self.private:
                    check(not self.sibling().exists(),'exists')
                    (stage/'payload').rename(self.sibling())
                    self.installed=str(self.sibling())
                    self.state='installed'
                else:
                    self.stage=stage
                    stage=None
                    self.ws.updating=True
                    self.state='installing'
        except Exception as exc:
            with self.lock:
                self.state='idle'
                self.problem=str(exc) if isinstance(exc,UpdateError) else 'network' if stage is None else 'failed'
        finally:
            if stage:shutil.rmtree(stage,ignore_errors=True)

    def call(self,msg):
        op=msg.get('action')
        with self.lock:
            if op=='preference':
                marker=self.home/'skip-update-check'
                if msg.get('automatic') is True:marker.unlink(missing_ok=True)
                else:marker.touch()
                self.auto=not marker.exists()
            if op=='show' and self.private and self.installed:
                os.startfile(self.installed)
            if self.state=='idle' and op in ('auto','check','install'):
                if op=='auto' and (not self.auto or time.time()-self.checked<86400 or self.problem):
                    return self.snapshot()
                install=op=='install'
                if install:
                    if not self.supported or msg.get('version')!=self.latest or not self.newer():
                        return self.snapshot('invalid')
                    if self.ws.job()['state']=='running':return self.snapshot('busy')
                self.state='downloading' if install else 'checking'
                self.done=0
                self.problem=''
                threading.Thread(target=self.worker,args=(install,),daemon=True).start()
            return self.snapshot()

    def shutdown(self):
        with self.lock:
            if not MAC and not self.private and self.state=='installing':
                s=self.stage
                subprocess.Popen([str(s/'runtime/python.exe'),'-B','-X','utf8',str(s/'updater.py'),
                                  '--apply',str(os.getppid()),self.release['tag'],self.release['sha']],
                                 cwd=s,creationflags=subprocess.CREATE_NO_WINDOW,
                                 stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

if not MAC and __name__=='__main__' and len(sys.argv)==5 and sys.argv[1]=='--apply':
    try:apply(*sys.argv[2:])
    except Exception:
        if ROOT.parent.name=='local':
            (ROOT.parent/'update-result').write_text('failed '+ROOT.name,'ascii')
        ctypes.windll.user32.MessageBoxW(None,'Update failed. Reopen Euboulia to retry.\n更新失败，请重新打开 Euboulia 重试。','Euboulia',16)
