"""Position-aware player statistics for validated cash histories.
An opportunity is recorded only at a decision, never on a forced post."""
from collections import defaultdict,Counter
import json, zlib
import results,store
from multi_quick import BLIND_DEFENSE, STEAL_SEATS

PATHS=[x.split('.') for x in 'B.B.B B.X.B X.B.B X.X.B XR.B.B XC.B.B C.C.C C.C.F XC.XC.XC XC.XC.XF XC.XR.B B.X.C'.split()]
STREETS=('flop','turn','river')
LETTERS={'bet':'B','check':'X','call':'C','raise':'R','fold':'F'}

def init(db):
    db.execute('CREATE TABLE card_index(hid INTEGER PRIMARY KEY REFERENCES hands ON DELETE CASCADE,n INTEGER,events BLOB)')

def write(db,hid,seats,moves,bb):
    pos={s[1]:s[2] for s in seats}
    stacks={s[1]:round(s[9]*100) for s in seats}
    decisions=defaultdict(list)
    stats=defaultdict(list)
    paid=Counter()
    live=set(stacks)
    allin=set()
    last=None
    flop_players=0
    for t,i,v,d,to,jam in moves:
        if t!=last:
            last=t
            if t=='flop':flop_players=len(live)
            high=0
            step=round(bb*100)
            calls=Counter()
            acted={}
        # A forced all-in followed by an automatic fold has no decision.
        if v in LETTERS and not (v == 'fold' and i in allin):
            facing=high-calls[i]
            can=(stacks[i]-paid[i]>facing and bool(live-allin-{i}) and
                 (i not in acted or high-acted[i]>=step))
            decisions[t].append((i,v,can,to>=high+step))
            acted[i]=max(high,to)
        if v=='fold':live.discard(i)
        paid[i]+=d
        if jam or paid[i]>=stacks[i]:allin.add(i)
        if v not in ('ante','return'):
            calls[i]=to
            if v=='straddle':step=to
            if v=='raise' and to>=high+step:step=to-high
            high=max(high,to,round(bb*100) if v=='bb' else 0)
    def add(i,k,hit,rival=None):
        stats[i].append((k,int(hit),rival))
    three={}
    op=reraiser=None
    cold=0
    four=False
    for i,v,can,full in decisions['preflop']:
        p=pos[i]
        raise_=v=='raise'
        if op is None:
            if can and v!='check':
                add(i,'rfi',raise_)
                if p in STEAL_SEATS:add(i,'steal',raise_)
            if v=='fold':continue
            if not raise_ or not full:break
            op=i
        elif reraiser is None:
            if cold==0:
                if can:
                    three[i]=raise_
                    add(i,'three',raise_,op)
                if p not in ('BB','ST','BTN/ST'):add(i,'cold',v=='call',op)
                if pos[op] in BLIND_DEFENSE.get(p,()):
                    for name in ('fold','call','raise'):
                        if name=='raise' and not can:continue
                        add(i,'blind.'+p+'.'+pos[op]+'.'+name,v==name,op)
            elif cold==1 and can:add(i,'sqz',raise_,op)
            if v=='fold':continue
            if raise_:
                if cold or not full:break
                reraiser=i
            else:cold+=1
        elif i!=(reraiser if four else op):
            if v!='fold':break
        elif four:
            add(i,'f4',v=='fold',op)
            break
        else:
            add(i,'f3',v=='fold',reraiser)
            add(i,'c3',v=='call',reraiser)
            if can:add(i,'four',raise_,reraiser)
            if not raise_ or not full:break
            four=True
    # Clean heads-up SRP or a direct 3-bet called by the original opener.
    active=[(i,v,full) for i,v,_,full in decisions['preflop'] if v!='fold']
    pattern=[v for _,v,_ in active]
    if (flop_players==2 and decisions['flop'] and pattern in (['raise','call'],['raise','raise','call'])
            and all(full for _,v,full in active if v=='raise')
            and (len(active)==2 or active[0][0]==active[2][0])):
        agg,defender=active[-2][0],active[-1][0]
        pot='srp.' if len(active)==2 else '3bp.'
        for hero,rival in ((agg,defender),(defender,agg)):
            add(hero,'hu',True,rival)
            prefix=[]
            chain=True
            for st in STREETS:
                played=''
                rights=[]
                bets=0
                first=None
                passed=False
                def post(key,hit):
                    add(hero,pot+key+'.'+st,hit,rival)
                for i,v,can,_ in decisions[st]:
                    if i==hero:
                        rights.append(can)
                        aggression=v in ('bet','raise')
                        post('afq',aggression)
                        # PKNG can end with a fold after a check. There was
                        # no wager to call, fold to, or raise.
                        if v=='fold' and first is None:continue
                        if aggression or v=='call':post('af',aggression)
                        if v in ('bet','check'):
                            post('bet',v=='bet')
                            if chain and hero==agg and not played:post('cbet',v=='bet')
                            if chain and hero==defender:post('probe' if passed else 'donk',v=='bet')
                        elif played in ('','X'):
                            post('fold',v=='fold')
                            if played and can:post('xr',v=='raise')
                            if chain and hero==defender and first==agg:
                                post('foldcb',v=='fold')
                                post('callcb',v=='call')
                                if can:post('raisecb',v=='raise')
                        elif bets==2 and first==hero:post('fraise',v=='fold')
                        played+=LETTERS[v]
                    if v=='check' and i==agg:passed=True
                    if v=='bet':first=i
                    if v in ('raise','bet'):bets+=1
                idx=len(prefix)
                for want in sorted({path[idx] for path in PATHS if path[:idx]==prefix}):
                    j=len(want)-1
                    if (len(played)>j and played[:j]==want[:j] and
                        (played[j] in 'BX')==(want[j] in 'BX') and (want[j]!='R' or rights[j])):
                        add(hero,pot+'line.'+'.'.join(prefix+[want]),played[j]==want[j],rival)
                prefix.append(played)
                chain=chain and first==agg and bets==1
    data=json.dumps(stats,separators=(',',':')).encode()
    db.execute('INSERT INTO card_index VALUES(?,?,?)',(hid,len(seats),zlib.compress(data,1)))
    return three

def calculate(db,scope,batch,table_type=''):
    import hud_tables
    tables=hud_tables.Distribution(table_type)
    choices=[dict(id=i,name=n) for i,n in db.execute(
        "SELECT id,filename FROM batches WHERE status='done' AND added>0 ORDER BY id")]
    if type(batch)!=int or (batch and not any(x['id']==batch for x in choices)):
        raise ValueError('Invalid import batch')
    sql,args=results.selection(scope)
    pred=''
    if batch:
        pred=' WHERE h.batch_id=?'
        args.append(batch)
    rivals=scope.get('opponentIds')
    selected=set(rivals) if rivals is not None else None
    rival_sql='NULL'
    if selected is not None:
        rival_sql="(SELECT group_concat(r.seat) FROM seats r WHERE r.hid=h.id AND r.pid IN (SELECT value FROM json_each(?)))"
        args.insert(len(args)-int(bool(batch)),results.ids(selected))
    sql+=f"""SELECT h.ts,i.n,i.events,{rival_sql},json_group_array(json_array(c.seat,c.position,
          c.vpip,c.pfr,c.netbb,c.showdown,f.saw)),h.straddle,h.id,h.bb,h.table_name,h.source,h.hud
          FROM chosen c JOIN hands h ON h.id=c.hid JOIN card_index i ON i.hid=h.id
          JOIN hand_facts f ON f.hid=c.hid AND f.seat=c.seat {pred} GROUP BY c.hid"""
    sums=defaultdict(lambda:[0,0])
    def add(key,hit,opp=1):
        pair=sums[key]
        pair[0]+=hit
        pair[1]+=opp
    known=players=hands=six=hu=eight=straddled=0
    first=last=''
    profit=0
    for ts,n,blob,ids,rows,st,hid,bb,table_name,source,hud in db.execute(sql,args):
        if not tables.accept(db,hid,n,bb,st,table_name,source,hud):continue
        first=min(first or ts,ts)
        last=max(last,ts)
        hands+=1
        six+=n==6
        eight+=n==8
        straddled+=st>0
        stats=json.loads(zlib.decompress(blob))
        versus=set(map(int,ids.split(','))) if ids else set()
        selected_rows=json.loads(rows)
        heads_up=None
        for seat,pos,vp,pf,net,sd,saw in selected_rows:
            players+=1
            if net is not None:
                known+=1
                profit+=net
            for k,value in [('vpip',vp),('pfr',pf)]:
                if value is not None:
                    add(k,value)
                    add(k+'.'+pos,value)
            if saw:
                add('wtsd',sd)
                if net is not None:
                    add('wwsf',int(net>0))
                    if sd:add('wsd',int(net>0))
            events=stats.get(str(seat),())
            free_fold=False
            for key,hit,rival in events:
                if selected is not None and rival not in versus:continue
                if key=='hu':
                    # Older indexes only counted voluntary preflop actions.
                    # A third player all-in on a forced post saw the flop too.
                    # Look up all seats only for ambiguous filtered hands.
                    if heads_up is None:
                        if n==2 or len(stats)==n:
                            heads_up=True
                        elif len(selected_rows)==n:
                            heads_up=sum(r[-1] for r in selected_rows)==2
                        else:
                            heads_up=db.execute('SELECT sum(saw) FROM hand_facts WHERE hid=?',(hid,)).fetchone()[0]==2
                    if heads_up:hu+=1
                    continue
                if key.startswith(('srp.','3bp.')):
                    if heads_up is False:continue
                    metric,street=key.split('.')[1:3]
                    # Older indexes logged a free fold as fold-to-bet, then
                    # emitted response-line opportunities on the same street.
                    if metric=='fold' and hit:
                        wager=key[:4]+'bet.'+street
                        free_fold=not any(k==wager and h for k,h,_ in stats.get(str(rival),()))
                        if free_fold:continue
                    if free_fold and metric=='line':continue
                    opp=1-hit if metric=='af' else 1
                    for prefix in (key[:4],'any.'):
                        add(prefix+key[4:],hit,opp)
                        if metric!='line':add(prefix+metric+'.all',hit,opp)
                else:
                    # Legacy blind rows also gave a 3-bet opportunity when
                    # the player could only call or fold. The direct-open
                    # 'three' event already recorded legal raising rights.
                    if (key.startswith('blind.') and key.endswith('.raise')
                            and not any(k=='three' and r==rival for k,_,r in events)):continue
                    add(key,hit)
                    if '.' not in key:add(key+'.'+pos,hit)
    metadata=tables.result()
    layouts=[row['positions'] for row in metadata['tableTypes'] if not table_type or row['id']==table_type]
    pairs=[p+'.'+o for p,opens in BLIND_DEFENSE.items() for o in opens
           if any(p in layout and o in layout for layout in layouts)]
    return dict(multi=True,n=hands,players=players,known=known,first=first[:10],last=last[:10],
       skipped=0,hu=hu,six=six,eight=eight,straddled=straddled,profit=profit,stats=sums,batches=choices,
       positions=[p for p in hud_tables.POSITIONS if p in tables.positions],blindPairs=pairs,
       stealPositions=[p for p in STEAL_SEATS if p in tables.positions],**metadata)
