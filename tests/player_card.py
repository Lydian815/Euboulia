"""Build a disposable six-handed library and check the player card end to end."""
from pathlib import Path
import sys
import time
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'out'/'Euboulia'))
import workspace
import locations
import messages

SAMPLE="""Poker Hand #QA000001: Hold'em No Limit ($0.50/$1.00) - 2025/01/02 04:05:06
Table 'Testing' 6-max Seat #1 is the button
Seat 1: Hero ($100 in chips)
Seat 2: A ($100 in chips)
Seat 3: B ($100 in chips)
Seat 4: C ($100 in chips)
Seat 5: D ($100 in chips)
Seat 6: E ($100 in chips)
A: posts small blind $0.50
B: posts big blind $1
*** HOLE CARDS ***
Dealt to Hero [As Ad]
C: folds
D: folds
E: folds
Hero: raises $1.50 to $2.50
A: folds
B: calls $1.50
*** FLOP *** [3s 4d 8h]
B: checks
Hero: bets $2
B: calls $2
*** TURN *** [3s 4d 8h] [5s]
B: checks
Hero: checks
*** RIVER *** [3s 4d 8h 5s] [6c]
B: checks
Hero: bets $4
B: calls $4
*** SHOWDOWN ***
B: shows [7d 7h] (a straight, Eight high)
Hero: shows [As Ad] (a pair of Aces)
B collected $17 from pot
*** SUMMARY ***
Total pot $17.50 | Rake $0.50 | Jackpot $0 | Bingo $0 | Fortune $0 | Tax $0
Board [3s 4d 8h 5s 6c]
Seat 1: Hero (button) showed [As Ad] and lost
Seat 3: B (big blind) showed [7d 7h] and won ($17)
"""

def run(folder):
    w=workspace.Workspace(folder/'local')
    try:
        assert locations.language(w.home)=='en'
        locations.save_language(w.home,'zh-CN')
        assert locations.language(w.home)=='zh-CN'
        locations.save_language(w.home,'en')
        assert locations.language(w.home)=='en'
        try:locations.save_language(w.home,'invalid')
        except ValueError:pass
        else:raise AssertionError('Accepted an unsupported language')
        assert locations.language(w.home)=='en'
        locations.save_language(w.home,'zh-CN')
        assert locations.language(w.home)=='zh-CN'
        job=dict(message='统计已就绪。',filename='玩家统计.txt')
        assert messages.translate_response('job',job)==dict(message='Stats ready. ',filename=job['filename'])
        assert job['message']=='统计已就绪。'
        def read(scope):
            return w.call('basic-stats',dict(scope=scope))
        assert read({})['players']==0
        file=folder/'input.txt'
        file.write_text(SAMPLE,'utf8')
        w.call('import',dict(source='GG',path=str(file)))
        while w.job()['state']=='running':time.sleep(.1)
        assert w.job()['state']=='done' and w.job()['added']==1,w.job()
        def quick(**kw):
            return w.call('quick',dict(scope={},request=kw))
        def count(**kw):
            return quick(**kw)['groups'][0].get(0,{}).get('hits',0)
        assert count(spot='open',action='RFI',me=['BTN'])==1
        assert count(spot='open',relative='IP')==0
        bb=dict(spot='vs',me=['BB'],opp=['BTN'],relative='OOP',effective=True,
                depth=[[80,120]],size=dict(unit='open',lo=2.5,hi=2.5,inclusive=True))
        assert count(**bb,action='Call')==1
        assert count(**bb,action='3-Bet')==0
        assert count(**dict(bb,relative='IP'))==0
        assert count(**dict(bb,depth=[[0,100]]))==0
        assert count(**dict(bb,depth=[[100,None]]))==1
        assert count(stage=1,spot='v1',action='Call',relative='OOP',size=dict(unit='pct',lo=36.36,hi=36.37))==1
        assert count(stage=1,spot='v1',size=dict(unit='pct',lo=36.36,hi=36.36,inclusive=True))==0
        assert count(stage=1,spot='c1',action='C-Bet',relative='IP')==1
        assert count(stage=2,spot='c2',action='Check',relative='IP')==1
        assert count(stage=3,spot='c3')==0
        r=quick(stage=3,spot='del3',action='Delayed C-Bet',pot='SRP')
        assert r['groups'][7]['AA']['hits']==1 and r['groups'][8]['one_pair']['hits']==1
        assert r['groups'][9]['overpair_aa']['hits']==1 and r['groups'][10]['overpair']['hits']==1
        assert r['groups'][11]['unknown']['hits']==1  # no future draws on the river
        assert r['groups'][0][0]['net']==-8.5 and r['groups'][0][0]['profit']==-4
        assert r['groups'][0][0]['pot']==9.5 and r['groups'][0][0]['ev']==-8.5
        assert count(stage=3,spot='vl3',action='Call')==1
        assert count(stage=3,spot='probe3',action='Check')==1
        assert r['indexed']
        assert w.call('meta',{})['quickIndex']['hands']==1
        assert w.call('quick',dict(scope=dict(lo=1,hi=1),request=dict(spot='open',action='RFI')))['groups'][0][0]['hits']==1
        hero=read({'subject':{'hero':True}})
        assert hero['players']==hero['hu']==hero['known']==1
        s=hero['stats']
        for key in ('vpip','pfr','rfi.BTN','steal','wtsd','srp.cbet.flop','any.line.B.X.B'):
            assert list(s[key])==[1,1],key
        for key in ('wsd','wwsf','srp.cbet.turn'):
            assert list(s[key])==[0,1],key
        assert list(s['3bp.line.B.X.B'])==[0,0]
        assert list(s['any.cbet.river'])==[0,0]
        pool=read({})
        assert pool['players']==6 and pool['hu']==2
        assert list(pool['stats']['blind.BB.BTN.call'])==[1,1]
        assert list(pool['stats']['wsd'])==[1,2]
        assert read({'positions':['BB']})['players']==1
        assert read({'start':'2026-01-01'})['players']==0
        zh,en=[w.call('export',dict(scope={},english=flag)).decode('utf-8-sig').splitlines() for flag in (False,True)]
        assert zh[0].startswith('来源,牌号,') and en[0].startswith('Source,Hand ID,')
        assert zh[1:]==en[1:]
        # The denominator belongs to the selected decision, even when a later
        # action misses. Include the integer limits of the 4 / 9.50 river bet.
        sequence=[('flop','caller','check'),('flop','opener','bet'),('flop','caller','call'),
                  ('turn','caller','check'),('turn','opener','check'),('river','caller','check'),
                  ('river','opener','bet'),('river','caller','call')]
        steps=[dict(street=s,actor=a,action=v) for s,a,v in sequence]
        steps[6]['potPct']=[42,43]
        request=dict(steps=steps,openers=['BTN'],callers=['BB'],targetStep=7,
                     groupBy=['next_action'],requireEnd=True,status='hit')
        def line(**kw):
            return w.call('lines',dict(scope={'subject':{'hero':True}},request={**request,**kw}))
        report=line()
        x=report['target']['overall']
        assert x['opps']==x['hits']==x['shown']==1 and x['won']==0
        assert x['meanPot']==9.5 and x['profit']==-4 and x['net']==-8.5 and x['ev']==-8.5,x
        assert report['target']['buckets'][0]['key']=={'next_action':'river.call'}
        assert line(bucket={'next_action':'river.call'})['total']==1
        assert line(groupBy=['month'])['target']['buckets'][0]['key']=={'month':'2025-01'}
        assert line(groupBy=['starting_class'])['target']['buckets'][0]['key']=={'starting_class':'AA'}
        assert line(groupBy=['made_hand'])['target']['buckets'][0]['key']=={'made_hand':'one_pair'}
        row=report['evidence'][0]
        hand=w.call('hand',dict(id=row['id'],pid=row['pid'],scope={}))
        assert hand['actions'][row['decision']-1]['action']=='bet'
        assert hand['dealt']=='As Ad' and hand['made']=='one_pair'
        assert hand['actions'][2]['potBefore']==1.5
        assert sum(1 for r in hand['participants'] if r.get('dealt'))==1
        steps[-1]['action']='fold'
        result=line(branch='fullLine',status='miss')
        assert result['total']==1 and result['target']['overall']['hits']==1
        assert result['fullLine']['overall']['hits']==0
        steps[6]['potPct']=[0,42]
        assert line()['target']['overall']['hits']==0
        q=dict(targetStep=1,steps=[dict(street='preflop',actor='BTN',action='raise')],
               skipPreflopFolds=True,groupBy=['position'])
        assert w.call('lines',dict(scope={},request=q))['target']['overall']['hits']==1
        print('Line analysis, grouped decisions, EV, hand history and playback data OK')
        print('Player card, preflop, showdown, scope and fixed lines OK')
    finally:w.stop()

if __name__=='__main__':
    with TemporaryDirectory() as tmp:run(Path(tmp))
