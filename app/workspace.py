"""Local workspace coordinator. Reads see one published SQLite snapshot per request."""
from contextlib import closing
from collections import OrderedDict
from pathlib import Path
import json,os,re,shutil,sqlite3,threading,time,uuid
import identity_bridge as identity
import results,stats,store,archive_tree
import maintenance,fast_view,scratch_guard
from release_info import VERSION
FORMATS={'workspace':1,'sqlite':1,'query':1,'metrics':1}
_required={
    'hands':'id site_id ts bb board raw source table_name pot rake batch_id body_hash fees balanced',
    'seats':'hid pid seat position cards net showdown ev vpip pfr stack',
    'players':'id name source kind',
    'batches':'id filename started finished status seen added duplicates errors conflicts unbalanced message',
    'saved_groups':'id family version payload archived','stars':'hid','bookmarks':'id name created value',
    'alias_events':'seq id event created payload','alias_links':'pid alias','sand_meta':'key value'}
def check_existing(path):
    """Recognize the earlier unversioned workspace before any DDL or journal change."""
    with closing(store.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        version=db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0,1,2,3):raise ValueError('牌库结构版本不匹配，请用原版本打开。')
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required=_required
        if version in (2,3):
            import packed_store
            views={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='view'")}
            if not {'hands','seats','headers'}<=views:raise ValueError('压缩库缺少读取视图。')
            if 'ordinals' not in tables or [r[0] for r in db.execute('SELECT i FROM ordinals ORDER BY i')]!=list(range(9)):
                raise ValueError('压缩库座位目录损坏。')
            tables.update(('hands','seats'))
            required={**_required,**packed_store.REQUIRED}
            if version==3:
                if not db.speed:raise ValueError('高速牌库缺少必要字段或去重索引，请从备份恢复。')
                required.update(scans='pack base ids marks',textual_sources='source')
            required['hands']+=' layout'
        for name,fields in required.items():
            if name not in tables and version==0 and name not in ('hands','seats','players','batches'):continue
            if name not in tables or not set(fields.split())<={r[1] for r in db.execute('PRAGMA table_info('+name+')')}:
                raise ValueError('本地数据库结构无法识别。请保留原文件并检查备份。')
def pack(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':'))

def local_path(v,folder=False):
    if not isinstance(v,str) or not v or v.startswith(('\\\\','//')) or '\0' in v:
        raise ValueError('请指定本机绝对路径。')
    p=Path(v)
    if not p.is_absolute() or p.drive.startswith('\\\\'):raise ValueError('请使用本机绝对路径。')
    p=p.resolve()
    if folder:
        if not p.is_dir():raise ValueError('目录不存在或无法访问。')
    elif p.is_dir():return p
    elif not p.is_file() or p.suffix.lower() not in ('.txt','.zip','.csv'):
        raise ValueError('请选择本机已有的 TXT、ZIP 或 CSV 文件。')
    return p

def pick(kind):
    # One native dialog per private process avoids Tk objects bound to a server thread.
    import subprocess,sys
    if kind not in ('file','folder'):raise ValueError('未知的选择类型。')
    result=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('picker.py')),kind],
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if result.returncode:raise ValueError('本机没有系统选择器组件，请直接粘贴文件或目录路径。')
    return {'path':result.stdout.decode('utf8').strip()}

def revision(db,key):
    r=db.execute("""SELECT coalesce((SELECT max(id) FROM batches WHERE status='done' AND added>0),0),
        coalesce((SELECT max(seq) FROM alias_events),0),
        (SELECT value FROM sand_meta WHERE key='identity'),
        (SELECT count(*) FROM saved_groups WHERE archived=1)""").fetchone()
    version=f'{key}-{r[2]}-{r[0]}-{r[1]}-{r[3]}'
    if db.multi:
        version+='-c'+str(db.execute("SELECT coalesce((SELECT value FROM sand_meta WHERE key='multi_revision'),0)").fetchone()[0])
    return version


def import_source(db,path,limit,progress,halt,source,home,folder=None):
    if folder is None and path.is_dir():folder=archive_tree.Folder(path,home)
    return store.import_file(db,folder or path,limit,progress,halt.is_set,source,filename=path.name)

class Stale(ValueError):pass

class Workspace:
    def __init__(self,home):
        self.home=Path(home).resolve()
        self.root=self.home/'libraries'
        self.root.mkdir(parents=True,exist_ok=True)
        self.catalog=self.home/'workspace.json'
        self.gate=threading.RLock()
        self.wpk=None
        self.pending={}
        self.task={'state':'idle'}
        self.halt=threading.Event()
        self.worker=None
        self.initialized=set()
        self.summary={}
        self.epoch=0
        from line_index import LineIndex
        self.lines=LineIndex()
        self.profiles=OrderedDict()
        self.index=self.home/'index-cache'
        if self.catalog.exists():
            self.data=json.loads(self.catalog.read_text('utf-8-sig'))
            if not isinstance(self.data,dict) or not isinstance(self.data.get('libraries'),dict):raise ValueError('工作区目录格式无效。')
            if self.data.get('version')!=1:raise ValueError('此工作区需要其他版本的应用，未改动原牌库。')
            if self.data.get('active') not in self.data['libraries']:raise ValueError('当前牌库记录不完整。')
            for k,v in self.data['libraries'].items():
                self.path(k)
                if not isinstance(v,dict) or not isinstance(v.get('name'),str):raise ValueError('现有牌库信息不完整。')
        else:
            items={}
            for p in sorted(self.root.glob('*.db')):
                if re.fullmatch('[a-zA-Z0-9_-]{1,64}',p.stem):
                    items[p.stem]=dict(name=p.stem)
            if not items:items={'main':{'name':'本地牌库'}}
            self.data=dict(version=1,active=next(iter(items)),libraries=items)
            self.setup(self.current,create=True)
            self.save()
        seen={k.casefold() for k in self.data['libraries']}
        for k,t in list(self.data.get('trash',{}).items()):
            self.path(k)
            if k.casefold() in seen or not isinstance(t,dict) or not isinstance(t.get('item',{}).get('name'),str):
                raise ValueError('最近删除的牌库记录异常。')
            seen.add(k.casefold())
            if t.get('purging') and not self.path(k).exists():
                self.data['trash'].pop(k)
        self.setup(self.current)
        self.recovered_temp_bytes=(scratch_guard.recover(self.root)+
                                   scratch_guard.recover(self.home/'index-cache'))
    @property
    def current(self):return self.data['active']
    def path(self,key):
        if not isinstance(key,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,64}',key):raise ValueError('牌库编号无效。')
        return self.root/(key+'.db')
    def setup(self,key,create=False,multi=False,mtt=False):
        p=self.path(key)
        if not create and not p.is_file():raise ValueError('本地牌库文件缺失。请从备份恢复该文件。')
        if key in self.initialized:return
        exists=p.exists()
        if exists:check_existing(p)
        with closing(store.connect(p)) as db:
            if not exists and mtt:
                import mtt_import
                mtt_import.initialize(db)
                db.multi=db.mtt=True
            elif not exists and multi:
                import multi_store
                multi_store.initialize(db)
            elif not exists:
                import packed_store
                packed_store.initialize(db)
            elif not db.v2:
                store.init(db);stats.init(db);db.executescript(identity.SCHEMA)
                if db.execute('PRAGMA user_version').fetchone()[0]==0:db.execute('PRAGMA user_version=1')
            if db.multi:
                import multi_store
                multi_store.upgrade(db)
            store.recover(db)
            if key in self.data['libraries']:
                self.data['libraries'][key].update(multi=db.multi,mtt=db.mtt)
        self.initialized.add(key)
    def save(self):
        temp=self.catalog.with_suffix('.tmp')
        with temp.open('w',encoding='utf8') as f:
            f.write(pack(self.data));f.flush();os.fsync(f.fileno())
        if self.catalog.exists():shutil.copyfile(self.catalog,self.catalog.with_suffix('.previous.json'))
        os.replace(temp,self.catalog)
    def mutate(self,fn):
        old=json.loads(pack(self.data))
        try:fn();self.save()
        except Exception:
            self.data=old
            raise
    def library_size(self,key):
        p=self.path(key)
        try:
            files=(p,Path(str(p)+'-wal'),Path(str(p)+'-journal'))
            return (sum(f.stat().st_size for f in files if f.is_file())+
                    sum(f.stat().st_size for f in maintenance.cached_files(self.index,key)))
        except OSError:return None
    def manage_library(self,op,b):
        # Keep the database in place until a separate, explicit purge. Only
        # catalog membership changes during trash/restore, even for large WALs.
        self.ensure_free()
        libs=self.data['libraries']
        trash=self.data.get('trash',{})
        key=b.get('id')
        path=self.path(key)
        with closing(store.connect(self.path(self.current))) as db:
            if b.get('generation')!=revision(db,self.current):raise Stale('牌库已变更，请刷新后重试。')
        if op=='library-trash':
            if key not in libs or key in trash or b.get('name')!=libs[key]['name']:raise Stale('请重新核对牌库。')
        elif key not in trash or key in libs or not trash[key].get('ticket') or b.get('ticket')!=trash[key]['ticket']:
            raise Stale('最近删除的记录已变更，请刷新后重试。')
        if path.resolve()!=path or not path.is_file() or path.stat().st_nlink!=1:
            raise ValueError('牌库文件缺失或指向其他位置，已停止操作。')
        for suffix in ('-wal','-shm','-journal'):
            side=Path(str(path)+suffix)
            if side.resolve()!=side or side.is_symlink():raise ValueError('日志文件路径异常。')
        check_existing(path)
        with closing(store.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            identity_id=db.execute("SELECT value FROM sand_meta WHERE key='identity'").fetchone()[0]
            hands=maintenance.count(db)
        if not identity_id:raise ValueError('无法确认牌库身份。')
        if op=='library-trash':
            if b.get('hands')!=hands:raise Stale('手数已更新，请重新确认。')
            other=self.current
            fresh=False
            if key==other:
                other=next((k for k in libs if k!=key),None)
                if other is None:
                    fresh=True
                    other=uuid.uuid4().hex
                self.setup(other,create=fresh)
            def hide():
                self.data.setdefault('trash',{})[key]=dict(item=libs.pop(key),hands=hands,identity=identity_id,
                    ticket=uuid.uuid4().hex,at=store.now())
                if fresh:libs[other]=dict(name='本地牌库')
                self.data['active']=other
            self.mutate(hide)
            if self.task.get('library')==key:self.task={'state':'idle'}
        else:
            t=trash[key]
            item=t['item']
            if t['identity']!=identity_id or hands!=t['hands']:raise Stale('牌库文件已变化，已停止操作。')
            if op=='library-restore':
                names={lib['name'] for lib in libs.values()}
                name=item['name']
                n=1
                while name in names:
                    name=item['name'][:48]+' · 恢复 '+str(n)
                    n+=1
                self.setup(key)
                def restore():
                    libs[key]=dict(item,name=name)
                    trash.pop(key)
                self.mutate(restore)
            elif op=='library-purge':
                if b.get('confirm')!=item['name']:raise ValueError('请输入完整牌库名称。')
                if any(k.casefold()==key.casefold() for k in libs) or len(self.pending)>1:
                    raise ValueError('仍有操作进行中，请稍后重试。')
                # Exit WAL mode through SQLite itself. Never recursively delete
                # directories, source hands, or external files.
                with closing(sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=1)) as db:
                    if db.execute('PRAGMA journal_mode=DELETE').fetchone()[0].lower()!='delete':
                        raise ValueError('牌库正在使用，请稍后重试。')
                if any(Path(str(path)+s).exists() for s in ('-wal','-journal')):
                    raise ValueError('牌库日志仍在使用，请稍后重试。')
                # A crash between the catalog write and unlink must never
                # leave an existing database without a way to recover it.
                self.mutate(lambda:t.update(purging=True))
                try:path.unlink()
                except OSError:
                    t.pop('purging',None)
                    raise
                trash.pop(key)
                try:self.save()
                except OSError:pass  # Startup reconciles the durable purge marker.
                self.initialized.discard(key)
                maintenance.forget(self.index,key)
        self.epoch+=1
        self.lines.clear();self.profiles.clear();self.summary.clear()
        return dict(ok=True,active=self.current)
    def _initial(self,key,gen,tag):
        data=maintenance.summary_read(self.index,key,tag,gen)
        if data:return data
    def snapshot(self,key,db):
        gen=revision(db,key)
        if gen in self.summary:return dict(self.summary[gen])
        cached=self._initial(key,gen,'meta')
        if cached:
            self.summary[gen]=dict(cached)
            return cached
        if db.v2 and not getattr(db,'aliases_active',False):
            rows=[dict(r) for r in db.execute("""SELECT p.source,p.kind,count(*) AS n,sum(a.n) AS nseat
                FROM (SELECT pn,sum(n) n FROM postings GROUP BY pn) a
                JOIN players p ON a.pn=p.pn GROUP BY p.source,p.kind""")]
        else:
            rows=[dict(r) for r in db.execute("""SELECT p.source,p.kind,count(DISTINCT p.id) AS n,count(*) AS nseat
                FROM seats s JOIN players p ON p.id=s.pid GROUP BY p.source,p.kind""")]
        def summary(items):
            x=dict(labels=0,verified=0,anonymous=0,confirmedHands=0,labelHands=0,anonymousHands=0,player_hands=0)
            for r in items:
                label,measure={'account':('verified','confirmedHands'),'label':('labels','labelHands')}.get(r['kind'],('anonymous','anonymousHands'))
                x[label]+=r['n'];x[measure]+=r['nseat'];x['player_hands']+=r['nseat']
            return x
        i=summary(rows)
        n,start,end=fast_view.bounds(db) or db.execute("SELECT count(*),min(ts),max(ts) FROM hands").fetchone()
        sources=sorted({r['source'] for r in rows})
        rec=dict(hands=n,players=i['labels']+i['verified'],confirmed=i['verified'],player_hands=i['player_hands'],
            start=(start or '')[:10],end=(end or '')[:10],identity=i,generation=gen,sources=sources,
            source='、'.join(sources) or '尚无来源',coverageBySource=[dict(source=src,**summary([r for r in rows if r['source']==src])) for src in sources])
        rec['hasHero']=any(r['kind']=='hero' for r in rows) or (any(r['kind']=='account' for r in rows) and
            bool(db.execute("SELECT 1 FROM main.players WHERE kind='account' AND name='Hero' COLLATE NOCASE LIMIT 1").fetchone()))
        if len(self.summary)>48:self.summary.clear()
        self.summary[gen]=dict(rec)
        return rec
    def _activate(self,key):
        # Browser origins can change on every launch. Keep the most recent library
        # for each game in the local catalog, alongside the active library.
        last=self.data.setdefault('lastModeLibrary',{})
        for lib in (self.current,key):
            last['mtt' if self.data['libraries'][lib].get('mtt') else 'cash']=lib
        self.data['active']=key

    def meta(self):
        with self.gate:
            key=self.current
            self.setup(key)
            with closing(store.connect(self.path(key))) as db:
                db.execute('BEGIN');identity.bind_views(db)
                rec=self.snapshot(key,db)
                rec['multi']=db.multi
                rec['mtt']=db.mtt
                if db.multi:
                    import multi_store
                    rec['positions']=[x for x in multi_store.POSITIONS if not db.mtt or x not in ('ST','BTN/ST')]
                    rec['straddled']=db.execute('SELECT count(*) FROM hands WHERE straddle>0').fetchone()[0]
                if db.scans and db.native_rows and rec['hands']:
                    import quick_index
                    rec['quickIndex']=quick_index.status(db)
                if db.v2 and db.scans and rec['hands']:
                    rec['lineUpgrade']=any(not (fast_view.header(self.index,key,spec) or {}).get('lineEvents')
                                           for spec in fast_view.stamp(db))
                formats=dict(FORMATS,sqlite=db.execute('PRAGMA user_version').fetchone()[0] if db.v2 else 1)
                pinned=db.execute("""SELECT id,name,source FROM players WHERE id=(
                    SELECT value FROM sand_meta WHERE key='curve_hero') AND kind IN ('label','account')""").fetchone()
                rec['heroPlayer']=dict(pinned) if pinned else None
                rec.update(groups=stats.groups(db),aliases=identity.aliases(db),aliasHistory=identity.aliases(db,True))
            libraries=[]
            for k,item in self.data['libraries'].items():
                count=rec['hands'] if key==k else None
                multi,mtt=item.get('multi',False),item.get('mtt',False)
                if key!=k and self.path(k).is_file():
                    try:
                        check_existing(self.path(k))
                        with closing(store.connect(self.path(k).as_uri()+'?mode=ro',uri=True)) as other:
                            count=maintenance.count(other)
                            multi,mtt=other.multi,other.mtt
                    except (ValueError,OSError,sqlite3.Error):pass
                libraries.append(dict(id=k,name=item['name'],multi=multi,mtt=mtt,active=k==key,hands=count,bytes=self.library_size(k)))
            rec['trash']=[dict(id=k,name=t['item']['name'],hands=t['hands'],bytes=self.library_size(k),
                at=t['at'],ticket=t['ticket']) for k,t in reversed(self.data.get('trash',{}).items())]
            item=self.data['libraries'][key]
            j=self.job()
            rec.update(library=key,name=item['name'],version=VERSION,formats=formats,libraries=libraries,
                lastModeLibrary=dict(self.data.get('lastModeLibrary') or {}),
                job=j if j['state']!='idle' and j.get('library')==key else None,
                freeBytes=shutil.disk_usage(self.home).free,
                capabilities={'数据域':'本机观察数据','身份':'来源内同显示名 / CSV 明确账号 / 可撤销改名关联',
                    '统计':'盈利、位置、VPIP、PFR、分摊抽水','EV':'全下锁定权益，未知项单独列示'})
            return rec
    def job(self):
        with self.gate:
            d=dict(self.task)
            if d['state']=='running':
                d['elapsed']=round(time.monotonic()-self.started,2)
                d['idleSeconds']=int(time.monotonic()-self.last_progress)
                d['stopping']=self.halt.is_set()
            return d
    def ensure_free(self):
        if getattr(self,'updating',False):raise ValueError('Installing update…')
        if self.task['state']=='running':raise ValueError('本轮正在写入。请等待完成或取消任务，查询仍可使用。')
    def preflight(self,body,*,prepared=None):
        path=local_path(body.get('path'))
        source=identity.title(body.get('source','GG'))
        limit=body.get('limit')
        if limit is not None and (type(limit)!=int or not 1<=limit<=9007199254740991):raise ValueError('手数上限需为正整数。')
        if self.data['libraries'][self.current].get('mtt'):
            import mtt_import
            return mtt_import.preview(path,limit,self.home)
        if self.data['libraries'][self.current].get('multi'):
            import multi_store
            if body.get('native'):raise ValueError('WPK / PokerStars · TXT / ZIP')
            return multi_store.preview(path,body.get('format','all'),limit,self.home)
        details={}
        if path.is_dir():
            inv=archive_tree.Folder(path,self.home)
            if prepared is not None:prepared.append(inv)
            size=inv.expanded
            details=dict(handFiles=inv.leaves,directory=True,sourceStamp=inv.source_stamp,archiveCount=inv.archives,archiveDepth=inv.depth)
        elif path.suffix.lower()=='.zip':
            inv=archive_tree.inventory(path,self.home)
            if not inv.files:raise ValueError('ZIP 及其子包里未找到 TXT 或 CSV 手牌文件。')
            size=inv.expanded
            details=dict(archiveCount=inv.archives,archiveDepth=inv.depth,handFiles=inv.files)
        else:size=path.stat().st_size
        # Leave room for the database, the concurrent SQLite journal and a free-space reserve.
        compact=False
        p=self.path(self.current)
        if p.is_file():
            with closing(store.connect(p.as_uri()+'?mode=ro',uri=True)) as db:compact=db.v2
        estimate=int(min(limit*2400,size) if limit else size)*(2 if compact else 4)+((128)<<20)
        free=shutil.disk_usage(self.home).free
        if details:
            estimate+=inv.scratch
        return dict(freeBytes=free,sizeBytes=inv.size if path.is_dir() else path.stat().st_size,expandedBytes=size,estimatedBytes=estimate,enough=free>=estimate,**details)
    def start(self,key,body,prepare_only=False):
        if prepare_only:
            path=self.path(key)
            with closing(store.connect(path.as_uri()+'?mode=ro',uri=True)) as src:
                if not getattr(src,'native_rows',False) or not src.scans or not maintenance.count(src):
                    raise ValueError('当前牌库没有需要补建的压缩手牌。')
        else:
            prepared=[]
            info=self.preflight(body,prepared=prepared)
            if 'sourceStamp' in body and body['sourceStamp']!=info.get('sourceStamp'):
                raise ValueError('导入期间源文件发生变化，请重新选择文件夹。')
            path=local_path(body.get('path'))
            source=identity.title(body.get('source','GG'))
            limit=body.get('limit')
            estimate=info['estimatedBytes']
            if not info['enough']:raise ValueError(f'可用磁盘空间不足。预估写入及事务需要约 {estimate/(1<<30):.2f} GiB。原牌库未改动。')
        self.halt=threading.Event()
        self.started=self.last_progress=time.monotonic()
        self.task=dict(state='running',library=key,message='正在准备…',filename=path.name,seen=0,added=0,
                       duplicates=0,errors=0,elapsed=0)
        low_space=False
        last_check=0
        def progress(info):
            nonlocal last_check
            if info.get('status')=='running':
                t=time.monotonic()
                if t>=last_check or info.get('finalizeSeconds') is not None:
                    if shutil.disk_usage(self.home).free < (128<<20):raise store.SpaceLow()
                    last_check=t+.4
            with self.gate:
                if any(info.get(k,self.task.get(k))!=self.task.get(k) for k in ('stage','read','seen','message','added','total')):
                    self.last_progress=time.monotonic()
                self.task.update(info)
                if not self.task.get('message'):self.task['message']='解析、核算及去重中…'
        def execute():
            state='failed'
            try:
                with closing(store.connect(self.path(key))) as db:
                    if prepare_only:batch=dict(id=None,added=0,message='',status='done')
                    elif db.mtt:
                        import mtt_import
                        batch=mtt_import.write(db,path,limit,progress,self.halt.is_set)
                    elif db.multi:
                        import multi_store
                        batch=multi_store.write(db,path,limit,progress,self.halt.is_set,body.get('format','all'))
                    else:batch=import_source(db,path,limit,progress,self.halt,source,self.home,prepared[0] if prepared else None)
                    state=batch['status']
                    if state=='done' and db.scans and db.native_rows and (prepare_only or batch['added'] or batch.get('duplicates')):
                        duplicate=not prepare_only and not batch['added']
                        with self.gate:
                            if batch['added']:
                                self.epoch+=1
                                self.lines.clear();self.profiles.clear();self.summary.clear()
                            progress(dict(committed=True,stage='prepare',read=0,total=0,workers=0,
                                message='正在核对已有索引…' if duplicate else '手牌已入库，正在准备统计…',
                                importSeconds=round(time.monotonic()-self.started,3)))
                        try:
                            import quick_index
                            def plan(qi):
                                return maintenance.repair_plan(db,self.index,key,revision(db,key),qi)
                            mode=None
                            if duplicate:
                                qi=quick_index.status(db)
                                mode=plan(qi)
                                if not mode:
                                    progress(dict(stage='end',message='索引已完整，无需补建。'+batch['message'],
                                                  quickIndex=qi,quickBytes=qi['bytes'],buildReady=True))
                                    return
                                progress(dict(autoRepair=mode,quickIndex=qi,message='发现未完成的索引，正在自动补建…'))
                            fast_view.check(self.halt.is_set)
                            ids=[batch['id']] if batch['added'] else []
                            if mode=='quick' or (prepare_only and body.get('quickOnly') and fast_view.view(db)):
                                started=time.monotonic()
                                qi=quick_index.build(db,self.halt.is_set,progress,
                                    force=prepare_only and body.get('rebuildQuick') is True)
                                extra=dict(seconds=round(time.monotonic()-started,2))
                            else:
                                extra=maintenance.prepare(db,self.index,key,ids,self.halt,progress,self.snapshot)
                            qi=quick_index.status(db)
                            issues=extra.get('warnings',[])
                            if not qi['ready'] or (duplicate and plan(qi)):
                                issues.append('索引尚未覆盖完整牌库。')
                            done='索引已自动补建并核对。' if duplicate else '统计已就绪。'
                            if issues:done='部分加速缓存未完成，可点击补建。'+' / '.join(issues)
                            progress(dict(stage='end',message=done+batch['message'],buildSeconds=extra.get('seconds',0),
                                quickIndex=qi,quickBytes=qi['bytes'],workers=0,buildTimings=extra.get('timings',{}),
                                capacity=extra.get('capacity'),buildReady=not issues))
                        except InterruptedError:
                            progress(dict(stage='end',buildReady=False,message='手牌已保留。已停止统计构建，随时可补建。'))
                        except Exception as exc:
                            progress(dict(stage='end',buildReady=False,message='手牌已保留。统计缓存未完成，可补建。'+str(exc)[:300]))
            except InterruptedError:
                state='failed' if low_space else 'cancelled'
                progress(dict(message='可用磁盘空间过低，未写入。' if low_space else '任务已取消，原牌库保持不变。',added=0))
            except Exception as exc:progress(dict(message='发布失败。'+str(exc)[:550],added=0))
            finally:
                with self.gate:
                    if state=='done' and (self.task.get('added') or self.task.get('enriched') or self.task.get('matched') or self.task.get('conflicts') or prepare_only or self.task.get('autoRepair')):
                        self.epoch+=1
                        self.lines.clear();self.profiles.clear();self.summary.clear()
                    if (state=='done' and not prepare_only and batch.get('added',0)>0
                            and self.task.get('buildReady',True) and not (self.home/'tour-seen').exists()):
                        try:(self.home/'tour-pending').write_text(str(key),encoding='utf8')
                        except OSError:pass
                        self.task['tourPending']=True
                    self.task.update(elapsed=round(time.monotonic()-self.started,2),state=state)
        self.worker=threading.Thread(target=execute,name='import',daemon=True)
        self.worker.start()
        return self.job()
    def stop(self):
        if self.wpk:self.wpk.stop()
        self.halt.set()
        if self.worker:self.worker.join(timeout=15)
        fast_view.release()
    def check(self,key,db,body):
        for ver in [body.get('generation'),(body.get('scope') or {}).get('generation')]:
            if ver and ver!=revision(db,key):raise Stale('牌库或身份映射已更新，请刷新页面再执行操作。')
    def call(self,op,body):
        rid=str(body.get('requestId') or uuid.uuid4().hex)
        event=threading.Event()
        import ctypes
        event.query_cancel=ctypes.c_int(0)
        with self.gate:
            if op=='cancel':
                pending=self.pending.get(str(body.get('target',rid)))
                if pending:
                    if hasattr(pending,'query_cancel'):pending.query_cancel.value=1
                    pending.set()
                return {'cancelled':pending is not None}
            if rid in self.pending:raise ValueError('请求编号重复。')
            self.pending[rid]=event
            epoch=self.epoch
        try:
            reply=self.handle(op,body,event)
            if op in ('profit-table','basic-stats','quick','lines','mtt-stats','chart-fees','overview','positions','hands','hand','players','player-names','export'):
                with self.gate:
                    if self.epoch!=epoch:raise Stale('读取期间牌库或名单已变更，请重新打开当前版本。')
                if event.is_set():raise InterruptedError()
            return reply
        finally:
            with self.gate:self.pending.pop(rid,None)
    def handle(self,op,b,event):
        if op.startswith('wpk-'):
            with self.gate:
                if self.wpk is None:
                    from wpk_import import TrialLibrary
                    self.wpk=TrialLibrary(self.home)
            return self.wpk.handle(op,b,event,local_path)
        if op=='meta':return self.meta()
        if op=='job':return self.job()
        if op=='job-cancel':
            with self.gate:
                if self.task.get('library')==self.current and self.task.get('state')=='running':self.halt.set()
                return self.job()
        if op=='pick':return pick(b.get('kind'))
        if op=='preflight':return self.preflight(b)
        if op in ('library-trash','library-restore','library-purge'):
            with self.gate:return self.manage_library(op,b)
        write=op in ('cash-repair','library-new','library-switch','import','prepare-stats','alias-save','hero-set',
                     'alias-remove','bookmark-save','bookmark-remove','star','save-group','delete-group','job-cancel')
        with self.gate:
            key=self.current
            self.setup(key)
            path=self.path(key)
        with closing(store.connect(path)) as db:
            if write:
                with self.gate:
                    if key!=self.current:raise Stale('牌库已切换，请刷新页面。')
                    self.ensure_free()
                    self.check(key,db,b)
                    if op=='cash-repair':
                        import cash_repair
                        if db.mtt or not db.multi or type(b.get('dryRun')) is not bool:
                            raise ValueError('Select a WPK / PokerStars library and repair mode')
                        if b.get('library',key)!=key or not b.get('generation'):
                            raise Stale('请重新打开牌库。')
                        return cash_repair.start(self,key,b['dryRun'])
                    if op=='hero-set':
                        if not b.get('generation') or 'id' not in b:raise Stale('请重新打开牌库。')
                        who=b['id']
                        identity.bind_views(db)
                        with db:
                            if who is None:db.execute("DELETE FROM sand_meta WHERE key='curve_hero'")
                            else:
                                stats.resolve(db,{'ids':[who]})
                                db.execute("INSERT OR REPLACE INTO sand_meta VALUES('curve_hero',?)",(who,))
                        return self.meta()
                    if op in ('library-new','library-switch','alias-save','alias-remove','delete-group','import'):
                        self.lines.clear();self.profiles.clear();self.summary.clear()
                    if op=='library-new':
                        name=identity.title(b.get('name'))
                        if any(lib['name']==name for lib in self.data['libraries'].values()):raise ValueError('此牌库名称已存在。')
                        other=uuid.uuid4().hex
                        mtt=b.get('mtt') is True
                        multi=mtt or b.get('multi') is True
                        self.setup(other,create=True,multi=multi,mtt=mtt)
                        def create():
                            self.data['libraries'][other]=dict(name=name,multi=multi,mtt=mtt)
                            self._activate(other)
                        self.mutate(create);self.epoch+=1
                        return self.meta()
                    if op=='library-switch':
                        other=b['id']
                        if other not in self.data['libraries']:raise ValueError('未找到牌库。')
                        self.setup(other)
                        self.mutate(lambda:self._activate(other));self.epoch+=1
                        return self.meta()
                    if op in ('import','prepare-stats'):return self.start(key,b,op=='prepare-stats')
                    if op in ('alias-save','alias-remove'):
                        (identity.save_link if op=='alias-save' else identity.remove_link)(db,b);self.epoch+=1
                        return self.meta()
                    if op=='star':
                        hid=b['id']
                        if type(b.get('starred'))!=bool or not db.execute('SELECT 1 FROM hands WHERE id=?',(hid,)).fetchone():raise ValueError('无效牌号或收藏状态。')
                        with db:db.execute('INSERT OR IGNORE INTO stars VALUES(?)' if b['starred'] else 'DELETE FROM stars WHERE hid=?',(hid,))
                        return dict(id=hid,starred=b['starred'])
                    if op=='bookmark-save':
                        item=dict(id=uuid.uuid4().hex,name=identity.title(b['name']),created=store.now(),value=b['value'])
                        with db:db.execute('INSERT INTO bookmarks VALUES(?,?,?,?)',(item['id'],item['name'],item['created'],pack(item['value'])))
                        return item
                    if op=='bookmark-remove':
                        with db:db.execute('DELETE FROM bookmarks WHERE id=?',(b['id'],))
                        return dict(id=b['id'])
                    identity.bind_views(db)
                    if op=='save-group':return stats.save_group(db,b)
                    if op=='delete-group':
                        info=stats.delete_group(db,b);self.epoch+=1
                        return info
            db.fast_cancel=getattr(event,'query_cancel',None)
            db.set_progress_handler(lambda:int(event.is_set()),10000)
            db.execute('BEGIN')
            self.check(key,db,b)
            if op=='cash-issues' and db.multi:
                page=max(1,int(b.get('page',1)))
                return dict(total=db.execute('SELECT count(*) FROM hand_issues').fetchone()[0],
                    recovered=db.execute("SELECT count(*) FROM hands WHERE repairs<>'' AND active=1").fetchone()[0],
                    reasons=[dict(r) for r in db.execute('SELECT reason,count(*) n FROM hand_issues GROUP BY reason ORDER BY n DESC LIMIT 12')],
                    rows=[dict(r) for r in db.execute('SELECT rowid AS id,source,site,reason FROM hand_issues ORDER BY rowid DESC LIMIT 20 OFFSET ?',((page-1)*20,))])
            if op=='cash-record' and db.multi:
                r=db.execute('SELECT i.raw,i.reason,i.member,i.ordinal,b.filename FROM hand_issues i LEFT JOIN batches b ON i.batch_id=b.id WHERE i.rowid=?',(int(b['id']),)).fetchone()
                if not r:raise ValueError('No such record')
                return dict(reason=r['reason'],raw=store.unpack(r['raw']),member=r['member'],filename=r['filename'],ordinal=r['ordinal'])
            if op=='batches':return dict(rows=[dict(r) for r in db.execute('SELECT * FROM batches ORDER BY id DESC LIMIT 100')])
            if op=='bookmarks':return dict(rows=[dict(dict(r),value=json.loads(r['value'])) for r in db.execute('SELECT * FROM bookmarks ORDER BY rowid DESC')])
            identity.bind_views(db)
            if op=='player-names':return stats.player_names(db,b)
            if op=='players':
                # Cache only read-only profile counters. Eligibility, thresholds, sorting,
                # exceptions and group membership are resolved again on every query.
                generation=revision(db,key)
                def read(sql,args):
                    profile=(generation,sql,tuple(args))
                    with self.gate:
                        if profile in self.profiles:
                            self.profiles.move_to_end(profile)
                            return self.profiles[profile]
                    rows=db.execute(sql,args).fetchall()
                    if len(rows)<=80000 and not event.is_set():
                        with self.gate:
                            self.profiles[profile]=rows
                            while len(self.profiles)>6 or sum(map(len,self.profiles.values()))>100000:
                                self.profiles.popitem(last=False)
                    return rows
                return stats.players(db,b,read)
            raw=b.get('scope') or {}
            if op=='quick':
                import quick
                request=b.get('request')
                tag=('quick',key,revision(db,key),json.dumps([raw,request],sort_keys=True,ensure_ascii=False))
                with self.gate:
                    if tag in self.profiles:return self.profiles[tag]
                value=quick.calculate(db,identity.scope_for(db,raw),request)
                with self.gate:
                    if not event.is_set():
                        self.profiles[tag]=value
                        while len(self.profiles)>6:self.profiles.popitem(last=False)
                return value
            if op=='lines':
                import lines
                request=b.get('request')
                lines.validate(request)
                s=identity.scope_for(db,raw,request.get('roles') or {})
                return self.lines.run(db,revision(db,key),raw,s,request,event.is_set)
            s=identity.scope_for(db,raw)
            if op=='mtt-stats':
                if not db.mtt:raise ValueError('Select a GG MTT library.')
                import mtt_stats
                return mtt_stats.calculate(db,s)
            if op=='basic-stats' and not db.multi:
                import basic_stats
                return basic_stats.calculate(db,s,b.get('batch',0),b.get('tableType',''))
            if op=='profit-table':
                import profit_table
                return profit_table.calculate(db,s)
            if op=='basic-stats' and db.multi:
                import multi_card
                return multi_card.calculate(db,s,b.get('batch',0),b.get('tableType',''))
            if op=='chart-fees':
                import chart_fees
                tag=(key,revision(db,key),json.dumps(raw,sort_keys=True,ensure_ascii=False))
                with self.gate:
                    if tag in self.profiles:return self.profiles[tag]
                full=results.selection(s)==results.selection({})
                value=maintenance.summary_read(self.index,key,'shares-v2',tag[1]) if full else None
                if not value:
                    value=chart_fees.calculate(db,s)
                    if full and not event.is_set():
                        try:maintenance.summary_write(self.index,key,'shares-v2',tag[1],value)
                        except OSError:pass
                with self.gate:
                    self.profiles[tag]=value
                    while len(self.profiles)>6:self.profiles.popitem(last=False)
                return value
            if op=='overview' and results.selection(s)==results.selection({}):
                # A merged library can include more than one blind level.
                gen=revision(db,key)
                chart='chart-usd' if s.get('unit')=='USD' else 'chart'
                initial=self._initial(key,gen,chart)
                if initial and initial.get('evMethod')=='locked-pot-v1' and 'evMatchedNet' in initial and 'handsPerHour' in initial:return initial
                if initial:
                    fresh=results.overview(db,s,1750)
                    if not event.is_set():
                        try:maintenance.summary_write(self.index,key,chart,gen,fresh)
                        except OSError:pass
                    return fresh
            if op=='overview':return results.overview(db,s,b.get('width',950))
            if op=='positions':return results.positions(db,s)
            if op=='hands':return results.hands(db,s,b)
            if op=='hand':
                detail=results.hand(db,s,b)
                if db.mtt:
                    row=db.execute('SELECT tournament,title,level,sb,bb,ante FROM mtt_hands WHERE hid=?',(int(b['id']),)).fetchone()
                    if row:detail['mtt']=dict(row)
                return detail
            if op=='export':return results.export_csv(db,s,b).encode('utf-8-sig')
            raise ValueError('没有此操作。')
