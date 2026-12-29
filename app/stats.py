"""Immutable player groups and scoped local directory. No fuzzy identity linking."""
from datetime import date,datetime
import json,math,operator,uuid

SCHEMA="""
    CREATE TABLE IF NOT EXISTS saved_groups(
        id TEXT PRIMARY KEY, family TEXT NOT NULL, version INTEGER NOT NULL,
        payload TEXT NOT NULL, archived INTEGER DEFAULT 0, UNIQUE(family,version));
    CREATE INDEX IF NOT EXISTS groups_active ON saved_groups(archived);
    """

def init(db):
    db.executescript(SCHEMA)

def hook(db,group):
    return group

def unhook(db,group):
    return group

def groups(db):
    return [hook(db,json.loads(r[0])) for r in db.execute('SELECT payload FROM saved_groups WHERE archived=0 ORDER BY rowid DESC')]

def _group(db,key):
    row=db.execute('SELECT payload FROM saved_groups WHERE id=? AND archived=0',(key,)).fetchone()
    if not row:raise ValueError('玩家组不存在或已归档')
    return hook(db,json.loads(row[0]))

def delete_group(db,body):
    with db:
        key=body['id']
        _group(db,key)
        db.execute('UPDATE saved_groups SET archived=1 WHERE id=?',(key,))
    return dict(id=key,archived=True)

def _ids(seq):
    if not isinstance(seq,list) or any(not isinstance(v,str) or not v for v in seq):
        raise ValueError('成员需为有效身份编号列表')
    return set(seq)

def _eligibility(mode,source):
    if mode not in ('label','verified'):raise ValueError('身份范围无效')
    clauses=["p.kind='account'" if mode=='verified' else "p.kind IN ('account','label')"]
    params=[]
    if source:
        clauses.append('p.source=?')
        params.append(source)
    return clauses,params

def resolve(db,selection,mode='label',source=''):
    clauses,params=_eligibility(mode,source)
    if selection is None or selection=='':
        if mode=='label' and not source:return None
        if mode=='label':clauses[0]='1'
        wanted=None
    elif isinstance(selection,dict) and set(selection)=={'ids'}:
        wanted=_ids(selection['ids'])
    elif isinstance(selection,str) or (isinstance(selection,dict) and set(selection)=={'group'}):
        saved=_group(db,selection if isinstance(selection,str) else selection['group'])
        wanted=set(saved['ids'])
    else:raise ValueError('必须指定玩家名单或已保存的版本')
    if wanted is not None:
        if not wanted:return set()
        clauses.append('p.id IN (SELECT value FROM json_each(?))')
        params.append(json.dumps(sorted(wanted)))
    result={r[0] for r in db.execute('SELECT p.id FROM players p WHERE '+' AND '.join(clauses),params)}
    if wanted is not None and result!=wanted:raise ValueError('名单含失效、匿名或超出来源及身份模式的成员，请重新选择')
    return result

FIELDS={'hands','vpip','pfr','gap','known','coverage','net','bb100'}
def _dates(body):
    start=body.get('start') or ''
    end=body.get('end') or ''
    for v in (start,end):
        if v and date.fromisoformat(v).isoformat()!=v:raise ValueError('日期格式应为 YYYY-MM-DD')
    if start and end and start>end:raise ValueError('开始日期晚于结束日期')
    return start,end

def _list(db,body,reader=None):
    mode=body.get('mode','label')
    source=body.get('source') or ''
    conditions,params=_eligibility(mode,source)
    start,end=_dates(body)
    if start:conditions.append('h.ts>=?');params.append(start)
    if end:conditions.append('h.ts<=?');params.append(end+' 23:59:59')
    if body.get('group'):conditions.append('p.id IN (SELECT value FROM json_each(?))');params.append(json.dumps(_group(db,body['group'])['ids']))
    if body.get('ids') is not None:
        conditions.append('p.id IN (SELECT value FROM json_each(?))')
        params.append(json.dumps(sorted(_ids(body['ids']))))
    q=(body.get('q') or '').strip().casefold()
    aliases=set()
    if q and db.execute("SELECT 1 FROM sqlite_master WHERE name='alias_links'").fetchone():
        aliases={r[0] for r in db.execute("SELECT a.alias,p.name FROM main.alias_links a JOIN main.players p ON p.id=a.pid") if q in r[1].casefold()}
    # Scan contiguous seat rows once. Joining names only after aggregation avoids
    # a random lookup in the compressed histories for each player-hand.
    predicates=[];date_args=[];directory=[];directory_args=[]
    pairs=iter(params)
    for clause in conditions:
        is_date=clause.startswith('h.ts')
        (predicates if is_date else directory).append(clause)
        if '?' in clause:(date_args if is_date else directory_args).append(next(pairs))
    sql="""WITH agg AS (
        SELECT s.pid,COUNT(*) hands,COALESCE(SUM(s.vpip),0) vhits,COUNT(s.vpip) vopp,
           COALESCE(SUM(s.pfr),0) phits,COUNT(s.pfr) popp,COUNT(s.net) known,
           SUM(s.net/h.bb) net,MIN(h.ts) first,MAX(h.ts) last
        FROM seats s NOT INDEXED CROSS JOIN hands h ON h.id=s.hid
        WHERE """+(' AND '.join(predicates) or '1')+""" GROUP BY s.pid)
        SELECT p.id,p.name,p.source,p.kind,a.hands,a.vhits,a.vopp,a.phits,a.popp,a.known,a.net,a.first,a.last
        FROM agg a JOIN players p ON p.id=a.pid WHERE """+' AND '.join(directory)
    params=date_args+directory_args
    if getattr(db,'mtt',False) and body.get('scope'):
        import identity_bridge,results
        scope=identity_bridge.scope_for(db,body['scope'])
        selection,bindings=results.selection(scope)
        sql=selection+', '+sql.removeprefix('WITH ').replace('FROM seats s NOT INDEXED','FROM chosen s')
        params=bindings+params
    if getattr(db,'v2',False) and not getattr(db,'aliases_active',False):
        # A co-routine evaluates the columns while the frame is hot. Grouping
        # pointers by player first would randomly re-inflate thousands of frames.
        when=' AND '.join(predicates).replace('h.ts','eu_hand(d.ref,0)') or '1'
        sql="""WITH vals AS (
            SELECT eu_seat(d.ref,o.i,0) pn,eu_seat(d.ref,o.i,7) vpip,
                   eu_seat(d.ref,o.i,8) pfr,eu_seat(d.ref,o.i,4)/eu_hand(d.ref,1) net,
                   eu_hand(d.ref,0) ts
            FROM deals d CROSS JOIN ordinals o
            WHERE o.i < ((d.mark & 32767)/2268+2) AND """+when+""" LIMIT -1 OFFSET 0),
            agg AS (SELECT pn,count(*) hands,coalesce(sum(vpip),0) vhits,count(vpip) vopp,
              coalesce(sum(pfr),0) phits,count(pfr) popp,count(net) known,
              sum(net) net,min(ts) first,max(ts) last FROM vals GROUP BY pn)
            SELECT p.id,p.name,p.source,p.kind,a.hands,a.vhits,a.vopp,a.phits,a.popp,a.known,a.net,a.first,a.last
            FROM agg a JOIN main.players p ON p.pn=a.pn WHERE """+' AND '.join(directory)+' ORDER BY p.id'
        if getattr(db,'native_rows',False):
            maxpn=db.execute('SELECT coalesce(max(pn),0) FROM main.players').fetchone()[0]
            if 0<maxpn<524288:
                statement=('SELECT eu_players(d.ref,?) FROM deals d NOT INDEXED WHERE '+when
                           if predicates else 'SELECT eu_players(fact,?) FROM packs')
                sql="""SELECT p.id,p.name,p.source,p.kind,
                    json_extract(j.value,'$[1]') hands,json_extract(j.value,'$[2]') vhits,
                    json_extract(j.value,'$[3]') vopp,json_extract(j.value,'$[4]') phits,
                    json_extract(j.value,'$[5]') popp,json_extract(j.value,'$[6]') known,
                    json_extract(j.value,'$[7]') net,json_extract(j.value,'$[9]') first,
                    json_extract(j.value,'$[10]') last
                    FROM json_each(("""+statement+""")) j CROSS JOIN main.players p
                    ON p.pn=json_extract(j.value,'$[0]') WHERE """+' AND '.join(directory)+' ORDER BY p.id'
                params=[maxpn+1]+params
    import fast_view
    stream=fast_view.profiles(db,directory,directory_args,q,start,end)
    if stream is None:stream=reader(sql,params) if reader else db.execute(sql,params)
    for item in stream:
        r=dict(item)
        if q and q not in r['name'].casefold() and q not in r['id'] and r['id'] not in aliases:continue
        v,p=r['vopp'],r['popp']
        r.update(vpip=100*r['vhits']/v if v else None,pfr=100*r['phits']/p if p else None,
            gap=100*(r['vhits']*p-r['phits']*v)/(v*p) if p and v else None,
            coverage=100*r['known']/r['hands'],bb100=r['net']*100/r['known'] if r['known'] else None)
        r.update(status='matched',reason='')
        yield r
def player_names(db,body):
    """Fast identity lookup for multi-select. Do not inflate history frames."""
    ids=body.get('ids')
    if ids is not None:
        if not isinstance(ids,list) or len(ids)>1000:raise ValueError('每次最多查询 1000 个姓名')
        ids=sorted(_ids(ids))
        rows=db.execute("SELECT id,name,source,kind FROM players WHERE id IN (SELECT value FROM json_each(?))",
                        (json.dumps(ids),)).fetchall()
        return dict(total=len(rows),rows=[dict(r) for r in rows])
    q=body.get('q','')
    if not isinstance(q,str):raise ValueError('请输入玩家名称或标识')
    q=q.strip().casefold()
    where,args=_eligibility(body.get('mode','label'),body.get('source') or '')
    sql="SELECT p.id,p.name,p.source,p.kind FROM players p WHERE "+' AND '.join(where)
    old=set()
    if getattr(db,'aliases_active',False) or db.execute('SELECT 1 FROM alias_links LIMIT 1').fetchone():
        old={alias for alias,name in db.execute("SELECT a.alias,p.name FROM alias_links a JOIN main.players p ON a.pid=p.id")
             if q in name.casefold()}
    size=max(1,min(100,int(body.get('size',30))))
    count=0;first=[];prefix=[];rest=[]
    for row in db.execute(sql,args):
        name=row['name'].casefold();pid=row['id']
        if name==q or pid.casefold()==q:dest=first
        elif name.startswith(q):dest=prefix
        elif q in name or q in pid.casefold() or pid in old:dest=rest
        else:continue
        count+=1
        if len(dest)<size:dest.append(dict(row))
    return dict(total=count,rows=(first+prefix+rest)[:size])

def players(db,body,reader=None):
    order=body.get('sort','hands')
    if order not in FIELDS|{'name','last','first','vopp','popp'}:raise ValueError('排序列无效')
    bucket=body.get('bucket') or 'all'
    counts=dict(matched=0,failed=0,insufficient=0,unknown=0,all=0,player_hands=0,all_player_hands=0)
    if bucket not in ('all','matched','failed','unknown','insufficient'):raise ValueError('名单类别无效')
    import fast_view
    page=fast_view.player_page(db,body,order,bucket)
    if page is not None:return page
    rows=[];matched=set()
    for r in _list(db,body,reader):
        status=r['status']
        counts[status]+=1
        counts['all']+=1
        counts['all_player_hands']+=r['hands']
        if status=='matched':
            counts['player_hands']+=r['hands']
            matched.add(r['id'])
        if bucket in ('all',status):rows.append(r)
    desc=bool(body.get('desc',True))
    rows.sort(key=lambda r:(r[order] is not None if desc else r[order] is None,r[order]),reverse=desc)
    size=max(1,min(1000,int(body.get('size',50))))
    offset=(max(1,int(body.get('page',1)))-1)*size
    result=dict(counts=counts,total=len(rows),rows=rows[offset:offset+size])
    return result

def save_group(db,body):
    mode=body.get('mode','label')
    source=body.get('source','')
    name=(body.get('name') or '').strip()
    members=resolve(db,{'ids':body.get('ids',[])},mode,source)
    if not members or not 1<=len(name)<=80:raise ValueError('请指定组名并勾选至少一人。')
    key=uuid.uuid4().hex
    group=dict(id=key,name=name,count=len(members),kind='fixed',version=1,family=key,
               previous=None,created=datetime.now().isoformat(timespec='seconds'),ids=sorted(members),
               mode=mode,source=source,include=[],exclude=[])
    with db:
        db.execute('INSERT INTO saved_groups(id,family,version,payload) VALUES(?,?,?,?)',
                   (key,key,1,json.dumps(unhook(db,dict(group)),ensure_ascii=False)))
    return group
