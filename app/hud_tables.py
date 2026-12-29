"""A HUD table type is a betting structure and a physical seat layout.

Use integer chips (hundredths) for grouping, never rounded display labels.
A vacant seat can change positions even at the same dealt count.
"""
import re
from functools import lru_cache
import store

POSITIONS=('UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB','ST','BTN/ST')
BITS={p:1<<i for i,p in enumerate(POSITIONS)}
KINDS=('none','uniform','bb','mixed','unknown')
MAX=re.compile(r"^Table '.*' ([2-9])-max Seat #",re.M)

def encode(text,moves,positions,currency):
    """Small, version-independent fields only. Do not index names or hand ids."""
    match=MAX.search(text)
    cap=int(match[1]) if match else 0
    ante={}
    bb_seat=sb=0
    for street,seat,v,d,_,_ in moves:
        if street!='preflop':break
        if v=='ante':ante[seat]=d
        elif v=='bb':bb_seat=seat
        elif v=='sb':sb=d
    kind=amount=0
    if ante:
        if len(ante)==len(positions) and len(set(ante.values()))==1:
            kind,amount=1,next(iter(ante.values()))
        elif len(ante)==1 and bb_seat in ante:
            kind,amount=2,ante[bb_seat]
        else:kind,amount=3,max(ante.values())
    mask=sum(BITS[p] for p in set(positions))
    return f'{cap}.{mask}.{sb}.{kind}.{amount}.{currency or ""}'

def legacy(db,hid):
    # The local preview stored the full, validated canonical hand. Read it
    # only for rows predating this column, with no writes from report threads.
    raw,currency=db.execute('SELECT raw,currency FROM hands WHERE id=?',(hid,)).fetchone()
    text=store.unpack(raw)
    positions=[p for p, in db.execute('SELECT position FROM seats WHERE hid=?',(hid,))]
    return encode(text,store._moves(text,store.dealt_names(text)),positions,currency)

def layout(mask):
    return [p for p in POSITIONS if mask & BITS[p]]

def describe(site,n,bb,st,cap,mask,sb,kind,amount,currency):
    key=f'{site}-{n}-{bb}-{st}-{cap}-{mask}-{sb}-{kind}-{amount}-{currency}'
    return dict(id=key,site=site,maxSeats=cap or None,dealt=n,positions=layout(mask),
                currency=currency,sb=sb/100 if sb else None,bb=bb/100,
                straddle=st/bb,anteKind=KINDS[kind],
                ante=amount/bb if kind<3 else None,maxAnte=amount/bb if kind==3 else None,n=0)

@lru_cache(2048)
def _describe(source,n,bb,st,hud):
    cap,mask,sb,kind,amount,currency=hud.split('.',5)
    return describe(source,n,round(bb*100),round(st*100),int(cap),int(mask),int(sb),
                    int(kind),int(amount),currency)

class Distribution:
    def __init__(self,table_type=''):
        if not isinstance(table_type,str) or len(table_type)>160:
            raise ValueError('Invalid table type')
        self.selected=table_type
        self.rows={}
        self.positions=set()

    def accept(self,db,hid,n,bb,st,table_name,source,hud):
        key=(source,n,bb,st,hud or legacy(db,hid))
        row=self.rows.get(key)
        if row is None:
            row=self.rows[key]=_describe(*key).copy()
            if not self.selected or row['id']==self.selected:
                self.positions.update(row['positions'])
        row['n']+=1
        return not self.selected or row['id']==self.selected

    def result(self):
        return dict(tableTypes=sorted(self.rows.values(),key=lambda r:(-r['n'],r['id'])),
                    canFilterTables=True,tableType=self.selected)
