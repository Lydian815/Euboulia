"""macOS bundle smoke test with the packaged interpreter and an isolated HOME.

Run python3 -I -B tests/mac_smoke.py /path/to/Contents/Resources/Euboulia.
No browser, system file dialog, real workspace, or external service is used.
"""
import http.cookiejar,json,os,platform,subprocess,sys,tempfile,time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request,ProxyHandler,HTTPCookieProcessor,build_opener
from urllib.parse import urlsplit


def run(root,home):
    env=dict(os.environ,HOME=str(home))
    local=home/'Library'/'Application Support'/'Euboulia'
    ready=local/'session.url'
    exe=[sys.executable,'-I','-B']
    entry=[str(root.parents[1]/'MacOS'/'Euboulia'),'--no-browser']
    options=dict(env=env,cwd=home)
    # Fail closed if a future runtime ignores HOME.
    subprocess.run(exe+['-c','import pathlib,os; assert str(pathlib.Path.home()) == os.environ["HOME"]'],
                   **options,check=True,timeout=10)
    for attempt in range(2):
        process=subprocess.Popen(entry,**options)
        try:
            until=time.monotonic()+60
            while not ready.exists():
                assert process.poll() is None,'Launcher exited early'
                assert time.monotonic()<until,'Local server startup timed out'
                time.sleep(.1)
            link=ready.read_text('ascii')
            url=urlsplit(link)
            assert url.scheme=='http' and url.hostname=='127.0.0.1' and url.port and url.path=='/'
            assert ready.stat().st_mode&0o077==0
            origin=f'http://127.0.0.1:{url.port}'
            client=build_opener(ProxyHandler({}),HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def get_page(path):
                with client.open(path,timeout=10) as reply:
                    assert reply.geturl()==origin+'/'
                    return reply.read().decode('utf8')
            def call(op,**body):
                request=Request(origin+'/api/'+op,json.dumps(body).encode('utf8'),
                                {'Content-Type':'application/json','Origin':origin})
                with client.open(request,timeout=60) as reply:return json.load(reply)
            try:call('meta')
            except HTTPError as exc:assert exc.code==403
            else:raise AssertionError('Missing desktop cookie accepted')
            assert 'data-desktop="mac"' in get_page(link)
            assert 'recovery' not in call('meta')
            if attempt:
                assert 'lang="zh-CN"' in get_page(origin+'/')
                assert call('meta')['hands']==1
            else:
                subprocess.run(entry,**options,check=True,timeout=20)
                assert ready.read_text('ascii')==link and process.poll() is None
                tab='acbd1001-0010-4800-1000-010101010101'
                assert call('desktop',action='attach',tab=tab)['tabs']==1
                assert call('desktop',action='detach',tab=tab)['tabs']==0
                update=call('updates',action='status')
                assert update['platform']=='mac' and update['arch']==platform.machine() and not update['supported']
                assert call('updates',action='install')['error']=='invalid'
                assert call('language',language='zh-CN')['language']=='zh-CN'
                sample=home/'示例 #1.txt'
                fixture=Path(__file__).with_name('player_card.py').read_text('utf8')
                sample.write_text(fixture.split('SAMPLE="""')[1].split('"""')[0],'utf8')
                job=call('import',source='GG',path=str(sample))
                until=time.monotonic()+120
                while job['state']=='running':
                    assert time.monotonic()<until,job
                    time.sleep(.2)
                    job=call('job')
                assert job['state']=='done' and job['added']==1 and job['buildReady'],job
                assert call('meta')['hands']==1
                assert call('basic-stats',scope={})['players']==6
                quick=call('quick',scope={},request={'spot':'open','action':'RFI','me':['BTN']})
                assert quick['indexed'] and quick['groups'][0]['0']['hits']==1
            assert call('desktop',action='quit')['quitting']
            assert process.wait(timeout=30)==0
            assert not ready.exists()
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


if __name__=='__main__':
    if sys.platform!='darwin':raise SystemExit('Run on macOS with the packaged interpreter')
    root=Path(sys.argv[1]).resolve(strict=True)
    sys.path.insert(0,str(root))
    import picker
    with tempfile.TemporaryDirectory(prefix='Euboulia QA ') as folder:
        home=Path(folder).resolve()
        for kind in (True,False):
            subprocess.run(['/usr/bin/osacompile','-o',str(home/f'{kind}.scpt'),'-e',picker.mac_prompt(kind)],
                           timeout=15,check=True,env=dict(os.environ,HOME=str(home)))
        run(root,home)
    print('macOS local server, lock, file chooser syntax, update mode, import, HUD, quick filter and restart passed.')
