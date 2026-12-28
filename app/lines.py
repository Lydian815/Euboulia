"""Euboulia local line evaluator. No network, global state or database writes."""
import itertools,json
import re
from collections import Counter, defaultdict
import store
import scope_filters

STREETS = ('preflop','flop','turn','river')
POSITIONS = ('UTG','HJ','CO','BTN','SB','BB')
ACTIONS = ('fold','check','bet','raise','call')
GROUPS = ('board_texture','made_hand','draw','position','starting_class','combo','pot_type','in_position','month','next_action')
BASIS = ('decision_time','retrospective_known_hole_cards')
ROLES = ('opener','caller')
RANKS = '23456789TJQKA'
WINDOWS = [frozenset((14,2,3,4,5))]+[frozenset(range(i-4,i+1)) for i in range(6,15)]

def validate(q):
    allowed = {'perspectiveRef','openers','callers','steps','requireEnd','skipPreflopFolds','targetStep','groupBy','roles','observationBasis','page','branch','bucket','status'}
    if not isinstance(q,dict) or set(q)-allowed or q.get('perspectiveRef','observer')!='observer':
        raise ValueError('仅支持观察者线路定义，请移除不受支持的字段。')
    def array(name,choices):
        values=q.get(name,[])
        if not isinstance(values,list) or any(v not in choices for v in values) or len(set(values))!=len(values):
            raise ValueError('请检查 '+name+' 的选项和重复值。')
        return values
    a,b=array('openers',POSITIONS),array('callers',POSITIONS)
    groups=array('groupBy',GROUPS)
    roles=q.get('roles',{})
    if not isinstance(roles,dict) or set(roles)-set(ROLES) or (not a and any(roles.values())):
        raise ValueError('仅开池者与跟注者模式可绑定双组。')
    if bool(a)!=bool(b) or (a and len(set(a+b))<2):
        raise ValueError('请同时选择开池和跟注位置，至少需要两个不同位置。')
    if any(type(q.get(k,False))!=bool for k in ('requireEnd','skipPreflopFolds')) or (a and q.get('skipPreflopFolds')):
        raise ValueError('请检查线路结束及省略翻前弃牌设置。')
    if q.get('observationBasis',BASIS[0]) not in BASIS:
        raise ValueError('请选择有效的牌力观察口径。')
    steps=q.get('steps')
    i=q.get('targetStep')
    if not isinstance(steps,list) or not 1<=len(steps)<=64 or type(i)!=int or not 1<=i<=len(steps):
        raise ValueError('请设置 1 至 64 个动作并指定目标步。')
    last=int(bool(a))
    for j,s in enumerate(steps,1):
        if (not isinstance(s,dict) or set(s)-{'street','actor','action','potPct'} or
            s.get('street') not in STREETS[last:] or s.get('actor') not in (ROLES if a else POSITIONS) or
            s.get('action') not in ACTIONS):
            raise ValueError(f'请检查第 {j} 步的街序、行动者或动作。')
        last=STREETS.index(s['street'])
        if 'potPct' in s:
            p=s['potPct']
            if s['action']!='bet' or not isinstance(p,list) or len(p)!=2 or any(type(v)!=int for v in p) or not 0<=p[0]<=p[1]<=4294967295:
                raise ValueError(f'第 {j} 步仅下注可设非负整数百分比范围，含两端。')
    if (type(q.get('page',1))!=int or q.get('page',1)<1 or q.get('branch','target') not in ('target','fullLine') or
        q.get('status','all') not in ('all','hit','miss','unknown') or (q.get('bucket') is not None and
        (not isinstance(q['bucket'],dict) or set(q['bucket'])!=set(groups) or any(not isinstance(x,str) for x in q['bucket'].values())))):
        raise ValueError('证据筛选参数无效，请重置分组或页码。')

def ranks(cards):
    return {RANKS.index(x[0])+2 for x in cards}

def texture(board):
    if not board:return ['unknown']
    suits=Counter(x[1] for x in board)
    counts=Counter(x[0] for x in board).values()
    pairs=sum(n>=2 for n in counts)
    labels=['paired'] if pairs else []
    if pairs>1:labels.append('double_paired')
    if max(counts)>=3:labels.append('trips_board')
    if len(board)==3:labels.append(['monotone','two_tone','rainbow'][len(suits)-1])
    rs=ranks(board)
    longest=max(len(rs&w) for w in WINDOWS)
    labels.append('disconnected' if longest<2 else 'semi_connected' if longest==2 else 'connected')
    if longest>=3:labels.append('straight_heavy')
    if max(suits.values())>=3:labels.append('flush_heavy')
    return labels

def strength(hole,board):
    if len(hole)!=2 or len(board)<3:return 'unknown',['unknown']
    cards=hole+board
    rs=ranks(cards)
    suits=Counter(c[1] for c in cards)
    flush=max(suits,key=suits.get)
    sf=ranks([c for c in cards if c[1]==flush])
    counts=sorted(Counter(c[0] for c in cards).values(),reverse=True)
    missing=[w-rs for w in WINDOWS]
    gap=min(map(len,missing))
    n=suits[flush]
    if n>=5 and any(w<=sf for w in WINDOWS):made='straight_flush'
    elif counts[0]==4:made='four_of_a_kind'
    elif counts[0]==3 and counts[1]>=2:made='full_house'
    elif n>=5:made='flush'
    elif not gap:made='straight'
    elif counts[0]==3:made='three_of_a_kind'
    elif counts[1]==2:made='two_pair'
    elif counts[0]==2:made='one_pair'
    else:made='high_card'
    if len(board)==5:return made,['unknown']
    draws=[]
    if n==4:draws.append('flush_draw')
    if gap==1:
        ends=Counter()
        internal=set()
        for high,(w,miss) in enumerate(zip(WINDOWS,missing),5):
            if len(miss)!=1:continue
            if miss & {high,14 if high==5 else high-4}:ends[w-miss]+=1
            else:internal.update(miss)
        draws.append('open_ended' if any(v>=2 for v in ends.values()) else 'double_gutshot' if len(internal)>1 else 'gutshot' if internal else 'one_ended')
        if n==4:draws.append('combo_draw')
    if len(board)==3:
        if gap==2:draws.append('backdoor_straight_draw')
        if n==3:draws.append('backdoor_flush_draw')
    return made,draws or ['none']

def dimensions(q,seat,board,ip,pot_type,dealt,month=None,following=None):
    groups=q.get('groupBy',[])
    hole=(seat['cards'] or '').split() if q.get('observationBasis')==BASIS[1] else dealt
    if len(hole)!=2 or len(set(hole+board))!=len(hole+board):hole=[]
    if not groups:return [],bool(hole)
    values={'month':[month],'next_action':[following],'position':[seat['position'] or 'unknown'],'pot_type':[pot_type],'in_position':[ip]}
    if 'board_texture' in groups:values['board_texture']=texture(board)
    if hole:
        a,b=sorted(hole,key=lambda c:(RANKS.index(c[0]),'cdhs'.index(c[1])),reverse=True)
        values['starting_class']=[a[0]+b[0]+('' if a[0]==b[0] else 's' if a[1]==b[1] else 'o')]
        values['combo']=[a+b]
        if 'made_hand' in groups or 'draw' in groups:
            made,draw=strength(hole,board)
            values['made_hand']=[made]
            values['draw']=draw
    return list(itertools.product(*(values.get(k,['unknown']) for k in groups))),bool(hole)

def cents(n):
    return round(n*100)

def matches(seat,allowed):
    return allowed is None or seat['pid'] in allowed

def evaluate(q,scope,seats,events,bb,drop=0):
    """None excluded; False indeterminate eligibility; otherwise one decision anchor."""
    actions=[(i,x) for i,x in enumerate(events) if x['action'] in ACTIONS]
    roles={}
    if q.get('openers'):
        if any(x['action']=='straddle' for x in events):return
        for _,x in actions:
            if x['street']!='preflop':break
            s=x['seat']
            if x['action']=='fold' and s not in roles.values():continue
            if x['action']=='raise' and not roles and cents(x['total'])>=2*bb:roles['opener']=s
            elif x['action']=='call' and len(roles)==1 and s!=roles['opener']:roles['caller']=s
            else:return
        if len(roles)!=2:return
        for r,s in roles.items():
            if s not in seats or not seats[s]['position']:return False
            if seats[s]['position'] not in q[r+'s'] or not matches(seats[s],scope.get('roleIds',{}).get(r)):return
    first=q['steps'][0]['street']
    actions=[pair for pair in actions if STREETS.index(pair[1]['street'])>=STREETS.index(first)]
    step=q['targetStep']-1
    skip=q.get('skipPreflopFolds',False)
    anchor=None
    ptr=0
    def failure(unknown=False):
        if anchor is None:return False if unknown else None
        status='unknown' if unknown else 'miss'
        return anchor,'hit' if j>step else status,status
    for j,node in enumerate(q['steps']):
        while True:
            if ptr>=len(actions):return failure()
            idx,x=actions[ptr]
            ptr+=1
            s=x['seat']
            if s not in seats:return failure(True)
            actor=roles.get(node['actor'])==s if roles else seats[s]['position']==node['actor']
            if x['street']==node['street'] and actor:break
            if not (skip and x['action']=='fold' and x['street']=='preflop'):return failure()
        if j==step or 'potPct' in node:
            before=events[:idx]
            pot=drop+sum(cents(y['amount'])*(-1 if y['action']=='return' else 1) for y in before)
        if j==step:
            seat=seats[s]
            if scope.get('heroOnly') and not seat.get('hero'):return
            if not matches(seat,scope.get('subjectIds')):return
            if scope.get('minStack') is not None or scope.get('maxStack') is not None:
                if not scope_filters.stack_matches(scope,seat['stack'],bb):return
            if scope.get('positions') and seat['position'] not in scope['positions']:return
            if scope.get('showdown') is not None and seat['showdown']!=scope['showdown']:return
            contributions=defaultdict(int)
            streetpaid=defaultdict(int)
            folded=set()
            allin=set()
            raised=0
            limped=False
            highest=0
            last_size=bb
            previous=None
            acted_at=None
            straddle=False
            dealt=set()
            voluntary=set()
            for y in before:
                t=y['seat']
                act=y['action']
                if t not in seats:return False
                if act in ACTIONS:dealt.add(t)
                if y['street']=='preflop' and act in ('call','raise','bet'):voluntary.add(t)
                delta=cents(y['amount'])*(-1 if act=='return' else 1)
                contributions[t]+=delta
                if act=='fold':folded.add(t)
                if y['allin']:allin.add(t)
                if y['street']!=previous:
                    previous=y['street']
                    highest=0
                    last_size=bb
                    acted_at=None
                    streetpaid.clear()
                if act not in ('ante','fold','check'):streetpaid[t]+=delta
                if act=='straddle':straddle=True
                if act=='call' and previous=='preflop':limped=True
                if streetpaid[t]>highest:
                    size=streetpaid[t]-highest
                    if size>=last_size:
                        last_size=size
                        if previous=='preflop' and act=='raise':raised+=1
                    highest=streetpaid[t]
                if t==s and act in ACTIONS:acted_at=highest
            # The first decision on a new street has no live wagers. Blinds
            # already posted on the current street remain in the live amount.
            if previous!=x['street']:
                highest=0
                streetpaid.clear()
                acted_at=None
            reopened=acted_at is None or highest-acted_at>=last_size
            active=set(seats)-folded
            if roles and active!=set(roles.values()):return False
            opponents=scope.get('opponentIds')
            relation=scope.get('relation')
            confirmed=[]
            uncertain=[]
            if roles:
                other=next(iter(active-{s}))
                if not matches(seats[other],opponents):return
                if relation=='vpip' and not {s,other}<=voluntary:return
                if relation!='direct' and opponents is not None:confirmed=[other]
            facing=highest-streetpaid[s]
            responders=active-allin-{s}
            if seat['stack'] is None or s in allin or s not in active:return False
            stack=cents(seat['stack'])-contributions[s]
            if stack<=0:return False
            legal={'call':facing>0,'check':facing==0,'bet':highest==0 and bool(responders),
                   'raise':highest>0 and stack>facing and reopened and bool(responders),'fold':facing>0}
            if not legal[node['action']]:return
            if relation=='direct':
                # Only prefix events are admissible. A later call or fold
                # cannot prove that a player was facing this opportunity.
                for t in sorted(responders):
                    rival=seats[t]
                    if not matches(rival,opponents):continue
                    if (t not in dealt or not rival['pid'] or rival['pid']==seat['pid']
                        or rival['stack'] is None or contributions[t]<0
                        or cents(rival['stack'])<contributions[t]):
                        uncertain.append(t)
                    elif cents(rival['stack'])>contributions[t]:
                        confirmed.append(t)
                if not confirmed:
                    if uncertain:return {'unverified':len(uncertain)}
                    return
            pot_type='straddled' if straddle else ('limped' if limped else 'unraised','single_raised','three_bet','four_bet_plus')[min(raised,3)]
            order=['SB','BB','UTG','HJ','CO','BTN'] if len(seats)>2 else ['BB','SB','BTN']
            indices=[order.index(seats[t]['position']) for t in active if seats[t]['position'] in order]
            ip='unknown'
            if len(indices)==len(active):
                n=order.index(seat['position'])
                ip='ip' if n==max(indices) else 'oop' if n==min(indices) else 'unknown'
            # Net includes the entire settlement. Add back the actor's sunk outlay only.
            net=None if seat['net'] is None else cents(seat['net'])
            profit=None if net is None else net+contributions[s]
            anchor=idx,x,pot,profit,net,ip,pot_type,confirmed,uncertain
        if x['action']!=node['action']:return failure()
        if 'potPct' in node:
            lo,hi=node['potPct']
            paid=cents(x['amount'])
            if pot<=0 or paid<=0:return failure(True)
            if not lo*pot<=100*paid<=hi*pot:return failure()
    if skip:
        while ptr<len(actions) and actions[ptr][1]['street']=='preflop' and actions[ptr][1]['action']=='fold':ptr+=1
    return anchor,'hit','miss' if q.get('requireEnd',False) and ptr<len(actions) else 'hit'

def summarize(c):
    h,o,k=c['hit'],c['hit']+c['miss'],c['known']
    # V10a encodes the empty sum as zero but leaves the per-decision ratio null.
    total=round(c['profit'],10) if k or not h else None
    return dict(hits=h,opps=o,unknown=c['unknown'],excluded=c['excluded'],known=k,visible=c['visible'],
                evKnown=c['evKnown'],ev=c['ev'] if c['evKnown'] else None,evDiff=c['matchedNet']-c['ev'] if c['evKnown'] else None,
                meanPot=c['pot']/h if h else None,shown=c['shown'],won=c['won'],shownKnown=c['shownKnown'],shownWon=c['shownWon'],
                deviation=max(0,c['squares']/k-(c['net']/k)**2)**0.5 if k else None,
                stat=h/o if o else None,profit=total,net=round(c['net'],10) if k or not h else None,
                profitStatus='empty' if not h else 'calculated' if k==h else 'partial' if k else 'unknown',
                perDecision=total/k if k else None,money=c['money']/100 if k or not h else None,
                decisions=o+c['unknown']-c['unbound'],unknownEligibility=c['unbound'],
                opponentOpps=c['opponentOpps'],unknownOpponentOpps=c['unknownOpponentOpps'])

def _admissible_layout(q,scope=None):
    """Necessary conditions only. Never constrain the observed target action.

    A target can miss its requested action and still be in the denominator.
    Only a proven impossible prefix (before the anchor) can be skipped.
    """
    import frames
    index=q['targetStep']-1
    street=STREETS.index(q['steps'][index]['street'])
    tests=[]
    if street:tests.append(f'((h.layout & 32767)/81)%4>={street}')
    scope=scope or {}
    if q.get('openers'):
        pairs=[]
        for opener in q['openers']:
            for caller in q['callers']:
                if opener==caller:continue
                x,y=frames.POSITION[opener],frames.POSITION[caller]
                pairs.append(str(1+8*x+y-int(y>x)))
        tests.append('(h.layout & 32767)%81 IN ('+','.join(pairs)+')')
        # Zero is the unknown sentinel in R1 or an exceptional record. Floor
        # buckets may over-admit at a boundary; evaluate() checks exact cents.
        if scope.get('minStack') is not None or scope.get('maxStack') is not None:
            shift=47 if q['steps'][index]['actor']=='opener' else 55
            expr=f'((h.layout>>{shift})&255)'
            lo=1+min(254,int(scope.get('minStack') or 0))
            hi=1+min(254,int(scope['maxStack'])) if scope.get('maxStack') is not None else 255
            tests.append(f'({expr}=0 OR {expr} BETWEEN {lo} AND {hi})')
        if q['steps'][0]['street']=='flop':
            first=next((s for s in q['steps'][:index] if s['action']=='bet'),None)
            if first and first.get('potPct'):
                lo,hi=(1+min(16382,x) for x in first['potPct'])
                expr='((h.layout>>33)&16383)'
                tests.append(f'({expr}=0 OR {expr} BETWEEN {lo} AND {hi})')
    k=min(index,6)
    if k and q['steps'][0]['street']=='flop':
        prefix=sum(store.DECISION[s['action']]<<(i*3) for i,s in enumerate(q['steps'][:k]))
        expr=f'((h.layout>>15) & {(1<<(k*3))-1})'
        tests.append(f'({expr}=0 OR {expr}={prefix})')
    return tests

def _candidate_scan(db,q,scope):
    """A narrow read-only list of candidates. Missing metadata disables it."""
    if (not getattr(db,'scans',False) or not getattr(db,'native_rows',False)
            or not q.get('openers') or q['steps'][0]['street']!='flop' or q['targetStep']<3):
        return None
    # A v2 writer from an earlier build might have appended packs without
    # admission data. Use the ordinary scan rather than losing those hands.
    if db.execute('''SELECT 1 FROM packs p LEFT JOIN scans x ON x.pack=p.id
            WHERE x.pack IS NULL OR length(x.marks)<>8*p.n OR
            (x.ids IS NOT NULL AND length(x.ids)<>8*p.n) LIMIT 1''').fetchone():
        return None
    if not db.execute('SELECT (SELECT count(*) FROM packs)=(SELECT count(*) FROM scans)').fetchone()[0]:
        return None
    import frames
    target=q['targetStep']-1
    node=q['steps'][target]
    opens=sum(1<<frames.POSITION[x] for x in q['openers'])
    calls=sum(1<<frames.POSITION[x] for x in q['callers'])
    k=min(6,target)
    prior=q['steps'][:target]
    pattern=sum(store.DECISION[x['action']]<<(3*j) for j,x in enumerate(prior[:k]))
    bet=next((x for x in prior if x['action']=='bet'),{})
    lower,upper=(1+min(16382,x) for x in bet.get('potPct',[0,16382]))
    stake_low=1+min(254,int(scope.get('minStack') or 0))
    stake_high=1+min(254,int(scope['maxStack'])) if scope.get('maxStack') is not None else 255
    flags=[opens,calls,STREETS.index(node['street']),(1<<(3*k))-1,pattern,lower,upper,
           47 if node['actor']=='opener' else 55,stake_low,stake_high]
    return ('h.id IN (SELECT j.value FROM main.scans x CROSS JOIN json_each('
            'eu_filter_ids(x.marks,x.base,x.ids,?,?,?,?,?,?,?,?,?,?)) j)',flags)

def run(conn,scope,request,cancel=None,collect=None):
    q=request
    validate(q)
    if scope.get('lo') is not None or scope.get('hi') is not None:
        raise ValueError('手序选区不能用于线路，请先主动清除选区。')
    for role in ROLES:
        if q.get('roles',{}).get(role) and scope.get('roleIds',{}).get(role) is None:
            raise ValueError('角色组尚未解析，请核对组版本。')
    selected=q['steps'][q['targetStep']-1]
    if scope.get('potType') and selected['street']=='preflop':
        raise ValueError('翻前目标不能按整条翻前结束后的底池类型筛选。请清除底池类型或选择翻后目标。')
    if not q.get('openers'):
        if any(v is not None for v in scope.get('roleIds',{}).values()):
            raise ValueError('位置线路不能使用开池者或跟注者角色组。')
        if scope.get('opponentIds') is not None or scope.get('relation')=='direct':
            if (scope.get('opponentIds') is None or scope.get('relation')!='direct'
                or selected['action']!='bet' or selected['street']=='preflop'):
                raise ValueError('位置模式指定对手时，请选择“直接面对可回应对手”和翻后下注目标。其他关系请使用单挑角色模式。')
    clause=[]
    args=[]
    for key,field in (('fromTs','h.ts>=?'),('toTs','h.ts<?'),('source','h.source=?')):
        if scope.get(key):
            clause.append(field)
            args.append(scope[key])
    scope_filters.add_sql(scope,clause,args,player=False)
    where=' WHERE '+' AND '.join(clause) if clause else ''
    # A matching decision must belong to its actor. The covering seat index can
    # discard unrelated hands before reading and decompressing any histories.
    wanted=scope.get('subjectIds')
    if q.get('openers'):
        role=scope.get('roleIds',{}).get(selected['actor'])
        if role is not None:wanted=role if wanted is None else set(wanted).intersection(role)
    skipped=0
    import fast_view
    reduced=None
    fast=fast_view.candidates(conn,scope,q,wanted,cancel,collect)
    if fast is not None:
        from block_import import read_events
        total_in_scope,eligible,stream,reduced=fast
        recorded=True
    else:
        total_in_scope=None
        if wanted is not None and len(wanted)<=4096:
            total_in_scope=conn.execute('SELECT count(*) FROM hands h'+where,args).fetchone()[0]
            lookup=scope_filters.POSTINGS if scope.get('_postings') else 'SELECT hid FROM seats WHERE pid IN(SELECT value FROM json_each(?))'
            clause.append('h.id IN ('+lookup+')')
            args.append(json.dumps(sorted(wanted),separators=(',',':')))
            where=' WHERE '+' AND '.join(clause)
        eligible=None
        if scope.get('_packed'):
            proof=_admissible_layout(q,scope)
            if proof:
                eligible=(conn.execute('SELECT count(*) FROM hands h'+where,args).fetchone()[0] if where
                          else conn.execute('SELECT coalesce(sum(n),0) FROM packs').fetchone()[0])
                scan=_candidate_scan(conn,q,scope) if wanted is None else None
                if scan:
                    clause.append(scan[0]);args.extend(scan[1])
                clause.extend(proof)
                where=' WHERE '+' AND '.join(clause)
        recorded=bool(scope.get('_packed') and getattr(conn,'speed',False))
        if recorded:
            from block_import import read_events
            hands=conn.execute('SELECT h.id,h.ts,h.site_id,h.bb,h.board,eu_actions(d.ref) FROM hands h JOIN deals d ON d.id=h.id'+where+' ORDER BY h.id',args)
        else:
            hands=conn.execute('SELECT h.id,h.ts,h.site_id,h.bb,h.board,h.raw FROM hands h'+where+' ORDER BY h.id',args)
        columns=['hid','seat','pid','position','net','showdown','cards','stack','ev']
        extra=''
        if scope.get('heroOnly'):
            columns.append('hero')
            extra=',s.pid IN ('+store.HERO_IDS+')'
        source=(' FROM hands h CROSS JOIN seats s ON s.hid=h.id' if scope.get('_packed') else
                ' FROM seats s JOIN hands h ON h.id=s.hid')
        seatrows=conn.execute('SELECT s.hid,s.seat,s.pid,s.position,s.net,s.showdown,s.cards,s.stack,s.ev'+extra+source+where+' ORDER BY h.id',args)
        seatgroups=itertools.groupby(seatrows,key=lambda row:row[0])
        def from_rows():
            for hand in hands:
                current,rows=next(seatgroups,(None,None))
                if hand[0]!=current:raise ValueError('手牌与座位索引不一致，请重新导入。')
                yield (*hand,{r[1]:dict(zip(columns,r)) for r in rows})
        stream=from_rows()
    groups=q.get('groupBy',[])
    names=['target','fullLine']
    tables=[defaultdict(Counter),defaultdict(Counter)]
    by_opponent=[Counter(),Counter()]
    evidence=[]
    total=0
    offset=(q.get('page',1)-1)*40
    branch=names.index(q.get('branch','target'))
    bucket=tuple(q['bucket'][g] for g in groups) if q.get('bucket') else None
    scanned=0
    for hid,ts,site_id,bigblind,board,raw,seats in stream:
        if scanned%128==0 and cancel and cancel():raise InterruptedError('已取消线路查询。')
        scanned+=1
        bb=cents(bigblind or 0)
        if recorded and raw:
            text=''
            moves,drop=read_events(raw)
        else:
            if recorded:raw=conn.execute('SELECT raw FROM hands WHERE id=?',(hid,)).fetchone()[0]
            text=store.unpack(raw)
            drop=sum(store.money(v) for v in store.DROP.findall(text.partition('*** SUMMARY ***')[0]))
            moves=store.actions(text)
        outcome=evaluate(q,scope,seats,moves,bb,drop) if bb>0 else False
        if not outcome or isinstance(outcome,dict):
            for table in tables:
                table[()]['excluded' if outcome is None else 'unknown']+=1
                if outcome is not None:table[()]['unbound']+=1
                if isinstance(outcome,dict):table[()]['unknownOpponentOpps']+=outcome['unverified']
            continue
        anchor,*statuses=outcome
        idx,x,pot,profit,net,ip,pot_type,confirmed,uncertain=anchor
        seat=seats[x['seat']]
        street=x['street']
        cards=(board or '').split()[:(0,3,4,5)[STREETS.index(street)]]
        dealt=[]
        if 'Dealt to ' in text and q.get('observationBasis')!=BASIS[1]:
            # A nickname (including "Hero") is not evidence of visible cards.
            who=next((m[2] for m in store.SEAT.finditer(text) if int(m[1])==x['seat']),None)
            if who:
                matches=re.findall(r'^Dealt to '+re.escape(who)+r' \[('+store.CARD+' '+store.CARD+r')\]',text,re.M)
                if len(set(matches))==1:dealt=matches[0].split()
        following=next((a['street']+'.'+a['action'] for a in moves[idx+1:] if a['action'] in ACTIONS),'end') if 'next_action' in groups else None
        keys,visible=dimensions(q,seat,cards,ip,pot_type,dealt,str(ts)[:7],following)
        for table,status,counts in zip(tables,statuses,by_opponent):
            if scope.get('opponentIds') is not None and status!='unknown':
                counts.update(seats[t]['pid'] for t in confirmed)
            for key in [(),*keys]:
                c=table[key]
                c[status]+=1
                c['visible']+=int(visible)
                c['opponentOpps']+=len(confirmed) if status!='unknown' else 0
                c['unknownOpponentOpps']+=len(uncertain)+(len(confirmed) if status=='unknown' else 0)
                if status=='hit':
                    shown=bool(seat['showdown'])
                    c.update(dict(pot=pot/bb,shown=int(shown)))
                    if net is not None:
                        if seat.get('ev') is not None:
                            c.update(dict(evKnown=1,ev=seat['ev']*100/bb,matchedNet=net/bb))
                        c.update(dict(squares=(net/bb)**2,won=int(net>0),shownKnown=int(shown),shownWon=int(shown and net>0)))
                if status=='hit' and profit is not None:
                    c.update(dict(known=1,profit=profit/bb,net=net/bb,money=profit))
        status=statuses[branch]
        include=(bucket is None or bucket in keys) and q.get('status','all') in ('all',status)
        if include:total+=1
        if collect is not None or (include and offset<total<=offset+40):
            item=dict(id=hid,site_id=site_id,date=ts,pid=seat['pid'],seat=x['seat'],position=seat['position'],
                decision=idx+1,street=street,action=x['action'],pot=pot/bb,paid=cents(x['amount'])/bb,status=status,
                opponentSeats=confirmed,unknownOpponentSeats=uncertain,
                board=' '.join(cards),profit=profit/bb if profit is not None and status=='hit' else None,visible=visible)
            if collect is not None:collect(item.copy(),statuses,keys,profit/bb if profit is not None else None)
            if include and offset<total<=offset+40:evidence.append(item)
    if reduced is not None:
        count,handled=fast_view.add_reduced(tables,reduced)
        total+=count
        scanned+=handled
    if eligible is not None:
        # Layout pruning is transparent to the public scanned/examined counts.
        for table in tables:table[()]['excluded']+=eligible-scanned
        scanned=eligible
    if total_in_scope is not None:
        skipped=total_in_scope-scanned
        for table in tables:table[()]['excluded']+=skipped
    result=dict(total=total,page=q.get('page',1),scanned=scanned+skipped,examined=scanned,
                prefiltered=skipped,evidence=evidence)
    for name,table,counts in zip(names,tables,by_opponent):
        result[name]=dict(overall=summarize(table[()]),buckets=[dict(key=dict(zip(groups,key)),data=summarize(table[key])) for key in sorted(table) if key])
        if scope.get('opponentIds') is not None:
            result[name]['overall']['opponentCounts']=[dict(id=k,opps=v) for k,v in counts.most_common()]
    return result
