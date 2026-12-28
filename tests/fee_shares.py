"""Standalone regression check. Optional argument: path to a packed sample database."""
import sys,math
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'out'/'Euboulia'))
import chart_fees as f,store,identity_bridge as identity,frames,results,struct

raw="""Poker Hand #QA100001: Hold'em No Limit ($0.50/$1.00) - 2025/01/01 01:01:01
Table 'QA' 4-max Seat #2 is the button
Seat 1: A ($50.00 in chips)
Seat 2: B ($50.00 in chips)
Seat 4: C ($50.00 in chips)
Seat 8: D ($50.00 in chips)
A: posts small blind $0.50
B: posts big blind $1.00
*** HOLE CARDS ***
C: raises $2.00 to $3.00
D: folds
A: folds
B: calls $2.00
*** FLOP *** [Ah 3s 2d]
B: bets $6.00
C: folds
Uncalled bet ($6.00) returned to B
Cash Drop to Pot : total $1.00
*** SUMMARY ***
Total pot $7.50 | Rake $0.26 | Jackpot $0.13 | Bingo $0 | Fortune $0 | Tax $0"""
shares=[f.fee_share(raw,{i}) for i in [1,2,4,8]]
for share,weight in zip(shares,[1,6,6,0]):
    assert math.isclose(share['base'],weight*2,abs_tol=1e-9)
    assert math.isclose(share['extra'],weight,abs_tol=1e-9)
    assert not share['mismatch']
assert f.fee_share(raw.replace('Jackpot $0.13','Tax $0'),{4}) is None
assert f.fee_share(raw+raw,{1}) is None
assert f.fee_share(raw,{2,4})['fraction']==12/13
tape=frames.encode_tape([raw.encode(),raw.replace('Rake $0.26','Rake $0').replace('Jackpot $0.13','Jackpot $0').encode()],1)
_,buf=f.decode((1,2,tape))
assert struct.unpack('<HHIIBBIBIBI',buf)==(4,0,26,13,3,1,50,2,300,4,300)
print('synthetic actions, refunds, drop, zero and missing fees OK')

# A post-call muck does not change a showdown to a non-showdown. GG can
# encode either a bet or a raise before the muck. Both readers must agree.
for bet,answer,total,paid in [
        ('B: Bet & Muck $6.00','C: calls $6.00','18.50',900),
        ('B: bets $2.00\nC: Bet & Muck $4.00 to $6.00','B: calls $4.00','18.50',900)]:
    actor='C' if ' to ' in bet else 'B'
    sample=raw[:raw.index('B: bets')]+bet+'\n'+answer+'\n'+actor+': Bet & Muck folds\n'
    sample+=('B' if actor=='C' else 'C')+' collected $18.11 from pot\n*** SUMMARY ***\n'
    sample+='Total pot $'+total+' | Rake $0.26 | Jackpot $0.13 | Bingo $0 | Fortune $0 | Tax $0'
    h,_,seats=store.parse(sample)
    assert h[11] and sum(x[5] for x in seats)==2
    assert math.isclose(f.fee_share(sample,{2})['fraction'],paid/1850)
    _,entry=f.decode((1,1,frames.encode_tape([sample.encode()],1)))
    assert struct.unpack('<HIIBBIBIBI',entry)==(2,26,13,3,1,50,2,paid,4,paid)
assert f.fee_share(raw.replace('$7.50','$7\0.50'),{1}) is None
assert f.fee_share(raw.replace('$6.00','$6\0.00'),{1}) is None
print('GG bet, raise, post-call muck and damaged values OK')

if len(sys.argv)>1:
    path=Path(sys.argv[1]).resolve()
    db=store.connect(path.as_uri()+'?mode=ro',uri=True)
    identity.bind_views(db)
    ids=[x[0] for x in db.execute("SELECT pid FROM seats GROUP BY pid ORDER BY count(*) DESC LIMIT 3")]
    by_pos=[]
    for raw in [{},{'subject':{'ids':ids[:1]}},{'subject':{'ids':ids},'unit':'USD'},
                {'lo':40,'hi':154},{'showdown':True}]+[{'positions':[pos]} for pos in ['UTG','HJ','CO','BTN','SB','BB']]:
        s=identity.scope_for(db,raw)
        m=f.sql_metrics(db,s)
        other=f.metrics(db,s)
        if other:
            for k in m:assert math.isclose(m[k],other[k],abs_tol=1e-6),(k,m[k],other[k])
        a=results.overview(db,s,500)
        assert a['player_hands']==m['players'] and a['evKnown']==m['evKnown']
        if raw.get('unit')!='USD' and a['evKnown']:assert math.isclose(a['ev'],m['evBB'],abs_tol=1e-6)
        if not raw:full=m
        if 'positions' in raw:by_pos.append(m)
        print('passed',list(raw),m['players'],round(m['base']+m['extra'],4))
    for k in ['players','covered','base','extra','evBB','evKnown']:
        assert math.isclose(sum(m[k] for m in by_pos),full[k],abs_tol=1e-6),k
    print('all six positions reconciled')
