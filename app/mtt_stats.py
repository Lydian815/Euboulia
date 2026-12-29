"""GG tournament reports. Chip amounts and starting stacks are in chips.

Only store decision flags in the extra index. An ante or a returned excess
bet changes the chip ledger, but neither is a voluntary decision. Net and
adjusted results always come from the same seats used by the hand viewer.
"""
from bisect import bisect_right
from collections import defaultdict

import results
import store


DEPTHS = (5, 10, 15, 20, 30, 40, 60, 100)
POSITIONS = ('UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB')
OPEN, THREE, REJAM, VS_JAM, RAISE, PUSH, CALL, FOLD = (1 << i for i in range(8))
METRICS = ('vpip','pfr','rfi','three','openJam','rejam','callJam','foldJam','wtsd','wsd')


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS mtt_decisions(
        hid INTEGER PRIMARY KEY REFERENCES hands(id) ON DELETE CASCADE,
        events BLOB NOT NULL)""")


def _events(bb, stacks, moves):
    """Three bytes per relevant decision: actor, flags, opposing seat (0 if unopened)."""
    flags = bytearray()
    # Moves include two decimal places. Convert stacks and nominal blind
    # once, even if the player posting the big blind had less than a BB.
    high = minimum = round(bb * 100)
    remaining = {seat:round(stack*100) for seat,stack in stacks.items()}
    live = set(remaining)
    paid = dict.fromkeys(live,0)
    raises = 0
    limped = called = full = jam = False
    aggressor = 0
    for street, seat, action, amount, total, allin in moves:
        if street != 'preflop':
            break
        push = allin or amount >= remaining[seat]
        if action in store.DECISION and seat in live:
            facing = high - paid[seat]
            can_raise = remaining[seat] > facing and len(live) > 1
            wager = action in ('bet','raise')
            mask = 0
            if not raises and not limped and facing > 0 and can_raise:
                mask |= OPEN
            elif raises == 1 and full and not limped and not called and can_raise:
                mask |= THREE
                if not jam:
                    mask |= REJAM
            if jam and facing > 0:
                mask |= VS_JAM
            if wager:
                mask |= RAISE
                if push:
                    mask |= PUSH
            elif action == 'call':
                mask |= CALL
            elif action == 'fold':
                mask |= FOLD
            flags.extend((seat,mask,aggressor))
            if action == 'call':
                called = True
                limped |= not raises
            elif wager:
                raises += 1
                aggressor = seat
                full = total-high >= minimum
                minimum = max(minimum,total-high)
                high = total
                jam = push
                called = False
        if push or action == 'fold':
            live.discard(seat)
        remaining[seat] -= amount
        if action != 'ante':
            paid[seat] = total
    return bytes(flags)


def write(db,hid,hand,seats,moves):
    events = _events(hand[2], {s[1]:s[9] for s in seats}, moves)
    db.execute('INSERT OR REPLACE INTO mtt_decisions VALUES(?,?)',(hid,events))


def _fallback(db,hid,bb):
    # A library created before the decision index can be queried read-only.
    raw = db.execute('SELECT raw FROM hands WHERE id=?',(hid,)).fetchone()[0]
    text = store.unpack(raw)
    stacks = dict(db.execute('SELECT seat,stack FROM seats WHERE hid=?',(hid,)))
    return _events(bb,stacks,store._moves(text,store.dealt_names(text)))


def _decisions(blob, rivals):
    events = defaultdict(list)
    for i in range(0,len(blob),3):
        seat,flags,rival = blob[i:i+3]
        actions = events[seat]  # Also mark a real decision with no raise rights.
        if rival and rivals is not None and rival not in rivals:
            continue
        if flags & OPEN:
            actions.extend((('rfi',bool(flags & RAISE)),('openJam',bool(flags & PUSH))))
        if flags & THREE:
            actions.append(('three',bool(flags & RAISE)))
        if flags & REJAM:
            actions.append(('rejam',bool(flags & PUSH)))
        if flags & VS_JAM:
            actions.extend((('callJam',bool(flags & CALL)),('foldJam',bool(flags & FOLD))))
    return events


class _Summary:
    def __init__(self):
        self.stats = {name:[0,0] for name in METRICS}
        self.hands = self.n = self.known = self.ev_known = self.stack_n = 0
        self.stack = self.chips = self.bb = self.ev = self.ev_bb = 0
        self.first = self.last = ''
        self.hid = None

    def add(self,hid,ts,depth,bb,net,ev,actions):
        if hid != self.hid:
            self.hid = hid
            self.hands += 1
            self.first = self.first or ts
            self.last = ts
        self.n += 1
        if depth is not None:
            self.stack += depth
            self.stack_n += 1
        if net is not None:
            self.chips += net
            self.bb += net / bb
            self.known += 1
        if ev is not None:
            self.ev += ev
            self.ev_bb += ev / bb
            self.ev_known += 1
        for name,hit in actions:
            pair = self.stats[name]
            pair[0] += int(hit)
            pair[1] += 1

    def report(self,**labels):
        return dict(**labels,hands=self.hands,n=self.n,first=self.first,last=self.last,
                    known=self.known,evKnown=self.ev_known,stats=self.stats,
                    depth=self.stack/self.stack_n if self.stack_n else None,
                    chips=self.chips if self.known else None,chipEV=self.ev if self.ev_known else None,
                    bb=self.bb if self.known else None,evBB=self.ev_bb if self.ev_known else None,
                    bb100=results.ratio(self.bb,self.known),ev100=results.ratio(self.ev_bb,self.ev_known))


def _depth(i):
    if i == -1:
        return dict(lo=None,hi=None)
    return dict(lo=DEPTHS[i-1] if i else 0,hi=DEPTHS[i] if i < len(DEPTHS) else None)


def calculate(db,scope):
    sql,args = results.selection(scope)
    indexed = db.execute("SELECT 1 FROM sqlite_master WHERE name='mtt_decisions'").fetchone()
    column = 'd.events' if indexed else 'NULL'
    join = 'LEFT JOIN mtt_decisions d ON d.hid=c.hid' if indexed else ''
    rivals = scope.get('opponentIds')
    enemy = 'NULL'
    if rivals is not None:
        enemy = """(SELECT group_concat(r.seat) FROM seats r WHERE r.hid=c.hid
                     AND r.pid IN (SELECT value FROM json_each(?))"""
        if scope.get('relation') == 'vpip':
            enemy += ' AND r.vpip=1'
        enemy += ')'
        args.append(results.ids(rivals))
    sql += f"""SELECT c.hid,c.ts,c.seat,c.position,c.stack,c.net,c.ev,c.vpip,c.pfr,c.showdown,
        f.saw,m.tournament,m.title,m.level,m.sb,m.bb,m.ante,{column},{enemy}
        FROM chosen c JOIN mtt_hands m ON m.hid=c.hid
        JOIN hand_facts f ON f.hid=c.hid AND f.seat=c.seat {join}
        WHERE c.source='GG MTT' ORDER BY c.ts,c.site_id,c.hid,c.seat"""
    summary = _Summary()
    depths, positions, matrix, levels, tournaments = (defaultdict(_Summary) for _ in range(5))
    names = {}
    # Compact the ordered hand curve as it grows. A whole table selection
    # still contributes one x-coordinate per hand, never one per seat.
    curve, stride = [[0,0,0]], 1

    def point():
        curve.append([summary.hands,summary.chips if summary.known else None,
                      summary.ev if summary.ev_known else None])

    for (hid,ts,seat,pos,stack,net,ev,vpip,pfr,sd,saw,tournament,title,level,sb,bb,ante,
         blob,opponents) in db.execute(sql,args):
        if summary.hid != hid:
            if summary.hands and summary.hands % stride == 0:
                point()
                if len(curve)>1024:
                    curve = curve[::2]
                    stride *= 2
            if blob is None:
                blob = _fallback(db,hid,bb)
            allowed = None if rivals is None else {int(i) for i in (opponents or '').split(',') if i}
            events = _decisions(blob,allowed)
            if title or tournament not in names:
                names[tournament] = title or ''
        actions = events.get(seat,[])
        if seat in events and vpip is not None:
            actions.append(('vpip',vpip))
        if seat in events and pfr is not None:
            actions.append(('pfr',pfr))
        if saw and sd is not None:
            actions.append(('wtsd',sd))
            if sd and net is not None:
                actions.append(('wsd',net>0))
        depth = stack/bb if stack is not None else None
        bucket = bisect_right(DEPTHS,depth) if depth is not None else -1
        for row in (summary,depths[bucket],positions[pos],matrix[bucket,pos],
                    levels[level,sb,bb,ante],tournaments[tournament]):
            row.add(hid,ts,depth,bb,net,ev,actions)
    if summary.hands:
        point()
    ordered = [p for p in POSITIONS if p in positions]+[p for p in positions if p not in POSITIONS]
    return dict(summary=summary.report(),curve=curve,
        depths=[depths[i].report(**_depth(i),positions=[
            matrix[i,p].report(position=p) for p in ordered if (i,p) in matrix]) for i in sorted(depths)],
        positions=[positions[p].report(position=p) for p in ordered],
        levels=[levels[l,s,b,a].report(level=l,sb=s,blind=b,ante=a)
                for l,s,b,a in sorted(levels,key=lambda k:tuple(-1 if x is None else x for x in k))],
        tournaments=[tournaments[k].report(tournament=k,title=names[k])
                     for k in sorted(tournaments,key=lambda k:tournaments[k].last,reverse=True)])
