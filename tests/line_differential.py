"""Deterministic, disposable GG imports. Use --hands 100000 for a longer run.
Synthetic awards alternate deliberately to test both signs of the settlement.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from random import Random
import argparse, itertools, math, os, sys, time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'out'/'Euboulia'))
import fast_view, identity_bridge, lines, store, workspace

DECK=[r+s for r in '23456789TJQKA' for s in 'cdhs']
def cash(x):return f'${x/100:.2f}'

def histories(n,seed):
    rng=Random(seed)
    for i in range(n):
        cards=rng.sample(DECK,9) if i else 'Ks 7d 2c 3h 4c 6d 5s As Ah'.split()
        flop=' '.join(cards[:3])
        board=' '.join(cards[:5])
        a,b=' '.join(cards[5:7]),' '.join(cards[7:])
        k=i%10
        dealt=f'Dealt to B [{a}]\n' if i%97==1 else ''
        actions=[f'*** FLOP *** [{flop}]']
        spent=250
        if k==1:
            actions+=['B: checks','O: bets $2','B: raises $4 to $6','O: calls $4']
            spent+=600
        elif k in (2,3,4):
            first=(100,180,275)[k-2]
            actions+=['B: checks',f'O: bets {cash(first)}',f'B: calls {cash(first)}']
            spent+=first
        elif k==5:
            actions+=['B: bets $2.75','O: calls $2.75']
            spent+=275
        else:actions+=['B: checks','O: checks']
        actions+=[f'*** TURN *** [{flop}] [{cards[3]}]','B: checks']
        if k in (1,9):actions+=['O: checks']
        else:
            size=180 if k in (0,6,7) else rng.choice((150,250,360,550,650))
            actions+=[f'O: bets {cash(size)}',f'B: calls {cash(size)}']
            spent+=size
        actions+=[f'*** RIVER *** [{flop} {cards[3]}] [{cards[4]}]']
        if k in (1,3,7):
            actions+=['B: checks','O: bets $4','B: calls $4']
            spent+=400
        else:
            size=10000-spent if k==8 else 680 if k==0 else 450
            suffix=' and is all-in' if k==8 else ''
            actions+=[f'B: bets {cash(size)}{suffix}',f'O: calls {cash(size)}{suffix}']
            spent+=size
        winner='B' if (i//10)%2==0 else 'O'
        reward=cash(2*spent)
        result=lambda p:f'won ({reward})' if p==winner else 'lost'
        moves='\n'.join(actions)
        yield f"""Poker Hand #QA{i+10000000}: Hold'em No Limit ($0.50/$1.00) - 2025/{1+i%12:02}/02 04:05:{i%60:02}
Table 'Synthetic' 6-max Seat #1 is the button
Seat 1: O ($100 in chips)
Seat 2: A ($100 in chips)
Seat 3: B ($100 in chips)
Seat 4: C ($100 in chips)
Seat 5: D ($100 in chips)
Seat 6: E ($100 in chips)
A: posts small blind $0.50
B: posts big blind $1
*** HOLE CARDS ***
{dealt}C: folds
D: folds
E: folds
O: raises $1.50 to $2.50
A: folds
B: calls $1.50
{moves}
*** SHOWDOWN ***
B: shows [{a}]
O: shows [{b}]
{winner} collected {reward} from pot
*** SUMMARY ***
Total pot {cash(2*spent+50)} | Rake $0.50 | Jackpot $0 | Bingo $0 | Fortune $0 | Tax $0
Board [{board}]
Seat 1: O (button) showed [{b}] and {result('O')}
Seat 3: B (big blind) showed [{a}] and {result('B')}

"""

def step(street,actor,action,**size):
    return dict(street=lines.STREETS[street],actor=lines.ROLES[actor],action=action,**size)

def query(steps,groups,**settings):
    q=dict(steps=steps,openers=['BTN'],callers=['BB'],targetStep=len(steps),
           groupBy=groups.split(),observationBasis=lines.BASIS[1])
    return dict(q,**settings)

def donk():
    return query([step(1,1,'check'),step(1,0,'check'),step(2,1,'check'),
                  step(2,0,'bet',potPct=[25,40]),step(2,1,'call'),step(3,1,'bet',potPct=[65,85])],
                 'hand_profile runout',observationStep=4,profitStep=5)

def same(a,b,where=''):
    if type(a)==dict:
        assert a.keys()==b.keys(),(where,a.keys(),b.keys())
        for k in a:same(a[k],b[k],where+'.'+k)
    elif type(a)==list:
        assert len(a)==len(b),(where,len(a),len(b))
        for i,(x,y) in enumerate(zip(a,b)):same(x,y,where+f'[{i}]')
    elif isinstance(a,float) and isinstance(b,(float,int)):
        assert math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-7),(where,a,b)
    else:assert a==b,(where,a,b)

def check_nodes(db,scope,n):
    q=donk()
    one=lines.run(db,scope,q)
    assert one['target']['overall']['hits']==(n+9)//10,one['target']['overall']
    row=one['evidence'][0]
    assert row['site_id']=='QA10000000' and row['status']=='hit',row
    # B paid 2.50 preflop, 1.80 on the turn, 6.80 on the river. Net +11.10.
    assert row['observedBoard']=='Ks 7d 2c 3h' and row['board']=='Ks 7d 2c 3h 4c',row
    same(13.6,row['profit'])
    later=lines.run(db,scope,dict(q,profitStep=6))
    same(15.4,later['evidence'][0]['profit'])
    same(one['target']['overall']['net'],later['target']['overall']['net'])
    moved=lines.run(db,scope,dict(q,observationStep=6))
    same(one['target']['overall'],moved['target']['overall'])
    assert one['target']['buckets']!=moved['target']['buckets']
    manual=[step(0,0,'raise'),step(0,1,'call')]+q['steps']
    pos=[dict(x,actor={'opener':'BTN','caller':'BB'}[x['actor']]) for x in manual]
    pos[0].update(raiseBB=[2.5,2.5],raiseX=[2.5,2.5])
    by_pos=lines.run(db,scope,dict(q,openers=[],callers=[],steps=pos,skipPreflopFolds=True,
                                   targetStep=8,profitStep=7,observationStep=6))
    same(one['target'],by_pos['target'])
    for bad in (dict(observationStep=0),dict(profitStep=4),dict(observationStep=7),dict(profitStep=True)):
        try:lines.validate(dict(q,**bad))
        except ValueError:continue
        raise AssertionError(bad)



def generated_queries(number,seed):
    '''Generate legal prefixes, then vary target, anchors, suffix, filters and grouping.'''
    rng=Random(seed)
    for i in range(number):
        moves=store.actions(next(itertools.islice(histories(10,seed+i),i%10,None)))
        path=[step(store.STREET[m['street']],int(m['seat']==3),m['action'])
              for m in moves if m['street']!='preflop' and m['action'] in lines.ACTIONS]
        target=rng.randint(2,len(path))
        chosen=path[target-1]
        if chosen['action'] in ('bet','raise'):
            chosen['potPct']=rng.choice(([10,45],[50.5,100],[[15,33.3],[70,130]]))
        if chosen['action'] in ('bet','raise','call'):
            chosen['allIn']=bool(i%3)
        if i%2:chosen['spr']=[0,10]
        before=[j for j,x in enumerate(path[:target],1) if x['actor']==chosen['actor']]
        dims=rng.sample(lines.GROUPS,k=rng.randint(1,3))
        yield query(path[:rng.randint(target,len(path))],' '.join(dims),targetStep=target,
                    observationStep=rng.randint(1,target),profitStep=rng.choice(before),
                    observationBasis=rng.choice(lines.BASIS),requireEnd=bool(i%2),
                    status=rng.choice(['hit','miss','all','unknown']),branch=rng.choice(['target','fullLine']))

def exercise(db,n,number,seed):
    scope=identity_bridge.scope_for(db,{})
    reduced=0
    compared=0
    def compare(name,q,raw=False):
        nonlocal reduced,compared
        db.last_reader=''
        got=lines.run(db,scope,q)
        assert db.last_reader=='line-reduce',(name,db.last_reader)
        handled=db.last_candidates-db.last_replay
        assert handled>0,(name,db.last_candidates,db.last_replay)
        reduced+=handled
        # Bypass both the view and prefix pruning. For raw tests bypass
        # the stored action stream to check parsing and card visibility too.
        with patch.object(fast_view,'candidates',return_value=None), \
             patch.object(lines,'_admissible_layout',return_value=[]):
            expected=lines.run(db,dict(scope,_packed=False) if raw else scope,q)
        same(got,expected,name)
        compared+=1
        print(name,got['total'],'decisions,',handled,'native rows,',len(got['target']['buckets']),'buckets',flush=True)
        return got
    check_nodes(db,scope,n)
    q=donk()
    base=compare('turn to river',q,True)
    cell=max(base['target']['buckets'],key=lambda r:r['data']['hits'])
    picked=compare('cell',dict(q,bucket=cell['key'],status='hit'))
    assert picked['total']==cell['data']['hits']
    x,b,c,r=step(1,1,'check'),step(1,0,'bet'),step(1,1,'call'),step(1,1,'raise')
    paths=[
        ('flop',query([x,b],'hand_detail draw_class')),
        ('texture',query([x,b],'board_texture draw')),
        ('window',query([x,b],'straight_run straight_density straight_combos')),
        ('traditional',query([x,b],'made_hand position pot_type in_position')),
        ('turn',query([x,step(1,0,'check'),step(2,1,'check'),step(2,0,'bet')],'hand_detail straight_change')),
        ('river',dict(q,observationStep=6,groupBy=['hand_detail','runout','straight_change'])),
        ('visibility',query([x,b,r],'hand_profile runout',observationBasis=lines.BASIS[0])),
        ('prefix',query([x,b,c],'starting_class next_action',targetStep=2,status='miss',branch='fullLine',page=2)),
        ('combo',query([x,b,r,step(1,0,'call')],'combo month',targetStep=3,requireEnd=True,branch='fullLine')),
        ('XR',query([x,b,dict(r,raiseX=[[1.9,2.1],[3,3]],potPct=[80,80],raiseBB=[6,6],
                              spr=[5,8],allIn=False)],'hand_profile draw_class',status='hit')),
        ('delta',query([x,dict(b,potPct=[[18.18,18.19],[49,51]]),c,step(2,1,'check'),
                        step(2,0,'bet',sizeDelta=[[-50,-10],[10,70]])],'runout hand_profile',status='hit')),
        ('all-in',query(q['steps'][:3]+[step(2,0,'bet'),step(2,1,'call'),step(3,1,'bet',allIn=True,spr=[0,0])],
                        'hand_detail straight_change',status='hit')),
    ]
    for name,request in paths:
        got=compare(name,request,name=='visibility')
        if name in ('XR','all-in','delta'):assert got['total']>0,name
        if name=='visibility':assert 0<got['target']['overall']['visible']<n
        if name=='texture':
            bucket=max(got['target']['buckets'],key=lambda row:row['data']['hits'])['key']
            compare('two overlapping labels',dict(request,bucket=bucket,page=2))
    for i,request in enumerate(generated_queries(number,seed)):
        compare(f'generated {i+1}',request)
    print(f'OK: {n:,} hands, {compared} differential queries, {reduced:,} native candidate rows')

def run(folder,n,seed,number=0):
    w=workspace.Workspace(folder/'local')
    try:
        path=folder/'synthetic.txt'
        with path.open('w',encoding='utf8') as f:f.writelines(histories(n,seed))
        w.call('import',dict(source='GG',path=str(path)))
        end=time.monotonic()+600
        while w.job()['state']=='running':
            assert time.monotonic()<end,w.job()
            time.sleep(.05)
        job=w.job()
        assert job['state']=='done' and job['added']==n and job['buildReady'],job
        db=store.connect(w.path(w.current))
        try:
            db.projection_folder=w.index
            identity_bridge.bind_views(db)
            assert fast_view.view(db)
            with patch.dict(os.environ,EUBOULIA_LINES_REDUCE='1',EUBOULIA_LINES_REDUCE_AT='1'):
                exercise(db,n,number,seed)
        finally:db.close()
    finally:
        w.stop()
        fast_view.release()

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--hands',type=int,default=5000)
    parser.add_argument('--seed',type=int,default=104)
    parser.add_argument('--lines',type=int,default=0,help='additional seeded line definitions')
    args=parser.parse_args()
    assert args.hands>=1000
    with TemporaryDirectory() as tmp:run(Path(tmp),args.hands,args.seed,args.lines)
