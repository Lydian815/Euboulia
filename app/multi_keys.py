"""Conservative identification of repeated, independently rotated PKNG exports.

Only compare records which have already passed the cash-game ledger. A seat
number, recorder-specific table suffix and displayed clock are not stable
identifiers. A shared hand number is only a candidate key.
"""
from datetime import datetime
import hashlib
import json
import re

import store

# Independently recorded views can differ by nearly a day.
# Only full eight-seat matches with identical stacks, actions and money
# are eligible. Short tables and other sites still require exact times.
MAX_SKEW_SECONDS = 24 * 60 * 60
TABLE = re.compile(r'PKNG([0-9]{6})[0-9]*')


def _ring(text):
    """Include the physical CO even when a verified repair omitted the seat."""
    play = text.partition('*** HOLE CARDS ***')[0]
    table = store.TABLE.search(play)
    button = int(table[2])
    seats = [(int(m[1]),m[2],store.money(m[3]),'sitting out' in m[4])
             for m in store.SEAT.finditer(play)]
    seats.sort(key=lambda row:(row[0]<button,row[0]))
    return table[1],seats


def _wide(table,ring):
    return (TABLE.fullmatch(table) is not None and len(ring)==8
            and len({name for _,name,_,_ in ring if name.isascii() and name.isdigit()})==8)


def signature(parsed,currency,zone):
    """Return a stable monetary and action digest plus independently known cards."""
    hand,people,seats,_ = parsed
    if hand[5]!='WPK':
        import wpk_import
        return wpk_import._fingerprint(parsed,currency,zone)
    text = store.unpack(hand[4])
    table,ring = _ring(text)
    names = {seat:name for seat,name,_,_ in ring}
    net = {s[1]:round(s[4]*100) for s in seats}
    cards = {names[s[1]]:sorted(s[3].split()) for s in seats if s[3]}
    moves = list(store._moves(text,{name:name for name in names.values()}))
    # Physical-seat rotation can change the order of simultaneous antes.
    antes = sorted(m for m in moves if m[2]=='ante')
    moves = [m for m in moves if m[2]!='ante']
    # The verified missing-CO variant has a physical player, no cards or
    # contribution and no decision. An explicit free preflop fold is the
    # ONLY compatible extra action. Do not give the omitted seat a fold.
    # The importer promotes a complete counterpart if one exists.
    co = ring[-1][1]
    normalise_co = (_wide(table,ring) and not antes and any(m[2]=='straddle' for m in moves)
                    and not any(row[3] for row in ring[:-1])
                    and (ring[-1][3] or [m for m in moves if m[1]==co]==[
                        ('preflop',co,'fold',0,0,False)]))
    if normalise_co:
        moves = [m for m in moves if m[1]!=co]
    players = [(name,stack,net.get(i,0),absent and not normalise_co)
               for i,name,stack,absent in ring]
    fees = sorted((k,store.money(v)) for k,v in store.FEE.findall(text.partition('*** SUMMARY ***')[2]))
    shape = [hand[0],currency,zone,round(hand[2]*100),hand[3],players,antes,moves,fees]
    return hashlib.sha256(json.dumps(shape,separators=(',',':')).encode()).digest(),cards


def _compatible(a,b):
    """Check both shown cards and previously merged 'Dealt to' viewpoints."""
    known = {}
    used = set()
    for text in (a,b):
        for line in text.splitlines():
            m = store.KNOWN_CARDS.match(line)
            if m:
                name,cards = m[1] or m[2],m[3]
            elif line.startswith('Seat ') and 'showed [' in line:
                name = line.split(': ',1)[1].split(' ',1)[0]
                pair = store.PAIR.search(line[line.rfind('showed ['):])
                if not pair:
                    return False
                cards = pair[1]
            else:
                continue
            pair = frozenset(cards.split())
            if name in known:
                if known[name]!=pair:
                    return False
            elif len(pair)!=2 or used.intersection(pair):
                return False
            else:
                known[name] = pair
                used.update(pair)
    return True


def compare(oldblob,oldts,sign,text,ts,signature):
    """Classify a WPK same-number candidate, failing closed on uncertainty."""
    prior = store.unpack(oldblob)
    if sign==signature and prior==text and oldts==ts:
        return 'same'
    old_table,old_ring = _ring(prior)
    table,ring = _ring(text)
    wide = _wide(old_table,old_ring) and _wide(table,ring)
    if wide and old_table[:10]!=table[:10]:
        # Two disjoint eight-player rosters at unrelated table roots are a
        # genuine number collision. Any overlap is too ambiguous to count.
        if {r[1] for r in old_ring}.isdisjoint(r[1] for r in ring):
            return 'distinct'
        return 'conflict'
    if sign!=signature:
        return 'conflict'
    if old_table!=table and not wide:
        return 'conflict'
    if oldts!=ts:
        if not wide:
            return 'conflict'
        delta = datetime.fromisoformat(ts)-datetime.fromisoformat(oldts)
        if abs(delta.total_seconds())>MAX_SKEW_SECONDS:
            return 'conflict'
    return 'same' if _compatible(prior,text) else 'conflict'


def prefer_complete(oldblob,text):
    """Called only after 'same'. Promote an explicit CO fold exactly once."""
    return (' is sitting out' in store.unpack(oldblob) and ' is sitting out' not in text)


def archived(db,hid,raw):
    """An already corroborated, less complete recording can have a different
    action signature. Only an exact original of this particular hand qualifies.
    Older archives keyed some rows on canonical text, others on compressed data.
    """
    return any(store.unpack(blob)==raw for blob, in db.execute(
        'SELECT original FROM perspectives WHERE hid=?',(hid,)))
