"""Start the workstation, or reopen the running copy for this data folder."""
import os,sys,json,subprocess,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parent
# Keep this portable copy's worker and native SQL temporary files on the project drive.
temp_dir=ROOT/'local'/'runtime'/'temp'
if sys.platform!='darwin' and not (ROOT/'installed.mode').is_file():
    temp_dir.mkdir(parents=True,exist_ok=True)
    for variable in ('TEMP','TMP','TMPDIR','SQLITE_TMPDIR'):
        os.environ[variable]=str(temp_dir)
sys.path.insert(0,str(ROOT))
import server
from locations import data_folder

def main():
    if sys.platform=='darwin':
        import launch_mac
        return launch_mac.main()
    if '--managed' not in sys.argv and '--no-browser' not in sys.argv:
        subprocess.Popen([str(ROOT/'Euboulia.exe')],cwd=ROOT)
        return
    home=data_folder(); home.mkdir(exist_ok=True,parents=True)
    live=home/'session.url'
    # Windows frees this handle if the terminal is closed unexpectedly.
    lock=(home/'session.lock').open('a+b')
    if os.name=='nt':
        import msvcrt
        lock.seek(0)
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            import re,time
            for attempt in range(40):
                url=live.read_text('utf8').strip() if live.exists() else ''
                if re.fullmatch(r'http://127\.0\.0\.1:[1-9][0-9]{2,4}/',url):
                    try:
                        req=urllib.request.Request(url+'api/meta',b'{}',{'Content-Type':'application/json'})
                        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=4) as resp:
                            if 'Euboulia' in json.load(resp).get('version',''):
                                print(url);return
                    except OSError:pass
                time.sleep(.15)
            raise SystemExit('Euboulia已经启动。请查看之前的窗口，等待牌库打开。')
    managed='--managed' in sys.argv
    extra=[]
    if managed:extra.append('--managed')
    port=0
    if (home/'port.txt').exists():
        number=(home/'port.txt').read_text('ascii').strip()
        if number.isdigit() and 1024<=int(number)<=65535:port=int(number)
    sys.argv=['server.py','--home',str(home),'--port',str(port),'--ready-file',str(live)]+extra
    try:
        try:server.run()
        except OSError as exc:
            if getattr(exc,'winerror',None)!=10048 and exc.errno!=98:raise
            sys.argv[4]='0'
            server.run()
    finally:
        lock.close()
if __name__=='__main__':main()
