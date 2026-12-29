"""Post-commit work. All files here are replaceable views of committed hands."""
import json,os,shutil,time,uuid,threading,ctypes,sqlite3
from pathlib import Path
import fast_view as fv,identity_bridge,scratch_guard

def count(db):
    if getattr(db,'multi',False):return db.execute('SELECT count(*) FROM main.hands WHERE active=1').fetchone()[0]
    if getattr(db,'scans',False):
        return db.execute("SELECT coalesce(sum(added),0) FROM main.batches WHERE status='done'").fetchone()[0]
    return db.execute('SELECT count(*) FROM hands').fetchone()[0]

def cached_files(folder,key):
    if not folder.is_dir() or folder.absolute()!=folder.resolve():return
    for p in folder.glob(key+'.*'):
        if not p.is_file() or p.is_symlink():continue
        parts=p.name.split('.')
        if parts[0]!=key:continue
        if len(parts)>2:
            if parts[1] in ('meta','chart','chart-usd','shares-v1','shares-v2') and parts[2:]==['summary','json']:yield p
            if len(parts)==3 and len(parts[1])==24 and parts[2] in ('fee1','share1','share2'):yield p
            if parts[1].isdecimal() and parts[2:] in (['eq4'],['eq4','json'],['eq4','qf']):yield p

def summary_path(folder,key,tag):
    if tag not in ('chart','chart-usd','meta','shares-v1','shares-v2'):raise ValueError('无效的概览类型。')
    return folder/(key+'.'+tag+'.summary.json')
def _summary_entry(p):
    try:
        if p.parent.absolute()!=p.parent.resolve() or p.is_symlink() or not p.is_file() or p.stat().st_size>16<<20:return
        val=json.loads(p.read_bytes())
        if isinstance(val.get('gen'),str) and isinstance(val.get('value'),dict):return val
    except (ValueError,AttributeError,OSError,TypeError):pass

def summary_read(folder,key,tag,gen):
    entry=_summary_entry(summary_path(folder,key,tag))
    if entry and entry['gen']==gen:return entry['value']

def _summary_complete(folder,key,tag,gen,field):
    # Alias and group revisions invalidate display values, but do not mean the
    # index build was interrupted. Only summary_read may supply query data.
    paths=[summary_path(folder,key,tag)]
    for path in paths:
        entry=_summary_entry(path)
        if (entry and entry['gen'].rsplit('-',2)[0]==gen.rsplit('-',2)[0]
                and field in entry['value']):return True
    return False

def summary_write(folder,key,tag,gen,value):
    path=summary_path(folder,key,tag)
    if folder.absolute()!=folder.resolve() or path.is_symlink():raise ValueError('缓存目录异常。')
    folder.mkdir(exist_ok=True,parents=True)
    part=folder/('summary-'+uuid.uuid4().hex+'.part')
    lease=None
    try:
        with part.open('x',encoding='utf8') as w:
            lease=scratch_guard.start(part)
            json.dump(dict(gen=gen,value=value),w,ensure_ascii=False,separators=(',',':'),allow_nan=False)
            w.flush();os.fsync(w.fileno())
        os.replace(part,path)
    finally:
        try:
            if part.is_file() and not part.is_symlink():part.unlink()
        finally:scratch_guard.finish(lease)
def forget(folder,key):
    fv.discard(folder,key)
    for p in cached_files(folder,key):
        try:p.unlink()
        except OSError:pass

def repair_plan(db,folder,key,gen,quick):
    """Inspect the committed library, including work interrupted after the last batch."""
    if not quick['total'] or fv.view(db) is None:return 'stats'
    if any(not (fv.header(folder,key,spec) or {}).get('lineEvents') for spec in fv.stamp(db)):
        return 'stats'
    for tag,field in (('shares-v2','base'),('chart','points'),('chart-usd','points')):
        if not _summary_complete(folder,key,tag,gen,field):return 'stats'
    return None if quick['ready'] else 'quick'

def prepare(db,folder,key,new_ids,halt,notify,snapshot):
    import chart_fees
    start=time.monotonic()
    notify(dict(message='正在生成手牌索引…'))
    fv.build(db,halt.is_set,notify=notify,warm_ids=new_ids,upgrade_lines=not new_ids)
    import quick_index
    index=quick_index.build(db,halt.is_set,notify)
    notify(dict(quickBytes=index['bytes'],workers=0,read=0,total=0,stage='overview'))
    if halt.is_set():raise InterruptedError()
    identity_bridge.bind_views(db)
    scope=identity_bridge.scope_for(db,{})
    gen=snapshot(key,db)['generation']
    notify(dict(message='正在计算盈利曲线和全下权益…'))
    pair=fv.overview(db,scope,1750,both=True)
    if not pair:raise ValueError('快速索引不可用')
    for tag,data in zip(('chart','chart-usd'),pair):summary_write(folder,key,tag,gen,data)
    if halt.is_set():raise InterruptedError()
    notify(dict(message='正在按玩家净出资分摊抽水…'))
    summary_write(folder,key,'shares-v2',gen,chart_fees.calculate(db,scope))
    return dict(seconds=round(time.monotonic()-start,2),quickBytes=index['bytes'])
