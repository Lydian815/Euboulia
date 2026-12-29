"""Synthetic cash breakdowns. Optionally compare the packed reader with a GG sample."""
from contextlib import closing
from pathlib import Path
import math
import sys

root = Path(__file__).resolve().parents[1]
build = Path(sys.executable).resolve().parents[1]
sys.path[:0] = [str(root/'tests'), str(build if (build/'profit_table.py').is_file() else root/'app')]
import store, identity_bridge as identity, multi_store, profit_table, results, wpk_import
from wpk_parser_test import eight, walk, flop_bet
from wpk_trial_test import stars


def synthetic():
    with closing(store.connect(':memory:')) as db:
        multi_store.initialize(db)
        db.execute("INSERT INTO batches(id,status) VALUES(1,'done')")
        for raw in (walk(), flop_bet(), eight(), stars().replace('2026/01','2026/02')):
            platform = wpk_import.classify(raw)
            parsed, currency, zone = wpk_import.parse(raw,platform)
            assert multi_store.save(db,1,raw,parsed,currency,zone,[])=='added'
        db.commit()
        multi_store.bind(db)
        def run(**raw):
            s = identity.scope_for(db,raw)
            p = profit_table.calculate(db,s)
            curve = results.overview(db,s)
            assert p['summary']['players']==curve['player_hands']
            for k in ('net','ev','bb100'):
                x,y = p['summary'][k],curve[k]
                assert x==y or math.isclose(x,y,abs_tol=1e-9)
            return p
        all_rows = run()
        # The two currencies share a blind of 2 but never a stake row.
        assert [r['key'] for r in all_rows['stakes']]==[('CNY',2,4),('USD',2,0)]
        assert [r['players'] for r in all_rows['month']]==[3,16]
        assert len(all_rows['source'])==2
        assert all_rows['summary']['players']==19
        assert math.isclose(all_rows['summary']['rake'],.375)
        assert all_rows['summary']['wwsf']==50
        assert all_rows['summary']['wtsd']==0 and all_rows['summary']['wsd'] is None
        st = run(positions=['ST'])['summary']
        assert st['players']==3 and st['vn']==2 and st['v']==1 and st['p']==1
        assert st['threeOpp']==1 and st['three']==1
        assert math.isclose(st['rake'],.125*4/11)
        assert run(lo=1,hi=1)['summary']['players']==4
        assert run(start='2026-02-01')['summary']['players']==3
        assert run(start='2027-01-01')['summary']['bb100'] is None
        print('Mixed currencies, live straddle, player-hand weighting, rake, scope and missing samples passed')


def differential(path):
    with closing(store.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        identity.bind_views(db)
        for raw in ({}, {'subject':{'hero':True}}, {'positions':['SB','BB'],'lo':4,'hi':12},
                    {'showdown':True}, {'unit':'USD','positions':['UTG','BTN'],'minStack':60,'maxStack':160}):
            scope = identity.scope_for(db,raw)
            actual = profit_table.native(db,scope)
            assert actual, 'Build the quick index and native query DLL first'
            reference = profit_table.sql_report(db,scope)
            for key in profit_table.DIMENSIONS:
                assert len(actual[key])==len(reference[key])
                for a,b in zip(actual[key],reference[key]):
                    for field,x in a.items():
                        y = b[field]
                        assert x==y or isinstance(x,(int,float)) and y is not None and math.isclose(x,y,abs_tol=1e-6), (key,a['key'],field,x,y)
            print('Passed',raw)


if __name__=='__main__':
    synthetic()
    if len(sys.argv)>1:
        differential(Path(sys.argv[1]))
