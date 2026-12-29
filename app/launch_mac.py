"""macOS application entry point. Serve the bundled UI in the default browser."""
import errno,os,re,secrets,subprocess,sys,threading,time
from pathlib import Path

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from locations import data_folder


def open_item(item):
    subprocess.run(['/usr/bin/open',str(item)],check=True,timeout=15)


class MacDesktop:
    """One browser session per workspace, with a separate lease for every tab."""
    def __init__(self,browser):
        self.entry='/?session='+secrets.token_urlsafe(32)
        self.browser=browser
        self.tabs=set()
        self.gate=threading.Lock()
        self.active=0
        self.closing=False
        self.deadline=None

    def start(self,host,url):
        self.host=host
        self.cookie=f'euboulia_{host.server_port}='+secrets.token_urlsafe(32)
        # Keep the origin stable so browser settings survive a restart.
        (host.home/'port.txt').write_text(str(host.server_port),'ascii')
        link=url.rstrip('/')+self.entry
        tmp=host.home/'session.tmp'
        tmp.write_text(link,'ascii')
        tmp.replace(host.home/'session.url')
        if self.browser:
            open_item(link)
            self.deadline=time.monotonic()+180
            threading.Thread(target=self.watch,daemon=True).start()

    def authorized(self,headers):
        return any(v.strip()==self.cookie for v in headers.get('Cookie','').split(';'))

    def begin(self):
        with self.gate:
            if self.closing:return False
            self.active+=1
            return True

    def end(self):
        with self.gate:
            self.active-=1
            if self.closing and not self.active:
                threading.Thread(target=self.host.shutdown,daemon=True).start()

    def busy(self):
        ws=self.host.workspace
        return hasattr(ws,'job') and ws.job()['state']=='running'

    def watch(self):
        # A reload, a language change or a library switch also closes a document.
        # Never cancel a background import because the last tab was closed.
        while True:
            time.sleep(2)
            with self.gate:
                if self.closing:return
                if self.deadline is None or time.monotonic()<self.deadline or self.active or self.busy():continue
                self.closing=True
            self.host.shutdown()
            return

    def call(self,msg):
        action=msg.get('action')
        if action=='folder':
            open_item(self.host.home)
            return dict(opened=True)
        with self.gate:
            if action=='quit':
                if self.active>1 or self.busy():return dict(busy=True)
                self.closing=True
                return dict(quitting=True)
            tab=msg.get('tab')
            if not isinstance(tab,str) or not re.fullmatch('[0-9a-f-]{36}',tab):raise ValueError('Invalid tab')
            if action=='attach':
                self.tabs.add(tab)
                self.deadline=None
            elif action=='detach':
                self.tabs.discard(tab)
                if not self.tabs:self.deadline=time.monotonic()+20
            else:raise ValueError('Invalid desktop action')
            return dict(tabs=len(self.tabs))


def main():
    import fcntl
    os.umask(0o077)
    home=data_folder()
    home.mkdir(mode=0o700,parents=True,exist_ok=True)
    live=home/'session.url'
    browser='--no-browser' not in sys.argv
    with (home/'session.lock').open('a+b') as lock:
        try:fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            for _ in range(120):
                try:link=live.read_text('ascii').strip()
                except (OSError,UnicodeError):link=''
                if re.fullmatch(r'http://127\.0\.0\.1:[1-9][0-9]{3,4}/\?session=[\w-]{43}',link,re.ASCII):
                    if browser:open_item(link)
                    return
                time.sleep(.25)
            raise RuntimeError('Euboulia is still starting.')
        live.unlink(missing_ok=True)
        import server
        try:port=int((home/'port.txt').read_text('ascii'))
        except (ValueError,OSError):port=0
        if not 1024<=port<=65535:port=0
        sys.argv=['server.py','--home',str(home),'--port',str(port),'--ready-file',str(live)]
        try:
            try:server.run(MacDesktop(browser))
            except OSError as exc:
                if not port or exc.errno!=errno.EADDRINUSE:raise
                sys.argv[4]='0'
                server.run(MacDesktop(browser))
        finally:live.unlink(missing_ok=True)


if __name__=='__main__':
    headless='--no-browser' in sys.argv
    try:main()
    except Exception:
        if not headless:
            subprocess.run(['/usr/bin/osascript','-e',
                'display alert "Euboulia" message "Could not open the app. Check your workspace and permissions. 请检查牌库目录及读写权限。"'])
        raise
