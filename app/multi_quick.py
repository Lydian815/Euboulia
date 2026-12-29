"""Decision index for verified cash histories with 2–9 players.

The imported hand, seats and decision facts share a transaction. Canonical
events include forced contributions and refunds, which advance the replay
cursor but do not create decisions. A bit set in spots is an opportunity.
"""
from functools import lru_cache
import time

import line_cards
import quick
import results
import store

# Keep the wire codes from quick.filters. Never feed these seats into the
# fixed-size GG index, which has no representation for a live straddle.
(ANY, OPEN, VS, VS3, VS4, SQUEEZE, VS_SQ, STEAL, DEFEND, LIMP,
 CB, VS_CB, XR, VS_XR, DONK, VS_DONK, STAB, VS_BET, PROBE, VS_PROBE,
 DELAY, VS_DELAY) = (1 << x for x in range(22))
POST_ORDER = ('SB','BB','ST','UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','BTN/ST')
STEAL_SEATS = ('CO','BTN','SB')
# The BB can open when there is a live straddle. Three-handed, the
# straddler is also the button, acting last both preflop and postflop.
BLIND_DEFENSE = {'SB': ('CO','BTN'), 'BB': STEAL_SEATS,
                 'ST': (*STEAL_SEATS,'BB'), 'BTN/ST': ('SB','BB')}
VERB = {v.lower():i for i,v in enumerate(quick.VERBS)}
KEYS = 'n hits known evKnown sd sdKnown sdWon won fold check call bet raise net profit ev matched pot'.split()


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS multi_quick(
        hid INTEGER REFERENCES hands(id) ON DELETE CASCADE,
        stage INTEGER, seat INTEGER, step INTEGER,
        spots INTEGER, verb INTEGER, rival INTEGER, rel INTEGER,
        can_raise INTEGER, raises INTEGER, before INTEGER, sunk INTEGER,
        amount INTEGER, base INTEGER,
        PRIMARY KEY(hid,stage,seat,step)) WITHOUT ROWID""")


def _decisions(hid, hand, seats, events=None, *, drop=None):
    bb = round(hand[2]*100)
    pos = {s[1]:s[2] for s in seats}
    stack = {s[1]:round(s[9]*100) for s in seats}
    paid = dict.fromkeys(pos,0)
    live, jammed = set(pos), set()
    # A room's cash drop increases the pot, never the player's investment.
    if drop is None:
        drop=sum(store.money(v) for v in store.DROP.findall(store.unpack(hand[4]))) if len(hand)>4 and hand[4] else 0
    pot = drop
    ante = {}
    high, minimum, stage = 0, bb, 0
    raises = calls = 0
    limped = squeezed = incomplete = False
    first = second = last = caller = None
    active_blind = None
    seen, checked = {}, set()
    previous_check = False
    if events is None:
        raw = store.unpack(hand[4])
        events = store._moves(raw,store.dealt_names(raw))
    for step,(street,i,act,delta,total,allin) in enumerate(events,1):
        t = store.STREET[street]
        if stage != t:
            # Postflop scenes are defined for two live players entering a
            # raised flop with chips left. A later all-in still has a response.
            if len(live)!=2 or jammed or not raises:
                return
            if not stage:
                pre = previous = chain = last
            else:
                previous_check = not bets
                chain = bettor if bets==1 and origin & CB else None
                if bets:
                    previous = bettor
            at_start = paid.copy()
            stage = t
            bets = origin = high = amount = base = 0
            minimum = bb
            seen.clear()
            checked.clear()
        if act == 'fold' and i in jammed:
            # GG MTT automatically folds some disconnected seats after
            # a forced all-in. No decision or opponent remains here.
            live.discard(i)
            jammed.discard(i)
            continue
        if act in VERB:
            first_time = i not in seen
            mask = ANY if first_time else 0
            # Stack includes the ante. The ante contributes to sunk costs,
            # never to the call price or the amount needed to reopen.
            current = paid[i]-ante.get(i,0) if not stage else paid[i]-at_start[i]
            can_raise = (stack[i]-paid[i] > high-current and len(live-jammed)>1
                         and (first_time or high-seen[i] >= minimum))
            if not stage:
                other = last if raises else caller
                amount,base = (high,bb) if raises else (0,0)
                if not raises:
                    if not limped and i!=active_blind and can_raise:
                        mask |= OPEN
                        if pos[i] in STEAL_SEATS:
                            mask |= STEAL
                    if first_time and calls==1:
                        mask |= LIMP
                elif not limped and not incomplete:
                    if raises==1 and not calls:
                        mask |= VS
                        if pos[first] in BLIND_DEFENSE.get(pos[i],()):
                            mask |= DEFEND
                    elif raises==1 and calls==1:
                        mask |= SQUEEZE
                    elif raises==2 and not calls and i==first:
                        mask |= VS_SQ if squeezed else VS3
                    elif raises==3 and not calls and not squeezed and i==second and last==first:
                        mask |= VS4
            else:
                other = next(j for j in live if j!=i)
                oop = POST_ORDER.index(pos[i]) < POST_ORDER.index(pos[other])
                if not bets and act!='fold':
                    if i==chain:
                        mask |= CB
                    if i!=previous and oop:
                        mask |= PROBE if previous_check else DONK
                    if previous_check and previous==i==pre:
                        mask |= DELAY
                    if not oop and previous==other and other in checked:
                        mask |= STAB
                elif bets==1:
                    mask |= VS_BET
                    if i in checked:
                        mask |= XR
                    for attack,reply in ((CB,VS_CB),(DONK,VS_DONK),(PROBE,VS_PROBE),(DELAY,VS_DELAY)):
                        if origin & attack:
                            mask |= reply
                elif bets==2 and other in checked:
                    mask |= VS_XR
            if mask:
                rel = (0 if other is None else
                       1 if POST_ORDER.index(pos[i]) > POST_ORDER.index(pos[other]) else 2)
                yield (hid,stage,i,step,mask,VERB[act],other,rel,can_raise,
                       min(3,raises),pot,paid[i],amount,base)
            if act=='fold':
                live.remove(i)
            elif act=='check':
                checked.add(i)
            elif act=='call' and not stage:
                limped |= raises==0
                calls += 1
                caller = i
            elif act in ('bet','raise'):
                if not stage and total-high<minimum:
                    incomplete = True
                minimum,high = max(minimum,total-high), total
                if stage:
                    if not bets:
                        origin = mask
                    amount,base,bettor = delta,pot,i
                    bets += 1
                else:
                    raises += 1
                    if raises==1:
                        first = i
                    if raises==2:
                        second,squeezed = i,calls>0
                    last,calls = i,0
            seen[i] = high
        elif act in ('sb','bb','straddle'):
            high = max(high,total,bb if act=='bb' else 0)
            minimum = max(minimum,total)
            active_blind = i
        elif act=='ante':
            ante[i] = delta
        if allin or paid[i]+delta>=stack[i]:
            jammed.add(i)
        pot += delta
        paid[i] += delta


def add(db,hid,hand,seats,moves=None,*,drop=None):
    db.executemany("INSERT INTO multi_quick VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   _decisions(hid,hand,seats,moves,drop=drop))


def _rows(db, scope, q, args):
    # Apply graph ordinals to the shared hand scope, before seat or spot
    # filters. The rival is the actor of the relevant bet, not any seat.
    sql,params = results.selection(scope)
    if any(scope.get(k) for k in ('fromTs','toTs','tournament','level','source','currency','heroOnly','positions','lo','hi','potType')) or any(
            scope.get(k) is not None for k in ('showdown','subjectIds','opponentIds','mttSB','mttAnte','bb','straddle','minStack','maxStack','dealtMin','dealtMax')):
        scanned = db.execute(sql+'SELECT count(DISTINCT hid) FROM chosen',params).fetchone()[0]
    else:
        scanned = db.execute('SELECT count(*) FROM hands').fetchone()[0]
    stage,code,_,_,relative,effective,pot,verb,_,ranges,inclusive,lo,hi = args[:13]
    spot = VS_BET if stage and not code and lo!=quick.NONE else 1<<code
    tests = ['q.stage=?','q.spots & ?']
    params.extend((stage,spot))
    if spot in (CB,DONK,STAB,PROBE,DELAY):
        # Pre-fix indexes may include a free fold after the other player
        # checked. Keep it in the first-action view, not bet/check splits.
        tests.append('q.verb<>?')
        params.append(VERB['fold'])
    if relative:
        tests.append('q.rel=?')
        params.append(relative)
    if stage and pot:
        tests.append('q.raises=?')
        params.append(pot)
    if verb==8:
        tests.append('q.can_raise=1')
    if q.get('me'):
        tests.append('s.position IN (SELECT value FROM json_each(?))')
        params.append(results.ids(q['me']))
    if q.get('opp'):
        tests.append('r.position IN (SELECT value FROM json_each(?))')
        params.append(results.ids(q['opp']))
    if scope.get('opponentIds') is not None:
        tests.append('r.pid IN (SELECT value FROM json_each(?))')
        params.append(results.ids(scope['opponentIds']))
        if scope.get('relation')=='vpip':
            tests.append('r.vpip=1')
    if q.get('liveBlind','any')!='any':
        tests.append('q.hid IN (SELECT id FROM hands WHERE coalesce(straddle,0)'+
                     ('>0)' if q['liveBlind']=='straddle' else '=0)'))
    depth = 'round('+('min(s.stack,r.stack)' if effective else 's.stack')+'*100)'
    blind = 'round(s.bb*100)'
    if effective:
        tests.append('q.rival IS NOT NULL')
    if ranges:
        spans = []
        for i in range(ranges):
            lower,upper = args[14+2*i:16+2*i]
            spans.append('('+depth+'*100>=?*'+blind+(' AND '+depth+'*100<?*'+blind if upper!=quick.NONE else '')+')')
            params.append(lower)
            if upper!=quick.NONE:
                params.append(upper)
        tests.append('('+' OR '.join(spans)+')')
    if lo!=quick.NONE:
        scale = 'q.amount*'+('10000' if stage else '100')
        tests.extend(('q.base>0',scale+'>=?*q.base'))
        params.append(lo)
        if hi!=quick.NONE:
            tests.append(scale+('<=' if inclusive else '<')+'?*q.base')
            params.append(hi)
    # The chosen seat already constrains active hand IDs. Without a named
    # rival, avoid materializing the entire alias projection for a left join.
    rival_join = 'JOIN seats' if scope.get('opponentIds') is not None else 'LEFT JOIN main.seats'
    query = sql+f"""SELECT s.hid,s.pid,s.ts,s.site_id,s.source,s.position,r.position,q.rel,
              s.cards,s.board,{depth}/{blind},s.showdown,s.netbb,s.ev/s.bb,
              q.verb,q.step,q.amount,q.base,q.before/{blind},q.sunk/{blind}
          FROM multi_quick q JOIN chosen s ON s.hid=q.hid AND s.seat=q.seat
          {rival_join} r ON r.hid=q.hid AND r.seat=q.rival
          WHERE {' AND '.join(tests)}
          ORDER BY q.hid,q.stage,q.seat,q.step"""
    return scanned,db.execute(query,params)


@lru_cache(maxsize=2704)
def _starting(cards):
    if not cards:
        return 'unknown'
    a,b = sorted(cards.split(),key=lambda c:line_cards.RANKS.index(c[0]),reverse=True)
    return a[0]+b[0]+('' if a[0]==b[0] else 's' if a[1]==b[1] else 'o')


def _strength(cards,board):
    if not cards:
        return ('unknown',)*4
    made,_,detail,profile,draw = line_cards._hand(cards.split(),board.split())
    return made,detail,profile,draw


def calculate(db,scope,q,args):
    started = time.monotonic()
    cancel = getattr(db,'fast_cancel',None)
    scanned,rows = _rows(db,scope,q,args)
    stage,action,offset,limit = args[0],args[7],args[8],args[13]
    groups = [{} for _ in range(12)]
    hands = []
    hits = 0
    for j,row in enumerate(rows):
        if not j%1024 and cancel is not None and cancel.value:
            raise InterruptedError()
        (hid,pid,date,site,source,pos,other,rel,cards,board,depth,sd,net,ev,
         verb,step,amount,base,before,sunk) = row
        label = quick.VERBS[verb]
        hit = not action or action==verb+4
        bucket = ('—' if depth is None else '< 40' if depth<40 else '40–80' if depth<80
                  else '80–120' if depth<120 else '120–200' if depth<200 else '200+')
        keys = (0,pos,other or '—',('—','IP','OOP')[rel],bucket,date[:7],label,_starting(cards))
        shown = board[:5+3*stage] if stage else ''
        if stage:
            keys += _strength(cards,shown)
        for k,key in enumerate(keys):
            a = groups[k].get(key)
            if a is None:
                a = groups[k][key] = [0]*len(KEYS)
            a[0] += 1
            a[8+verb] += 1
            if not hit and k!=6:
                continue
            a[1] += 1
            a[4] += sd
            a[17] += before
            if net is None:
                continue
            a[2] += 1
            a[5] += sd
            a[6] += sd and net>0
            a[7] += net>0
            a[13] += net
            a[14] += net+sunk
            if ev is not None:
                a[3] += 1
                a[15] += ev
                a[16] += net
        if hit:
            if offset<=hits<offset+limit:
                hands.append(dict(id=hid,pid=pid,date=date,site=site,source=source,pos=pos,
                                  decision=step,action=label,net=net,board=shown,
                                  size=amount*(100 if stage else 1)/base if base else -1))
            hits += 1
    return dict(groups=[{key:dict(zip(KEYS,val)) for key,val in g.items()} for g in groups],
                indexed=True,scanned=scanned,skipped=0,hands=hands,
                seconds=round(time.monotonic()-started,3))
