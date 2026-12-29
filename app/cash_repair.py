"""Re-run trusted cash parsers on the isolated originals.

Use the library window, or run cash_repair.py DATABASE [--apply] with
the desktop application closed. The default simulates the entire transaction
and rolls it back. No source archive or network is needed.
"""
from pathlib import Path
import argparse
from collections import Counter
from contextlib import closing,contextmanager
import json,os,sqlite3,sys,threading,time,uuid

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import store,multi_store,wpk_import


def _scalar(db,sql):
    return db.execute(sql).fetchone()[0]


def _retry(db,linked,check,counts):
    # Page by rowid to keep memory bounded. Never rewrite an existing hand
    # on the strength of a previously rejected, conflicting description.
    lower=0
    while True:
        rows=db.execute("""SELECT i.rowid,i.batch_id,i.source,i.site,i.raw,i.reason
            FROM hand_issues i JOIN batches b ON b.id=i.batch_id
            WHERE i.rowid>? AND i.reason!='conflict' AND b.status='done'
            ORDER BY i.rowid LIMIT 128""",(lower,)).fetchall()
        if not rows:break
        for lower,batch,room,site,blob,reason in rows:
            check()
            counts['seen']+=1
            if room not in wpk_import.PLATFORMS:continue
            try:
                raw=store.unpack(blob)
                if wpk_import.classify(raw)!=room:continue
                flags=[]
                parsed,currency,zone=wpk_import.parse(raw,room,repairs=flags)
                if not site or parsed[0][0]!=site or not parsed[0][-1]:continue
            except ValueError:
                continue
            db.execute('SAVEPOINT cash_retry')
            try:
                outcome=multi_store._guarded_save(db,linked,batch,raw,parsed,currency,zone,flags or ['rechecked'])
                if outcome not in ('added','duplicates','enriched'):
                    db.execute('ROLLBACK TO cash_retry')
                    continue
                if outcome=='added':
                    db.execute('UPDATE batches SET added=added+1 WHERE id=?',(batch,))
                    counts['added']+=1
                elif outcome=='enriched':
                    counts['enriched']+=1
                db.execute('DELETE FROM hand_issues WHERE rowid=?',(lower,))
            except (ValueError,sqlite3.IntegrityError):
                db.execute('ROLLBACK TO cash_retry')
            finally:
                db.execute('RELEASE cash_retry')


def reconcile_batches(db):
    """Issue rows are authoritative, including matches across batches."""
    actual={r[0]:r[1:] for r in db.execute("""SELECT batch_id,
        SUM(reason!='conflict'), SUM(reason='conflict') FROM hand_issues GROUP BY batch_id""")}
    for bid,seen,added,dup,err,conf in db.execute("""SELECT id,seen,added,duplicates,errors,conflicts
            FROM batches WHERE status='done'""").fetchall():
        e,c=actual.get(bid,(0,0))
        d=seen-added-e-c
        if d<0:raise ValueError('Inconsistent cash batch')
        if (d,e,c)!=(dup,err,conf):
            msg=f'Added {added} · Duplicates {d} · Issues {e} · Conflicts {c}'
            db.execute('UPDATE batches SET duplicates=?,errors=?,conflicts=?,message=? WHERE id=?',(d,e,c,msg,bid))


def corroborate(db,batch,linked,counts,reasons,check):
    import pkng_views
    if _scalar(db,"SELECT EXISTS(SELECT 1 FROM hand_issues WHERE reason='conflict' AND source='PKNG')"):
        pkng_views.fix_conflicts(db,batch,linked,counts,reasons,check)
    multi_store._revisit(db,batch,linked,counts,reasons,check)


def repair(db,*,dry_run=True,progress=lambda x: None,cancel=lambda: False):
    if not db.multi or db.in_transaction:
        raise ValueError('Select an idle WPK / PokerStars library')
    if db.execute("SELECT 1 FROM sqlite_temp_master WHERE name IN ('hands','seats')").fetchone():
        raise ValueError('Use a fresh writer connection')
    counts=Counter()
    stage='retry'
    tick=0
    def check():
        nonlocal tick
        if cancel():raise InterruptedError()
        if time.monotonic()>=tick:
            tick=time.monotonic()+.35
            progress(dict(stage=stage,seen=counts['seen'],total=total))
        return False
    db.execute('BEGIN IMMEDIATE')
    try:
        if _scalar(db,"SELECT count(*) FROM batches WHERE status='running'"):raise ValueError('Import in progress')
        multi_store.upgrade(db)  # Also rolled back during a dry run.
        total=_scalar(db,'SELECT count(*) FROM hand_issues')
        linked=bool(_scalar(db,'SELECT EXISTS(SELECT 1 FROM alias_links)'))
        check()
        _retry(db,linked,check,counts)
        stage='corroborate'
        tick=0
        check()
        corroborate(db,None,linked,counts,Counter(),check)
        reasons=dict(db.execute('SELECT reason,count(*) n FROM hand_issues GROUP BY reason ORDER BY n DESC'))
        left=sum(reasons.values())
        resolved=total-left
        if resolved:
            reconcile_batches(db)
            db.execute("INSERT OR REPLACE INTO sand_meta VALUES('multi_revision',?)",('repair-'+uuid.uuid4().hex,))
        result=dict(seen=total,total=total,resolved=resolved,added=counts['added'],
                    duplicates=resolved-counts['added'],restored=counts['resolvedHands'],remaining=left,
                    reasons=reasons,changed=bool(resolved and not dry_run),dryRun=dry_run)
        check()
        if dry_run or not resolved:db.rollback()
        else:db.commit()
        return result
    except BaseException:
        db.rollback()
        raise


def start(ws,key,dry_run):
    """Called under the same job lock as import, library switching and alias edits."""
    ws.halt=threading.Event()
    ws.started=ws.last_progress=time.monotonic()
    ws.task=dict(cashRepair=True,dryRun=dry_run,state='running',library=key,seen=0,total=0,
                 elapsed=0,stopping=False,resolved=0,added=0,remaining=0,duplicates=0,
                 reasons={},changed=False,message='')
    def progress(data):
        with ws.gate:
            ws.last_progress=time.monotonic()
            ws.task.update(data)
    def run():
        state='failed'
        result={}
        try:
            with closing(store.connect(ws.path(key))) as db:
                result=repair(db,dry_run=dry_run,progress=progress,cancel=ws.halt.is_set)
                state='done'
        except InterruptedError:
            state='cancelled'
        except Exception as exc:
            result=dict(message=str(exc)[:350])
        finally:
            with ws.gate:
                if result.get('changed'):
                    ws.epoch+=1
                    ws.lines.clear();ws.profiles.clear();ws.summary.clear()
                ws.task.update(result)
                ws.task.update(state=state,stopping=False,elapsed=round(time.monotonic()-ws.started,2))
    ws.worker=threading.Thread(target=run,name='cash-repair',daemon=True)
    ws.worker.start()
    return ws.job()


@contextmanager
def offline(path):
    if path.parent.name=='libraries' and (path.parent.parent/'workspace.json').is_file():
        import scratch_guard
        with (path.parent.parent/'session.lock').open('a+b') as lock:
            lock.seek(0)
            try:scratch_guard._lock(lock)
            except OSError:raise SystemExit('Close the desktop application or use Issues & repairs in the app.')
            yield
    else:
        yield


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('database',type=Path)
    cli.add_argument('--apply',action='store_true',help='commit verified repairs')
    args=cli.parse_args()
    path=args.database.resolve(strict=True)
    if not path.is_file():cli.error('Select a database file')
    with offline(path), closing(store.connect(path.as_uri()+'?mode=rw',uri=True)) as db:
        print(json.dumps(repair(db,dry_run=not args.apply),ensure_ascii=False,indent=2))

if __name__=='__main__':main()
