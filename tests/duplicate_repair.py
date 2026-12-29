"""Exercise repeat imports with missing, partial and interrupted indexes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys, time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from player_card import SAMPLE, workspace
import fast_view, quick_index, maintenance, messages


def run(folder):
    w=workspace.Workspace(folder/'local')
    source=folder/'sample.txt'
    source.write_text(SAMPLE,encoding='utf8')
    try:
        def load(added=0,duplicates=1):
            w.call('import',dict(source='GG',path=str(source)))
            end=time.monotonic()+30
            while w.job()['state']=='running':
                assert time.monotonic()<end,w.job()
                time.sleep(.02)
            j=w.job()
            assert j['state']=='done' and j['added']==added and j['duplicates']==duplicates,j
            return j
        def ready(mode=None):
            j=load()
            assert j['buildReady'] and j.get('autoRepair')==mode,j
            assert not j.get('tourPending')
            assert j['quickIndex']['ready'] and j['quickIndex']['hands']==2
            assert w.call('meta',{})['generation']==gen
            assert messages.message(j['message']).startswith('Missing indexes' if mode else 'Indexes verified')
        assert load(1,0)['buildReady']
        second=SAMPLE.replace('QA000001','QA000002').replace("'Testing'","'Second'")
        source.write_text(SAMPLE+'\n'+second,encoding='utf8')
        assert load(1,1)['buildReady']
        source.write_text(SAMPLE,encoding='utf8')
        gen=w.call('meta',{})['generation']
        base=sorted(w.index.glob('*.eq4'))
        quick=sorted(w.index.glob('*.eq4.qf'))
        assert len(base)==len(quick)==2
        with patch.object(maintenance,'prepare',side_effect=AssertionError('unexpected rebuild')), \
             patch.object(quick_index,'build',side_effect=AssertionError('unexpected quick rebuild')):
            ready()

        # A change to player groups does not invalidate the hand indexes.
        # Cached display data must still require an exact generation match.
        other=gen.rsplit('-',1)[0]+'-99'
        assert maintenance.summary_read(w.index,'main','chart',other) is None
        assert maintenance._summary_complete(w.index,'main','chart',other,'points')
        assert not maintenance._summary_complete(w.index,'main','chart',gen.rsplit('-',3)[0]+'-0-0-0','points')

        # Repeating batch one must also repair batch two. Keep all good files.
        fast_view.release()
        stable={p:p.stat().st_mtime_ns for p in [*base,quick[0]]}
        quick[1].write_bytes(b'truncated')
        request=dict(scope={},request=dict(spot='open',action='RFI'))
        assert not w.call('quick',request)['indexed']
        with patch.object(maintenance,'prepare',side_effect=AssertionError('unexpected full rebuild')):
            ready('quick')
        assert w.call('quick',request)['indexed']
        assert all(p.stat().st_mtime_ns==stamp for p,stamp in stable.items())

        fast_view.release()
        base[1].unlink()
        ready('stats')
        assert base[1].exists() and base[0].stat().st_mtime_ns==stable[base[0]]
        (w.index/'main.chart.summary.json').unlink()
        ready('stats')

        fast_view.release()
        quick[1].unlink()
        for error in [InterruptedError(),OSError('disk full')]:
            with patch.object(quick_index,'build',side_effect=error):
                j=load()
                assert j['committed'] and not j['buildReady'] and j['autoRepair']=='quick',j
                assert w.call('meta',{})['hands']==2
        ready('quick')
        ready()
        print('Duplicate repair, partial coverage, cache invalidation, failure and retry OK')
    finally:
        w.stop()


if __name__=='__main__':
    with TemporaryDirectory() as tmp:run(Path(tmp))
