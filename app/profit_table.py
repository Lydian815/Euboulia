"""Read-only portfolio breakdowns over exactly the chart's player-hand scope."""
from collections import defaultdict
import ctypes as C
import mmap
import struct
import chart_fees, fast_view as fv, frames, quick_index, results, store

FIELDS = ('players','known','net','netBB','evKnown','ev','evBB','matched',
          'v','vn','p','pn','three','threeOpp','saw','shown','showKnown',
          'showWon','sawKnown','sawWon','rake','covered','decisions')
ROW = struct.Struct('<II'+'d'*len(FIELDS))
DIMENSIONS = ('stakes','position','month','source')
ORDER = (*frames.POSITIONS,'ST','BTN/ST')


def empty():
    return [0]*len(FIELDS)


def merge(a, b):
    for i, x in enumerate(b):
        if x is not None:
            a[i] += x


def finish(row):
    r = {k:(round(x,10) if k in ('net','netBB','ev','evBB','matched','rake') else int(x))
         for k,x in zip(FIELDS,row)}
    ratio = results.ratio
    if not r['known']:
        r['net'] = None
    if not r['evKnown']:
        r['ev'] = None
    if not r['covered']:
        r['rake'] = None
    r.update(vpip=ratio(r['v'],r['vn']), pfr=ratio(r['p'],r['pn']),
             threeBet=ratio(r['three'],r['threeOpp']),
             wtsd=ratio(r['shown'],r['saw']), wsd=ratio(r['showWon'],r['showKnown']),
             wwsf=ratio(r['sawWon'],r['sawKnown']), bb100=ratio(r['netBB'],r['known']),
             ev100=ratio(r['evBB'],r['evKnown']), rake100=ratio(r['rake'],r['players']),
             diff=round(r['matched']-r['ev'],10) if r['evKnown'] else None)
    return r


def report(groups, multi):
    result = dict(multi=multi)
    grand = empty()
    for row in groups['position'].values():
        merge(grand,row)
    result['summary'] = finish(grand)
    for dim, data in groups.items():
        assert sum(row[0] for row in data.values()) == grand[0]
        if dim=='position':
            keys = sorted(data, key=lambda k:ORDER.index(k) if k in ORDER else len(ORDER))
        else:
            keys = sorted(data, reverse=dim=='month')
        result[dim] = [dict(key=k, **finish(data[k])) for k in keys]
    return result


def native(db,scope):
    view = fv.view(db)
    if not view:
        return
    lib = fv.engine()
    if not hasattr(lib,'eq_profit_table'):
        return
    idx = quick_index.indexes(db)
    if not idx:
        return
    fv.api(lib,'eq_profit_table',[fv.P,fv.P,fv.P,fv.U,fv.P,fv.L,fv.U,fv.UP],fv.P)
    p = fv.makeplan(db,scope,view)
    size = fv.U()
    with chart_fees.cache(db).open('rb') as file, mmap.mmap(file.fileno(),0,access=mmap.ACCESS_READ) as buf:
        ptr, release = fv.pointer(buf)
        try:
            mem = lib.eq_profit_table(view.handle,C.byref(p),idx,len(idx),ptr.buf,ptr.len,len(FIELDS),C.byref(size))
        finally:
            release(C.byref(ptr))
        try:
            fv.ensure(mem,p)
            raw = C.string_at(mem,size.value)
        finally:
            if mem:
                lib.eq_free(mem)
    groups = {dim:defaultdict(empty) for dim in DIMENSIONS}
    for kind,key,*row in ROW.iter_unpack(raw):
        if kind==0:
            dim, tag = 'position', frames.POSITIONS[key]
        elif kind in (1,2):
            dim, tag = 'stakes', ('USD',key/100,-1 if kind==2 else 0)
        elif kind==3:
            dim, tag = 'month', f'{key//100:04d}-{key%100:02d}'
        else:
            # A packed writer has one source per batch. Resolve just one
            # representative hand id to avoid scanning all rows by batch.
            dim = 'source'
            tag = db.execute('SELECT r.source FROM main.deals d JOIN main.rooms r ON r.id=d.room WHERE d.id=?',(key,)).fetchone()[0]
        merge(groups[dim][tag],row)
    return report(groups,False)


def multi_rows(db,scope):
    # The per-seat facts are stored on import. Never reparse source text or
    # convert currency amounts across rooms. Accumulate BB before grouping.
    sql,args = results.selection(scope)
    query = sql+"""
      SELECT c.source,h.currency,c.bb,h.straddle,substr(c.ts,1,7),c.position,
        count(*), count(c.netbb), sum(c.netbb), sum(c.netbb),
        count(c.ev), sum(c.ev/c.bb), sum(c.ev/c.bb), sum(iif(c.ev IS NOT NULL,c.netbb,NULL)),
        sum(c.vpip), count(c.vpip), sum(c.pfr), count(c.pfr),
        sum(f.three_hit), sum(f.three_opp), sum(f.saw), sum(f.saw AND c.showdown),
        sum(f.saw AND c.showdown AND c.net IS NOT NULL),sum(f.saw AND c.showdown AND f.won),
        sum(f.saw AND c.net IS NOT NULL),sum(f.saw AND f.won),
        sum((f.rake_share+f.extra_share)/c.bb),count(f.rake_share+f.extra_share),count(f.saw)
      FROM chosen c JOIN main.hands h ON h.id=c.hid
      LEFT JOIN hand_facts f ON f.hid=c.hid AND f.seat=c.seat
      GROUP BY 1,2,3,4,5,6"""
    yield from db.execute(query,args)


def gg_decisions(text,bb):
    # Match the GG six-max scorecard's direct 3Bet opportunities. A missing
    # action stream or cash drop stays out of action-dependent metrics.
    names = store.dealt_names(text)
    play = text.partition('*** SUMMARY ***')[0]
    decisions = not any(store.money(v) for v in store.DROP.findall(play))
    folded, three = set(),{}
    eligible = decisions and len(names)==6 and store.TABLE.search(play)
    if eligible:
        btn = int(eligible[2])
        order = sorted(names.values(),key=lambda seat:(seat<btn,seat))
        stacks = {int(m[1]):store.money(m[3]) for m in store.SEAT.finditer(play) if m[2] in names}
        eligible = len(stacks)==6 and all(stacks.values())
    opener = st = False
    high = 0
    blind = round(bb*100)
    for street,i,v,d,to,ai in store._moves(text,names):
        if street!='preflop':
            break
        if v=='fold':
            folded.add(i)
        if v=='straddle':
            st = True
        if not eligible:
            continue
        if v in ('sb','bb'):
            if opener or to>blind or i!=order[1 if v=='sb' else 2]:
                eligible = False
            high = max(high,to)
        elif v not in ('raise','fold','call') or high<blind:
            eligible = False
        elif opener:
            three[i] = v=='raise'
            if v!='fold':
                eligible = False
        elif v!='fold':
            opener = eligible = v=='raise' and i!=order[2] and not ai and to<stacks[i] and 2*blind<=to and 10*to<33*blind
    return decisions,folded,three,st


def gg_rows(db,scope):
    sql,args = results.selection(scope)
    query = results.with_ev(db,sql)+"""
      SELECT c.hid,c.source,c.bb,substr(c.ts,1,7),c.position,c.seat,c.vpip,c.pfr,
         c.net,c.ev,c.showdown,c.board
      FROM chosen c ORDER BY c.hid"""
    unit = scope.get('unit')=='USD'
    current = None
    for hid,src,bb,month,pos,seat,v,p,net,ev,sd,board in db.execute(query,args):
        if hid!=current:
            text = store.unpack(db.execute('SELECT raw FROM hands WHERE id=?',(hid,)).fetchone()[0])
            try:
                decisions,folded,three,st = gg_decisions(text,bb)
            except (KeyError,ValueError,TypeError):
                decisions,folded,three,st = False,set(),{},'posts straddle' in text
            current = hid
        fee = chart_fees.fee_share(text,{seat})
        saw = decisions and bool(board) and seat not in folded
        shown = saw and bool(sd)
        known = net is not None
        won = known and net>0
        ev_known = ev is not None
        div = 1 if unit else bb
        yield (src,'USD',bb,-1 if st else 0,month,pos,
               1,known,(net or 0)/div,(net or 0)/bb,
               ev_known,(ev or 0)/div,(ev or 0)/bb,(net or 0)/div if ev_known else 0,
               v,v is not None,p,p is not None,three.get(seat,0),seat in three,
               saw,shown,shown and known,shown and won,saw and known,saw and won,
               (fee['base']+fee['extra'])/(100*bb) if fee else 0,fee is not None,decisions)


def sql_report(db,scope):
    multi = getattr(db,'multi',False)
    groups = {dim:defaultdict(empty) for dim in DIMENSIONS}
    for src,currency,bb,st,month,pos,*row in (multi_rows if multi else gg_rows)(db,scope):
        for dim,key in zip(DIMENSIONS,((currency,bb,st),pos or '?',month,src)):
            merge(groups[dim][key],row)
    return report(groups,multi)


def calculate(db,scope):
    if not getattr(db,'multi',False):
        try:
            answer = native(db,scope)
            if answer is not None:
                return answer
        except fv.READ_ERRORS as exc:
            fv.fallback(exc)
    return sql_report(db,scope)
