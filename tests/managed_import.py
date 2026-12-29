"""Optional Windows integration test, run after Build.ps1 with the bundled Python.

Recreate the managed stdin pipe and a fragmented ZIP in a disposable copy.
This test does not use the real library, the network, or the user's profiles.
"""
from pathlib import Path
import json, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'out'/'Euboulia'
SAMPLE=(ROOT/'tests/player_card.py').read_text('utf8').split('SAMPLE="""')[1].split('"""')[0]
N=195494

def generate(path):
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as z:
        for lo in range(0,N,100):
            lines=[]
            for i in range(lo,min(lo+100,N)):
                name='RC'+str(2000000000000+i)
                if i in (12,N-2):
                    lines.append(f'Poker Hand #{name}: damaged header\n*** SUMMARY ***\n\n')
                else:
                    raw=SAMPLE.replace('QA000001',name).replace('02 04:05:06',
                          f'{2+i//86400:02d} {i//3600%24:02d}:{i//60%60:02d}:{i%60:02d}')
                    for j,player in enumerate('ABCDE'):
                        pid=f'{(i*443+j*37)%7123+10000:08x}'
                        raw=raw.replace(' '+player+' (',' '+pid+' (').replace('\n'+player+':','\n'+pid+':').replace('\n'+player+' collected','\n'+pid+' collected')
                    lines.append(raw.replace("'Testing'",f"'Table{i%328}'")+'\n')
            z.writestr(f'histories/part-{lo:06d}.txt',''.join(lines))

def run(folder):
    copy=folder/'test'
    shutil.copytree(APP,copy,ignore=shutil.ignore_patterns('local','*.db*','backup-*','__pycache__'))
    source=folder/'history.zip'
    generate(source)
    with subprocess.Popen([str(copy/'runtime/python.exe'),'-B','-X','utf8','launch.py','--managed','--no-browser'],
              cwd=copy,stdin=subprocess.PIPE,stdout=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW) as server:
        try:
            url=server.stdout.readline().decode().split()[-1]
            assert url.startswith('http://127.0.0.1:')
            client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
            def call(op,**obj):
                req=urllib.request.Request(url+'api/'+op,json.dumps(obj).encode(),{'Content-Type':'application/json'})
                with client.open(req,timeout=30) as r:return json.load(r)
            def wait(job):
                until=time.monotonic()+180
                while job['state']=='running':
                    if time.monotonic()>until:
                        call('job-cancel')
                        raise TimeoutError(job)
                    time.sleep(.2)
                    job=call('job')
                assert job['state']=='done',job
                return job
            job=wait(call('import',path=str(source),source='GG'))
            assert (job['seen'],job['added'],job['errors'])==(N,N-2,2),job
            assert job['buildReady'],job
            meta=call('meta')
            assert meta['quickIndex']['ready'] and meta['hands']==N-2
            def quick(**extra):
                return call('quick',scope={},request=dict(stage=1,spot='c1',action='C-Bet',**extra))
            result=quick(prefetch=True)
            assert result['indexed'] and result['groups'][0]['0']['hits']==N-2
            assert result['hands'][40:80]==quick(page=1)['hands']
            assert len(quick(page=3000)['hands'])==40
            built=wait(call('prepare-stats',quickOnly=True,rebuildQuick=True,generation=meta['generation']))
            assert built['buildReady'] and quick()['indexed']
            again=wait(call('import',path=str(source),source='GG'))
            assert again['added']==0 and again['duplicates']==N-2 and again['errors']==2,again
            print('Managed import, rebuild, pagination and duplicates OK',job['added'],job['buildSeconds'],meta['quickIndex']['bytes'])
        finally:
            server.stdin.close()
            try:server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
                raise

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as tmp:run(Path(tmp))
