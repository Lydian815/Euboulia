"""Quick decision filters over the existing local action index."""
import ctypes as C
import struct
from functools import lru_cache
import block_import
import fast_view as fv
import quick_index
import time
import frames
import store

PRE='all open vs vs3 vs4 sq vsq steal blind iso'.split()
POST='c v x xr d vd stab bet probe vp del vl'.split()
VERBS=['Fold','Check','Call','Bet','Raise']
ACTIONS={v:i+4 for i,v in enumerate(VERBS)}
ACTIONS.update(dict(Limp=6,Overlimp=6))
ACTIONS.update(dict.fromkeys(['Donk','C-Bet','二枪','三枪','Delayed C-Bet','Probe','Stab'],7))
ACTIONS.update(dict.fromkeys(['Iso Raise','Steal','Squeeze','RFI','3-Bet','4-Bet','5-Bet','Check-Raise','再加注'],8))
NONE=0xffffffff
STAT=struct.Struct('<14Q5d')
PROOF=struct.Struct('<8I2d32s16s')

def check(ok):
    if not ok:raise ValueError('Invalid quick filter')

def number(value):
    check(type(value) in (int,float) and 0<=value<=100000 and round(value,2)==value)
    return round(value*100)

def filters(q,multi=False):
    check(isinstance(q,dict))
    t=q.get('stage',0)
    check(type(t)==int and 0<=t<=3)
    key=q.get('spot','all')
    if t:
        check(isinstance(key,str) and key.endswith(str(t)))
        prefix=key[:-1]
        check(prefix=='any' or prefix in POST[:8 if t==1 else 12])
        code=0 if prefix=='any' else 10+POST.index(prefix)
    else:
        check(key in PRE)
        code=PRE.index(key)
    seat_codes={**frames.POSITION,'ST':9,'BTN/ST':10} if multi else frames.POSITION
    allowed=seat_codes if multi else ('UTG','HJ','CO','BTN','SB','BB')
    check(q.get('liveBlind','any') in (('any','straddle','normal') if multi else ('any',)))
    def positions(k):
        a=q.get(k,[])
        check(type(a)==list and all(isinstance(p,str) and p in allowed for p in a))
        return sum(1<<seat_codes[p] for p in set(a))
    spans=q.get('depth',[])
    check(type(spans)==list and len(spans)<=6)
    ranges=[]
    for pair in spans:
        check(type(pair)==list and len(pair)==2)
        lo,hi=number(pair[0]),NONE if pair[1] is None else number(pair[1])
        check(hi>lo)
        ranges.extend([lo,hi])
    sz=q.get('size')
    lo=hi=NONE
    inclusive=0
    if sz is not None:
        check(type(sz)==dict and code in (2,3,4,5,6,8,11,12,15,17,19,21) or
              (type(sz)==dict and t and not code))
        check(sz.get('unit')==('pct' if t else 'three' if code in (3,6) else 'four' if code==4 else 'open'))
        lo=number(sz.get('lo'))
        if sz.get('hi') is not None:hi=number(sz['hi'])
        inclusive=int(sz.get('inclusive') is True)
        check(hi>lo or hi==lo and inclusive)
    action=q.get('action','')
    check(action=='' or action in ACTIONS)
    relative=['不限','IP','OOP'].index(q.get('relative','不限'))
    pot=['不限','SRP','3BP','4BP'].index(q.get('pot','不限'))
    page=q.get('page',0)
    check(type(page)==int and 0<=page<=100000000)
    return (fv.U*27)(t,code,positions('me') or (2047 if multi else 511),positions('opp'),relative,
                     int(q.get('effective') is True),pot,ACTIONS.get(action,0),40*page,len(spans),
                     inclusive,lo,hi,400 if q.get('prefetch') is True else 40,*ranges)

def decode(db,data):
    scanned,skipped,n=struct.unpack_from('<3Q',data)
    groups=[{} for _ in range(12)]
    hands=[]
    for row in STAT.iter_unpack(data[24:24+n*STAT.size]):
        k,x=divmod(row[0],1<<32)
        if k in (1,2):x=frames.POSITIONS[x] if x<9 else '—'
        if k==3:x=('—','IP','OOP')[x]
        if k==4:x=('< 40','40–80','80–120','120–200','200+','—')[x]
        if k==5:x=f'{x//100}-{x%100:02}'
        if k==6:x=VERBS[x-4]
        if 7<=k<=11:x=fv._dim((4,1,10,11,12)[k-7],x)
        groups[k][x]=dict(zip('n hits known evKnown sd sdKnown sdWon won fold check call bet raise net profit ev matched pot'.split(),row[1:]))
    sql='SELECT id FROM main.players WHERE pn=?'
    if getattr(db,'aliases_active',False):
        sql='SELECT coalesce(a.alias,p.id) FROM main.players p LEFT JOIN main.alias_links a ON a.pid=p.id WHERE p.pn=?'
    for hid,pn,day,tick,seat,decision,pos,v,size,net,site,board in PROOF.iter_unpack(data[24+n*STAT.size:]):
        pid=db.execute(sql,(pn,)).fetchone()[0]
        hands.append(dict(id=hid,pid=pid,decision=decision,pos=frames.POSITIONS[pos],action=VERBS[v-4],
                          size=size,net=net if net==net else None,date=fv.date_string(day,tick),
                          site=site.split(b'\0')[0].decode(),board=board.split(b'\0')[0].decode()))
    return dict(groups=groups,hands=hands,scanned=scanned,skipped=skipped)

@lru_cache(None)
def engine():
    lib=fv.engine()
    p,u=fv.P,fv.U
    fv.api(lib,'quick_scan',[p,p,p,u,p,u],p)
    fv.api(lib,'quick_open',[p,p,p,u],p)
    fv.api(lib,'quick_next',[p],u)
    fv.api(lib,'quick_pack',[p,u,u,p,u,p,u,p],fv.I)
    fv.api(lib,'quick_retry',[p,u,p,u],fv.I)
    fv.api(lib,'quick_close',[p],None)
    fv.api(lib,'quick_result',[p,p],p)
    return lib


def calculate(db,scope,q):
    started=time.monotonic()
    multi=getattr(db,'multi',False)
    args=filters(q,multi)
    if scope.get('relation')=='direct':raise ValueError('Choose table or VPIP for quick filters.')
    if multi:
        import multi_quick
        return multi_quick.calculate(db,scope,q,args)
    view=fv.view(db)
    if not view:raise ValueError('请先在「牌库管理与导入」补建统计索引。')
    plan=fv.makeplan(db,scope,view)
    lib=engine()
    retry=(fv.U*513)()
    index=quick_index.indexes(db)
    params=(view.handle,C.byref(plan),C.byref(args),C.sizeof(args))
    if index:
        broad=view.n>2000000 and not (plan.sparse or plan.lo or plan.hi or plan.start or plan.end or plan.bb)
        args[26]=int(broad and not getattr(view,'quickWarm',False))
        handle=lib.quick_scan(*params,index,len(index))
        if handle and broad:view.quickWarm=True
        if not handle and not plan._cancel.value:
            raise ValueError('Quick index read failed. Rebuild the quick index. / 快捷索引异常，请重新构建。')
    else:handle=lib.quick_open(*params)
    if not handle:fv.ensure(handle,plan)
    try:
        while key:=lib.quick_next(handle):
            if plan._cancel.value:raise InterruptedError()
            n,tape,actions=db.execute('SELECT n,tape,actions FROM main.packs WHERE id=?',(key,)).fetchone()
            fv.ensure(lib.quick_pack(handle,key,n,tape,len(tape),actions,len(actions or b''),retry),plan)
            for j in retry[1:1+retry[0]]:
                raw=db.execute("SELECT eu_raw(?,'basic')",((key<<9)+j,)).fetchone()[0]
                play=raw.partition('*** SUMMARY ***')[0]
                try:
                    drop=sum(store.money(v) for v in store.DROP.findall(play))
                    data=block_import.events(store._moves(play,store.dealt_names(play)),drop)
                except (ValueError,KeyError,TypeError):data=b''
                fv.ensure(lib.quick_retry(handle,j,data,len(data)),plan)

        size=fv.U()
        ptr=lib.quick_result(handle,C.byref(size))
        if not ptr:fv.ensure(ptr,plan)
        return dict(decode(db,C.string_at(ptr,size.value)),indexed=bool(index),seconds=round(time.monotonic()-started,3))
    finally:lib.quick_close(handle)
