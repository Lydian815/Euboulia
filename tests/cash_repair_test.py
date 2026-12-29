"""Recover legacy PMS quarantine through the same API used by both desktop apps."""
from pathlib import Path
from contextlib import closing
import sys,tempfile,unittest,zlib
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
from multi_cash_test import PMS,store,workspace
import cash_repair,multi_store

DROP=PMS.replace('Nova Ace: posts','Cash Drop to Pot : total $10.00\nNova Ace: posts').replace('12.50','22.50')
BAD=PMS.replace('#101:', '#102:').replace('12.50','25.50')

class Repair(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws=workspace.Workspace(Path(tmp.name))
        self.addCleanup(self.ws.stop)
        self.ws.call('library-new',dict(name='WPK',multi=True))
        self.path=self.ws.path(self.ws.current)
        with closing(store.connect(self.path)) as db, db:
            db.execute("INSERT INTO batches(id,status,seen,errors) VALUES(1,'done',3,3)")
            for n,raw in enumerate((DROP,DROP,BAD),1):
                db.execute("INSERT INTO hand_issues VALUES(1,'file',?,'PMS',?,?,?)",
                    (n,'102' if n==3 else '101','award_mismatch' if n==3 else 'unsupported_post',zlib.compress(raw.encode())))

    def task(self,dry):
        meta=self.ws.meta()
        self.ws.call('cash-repair',dict(library=meta['library'],generation=meta['generation'],dryRun=dry))
        self.ws.worker.join(10)
        result=self.ws.job()
        self.assertEqual(result['state'],'done',result)
        return result

    def test_repair(self):
        gen=self.ws.meta()['generation']
        preview=self.task(True)
        self.assertEqual((preview['resolved'],preview['duplicates'],preview['added'],preview['remaining']),(2,1,1,1))
        self.assertEqual(self.ws.meta()['generation'],gen)
        self.assertEqual(self.ws.call('cash-issues',{})['total'],3)
        done=self.task(False)
        self.assertTrue(done['changed'])
        self.assertEqual(done['reasons'],{'award_mismatch':1})
        self.assertEqual(self.ws.meta()['hands'],1)
        self.assertNotEqual(self.ws.meta()['generation'],gen)
        self.assertFalse(self.task(False)['changed'])
        with closing(store.connect(self.path)) as db:
            self.assertEqual(tuple(db.execute('SELECT seen,added,duplicates,errors FROM batches').fetchone()),(3,1,1,1))
            self.assertEqual(db.execute('SELECT min(before) FROM multi_quick WHERE stage=1').fetchone()[0],2300)
            self.assertEqual(tuple(db.execute('SELECT sum(paid),sum(rake_share),sum(extra_share) FROM hand_facts').fetchone()),(13,.25,.25))
            self.assertEqual(db.execute('SELECT sum(net) FROM seats').fetchone()[0],9.50)
            original=db.execute('SELECT original FROM hands').fetchone()[0]
            self.assertEqual(store.unpack(original),DROP)
            self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())

    def test_rollback_and_cancel(self):
        with closing(store.connect(self.path)) as db:
            with patch.object(cash_repair,'corroborate',side_effect=OSError('test')):
                with self.assertRaises(OSError):cash_repair.repair(db,dry_run=False)
            with self.assertRaises(InterruptedError):cash_repair.repair(db,dry_run=False,cancel=lambda:True)
            self.assertEqual(db.execute('SELECT count(*) FROM hands').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM hand_issues').fetchone()[0],3)
            self.assertTrue(cash_repair.repair(db,dry_run=False)['changed'])

    def test_wrong_library_or_stale(self):
        with self.assertRaises(ValueError):
            self.ws.call('cash-repair',dict(dryRun='false',generation=self.ws.meta()['generation']))
        with self.assertRaises(workspace.Stale):
            self.ws.call('cash-repair',dict(dryRun=False,generation='stale'))
        with self.assertRaises(workspace.Stale):
            self.ws.call('cash-repair',dict(dryRun=False,generation=self.ws.meta()['generation'],library='other'))

    def test_new_import(self):
        raw=self.path.parent.parent/'cash.txt'
        raw.write_text(DROP,encoding='utf8')
        self.ws.call('import',dict(path=str(raw),format='PMS',limit=None))
        self.ws.worker.join(10)
        job=self.ws.job()
        self.assertEqual((job['state'],job['added'],job['errors']),('done',1,0),job)
        self.assertEqual(self.ws.meta()['hands'],1)
        self.assertEqual(self.task(False)['added'],0)
        with closing(store.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM hands WHERE repairs LIKE '%cash_drop%'").fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM card_index').fetchone()[0],1)

if __name__=='__main__':unittest.main()
