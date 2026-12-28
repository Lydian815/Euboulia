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
Hero: shows [As Ad] (a straight, Six high)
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
        print('Player card, preflop, showdown, scope and fixed lines OK')
    finally:w.stop()

if __name__=='__main__':
    with TemporaryDirectory() as tmp:run(Path(tmp))
