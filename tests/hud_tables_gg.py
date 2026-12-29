"""Native GG HUD over mixed stakes, short tables, straddles and antes."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'out' / 'Euboulia'),str(ROOT / 'tests')]
import workspace
from multi_card_positions_test import steal, PLAIN, LIVE
sys.path.insert(0,str(ROOT / 'out' / 'Euboulia'))


def records():
    for n in range(2,10):
        for st in range(int(n>=3)+1):
            for ante in (0,1):
                for cap in sorted({n,9}):
                    for actor in range(n-1):
                        value = n*100000 + st*10000 + ante*1000 + cap*10 + actor
                        text = steal(value,n,st,ante,actor,table='Zoom',cap=cap)
                        text = text.replace('PokerStars Hand #','Poker Hand #QA').replace(' USD)',')')
                        text = text.replace('12:00:00 UTC','12:00:00')
                        yield text, (n,st,ante,cap)


def run(folder):
    w = workspace.Workspace(folder / 'local')
    try:
        samples = list(records())
        file = folder / 'mixed.txt'
        file.write_text('\n\n'.join(t for t,_ in samples)+'\n','utf8')
        w.call('import',dict(source='GG',path=str(file)))
        deadline = time.monotonic()+90
        while w.job()['state']=='running':
            assert time.monotonic()<deadline,w.job()
            time.sleep(.05)
        job = w.job()
        assert job['state']=='done' and job['added']==len(samples) and not job['errors'],job

        def read(table='',**scope):
            return w.call('basic-stats',dict(scope=scope,tableType=table))

        total = read()
        assert total['n']==len(samples)
        assert len(total['tableTypes'])==len(set(key for _,key in samples))
        assert total['players']==sum(key[0] for _,key in samples)
        assert total['stats']['pfr'][0]==len(samples)
        for row in total['tableTypes']:
            n,st,ante,cap = row['dealt'],row['straddle']>0,row['ante']>0,row['maxSeats']
            assert row['site']=='GG' and (row['sb'],row['bb'])==(1,2),row
            assert row['straddle']==2*st and row['ante']==ante*.5,row
            assert row['anteKind']==('uniform' if ante else 'none'),row
            assert row['n']==n-1 and cap in {9,n},row
            positions = (LIVE if st else PLAIN)[n].split()
            assert set(row['positions'])==set(positions),row
            card = read(row['id'])
            assert card['tableTypes']==total['tableTypes']
            assert card['n']==n-1 and card['players']==n*(n-1),row
            assert abs(card['profit'])<1e-8
            for i,p in enumerate(positions):
                v = card['stats']
                assert list(v['vpip.'+p])==[int(i<n-1),n-1],(row,p,v['vpip.'+p])
                assert list(v['rfi.'+p])==[int(i<n-1),n-1-i],(row,p,v['rfi.'+p])
            if st and n==8:
                assert list(card['stats']['blind.ST.BB.fold'])==[1,1]
        assert read(start='2026-02-01')['tableTypes']==[]
        assert read(positions=['BB'])['players']==len(samples)
        early=read(positions=['UTG+1'])
        expected=sum('UTG+1' in (LIVE if st else PLAIN)[n] for _,(n,st,_,_) in samples)
        assert early['players']==early['stats']['vpip.UTG+1'][1]==expected
        assert read(positions=['UTG'],lo=1,hi=3)['n']==3
        print(f'GG HUD OK: {len(samples)} hands, {len(total["tableTypes"])} table types')
    finally:
        w.stop()


if __name__=='__main__':
    with TemporaryDirectory() as tmp:
        run(Path(tmp))
