"""Offline UI server. Only loopback, no public directory listing or remote scripts."""
import argparse,json,os,sqlite3,sys,threading,traceback,zipfile,secrets
from release_info import SEMVER
import updater
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit
from workspace import Workspace,Stale,pack,VERSION,FORMATS
from locations import data_folder,language,save_language,theme,save_theme,DARK_THEMES
import messages
ROOT=Path(__file__).resolve().parent
WEB=ROOT/'web'
ROUTES={'/','/overview','/positions','/hands','/players','/research/lines','/popup','/mtt','/mtt-hud'}
MIME={'.html':'text/html; charset=utf-8','.js':'application/javascript; charset=utf-8',
      '.css':'text/css; charset=utf-8','.svg':'image/svg+xml','.woff2':'font/woff2','.png':'image/png'}
ASSETS={'/'+f.name:f for f in WEB.iterdir() if f.is_file() and f.suffix in MIME}
LIMIT=8*1024*1024
class Handler(BaseHTTPRequestHandler):
    server_version='Euboulia'
    sys_version=''
    def setup(self):
        super().setup()
        self.connection.settimeout(40)
    def log_message(self,*args):pass
    def send(self,data,kind='application/json; charset=utf-8',code=200):
        if not isinstance(data,bytes):data=pack(data).encode('utf8')
        try:
            self.send_response(code)
            self.send_header('Content-Type',kind)
            if kind.startswith('text/csv'):self.send_header('Content-Disposition','attachment; filename="Euboulia.csv"')
            self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('Cross-Origin-Resource-Policy','same-origin')
            self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            if data:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError,TimeoutError):pass
    def error(self,code,message):
        text=messages.message(str(message),language(self.server.home))
        self.send(dict(error=text,code=code),code=code)
    def allowed(self):
        host=self.headers.get('Host','')
        return (host=='127.0.0.1:'+str(self.server.server_port)
          and self.headers.get('Origin','http://'+host)=='http://'+host
          and self.headers.get('Sec-Fetch-Site','none') in ('same-origin','none'))
    def do_GET(self):
        if not self.allowed():return self.error(403,'仅允许同源本机访问。')
        desktop=self.server.desktop
        if desktop:
            if self.path==desktop.entry:
                self.send_response(303)
                self.send_header('Location','/')
                self.send_header('Set-Cookie',desktop.cookie+'; Path=/; HttpOnly; SameSite=Strict')
                self.send_header('Cache-Control','no-store')
                self.send_header('Referrer-Policy','no-referrer')
                self.send_header('Content-Length','0')
                self.end_headers()
                return
            if not desktop.authorized(self.headers):
                return self.error(403,'Reopen Euboulia.app to start a session. 请重新打开 Euboulia.app。')
        path=urlsplit(self.path).path
        if path=='/favicon.ico':return self.send(b'','image/x-icon',204)
        file=WEB/'index.html' if path in ROUTES else ASSETS.get(path)
        if not file:return self.error(404,'页面不存在。')
        content=file.read_bytes()
        if desktop and file.name=='index.html':
            content=content.replace(b'<html ',b'<html data-desktop="mac" ',1)
        if file.name=='index.html':
            current=language(self.server.home)
            skin=theme(self.server.home)
            attrs=f'data-theme="{skin}"' + (' data-dark' if skin in DARK_THEMES else '')
            content=content.replace(b'<html ',('<html '+attrs+' ').encode('ascii'),1)
            content=content.replace(b'lang="en"',f'lang="{current}"'.encode('ascii'),1)
        self.send(content,MIME[file.suffix])
    def do_POST(self):
        if not self.allowed():return self.error(403,'仅允许同源本机访问。')
        if not self.path.startswith('/api/'):return self.error(404,'接口不存在。')
        if self.headers.get_content_type()!='application/json':return self.error(415,'接口只接收 application/json。')
        desktop=self.server.desktop
        if desktop:
            if not desktop.authorized(self.headers):return self.error(403,'Open Euboulia.app')
            if not desktop.begin():return self.error(409,'Exiting Euboulia')
        try:self.post()
        finally:
            if desktop:desktop.end()
    def post(self):
        try:
            n=int(self.headers.get('Content-Length','0'))
            if n<1 or n>LIMIT:return self.error(413,'请求正文不应超过 8 MiB，导入请传本地文件路径。')
            msg=json.loads(self.rfile.read(n).decode('utf-8-sig'))
            if not isinstance(msg,dict):raise ValueError('请求需为 JSON 对象。')
            op=self.path[5:]
            if op=='desktop' and self.server.desktop:
                if self.headers.get('Origin')!='http://127.0.0.1:'+str(self.server.server_port):
                    return self.error(403,'Local window required')
                return self.send(self.server.desktop.call(msg))
            if op in ('updates','update-state'):
                if not self.server.updates:raise ValueError('Unavailable in recovery mode')
                if op=='updates' and self.headers.get('Origin')!='http://127.0.0.1:'+str(self.server.server_port):
                    return self.error(403,'Local window required')
                return self.send(self.server.updates.call(msg if op=='updates' else {}))
            if op=='guide-seen':
                if isinstance(self.server.workspace,Recovery):raise ValueError('Library in recovery mode')
                (self.server.home/'guide-seen').touch(exist_ok=True)
                if msg.get('part')==2:(self.server.home/'tour-seen').touch(exist_ok=True)
                return self.send(dict(guideSeen=True))
            if op=='theme':
                if isinstance(self.server.workspace,Recovery):raise ValueError('Library in recovery mode')
                return self.send(save_theme(self.server.home,msg.get('theme')))
            if op=='language':
                if isinstance(self.server.workspace,Recovery):raise ValueError('Library in recovery mode')
                return self.send(save_language(self.server.home,msg.get('language')))
            current=language(self.server.home)
            if op=='export':msg['english']=current!='zh-CN'
            data=self.server.workspace.call(op,msg)
            if op=='meta':
                home=self.server.home
                try:pending=(home/'tour-pending').read_text('utf8')==str(data.get('library'))
                except (OSError,UnicodeError):pending=False
                data=dict(data,guideSeen=(home/'guide-seen').is_file(),tourSeen=(home/'tour-seen').is_file(),
                          tourPending=pending and bool(data.get('hands')))
            if current!='zh-CN':data=messages.translate_response(op,data,current)
            self.send(data,'text/csv; charset=utf-8' if op=='export' else 'application/json; charset=utf-8')
        except Stale as exc:self.error(409,exc)
        except InterruptedError:self.error(409,'已取消。')
        except (KeyError,TypeError,IndexError,AttributeError,OverflowError,RecursionError) as exc:
            self.error(400,'请求字段缺失或格式有误。'+str(exc)[:155])
        except (ValueError,zipfile.BadZipFile) as exc:self.error(400,exc)
        except sqlite3.OperationalError as exc:
            self.error(409,'查询已取消。' if 'interrupted' in str(exc) else '数据库操作未完成。'+str(exc)[:180])
        except (OSError,sqlite3.Error) as exc:self.error(400,'读写失败。'+str(exc)[:300])
        except Exception:
            traceback.print_exc()
            self.error(500,'本地操作失败，请查看终端并保留原始数据。')

class Recovery:
    def __init__(self,reason):self.reason=reason
    def call(self,op,msg):
        if op=='meta':return dict(version=VERSION,formats=FORMATS,recovery=self.reason)
        raise ValueError('牌库未就绪。当前只提供恢复说明。')
    def stop(self):pass

def open_workspace(home):
    try:return Workspace(home)
    except (ValueError,sqlite3.DatabaseError,KeyError,TypeError,PermissionError,OSError) as exc:
        if isinstance(exc,PermissionError):reason='工作区没有足够的读写权限。'
        elif isinstance(exc,json.JSONDecodeError):reason='工作区目录 JSON 不完整。'
        elif isinstance(exc,ValueError):reason=str(exc)
        else:reason='现有工作区无法安全打开，请检查牌库文件、磁盘空间与访问权限。'
        return Recovery(reason)

class LocalServer(ThreadingHTTPServer):
    daemon_threads=True
    request_queue_size=48
    allow_reuse_address=sys.platform=='darwin'
    desktop=None

def wait_for_launcher():
    # Spawn in managed mode inherits the launcher's pipe on Windows.
    # A concurrent synchronous read can block another process opening stdin.
    import os
    if os.name=='nt':
        import ctypes,msvcrt,time
        from ctypes import wintypes as w
        handle=msvcrt.get_osfhandle(sys.stdin.fileno())
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kind=kernel.GetFileType
        kind.argtypes=[w.HANDLE];kind.restype=w.DWORD
        if kind(handle)==3: # FILE_TYPE_PIPE
            peek=kernel.PeekNamedPipe
            peek.argtypes=[w.HANDLE,w.LPVOID,w.DWORD,w.LPVOID,ctypes.POINTER(w.DWORD),w.LPVOID]
            peek.restype=w.BOOL
            n=w.DWORD()
            while peek(handle,None,0,None,ctypes.byref(n),None):
                if n.value:
                    if b'\n' in os.read(sys.stdin.fileno(),min(n.value,4096)):return
                time.sleep(.3)
            return
    sys.stdin.readline()

def run(desktop=None):
    parser=argparse.ArgumentParser()
    parser.add_argument('--home',type=Path,default=data_folder())
    parser.add_argument('--port',type=int,default=0)
    parser.add_argument('--managed',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--ready-file',type=Path)
    args=parser.parse_args()
    if sys.version_info<(3,14):raise SystemExit('Python 3.14+ required.')
    if sys.stdout:sys.stdout.reconfigure(errors='replace')
    with LocalServer(('127.0.0.1',args.port),Handler) as host:
        host.home=args.home
        host.desktop=desktop
        host.workspace=open_workspace(args.home)
        host.updates=updater.Manager(args.home,host.workspace,args.managed) if isinstance(host.workspace,Workspace) else None
        url='http://127.0.0.1:'+str(host.server_port)+'/'
        print('Euboulia   '+url+'\n仅在本机运行。按 Ctrl+C 安全退出。',flush=True)
        if desktop:desktop.start(host,url)
        elif args.ready_file:args.ready_file.write_text(url,encoding='utf8')
        if args.managed:
            def on_launcher_exit():
                try:wait_for_launcher()
                finally:host.shutdown()
            threading.Thread(target=on_launcher_exit,daemon=True).start()
        try:host.serve_forever(poll_interval=.3)
        except KeyboardInterrupt:pass
        finally:
            host.workspace.stop()
            if host.updates:host.updates.shutdown()
            if args.ready_file:args.ready_file.unlink(missing_ok=True)
if __name__=='__main__':run()
