"""Exact all-in adjusted profit. Read-only overlay on immutable hand packs.

One sparse patch per pair of compressed fact/tape columns. A patch contains
only adjusted showdown seats and unresolved all-ins. Actual net and the
original hands remain intact. No credentials, names or hole cards in cache.
"""
import math, sqlite3, struct, hashlib, weakref, threading, bisect
from pathlib import Path
from functools import lru_cache
import frames,store,evmath
VERSION=1
ITEM=struct.Struct('<Hd')
TAG=b'EU-EV1.2\0'
NAN=float('nan')
def key(f,t):
    h=hashlib.sha256(TAG);h.update(f);h.update(t)
    return h.digest()
def layers(paid,players,fees,play,names,board,info,*,wager=None,dead_ante=0):
    """Resolve only unambiguous single-board pot assignments.
    Never prorate fees or infer a side pot from total payout alone."""
    if wager is None:wager=paid
    amounts=sorted({wager[i] for i in players})
    previous=0; pots=[]
    for top in amounts:
        live=tuple(i for i in players if wager[i]>=top)
        gross=sum(max(0,min(top,v)-previous) for v in wager.values())
        if previous==0:gross+=dead_ante
        if len(live)<2:return None
        pots.append((live,gross));previous=top
    if len(pots)>5 or '*** SECOND ' in play:return None
    awards=[(names[n],store.money(v)) for n,v in store.AWARD.findall(play)]
    if len(awards)!=len(pots):return None
    import itertools
    possibilities=set()
    for perm in itertools.permutations(awards):
        if all(i in live and 0<=gross-a<=fees for (live,gross),(i,a) in zip(pots,perm)):
            possibilities.add(tuple(v for _,v in perm))
    if len(possibilities)!=1:return None
    potsizes=next(iter(possibilities))
    net={i:-paid[i] for i in players}
    cards={s:evmath.cards(x[0]) for s,x in players.items()}
    details=[]
    for (live,gross),amount in zip(pots,potsizes):
        dead=tuple(c for i in cards if i not in live for c in cards[i])
        shares=evmath.equity(tuple(cards[i] for i in live),board,dead)
        for i,x in zip(live,shares):net[i]+=amount*x
        details.append(dict(netPot=amount/100,shares=dict(zip(live,shares))))
    if info is not None:info['pots']=details
    return {i:v/100 for i,v in net.items()}

def solve(raw,players,board,fees,info=None,*,cash_antes=False):
    """players = {showdown seat:(cards,net)}. Output values in USD."""
    play=raw.partition('*** SUMMARY ***')[0]
    names=store.dealt_names(play)
    moves=list(store._moves(play,names))
    paid={i:0 for i in names.values()}
    locked=set();last=0;early=False;streets=set()
    for street,seat,verb,d,total,isall in moves:
        paid[seat]+=d
        if verb in ('raise','fold','bet','call','sb','bb','straddle','ante'):
            last=store.STREET[street]
        if isall and seat in players and street!='river' and verb not in ('fold','check'):
            early=True;locked.add(seat);streets.add(store.STREET[street])
    if not early:return {},'river'
    def unknown(why):return {i:NAN for i in players},why
    if last>=3:return unknown('late_decision')
    if len(locked)<len(players)-1:return unknown('not_locked')
    if any(x[1] is None for x in players.values()):return unknown('settlement')
    if not all(x[0] for x in players.values()):return unknown('cards')
    # The imported net and our adjusted net refer to pot awards only. A GG
    # cash-out risk payment is external to the pot and never added twice.
    if 'insurance' in play.lower():return unknown('insurance')
    if any(i not in paid for i in players) or min(paid.values())<0:return unknown('actions')
    # Validated cash exports can charge one big blind ante on behalf of
    # everyone. The ante belongs to the main pot, never to a side pot. Keep
    # the full cost in paid so the BB's own net and the ledger stay correct.
    wager=paid
    dead_ante=0
    if cash_antes:
        antes=[(seat,d) for _,seat,verb,d,_,_ in moves if verb=='ante']
        blinds=[seat for _,seat,verb,_,_,_ in moves if verb=='bb']
        if len(antes)==1 and blinds==[antes[0][0]]:
            seat,dead_ante=antes[0]
            wager=paid.copy()
            wager[seat]-=dead_ante
    stake=[wager[i] for i in players]
    if min(stake)<=0 or max(wager.values())>max(stake):
        return unknown('side')
    award=sum(x[1] for x in players.values())
    cents=round(award*100)+sum(paid[i] for i in players)
    drop=sum(store.money(v) for v in store.DROP.findall(play))
    if fees is None or cents<=0 or cents!=sum(paid.values())+drop-round(fees*100):
        return unknown('ledger')
    if any(round(x[1]*100)+paid[i]<0 for i,x in players.items()):return unknown('ledger')
    required=(0,3,4)[last]
    face=evmath.cards(board or '')[:required]
    if len(face)!=required:return unknown('board')
    hole=tuple(evmath.cards(pair) for pair,_ in players.values())
    if len(set(c for hand in hole for c in hand))!=2*len(hole):return unknown('cards')
    side=len(set(stake))>1
    if side:
        if streets!={last} or drop:return unknown('side')
        values=layers(paid,players,round(fees*100),play,names,face,info,
                      wager=wager,dead_ante=dead_ante)
        if values is None:return unknown('side')
    else:
        shares=evmath.equity(hole,face)
        values={i:(cents*p-paid[i])/100 for i,p in zip(players,shares)}
    if abs(math.fsum(values.values())-award)>1e-6:return unknown('ledger')
    if info is not None:
        info.update(stage=('preflop','flop','turn')[last],netPot=cents/100,paid={i:paid[i]/100 for i in players})
        if not side:info.update(shares=dict(zip(players,shares)))
    return values,('preflop','flop','turn')[last]
def evaluate(raw,players,board,fees,info=None,*,cash_antes=False):
    if len(players)<2 or 'and is all-in' not in raw:return {},'regular'
    try:return solve(raw,players,board,fees,info,cash_antes=cash_antes)
    except (ValueError,KeyError,IndexError,OverflowError,TypeError):
        return {s:NAN for s in players},'invalid'
def usd(c,i):
    if c[0]==73:
        v=struct.unpack_from('<q',c,1+i*8)[0]
        return None if v==frames.MISSING else v/100
    v=struct.unpack_from('<d',c,1+i*8)[0]
    return v if math.isfinite(v) else None
def sparse(f,t,restore=None,stats=None,examples=None,*,stop=None):
    data=frames.decompress(t,frames.TAPE_LIMIT)
    magic,n=struct.unpack_from('<4sI',data)
    if magic!=b'EUT1' or not 1<=n<=512:raise ValueError('原文块损坏')
    off=struct.unpack_from('<%dI'%(n+1),data,8);base=12+n*4
    if off[0]!=0 or off[-1]+base!=len(data) or any(a>b for a,b in zip(off,off[1:])):raise ValueError('原文块目录错误')
    pos=base;out=bytearray();c=None
    while (a:=data.find(b'and is all-in',pos))>=0:
        if stop and stop():raise InterruptedError()
        j=bisect.bisect_right(off,a-base)-1
        if j<0 or j>=n:raise ValueError('原文索引错误')
        start=base+off[j];pos=base+off[j+1]
        if data.find(b'RIVER ***',start,a)>=0:continue
        if c is None:
            block=frames.decompress(f,frames.FACT_LIMIT)
            if block[:4]!=b'EUF1' or struct.unpack_from('<I',block,4)[0]!=n:raise ValueError('统计块不匹配')
            c=frames.parts(block,12,16)
        if not c[7][j]:continue
        lo,hi=struct.unpack_from('<II',c[8],j*4)
        live=[i for i in range(lo,hi) if c[11][i*2]&16]
        if len(live)<2:continue
        try:raw=data[start:pos].decode('utf8')
        except UnicodeDecodeError:
            if restore is None:raise
            raw=restore(j)
        seats={struct.unpack_from('<q',c[10],i*8)[0]:i for i in live}
        people={s:((c[12][i*5:i*5+5].decode() if c[12][i*5] else None),usd(c[13],i)) for s,i in seats.items()}
        left,right=struct.unpack_from('<II',c[2],j*4);origin=4*(n+1)
        board=c[2][origin+left:origin+right].decode()
        updates,why=evaluate(raw,people,board,usd(c[6],j))
        if stats is not None:
            stats[why]+=1
            if updates:
                good=all(math.isfinite(v) for v in updates.values())
                stats['adjustedSeats' if good else 'missingSeats']+=len(updates)
                if good:
                    stats['live'+str(len(updates))]+=1
                    if 'EV Cashout' in raw:stats['cashoutIncluded']+=1
                    if len({round(x[1]*100) for x in people.values()})>1 and len(people)>2:
                        stats['multiIncluded']+=1
                if examples is not None:examples.setdefault(why,j)
        for seat,value in updates.items():out+=ITEM.pack(seats[seat],value)
    return bytes(out)

def unpack_patch(z):
    if z is None or len(z)<8 or hashlib.blake2s(z[8:],digest_size=8).digest()!=z[:8]:return None
    return z[8:]
def pack_patch(z):return hashlib.blake2s(z,digest_size=8).digest()+z
def open_cache(file):
    cn=sqlite3.connect(file,timeout=2,check_same_thread=False)
    cn.execute('PRAGMA synchronous=NORMAL')
    cn.execute('CREATE TABLE IF NOT EXISTS ev (k BLOB PRIMARY KEY,v BLOB NOT NULL) WITHOUT ROWID')
    return cn
class Patches:
    def __init__(self,db,raw):
        self.db=weakref.ref(db);self.raw=raw
        path=db.execute('PRAGMA main.database_list').fetchone()[2]
        self.file=Path(path).parent/'ev-v1.cache' if path else None
        self.cache=None;self.writeable=True
    def patch(self,k):
        db=self.db()
        f,t=db.execute('SELECT fact,tape FROM main.packs WHERE id=?',(k,)).fetchone()
        stamp=key(f,t)
        if self.file and self.writeable:
            try:
                if self.cache is None:self.cache=open_cache(self.file)
                entry=self.cache.execute('SELECT v FROM ev WHERE k=?',(stamp,)).fetchone()
                if entry:
                    data=unpack_patch(entry[0])
                    if data is not None:return data
            except sqlite3.Error:self.writeable=False
        def restore(j):
            ptr=k*512+j
            # The header is never consulted by the action and award parsers.
            return self.raw(ptr,'EV')
        data=sparse(f,t,restore)
        if self.cache is not None and self.writeable:
            try:
                with self.cache:self.cache.execute('INSERT OR REPLACE INTO ev VALUES(?,?)',(stamp,pack_patch(data)))
            except sqlite3.Error:self.writeable=False
        return data
    def close(self):
        if self.cache is not None:self.cache.close();self.cache=None
def bind(db,raw,facts):
    patches=Patches(db,raw)
    db.ev_cache=patches
    db.create_function('eu_evpack',1,patches.patch)
    if db.reader!='native':
        @lru_cache(maxsize=4)
        def values(k):return dict(ITEM.iter_unpack(patches.patch(k)))
        def seat(p,i,col):
            k,j=divmod(p,512)
            f=facts(k)
            v=f.seat(j,i,col)
            if col!=6 or v is not None:return v
            x=values(k).get(f.starts[j]+i,f.seat(j,i,4))
            return x if x is not None and math.isfinite(x) else None
        db.create_function('eu_seat',3,seat)
        db.ev_reset=values.cache_clear
