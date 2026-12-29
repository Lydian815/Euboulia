"""Read-only projections shared by the chart, hand list, positions and CSV."""
import csv
import io
import json
import math
import re
import struct
import store
import scope_filters
import fast_view

def ids(values):
    return json.dumps(list(values),separators=(',',':'))

def selection(scope,number=False):
    tests=[]
    args=[]
    for k,test in [('fromTs','h.ts>=?'),('toTs','h.ts<?'),('source','h.source=?')]:
        if scope.get(k):
            tests.append(test)
            args.append(scope[k])
    if scope.get('positions'):
        tests.append('s.position IN (SELECT value FROM json_each(?))')
        args.append(ids(scope['positions']))
    if scope.get('showdown') is not None:
        tests.append('s.showdown=?')
        args.append(int(scope['showdown']))
    if scope.get('subjectIds') is not None:
        if scope.get('_postings') and len(scope['subjectIds'])<=scope.get('_postLimit',64):
            tests.append('h.id IN ('+scope_filters.POSTINGS+')')
            args.append(ids(scope['subjectIds']))
        tests.append('s.pid IN (SELECT value FROM json_each(?))')
        args.append(ids(scope['subjectIds']))
    elif scope.get('heroOnly'):
        tests.append('s.pid IN ('+store.HERO_IDS+')')
    relation=scope.get('relation','table')
    if relation not in ('table','vpip'):raise ValueError('请使用同桌或共同入池筛选。')
    if scope.get('opponentIds') is not None:
        tests.append('EXISTS(SELECT 1 FROM seats v WHERE v.hid=s.hid AND v.seat<>s.seat AND v.pid IN (SELECT value FROM json_each(?))'+(' AND s.vpip=1 AND v.vpip=1' if relation=='vpip' else '')+')')
        args.append(ids(scope['opponentIds']))
    scope_filters.add_sql(scope,tests,args)
    order='h.ts,h.site_id,h.id'
    rank='dense_rank() OVER(ORDER BY '+order+')' if number or scope.get('lo') or scope.get('hi') else 'NULL'
    sql=f'''WITH selected AS (SELECT s.*,h.ts,h.site_id,h.bb,h.pot,h.board,h.source,
        s.net/NULLIF(h.bb,0) AS netbb,{rank} AS ix
        FROM hands h JOIN seats s ON s.hid=h.id WHERE '''+(' AND '.join(tests) or '1')+')'
    parts=[]
    for key,test in (('lo','ix>=?'),('hi','ix<=?')):
        if scope.get(key) is not None:
            args.append(scope[key]);parts.append(test)
    return sql+', chosen AS (SELECT * FROM selected WHERE '+(' AND '.join(parts) or '1')+') ',args

def amount(scope):
    return 'net' if scope.get('unit')=='USD' else 'netbb'

def ratio(value,n,scale=100):
    return value*scale/n if n and value is not None else None

def _sql_overview(db,scope,sql,args,unit):
    sql=with_ev(db,sql)
    ev='ev' if unit=='net' else 'ev/NULLIF(bb,0)'
    if scope.get('lo') or scope.get('hi'):
        count,allcount=db.execute(sql+'SELECT count(DISTINCT hid), (SELECT count(DISTINCT hid) FROM selected) FROM chosen',args).fetchone()
    else:
        count=allcount=db.execute(sql+'SELECT count(DISTINCT hid) FROM chosen',args).fetchone()[0]
    if not count and allcount and (scope.get('lo') or scope.get('hi')):raise ValueError('手序超出当前范围，请清除选区。')
    stream=db.execute(sql+f'''SELECT hid,ts,count(*),count({unit}),SUM({unit}),SUM(netbb),count(netbb),
        SUM(CASE WHEN showdown=1 THEN {unit} END),SUM(CASE WHEN showdown=0 THEN {unit} END),
        SUM(CASE WHEN showdown IS NULL THEN {unit} END),SUM({ev}),count({ev}),count(CASE WHEN showdown=1 THEN {unit} END),
        count(CASE WHEN showdown=0 THEN {unit} END),SUM(CASE WHEN {ev} IS NOT NULL THEN {unit} END) FROM chosen
        GROUP BY hid ORDER BY ts,site_id,hid''',args)
    return count,allcount,stream

_HAND_TOTALS=struct.Struct('=5B6d')

def _can_columns(db,scope):
    return (getattr(db,'native_rows',False) and scope.get('_packed') and not scope.get('heroOnly') and
            all(scope.get(k) is None for k in ('subjectIds','opponentIds','lo','hi')))

def _column_overview(db,scope):
    where,args,opts=_column_plan(scope)
    mode=2 if amount(scope)=='net' else 1
    match=where if opts==[511,-1,-1,-1] else where+' AND eu_summary(h.ref,?,?,?,?,0)>0'
    params=args if match==where else args+opts
    count=db.execute('SELECT count(*) FROM deals h NOT INDEXED WHERE '+match,params).fetchone()[0]
    def rows():
        if not count:return
        query=('SELECT h.id,eu_hand(h.ref,0),eu_summary(h.ref,?,?,?,?,?) FROM headers h WHERE '+
               match+' ORDER BY 2,h.site_id,h.id')
        for hid,ts,blob in db.execute(query,opts+[mode]+params):
            n,k,sn,nn,ek,delta,bbdelta,sd,ns,ev,comparable=_HAND_TOTALS.unpack(blob)
            yield hid,ts,n,k,delta,bbdelta,k,sd,ns,0,ev,ek,sn,nn,comparable
    return count,count,rows()

def overview(db,scope,width=950):
    sql,args=selection(scope)
    result=fast_view.overview(db,scope,width)
    if result is not None:return result
    if _can_columns(db,scope):
        count,allcount,stream=_column_overview(db,scope)
    else:
        count,allcount,stream=_sql_overview(db,scope,sql,args,amount(scope))
    stride=max(1,math.ceil(count/max(1,min(int(width),4096))))
    points=[]
    block=[]
    metrics=('net','showdown','nonshowdown','ev')
    def flush():
        if not block:return
        keep={0,len(block)-1}
        for metric in metrics:
            indexes=[i for i,p in enumerate(block) if p[metric] is not None]
            if indexes:
                keep.add(min(indexes,key=lambda i:block[i][metric]))
                keep.add(max(indexes,key=lambda i:block[i][metric]))
        points.extend(block[i] for i in sorted(keep))
        block.clear()
    pace=fast_view.PlayTime()
    start=end=None
    net=sd=ns=evsum=unc=netbb=peak=evnet=0.
    players=known=bbknown=evknown=sdhands=nshands=peakidx=0
    drawdown={'amount':0,'from':0,'to':0}
    for i,(hid,date,n,k,delta,bbdelta,bk,s,nons,u,e,ek,sn,nn,comparable) in enumerate(stream,1):
        pace.add(date)
        evnet+=comparable or 0
        if i==1:
            start=date
            points.append(dict(i=0,date=date,id=None,net=0,showdown=0,nonshowdown=0,ev=0))
        end=date
        players+=n;known+=k;bbknown+=bk;evknown+=ek;sdhands+=sn;nshands+=nn
        net+=delta or 0;sd+=s or 0;ns+=nons or 0;unc+=u or 0;netbb+=bbdelta or 0;evsum+=e or 0
        if net>=peak:peak=net;peakidx=i
        if net-peak<drawdown['amount']-1e-10:
            drawdown=dict(amount=round(net-peak,10),to=i,**{'from':peakidx})
        block.append(dict(i=i,id=hid,date=date,net=round(net,10) if known else None,
                     showdown=round(sd,10) if known else None,nonshowdown=round(ns,10) if known else None,
                     ev=round(evsum,10) if evknown else None))
        if len(block)==stride:flush()
    flush()
    for point in points:
        if not evknown:point['ev']=None
        if not known:
            for key in metrics[:3]:point[key]=None
    return dict(**pace.finish(),hands=count,totalHands=allcount,offset=(scope.get('lo') or 1)-1,player_hands=players,known=known,
        net=round(net,10) if known else None,bb100=ratio(netbb,bbknown),showdown=round(sd,10) if known else None,
        nonshowdown=round(ns,10) if known else None,unclassified=round(unc,10) if known else None,
        ev=round(evsum,10) if evknown else None,evKnown=evknown,evMissing=players-evknown,
        evMethod='locked-pot-v1',evPartial=evknown<players,
        evMatchedNet=round(evnet,10) if evknown else None,evDiff=round(evnet-evsum,6) if evknown else None,
        start=start,end=end,sdHands=sdhands,nsHands=nshands,points=points,drawdown=drawdown if known else {'amount':None,'from':0,'to':0})

def _column_plan(scope):
    import frames
    pred=[]; args=[]
    for k,clause in (('fromTs','h.ts>=?'),('toTs','h.ts<?'),('source','h.source=?')):
        if scope.get(k):
            pred.append(clause);args.append(scope[k])
    scope_filters.add_sql(scope,pred,args,player=False)
    selected=scope.get('positions') or frames.POSITIONS
    mask=sum(1<<i for i,k in enumerate(frames.POSITIONS) if k in selected)
    opts=[mask]+[scope[f] if scope.get(f) is not None else -1 for f in ('showdown','minStack','maxStack')]
    if pred:
        conditions=' AND '.join(pred).replace('h.layout','h.mark').replace('h.bb','eu_hand(h.ref,1)').replace('h.ts','eu_hand(h.ref,0)')
        conditions=conditions.replace('h.source=?','h.room IN (SELECT id FROM rooms WHERE source=?)')
    else:
        conditions='1'
    return conditions,args,opts

def _column_positions(db,scope):
    import frames
    conditions,args,opts=_column_plan(scope)
    if conditions!='1':
        sql='SELECT eu_positions(h.ref,?,?,?,?) FROM deals h NOT INDEXED WHERE '+conditions
    else:
        sql='SELECT eu_positions(fact,?,?,?,?) FROM packs'
    data=json.loads(db.execute(sql,opts+args).fetchone()[0])
    for i,n,v,vn,p,pn,k,bb,net,_,_ in sorted(data,key=lambda row:frames.POSITIONS[row[0]]):
        yield frames.POSITIONS[i],n,k,net if amount(scope)=='net' else bb,bb,k,v,vn,p,pn

def positions(db,scope):
    sql,args=selection(scope)
    unit=amount(scope)
    rows=[]
    origin='chosen'
    if getattr(db,'v2',False):
        origin='(SELECT position,net,netbb,vpip,pfr FROM chosen LIMIT -1 OFFSET 0)'
    counters=fast_view.positions(db,scope)
    if counters is not None:pass
    elif _can_columns(db,scope):
        counters=_column_positions(db,scope)
    else:
        counters=db.execute(sql+f'''SELECT position,count(*),count({unit}),sum({unit}),sum(netbb),count(netbb),
            sum(vpip),count(vpip),sum(pfr),count(pfr) FROM {origin} GROUP BY position''',args)
    for pos,n,k,net,bb,bk,v,vn,p,pn in counters:
        rows.append(dict(position=pos or '未知',hands=n,known=k,net=net,bb100=ratio(bb,bk),
                         vpip=ratio(v,vn),pfr=ratio(p,pn),vhits=v or 0,vopp=vn,phits=p or 0,popp=pn))
    order=('UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB','ST','BTN/ST')
    return {'rows':sorted(rows,key=lambda row:order.index(row['position']) if row['position'] in order else len(order))}

def fields(scope):
    return f'''s.hid AS id,s.pid,s.site_id,s.ts AS date,p.name AS player,s.position,
       replace(coalesce(s.cards,''),' ','') AS cards,replace(coalesce(s.board,''),' ','') AS board,
       s.{amount(scope)} AS net,s.showdown,{"s.ev" if amount(scope)=="net" else "s.ev/NULLIF(s.bb,0)"} AS ev,s.bb,s.pot,
       (z.hid IS NOT NULL) AS starred,s.stack,s.seat,s.source,p.kind,s.ix AS handIndex'''
JOIN=' FROM chosen s JOIN players p ON p.id=s.pid LEFT JOIN stars z ON z.hid=s.hid '

def listing(scope,body):
    ix=body.get('index')
    sql,args=selection(scope,ix is not None)
    filters=[]
    if ix is not None:
        filters.append('s.ix=?')
        args.append(int(ix)+(scope.get('lo') or 1)-1)
    if body.get('ids') is not None:
        filters.append('s.hid IN (SELECT value FROM json_each(?))')
        args.append(ids(body['ids']))
    if body.get('starred'):filters.append('z.hid IS NOT NULL')
    q=str(body.get('q') or '').strip().upper().replace(' ','')
    if q:
        combo="upper(replace(s.cards,' ',''))"
        if q.startswith('#'):
            if len(q)==1:raise ValueError('请在 # 后输入完整手牌号。')
            filters.append("upper(ltrim(s.site_id,'#'))=?")
            args.append(q[1:])
        elif re.fullmatch(r'[2-9TJQKA][CDHS][2-9TJQKA][CDHS]',q):
            filters.append(combo+' IN (?,?)')
            args.extend([q,q[2:]+q[:2]])
        elif re.fullmatch(r'[2-9TJQKA]{2}[SO]?',q) and (not q.isdigit() or q[0]==q[1]):
            if q[0]==q[1] and len(q)==3:raise ValueError('对子无需添加同花或非同花后缀。')
            filters.append(f'(substr({combo},1,1)||substr({combo},3,1)) IN (?,?)')
            args.extend([q[:2],q[:2][::-1]])
            if len(q)==3:filters.append(f'substr({combo},2,1)'+('=' if q[-1]=='S' else '<>')+f'substr({combo},4,1)')
        else:
            filters.append('instr(upper(s.site_id),?)>0')
            args.append(q)
    where=' WHERE '+' AND '.join(filters) if filters else ''
    desc=' DESC' if body.get('desc',True) else ' ASC'
    field={'date':'s.ts','net':'s.'+amount(scope),'pot':'s.pot'}.get(body.get('sort'),'s.ts')
    order=' ORDER BY '+field+desc+' NULLS LAST,s.ts'+desc+',s.site_id'+desc+',s.hid'+desc+',s.seat'
    return sql,args,JOIN+where,order

def _column_page_ids(db,scope,order,limit):
    # For date and pot, every row of a hand sorts contiguously. Even if just
    # one seat per hand matches, the first 'limit' hands cover the seat page.
    where,args,opts=_column_plan(scope)
    counts=('SELECT coalesce(sum(n),0),count(*) FROM (SELECT eu_summary(h.ref,?,?,?,?,0) n '
            'FROM deals h NOT INDEXED WHERE '+where+' LIMIT -1 OFFSET 0) WHERE n>0')
    total,unique=db.execute(counts,opts+args).fetchone()
    hand_order=order.rsplit(',s.seat',1)[0].replace('s.hid','h.id').replace('s.site_id','h.site_id')
    hand_order=hand_order.replace('s.ts','eu_hand(h.ref,0)').replace('s.pot','eu_hand(h.ref,4)')
    query='SELECT h.id FROM headers h WHERE '+where+' AND eu_summary(h.ref,?,?,?,?,0)>0'+hand_order+' LIMIT ?'
    return total,unique,ids(row[0] for row in db.execute(query,args+opts+[limit]))

def site_candidates(db,key):
    out=[]
    for room,prefix,width in db.execute("SELECT id,upper(ltrim(prefix,'#')),width FROM main.rooms"):
        if not width:
            out.extend(r[0] for r in db.execute("SELECT id FROM main.deals WHERE room=? AND upper(ltrim(site_key,'#'))=?",(room,key)))
            continue
        if key.startswith(prefix):
            suffix=key[len(prefix):]
            if len(suffix)<=18 and suffix.isascii() and suffix.isdigit():
                row=db.execute('SELECT id FROM main.deals WHERE room=? AND site_key=?',(room,int(suffix))).fetchone()
                if row:out.append(row[0])
    return out

def hands(db,scope,body):
    sql,args,joined,order=listing(scope,body)
    sql=with_ev(db,sql)
    q=str(body.get('q') or '').strip().upper().replace(' ','')
    if (q.startswith('#') and len(q)>1 and getattr(db,'speed',False) and
        not scope.get('lo') and not scope.get('hi') and body.get('index') is None):
        # Preserve the literal final check, including leading zeroes, mixed
        # spelling and aliases. Only narrow by the room's unique key first.
        handnos=site_candidates(db,q[1:])
        if handnos is not None:
            joined+=' AND s.hid IN (SELECT value FROM json_each(?))'
            args.append(ids(handnos))
    size=max(1,min(200,int(body.get('size',50))))
    page=max(1,int(body.get('page',1)))
    narrow=fast_view.page(db,scope,body,size,page)
    if narrow is not None:
        total,unique,candidates,ranked=narrow
        if not candidates:return dict(total=total,unique=unique,rows=[],page=page,size=size)
        # Rank before applying the page offset. Only the final candidate
        # hands need name/star joins, labels, cards and sparse EV resolution.
        chosen={k:v for k,v in scope.items() if k not in ('lo','hi','_postings')}
        sql,args=selection(chosen)
        suffix=' FROM chosen s WHERE s.hid IN (SELECT value FROM json_each(?))'
        page_sql=sql+', slice AS (SELECT s.*'+suffix+order+' LIMIT ? OFFSET ?) SELECT '+fields(scope)+JOIN.replace('chosen s','slice s')+order
        rows=[dict(r) for r in db.execute(page_sql,args+[ids(candidates),size,(page-1)*size])]
        if ranked:
            for row in rows:row['handIndex']=candidates[row['id']]
        return dict(total=total,unique=unique,rows=rows,page=page,size=size)
    if getattr(db,'v2',False):
        # The packed writer guarantees a backing player for every seat. Resolve
        # display names and stars only after choosing the requested page.
        source=' FROM chosen s '+('LEFT JOIN stars z ON z.hid=s.hid ' if body.get('starred') else '')+joined[len(JOIN):]
        if (sql,args)==selection({}) and joined==JOIN and body.get('sort','date') in ('date','pot'):
            total,unique=db.execute('SELECT coalesce(sum((mark&32767)/2268+2),0),count(*) FROM deals').fetchone()
            # Every hand has at least two seats. Resolve the ordered prefix of
            # hands first, then apply the exact seat-level ordering and offset.
            hand_order=order.rsplit(',s.seat',1)[0].replace('s.hid','h.id').replace('s.','h.')
            source+=' WHERE s.hid IN (SELECT h.id FROM hands h'+hand_order+' LIMIT ?)'
            args=args+[(page*size+1)//2]
        elif (_can_columns(db,scope) and joined==JOIN and body.get('sort','date') in ('date','pot')
              and page*size<=10000):
            total,unique,candidates=_column_page_ids(db,scope,order,page*size)
            source+=' WHERE s.hid IN (SELECT value FROM json_each(?))'
            args=args+[candidates]
        else:
            total,unique=db.execute(sql+'SELECT count(*),count(DISTINCT s.hid)'+source,args).fetchone()
        page_sql=sql+', slice AS (SELECT s.*'+source+order+' LIMIT ? OFFSET ?) SELECT '+fields(scope)+JOIN.replace('chosen s','slice s')+order
        rows=[dict(r) for r in db.execute(page_sql,args+[size,(page-1)*size])]
    else:
        total,unique=db.execute(sql+'SELECT count(*),count(DISTINCT s.hid)'+joined,args).fetchone()
        rows=[dict(r) for r in db.execute(sql+'SELECT '+fields(scope)+joined+order+' LIMIT ? OFFSET ?',args+[size,(page-1)*size])]
    if getattr(db,'multi',False) and rows:
        rooms=dict(db.execute('SELECT id,currency FROM hands WHERE id IN (SELECT value FROM json_each(?))',
                               (ids({r['id'] for r in rows}),)))
        for r in rows:r['currency']=rooms[r['id']]
    return dict(total=total,unique=unique,rows=rows,page=page,size=size)

def hand(db,scope,body):
    hid=int(body['id'])
    selected,params=selection(scope)
    query='SELECT pid FROM chosen WHERE hid=?'
    params.append(hid)
    if body.get('pid') is not None:
        query+=' AND pid=?'
        params.append(body['pid'])
    member=db.execute(selected+query+' ORDER BY seat LIMIT 1',params).fetchone()
    if member is None:raise ValueError('此手或所选玩家已不在当前范围内。请从当前列表重新打开。')
    h=db.execute('SELECT raw,rake,fees,balanced,table_name FROM hands WHERE id=?',(hid,)).fetchone()
    if not h:raise ValueError('当前库内找不到这手牌。')
    sql,args=selection({})
    sql=with_ev(db,sql)
    people=[dict(r) for r in db.execute(sql+'SELECT '+fields(scope)+JOIN+' WHERE s.hid=? ORDER BY s.seat',[hid])]
    if not people:raise ValueError('缺少座位记录。')
    chosen=next(r for r in people if r['pid']==member[0])
    names={r['seat']:r['player'] for r in people}
    raw=store.unpack(h['raw'])
    import allin
    info={}
    if h['balanced']:
        scale=1 if amount(scope)=='net' else chosen['bb']
        live={p['seat']:(' '.join([p['cards'][:2],p['cards'][2:]]) if p['cards'] else None,
                       p['net']*scale if p['net'] is not None else None) for p in people if p['showdown']}
        face=' '.join(re.findall(store.CARD,chosen['board'] or ''))
        _,why=allin.evaluate(raw,live,face,h['fees'],info,cash_antes=bool(db.multi))
        info['status']=why
        for p in people:p['equity']=info.get('shares',{}).get(p['seat'])
    else:info['status']='settlement'
    from lines import strength
    names_by_seat={int(m[1]):m[2] for m in store.SEAT.finditer(raw)}
    for player in people:
        name=names_by_seat.get(player['seat'])
        if name:
            cards=re.findall(r'^Dealt to '+re.escape(name)+r' \[('+store.CARD+' '+store.CARD+r')\]',raw,re.M)
            if len(set(cards))==1:player['dealt']=cards[0]
        board=re.findall(store.CARD,player['board'] or '')
        hand=re.findall(store.CARD,player['cards'] or '')
        if len(hand)==2 and len(board)==5 and len(set(board+hand))==7:
            player['made']=strength(hand,board)[0]
    if getattr(db,'multi',False) and '*** SECOND ' in raw:
        boards=re.findall(r'^(?:FIRST|SECOND|THIRD) Board \[([^\]]+)\]$',raw.partition('*** SUMMARY ***')[2],re.M)
        if len(boards)>=2:
            chosen['boards']=[face.replace(' ','') for face in boards]
            for player in people:
                hole=re.findall(store.CARD,player['cards'] or '')
                player['madeByBoard']=[strength(hole,face.split())[0] if len(hole)==2 else None for face in boards]
    moves=store.actions(raw)
    pot=sum(store.money(v) for v in store.DROP.findall(raw.partition('*** SUMMARY ***')[0]))
    for x in moves:
        x['name']=names.get(x['seat'],'未知')
        x['potBefore']=pot/100
        x['potPct']=x['amount']*10000/pot if pot and x['action']=='bet' else None
        pot+=round(x['amount']*100)*(-1 if x['action']=='return' else 1)
    import chart_fees
    share=chart_fees.fee_share(raw,{chosen['seat']})
    if getattr(db,'multi',False):
        currency,zone,straddle,original,repairs=db.execute(
            'SELECT currency,zone,straddle,original,repairs FROM hands WHERE id=?',(hid,)).fetchone()
        base,extra,paid=db.execute('SELECT rake_share,extra_share,paid FROM hand_facts WHERE hid=? AND seat=?',
                                   (hid,chosen['seat'])).fetchone()
        share=dict(base=base*100,extra=extra*100,fraction=paid/chosen['pot'],mismatch=False)
        chosen.update(currency=currency,zone=zone,straddle=straddle,original=store.unpack(original),repairs=repairs,
            extra=sum(store.money(v) for k,v in store.FEE.findall(raw.partition('*** SUMMARY ***')[2]) if k=='Jackpot')/100)
    return dict(chosen,raw=raw,feeShare=share,actions=moves,participants=people,rake=h['rake'],fees=h['fees'],balanced=h['balanced'],table=h['table_name'],allin=info)

def with_ev(db,sql):
    if getattr(db,'multi',False):return sql
    # v1 databases contain regular seat rows. Keep them read-only, too.
    if getattr(db,'v2',False):return sql
    if not getattr(db,'ev_bound',False):
        import allin,weakref
        from functools import lru_cache
        conn=weakref.ref(db) if isinstance(db,store.Connection) else lambda:db
        @lru_cache(maxsize=32)
        def values(hid):
            c=conn()
            r=c.execute('SELECT raw,board,fees FROM main.hands WHERE id=?',(hid,)).fetchone()
            if not r or not r[0]:return {}
            text=store.unpack(r[0])
            if 'and is all-in' not in text:return {}
            players={s:(cards,x) for s,cards,x in c.execute('SELECT seat,cards,net FROM main.seats WHERE hid=? AND showdown=1',(hid,))}
            return allin.evaluate(text,players,r[1],r[2])[0]
        def value(hid,seat,net,sd):
            if not sd or net is None:return net
            x=values(hid).get(seat,net)
            return x if math.isfinite(x) else None
        db.create_function('eu_legacy_ev',4,value)
        if isinstance(db,store.Connection):db.ev_bound=True
    return sql.replace('SELECT s.*,h.ts','SELECT s.hid,s.pid,s.seat,s.position,s.cards,s.net,s.showdown,coalesce(s.ev,eu_legacy_ev(s.hid,s.seat,s.net,s.showdown)) AS ev,s.vpip,s.pfr,s.stack,h.ts',1)

def export_csv(db,scope,body=None):
    sql,args,joined,order=listing(scope,body or {})
    sql=with_ev(db,sql)
    out=io.StringIO(newline='')
    writer=csv.writer(out)
    columns=['来源','牌号','时间','座位','玩家','位置','底牌','牌面','净额 ('+scope.get('unit','BB')+')','摊牌','大盲 (原币)' if getattr(db,'multi',False) else '大盲 USD','底池 (原币)' if getattr(db,'multi',False) else '底池 USD','收藏','All-in EV ('+scope.get('unit','BB')+')']
    if body and body.get('english'):
        from messages import message
        columns=[message(c) for c in columns]
    if getattr(db,'mtt',False):
        columns[10:12]=['Big blind (chips)','Pot (chips)'] if body and body.get('english') else ['大盲（筹码）','底池（筹码）']
        columns.extend(['Tournament ID','Tournament','Level','Small blind','Ante','Net chips','Chip EV'] if body and body.get('english')
                       else ['赛事编号','赛事名称','盲注级别','小盲','前注','净筹码','筹码 EV'])
    writer.writerow(columns)
    def safe(v):
        return "'"+v if isinstance(v,str) and v.lstrip().startswith(('=','@','+','-')) else v
    keys=('source','site_id','date','seat','player','position','cards','board','net','showdown','bb','pot','starred','ev')
    extra=''
    if getattr(db,'mtt',False):
        extra=',m.tournament,m.title,m.level,m.sb,m.ante,s.net AS chipNet,s.ev AS chipEV'
        joined=joined.replace(' FROM chosen s ',' FROM chosen s JOIN mtt_hands m ON m.hid=s.hid ')
        keys+=('tournament','title','level','sb','ante','chipNet','chipEV')
    for row in db.execute(sql+'SELECT '+fields(scope)+extra+joined+order,args):
        writer.writerow([safe(row[k]) for k in keys])
    return out.getvalue()
