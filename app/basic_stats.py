"""Fixed, local player card for the overview and player directory."""
import ctypes as C
import struct
from functools import lru_cache
import block_import
import fast_view as fv
import hud_tables
from multi_quick import BLIND_DEFENSE,STEAL_SEATS
BLINDS=[seat+"."+op for seat,opens in BLIND_DEFENSE.items() for op in opens]
import store

PRE='vpip pfr rfi cold three sqz f3 c3 four f4 steal'.split()
POST='bet cbet probe donk xr afq fold foldcb callcb raisecb fraise af'.split()
LINES='B.B.B B.X.B X.B.B X.X.B XR.B.B XC.B.B C.C.C C.C.F XC.XC.XC XC.XC.XF XC.XR.B B.X.C'.split()
STREETS=('flop','turn','river')
POTS=('srp','3bp')
HEADER=struct.Struct('<8Qd')
PAIR=struct.Struct('<QQ')
SIZE=HEADER.size+PAIR.size*(len(PRE)*len(hud_tables.POSITIONS)+3*len(BLINDS)+3+2*3*(len(POST)+len(LINES)))

@lru_cache(None)
def engine():
    lib=fv.engine()
    p,u=fv.P,fv.U
    fv.api(lib,'basic_open',[p,p,u,p,u],p)
    fv.api(lib,'basic_filter',[p,p],None)
    fv.api(lib,'basic_tables',[p,p,u],u)
    fv.api(lib,'basic_next',[p],u)
    fv.api(lib,'basic_pack',[p,u,u,p,u,p,u,p],fv.I)
    fv.api(lib,'basic_retry',[p,u,p,u],fv.I)
    fv.api(lib,'basic_close',[p],None)
    return lib

def read_stats(buf):
    hands,players,known,start,end,skipped,hu,six,profit=HEADER.unpack_from(buf)
    stats={}
    pairs=PAIR.iter_unpack(buf[HEADER.size:])
    def merge(key,values):
        stats[key]=[sum(x) for x in zip(*values)]
    for metric in PRE:
        values=[]
        for pos in hud_tables.POSITIONS:
            value=next(pairs)
            stats[metric+'.'+pos]=value
            values.append(value)
        merge(metric,values)
    for seat in BLINDS:
        for action in ('fold','call','raise'):stats['blind.'+seat+'.'+action]=next(pairs)
    for metric in ('wtsd','wsd','wwsf'):stats[metric]=next(pairs)
    for pot in POTS:
        for metric in POST:
            for street in STREETS:stats[f'{pot}.{metric}.{street}']=next(pairs)
            merge(f'{pot}.{metric}.all',[stats[f'{pot}.{metric}.{t}'] for t in STREETS])
    for pot in POTS:
        for line in LINES:
            for i in range(1,4):
                stats[pot+'.line.'+'.'.join(line.split('.')[:i])]=next(pairs)
    for key in list(stats):
        if key.startswith('srp.'):merge('any'+key[3:],[stats[key],stats['3bp'+key[3:]]])
    def date(x):
        return f'{x//10000:04}-{x//100%100:02}-{x%100:02}' if x else ''
    return dict(n=hands,players=players,known=known,first=date(start),last=date(end),
                skipped=skipped,hu=hu,six=six,profit=profit,stats=stats)

def table_info(lib,handle,tables):
    count=lib.basic_tables(handle,None,0)
    values=(C.c_uint64*(9*count))()
    if count:lib.basic_tables(handle,values,count)
    layouts=[]
    for start in range(0,len(values),9):
        row=hud_tables.describe('GG',*values[start:start+8],'USD')
        row['n']=values[start+8]
        tables.rows[row['id']]=row
        if not tables.selected or tables.selected==row['id']:
            layouts.append(row['positions'])
            tables.positions.update(row['positions'])
    return dict(positions=[p for p in hud_tables.POSITIONS if p in tables.positions],
                blindPairs=[b for b in BLINDS if any(set(b.split('.'))<=set(v) for v in layouts)],
                stealPositions=[p for p in STEAL_SEATS if p in tables.positions],**tables.result())

def calculate(db,scope,batch,table_type=''):
    tables=hud_tables.Distribution(table_type)
    if type(batch)!=int or not 0<=batch<=0xffffffff:raise ValueError('导入批次无效。')
    choices=[dict(id=r[0],name=r[1]) for r in db.execute(
        "SELECT id,filename FROM batches WHERE status='done' AND added>0 ORDER BY id")]
    if batch and not any(r['id']==batch for r in choices):raise ValueError('批次已变更，请重新打开。')
    if not choices:return dict(read_stats(bytes(SIZE)),batches=[],**tables.result())
    view=fv.view(db)
    if not view:raise ValueError('请先在「牌库管理与导入」补建统计索引。')
    plan=fv.makeplan(db,scope,view)
    lib=engine()
    buf=C.create_string_buffer(SIZE)
    retry=(fv.U*513)()
    handle=lib.basic_open(view.handle,C.byref(plan),batch,buf,SIZE)
    if not handle:fv.ensure(handle,plan)
    try:
        if table_type:
            parts=table_type.split('-')
            if (len(parts)!=10 or parts[0]!='GG' or parts[-1]!='USD' or
                    not all(v.isascii() and v.isdigit() and str(int(v))==v and int(v)<=0xffffffff
                            for v in parts[1:-1]) or not 2<=int(parts[1])<=9):
                raise ValueError('Invalid table type')
            lib.basic_filter(handle,(fv.U*8)(*map(int,parts[1:-1])))
        while key:=lib.basic_next(handle):
            if plan._cancel.value:raise InterruptedError()
            n,tape,actions=db.execute('SELECT n,tape,actions FROM main.packs WHERE id=?',(key,)).fetchone()
            fv.ensure(lib.basic_pack(handle,key,n,tape,len(tape),actions,len(actions or b''),retry),plan)
            for j in retry[1:1+retry[0]]:
                raw=db.execute("SELECT eu_raw(?,'basic')",((key<<9)+j,)).fetchone()[0]
                play=raw.partition('*** SUMMARY ***')[0]
                try:
                    drop=sum(store.money(v) for v in store.DROP.findall(play))
                    data=block_import.events(store._moves(play,store.dealt_names(play)),drop)
                except (ValueError,KeyError,TypeError):data=b''
                fv.ensure(lib.basic_retry(handle,j,data,len(data)),plan)
        metadata=table_info(lib,handle,tables)
    finally:lib.basic_close(handle)
    return dict(read_stats(buf.raw),batches=choices,**metadata)
