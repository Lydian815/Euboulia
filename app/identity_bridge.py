"""Read-time, reversible local name links. Never rewrite hands or player labels."""
from datetime import date,timedelta
import json,uuid
import store,stats,scope_filters
SCHEMA="""
CREATE TABLE IF NOT EXISTS sand_meta(key TEXT PRIMARY KEY,value TEXT);
INSERT OR IGNORE INTO sand_meta(key,value) VALUES('identity',lower(hex(randomblob(12))));
CREATE TABLE IF NOT EXISTS stars(hid INTEGER PRIMARY KEY REFERENCES hands(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS bookmarks(id TEXT PRIMARY KEY,name TEXT NOT NULL,created TEXT,value TEXT);
CREATE TABLE IF NOT EXISTS alias_events(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT,event TEXT,created TEXT,payload TEXT);
CREATE TABLE IF NOT EXISTS alias_links(pid TEXT PRIMARY KEY REFERENCES players(id),alias TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS byalias ON alias_links(alias);
CREATE TRIGGER IF NOT EXISTS alias_seat_integrity BEFORE INSERT ON seats
 WHEN EXISTS (SELECT 1 FROM alias_links a WHERE a.pid=NEW.pid)
 AND EXISTS (SELECT 1 FROM seats s JOIN alias_links b ON s.pid=b.pid
             JOIN alias_links a ON a.pid=NEW.pid AND b.alias=a.alias WHERE s.hid=NEW.hid)
 BEGIN SELECT RAISE(ABORT,'same-hand-alias-conflict'); END;
"""
def aliases(db,history=False):
    sql='SELECT payload,event,created FROM alias_events '
    if not history:sql+="WHERE event='save' AND id IN (SELECT alias FROM alias_links) "
    return [dict(json.loads(r['payload']),event=r['event'],eventTime=r['created']) for r in db.execute(sql+'ORDER BY seq DESC')]

def _map_group(db,g,reverse):
    rows=db.execute('SELECT pid,alias FROM alias_links').fetchall()
    if not rows:return g
    mapping={}
    for r in rows:
        k,v=(r['alias'],r['pid']) if reverse else (r['pid'],r['alias'])
        mapping.setdefault(k,set()).add(v)
    out=dict(g)
    for field in ('ids','include','exclude'):
        orig=g.get(field,[])
        out[field]=sorted({p for k in orig for p in mapping.get(k,[k])})
        if not reverse and set(orig)!=set(out[field]):out['linkedNames']=True
    out['count']=len(out['ids'])
    return out
stats.hook=lambda db,g:_map_group(db,g,False)
stats.unhook=lambda db,g:_map_group(db,g,True)

def bind_views(db):
    if getattr(db,'multi',False):
        import multi_store
        multi_store.bind(db)
    if not db.execute('SELECT 1 FROM alias_links LIMIT 1').fetchone():return
    if getattr(db,'multi',False):db.execute('DROP VIEW temp.seats')
    if getattr(db,'v2',False):db.aliases_active=True
    db.execute("""CREATE TEMP VIEW seats AS SELECT s.hid,coalesce(a.alias,s.pid) AS pid,
        s.seat,s.position,s.cards,s.net,s.showdown,s.ev,s.vpip,s.pfr,s.stack
        FROM main.seats s LEFT JOIN main.alias_links a ON a.pid=s.pid"""+(" WHERE s.hid IN (SELECT id FROM hands)" if getattr(db,'multi',False) else ""))
    # Materialize just the compact name directory. The explicit primary key prevents
    # a planner reorder from doing a full label scan per seat when aliases are active.
    db.execute("CREATE TEMP TABLE players(id TEXT PRIMARY KEY,name TEXT,source TEXT,kind TEXT) WITHOUT ROWID")
    db.execute("""INSERT INTO temp.players(id,name,source,kind)
        SELECT p.id,p.name,p.source,p.kind FROM main.players p WHERE NOT EXISTS(SELECT 1 FROM main.alias_links a WHERE a.pid=p.id)
        UNION ALL SELECT e.id,json_extract(e.payload,'$.name'),json_extract(e.payload,'$.source'),'label'
        FROM main.alias_events e WHERE e.event='save' AND e.id IN(SELECT alias FROM main.alias_links)""")

def save_link(db,body):
    name=title(body.get('name'))
    ids=body.get('ids')
    if not isinstance(ids,list) or not all(isinstance(x,str) and x for x in ids) or not 2<=len(set(ids))<=64:
        raise ValueError('请选择 2 至 64 个不同的来源内显示名。')
    original=set(ids)
    data=json.dumps(sorted(original))
    with db:
        db.execute('BEGIN IMMEDIATE')
        members=[dict(r) for r in db.execute("""SELECT p.id,p.name,p.source,p.kind,min(h.ts) AS first,max(h.ts) AS last
            FROM main.players p JOIN main.seats s ON s.pid=p.id JOIN hands h ON h.id=s.hid
            WHERE p.id IN(SELECT value FROM json_each(?)) AND p.id NOT IN(SELECT pid FROM alias_links) GROUP BY p.id""",(data,))]
        if len(members)!=len(original) or len({m['source'] for m in members})!=1 or any(m['kind']!='label' for m in members):
            raise ValueError('只能关联合并同一来源的未关联显示名。明确账号、占位名及已有合并记录不允许再次合并。')
        if db.execute('SELECT hid FROM main.seats WHERE pid IN (SELECT value FROM json_each(?)) GROUP BY hid HAVING count(*)>1 LIMIT 1',(data,)).fetchone():
            raise ValueError('这些名字曾在同一手占据不同座位，禁止关联。')
        key='link-'+uuid.uuid4().hex
        info=dict(id=key,name=name,created=store.now(),members=members,source=members[0]['source'])
        db.execute("INSERT INTO alias_events(id,event,created,payload) VALUES (?,'save',?,?)",(key,info['created'],json.dumps(info,ensure_ascii=False)))
        db.executemany('INSERT INTO alias_links(pid,alias) VALUES(?,?)',[(k,key) for k in original])
def remove_link(db,body):
    key=body['id']
    with db:
        if not db.execute('DELETE FROM alias_links WHERE alias=?',(key,)).rowcount:raise ValueError('未找到关联，可能已经撤销。')
        db.execute("""INSERT INTO alias_events(id,event,created,payload)
            SELECT id,'remove',?,payload FROM alias_events WHERE id=? AND event='save'""",(store.now(),key))
def title(v):
    if not isinstance(v,str) or not v.strip() or len(v.strip())>100:raise ValueError('名称需为 1–100 个字符。')
    return v.strip()
def scope_for(db,raw,roles=None):
    if not isinstance(raw,dict):raise ValueError('筛选范围格式无效。')
    fields={'generation','subject','opponent','relation','start','end','positions','showdown','lo','hi','unit','mode','source'}
    if getattr(db,'mtt',False):
        fields.update(('tournament','level','mttSB','mttAnte'))
        for key in ('mttSB','mttAnte'):
            v=raw.get(key)
            if v is not None and (type(v)!=int or not 0<=v<10**12):
                raise ValueError('Check tournament ID and level.')
        event=raw.get('tournament','')
        level=raw.get('level')
        if type(event)!=str or (event and (len(event)>30 or not event.isascii() or not event.isdigit())) or (
                level is not None and (type(level)!=int or not 1<=level<=99999)):
            raise ValueError('Check tournament ID and level.')
        if raw.get('currency') or raw.get('straddle') is not None or raw.get('unit','BB')!='BB':
            raise ValueError('GG MTT · BB only')
    if set(raw)-fields-scope_filters.FIELDS:raise ValueError('存在未支持的范围字段，已拒绝执行。')
    s=dict(raw)
    scope_filters.validate(s)
    if getattr(db,'multi',False):
        if s.get('unit','BB')!='BB':raise ValueError('WPK / PokerStars · BB only')
        s['_multi']=True
    elif s.get('currency') or s.get('straddle') is not None:
        raise ValueError('Currency and straddle amounts require a WPK / PokerStars library.')
    if getattr(db,'v2',False):
        s['_packed']=True
        s['_postings']=True
    scope_filters.register(db,s)
    start,end=s.get('start'),s.get('end')
    try:
        s['fromTs']=date.fromisoformat(start).isoformat() if start else ''
        s['toTs']=(date.fromisoformat(end)+timedelta(days=1)).isoformat() if end else ''
    except (TypeError,ValueError,OverflowError):raise ValueError('日期格式应为 YYYY-MM-DD。')
    if s['toTs'] and s['toTs']<=s['fromTs']:raise ValueError('结束日期不得早于开始日期。')
    mode=s.get('mode','label')
    source=s.get('source','') or ''
    if source and not db.execute('SELECT 1 FROM main.players WHERE source=? LIMIT 1',(source,)).fetchone():
        raise ValueError('当前库没有此来源。')
    if s.get('unit','BB') not in ['BB','USD'] or s.get('relation','table') not in (['table','vpip','direct'] if roles is not None else ['table','vpip']):raise ValueError('未知的计价或交手模式。')
    if s.get('showdown') is not None and type(s['showdown'])!=bool:raise ValueError('摊牌条件无效。')
    for key in ('lo','hi'):
        if s.get(key) is not None and (type(s[key])!=int or s[key]<1):raise ValueError('无效的曲线区间。')
    if s.get('lo') and s.get('hi') and s['lo']>s['hi']:raise ValueError('曲线区间顺序错误。')
    if not isinstance(s.get('positions',[]),list) or not set(s.get('positions',[]))<={'UTG','UTG+1','UTG+2','LJ','HJ','CO','BTN','SB','BB','ST','BTN/ST','未知'}:raise ValueError('座位范围无效。')
    def member(v):
        if isinstance(v,dict) and set(v) not in ({'ids'},{'group'}):raise ValueError('身份条件只接受固定名单或一个组版本。')
        # Cash room is a hand-level filter. A mixed-room roster remains
        # valid when drilling down to a single room, including its rivals.
        return stats.resolve(db,v,mode,'' if s.get('_multi') else source)
    if s.get('subject')=={'hero':True}:
        if mode!='label':raise ValueError('牌谱 Hero 需要使用显示名口径。')
        s['heroOnly']=True
        s['subjectIds']=None
    elif (s.get('subject') in (None,'') and source and mode=='label' and getattr(db,'speed',False)
          and not getattr(db,'aliases_active',False)):
        # The packed writer binds every seat to the source of its hand.
        # All projections still constrain the hand/room or source batch.
        s['subjectIds']=None
    else:s['subjectIds']=member(s.get('subject'))
    s['opponentIds']=member(s.get('opponent')) if s.get('opponent') else None
    if roles and (not isinstance(roles,dict) or set(roles)-{'opener','caller'}):raise ValueError('角色只接受开池者和跟注者。')
    s['roleIds']={k:member(v) if v else None for k,v in (roles or {}).items()}
    return s
