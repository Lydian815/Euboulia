"""Button-relative PKNG identity and number collision checks on synthetic hands."""
from pathlib import Path
from collections import Counter
import re
import sys
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0,str(Path(__file__).resolve().parent))
from multi_quick_test import sample,STARS
import multi_keys
import multi_store
import pkng_views
import quick
import store
import wpk_import
import wpk_parser


def hand(case='river'):
    return sample(case=case).replace('PKNGtest','PKNG123456711')


def rotate(text,seat_shift=3):
    def seat(m):
        return m[1]+str((int(m[2])-1+seat_shift)%8+1)
    return re.sub(r'(Seat #?)([1-8])',seat,text).replace('PKNG123456711','PKNG1234563').replace('12:00:00','12:00:51')


def indexed(raw):
    parsed = wpk_parser.parse(raw)
    key,cards = multi_keys.signature(parsed,'CNY','UTC')
    h = parsed[0]
    return h[4],h[1],key,cards


def compare(first,second):
    blob,stamp,sign,_ = indexed(first)
    fresh,when,key,_ = indexed(second)
    return multi_keys.compare(blob,stamp,sign,store.unpack(fresh),when,key)


def record(db,batch,text):
    repairs = []
    parsed = wpk_parser.parse(text,repairs=repairs)
    return multi_store.save(db,batch,text,parsed,'CNY','UTC',repairs)


class Identities(unittest.TestCase):
    def test_rotation_clock_and_dealt_perspective(self):
        first = hand()
        second = rotate(first).replace('104 [7h 7c]','105 [As 5h]')
        self.assertEqual(compare(first,second),'same')
        self.assertEqual(compare(second,first),'same')
        self.assertEqual(indexed(second)[3],{'105':['5h','As']})
        self.assertEqual(compare(first,rotate(first).replace('7h 7c','7c 7h')),'same')
        self.assertEqual(compare(first,second.replace('12:00:51','12:01:00')),'same')
        self.assertEqual(compare(first,second.replace('12:00:51','12:01:51')),'same')
        self.assertEqual(compare(first,second.replace('12:00:51','12:02:00')),'same')
        self.assertEqual(compare(first,second.replace('12:00:51','12:02:01')),'same')
        tomorrow = second.replace('01/01 12:00:51','01/02 12:00:00')
        self.assertEqual(compare(first,tomorrow),'same')
        self.assertEqual(compare(first,tomorrow.replace('12:00:00','12:00:01')),'conflict')

    def test_incompatible_evidence(self):
        original = hand()
        other = rotate(original)
        for changed in (other.replace('7c','8h'),other.replace('104 [7h 7c]','105 [7c 8h]'),
                        other.replace('Ks','Kc'),other.replace('¥200 in chips','¥180 in chips'),
                        other.replace('¥21.75','¥20.75'),rotate(hand('three'))):
            self.assertEqual(compare(original,changed),'conflict')

    def test_verified_missing_co_is_promoted_only_when_complete(self):
        full = rotate(hand()).replace('104 [7h 7c]','108 [Ad 9c]')
        missing = hand().replace('108: folds\n','').replace('Seat 8: 108 folded before Flop','Seat 8: 108 lost')
        self.assertEqual(compare(missing,full),'same')
        self.assertEqual(compare(full,missing),'same')
        self.assertTrue(multi_keys.prefer_complete(indexed(missing)[0],store.unpack(indexed(full)[0])))
        self.assertFalse(multi_keys.prefer_complete(indexed(full)[0],store.unpack(indexed(missing)[0])))
        self.assertEqual(compare(missing,rotate(hand('sq'))),'conflict')

    def test_unrelated_table_and_disjoint_roster(self):
        first = hand()
        other = re.sub(r'\b10([1-8])\b',r'20\1',rotate(hand('three'))).replace('#201:','#101:')
        unrelated = other.replace('1234563','987654720')
        self.assertEqual(compare(first,unrelated),'distinct')
        self.assertEqual(compare(unrelated,first),'distinct')
        self.assertEqual(compare(first,other),'conflict')
        self.assertEqual(compare(first,unrelated.replace('204','104')),'conflict')

    def test_short_tables_use_strict_table_and_time(self):
        first = hand('button')
        self.assertEqual(compare(first,first),'same')
        self.assertEqual(compare(first,first.replace('123456711','12345612')),'conflict')
        self.assertEqual(compare(first,first.replace('12:00:00','12:00:01')),'conflict')

    def test_stars_signature_unchanged(self):
        parsed,ccy,zone = wpk_import.parse(STARS,'PokerStars')
        self.assertEqual(multi_keys.signature(parsed,ccy,zone),wpk_import._fingerprint(parsed,ccy,zone))

    def test_import_order_promotion_and_repeat(self):
        missing = hand().replace('108: folds\n','').replace('Seat 8: 108 folded before Flop','Seat 8: 108 lost')
        full = rotate(hand()).replace('104 [7h 7c]','108 [Ad 9c]')
        unrelated = re.sub(r'\b10([1-8])\b',r'20\1',rotate(hand('three'))).replace('#201:','#101:')
        unrelated = unrelated.replace('1234563','987654720')
        for originals in ((missing,full,unrelated),(unrelated,full,missing)):
            db = store.connect(':memory:')
            self.addCleanup(db.close)
            multi_store.initialize(db)
            batch = db.execute("INSERT INTO batches(filename,status) VALUES('test','done')").lastrowid
            self.assertCountEqual([record(db,batch,t) for t in originals],['added','added','enriched'])
            self.assertEqual([record(db,batch,t) for t in originals],['duplicates']*3)
            self.assertEqual(db.execute('SELECT count(*),count(DISTINCT site_id),sum(active) FROM hands').fetchone()[:],(2,1,2))
            self.assertEqual(db.execute('SELECT count(*) FROM seats').fetchone()[0],16)
            self.assertEqual(db.execute('SELECT count(*) FROM hand_facts').fetchone()[0],16)
            self.assertEqual(db.execute('SELECT sum(n) FROM card_index').fetchone()[0],16)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
            multi_store.bind(db)
            hits = quick.calculate(db,{},dict(me=['CO'],spot='vs',action='Fold'))
            self.assertEqual(hits['groups'][0][0]['hits'],2)
            self.assertEqual({frozenset(row[0].split()) for row in db.execute(
                "SELECT cards FROM seats JOIN hands ON hid=id WHERE table_name='PKNG1234563' AND cards IS NOT NULL"
            )},{frozenset(('7h','7c')),frozenset(('Ad','9c'))})

    def test_conflicting_view_is_excluded_from_decisions(self):
        db = store.connect(':memory:')
        self.addCleanup(db.close)
        multi_store.initialize(db)
        batch = db.execute("INSERT INTO batches(filename,status) VALUES('test','done')").lastrowid
        self.assertEqual(record(db,batch,hand()),'added')
        self.assertEqual(record(db,batch,rotate(hand()).replace('7c','9c')),'conflicts')
        multi_store.bind(db)
        self.assertEqual(quick.calculate(db,{},dict(spot='all'))['scanned'],0)


def omitted(name):
    seat = name[-1]
    return (hand().replace(name + ': folds\n', '')
            .replace(f'Seat {seat}: {name} folded before Flop', f'Seat {seat}: {name} lost'))


def lead(complete):
    events = ('104: bets ¥4\n105: raises ¥6 to ¥10' if complete else '105: bets ¥10')
    return (hand().partition('104: checks')[0] + events +
            '\n104: raises ¥12 to ¥22\n105: folds\nUncalled bet (¥12) returned to 104\n'
            '104 collected ¥39 from pot\n*** SUMMARY ***\nTotal pot ¥39 | Rake ¥0\nBoard [Ks 7s 2h]\n'
            'Seat 1: 101 folded before Flop\nSeat 2: 102 folded before Flop\nSeat 3: 103 folded before Flop\n'
            'Seat 4: 104 collected (¥39)\nSeat 5: 105 folded on the Flop\n'
            'Seat 6: 106 folded before Flop\nSeat 7: 107 folded before Flop\nSeat 8: 108 folded before Flop')


class CorroboratedViews(unittest.TestCase):
    def conflict(self, first, *copies):
        db = store.connect(':memory:')
        self.addCleanup(db.close)
        multi_store.initialize(db)
        for i,raw in enumerate((first,*copies),1):
            db.execute("INSERT INTO batches(id,filename,status) VALUES(?,'test','done')",(i,))
            self.assertEqual(record(db,i,raw), 'added' if i==1 else 'conflicts')
            if i>1:
                db.execute("INSERT INTO hand_issues VALUES(?,'input',1,'PKNG','101','conflict',?)",
                           (i,zlib.compress(raw.encode(),1)))
        db.execute('INSERT INTO stars VALUES(1)')
        return db

    def test_promotion_keeps_identity_and_updates_only_current_batch_counts(self):
        partial = omitted('106')
        full = rotate(hand()).replace('104 [7h 7c]', '106 [Ad 9c]')
        db = self.conflict(partial,full,partial)
        counts, reasons = Counter(conflicts=1), Counter(conflict=1)
        result = pkng_views.fix_conflicts(db,3,False,counts,reasons,lambda:False)
        self.assertEqual(result, {2:1,3:1})
        self.assertEqual(counts, dict(duplicates=1,conflicts=0,enriched=1,matched=2,resolvedHands=1))
        self.assertFalse(reasons)
        self.assertFalse(pkng_views.fix_conflicts(db,3,False,counts,reasons,lambda:False))
        self.assertEqual(db.execute('SELECT id,batch_id,active FROM hands').fetchone()[:],(1,1,1))
        self.assertEqual(db.execute('SELECT hid FROM stars').fetchone()[0],1)
        self.assertEqual(db.execute('SELECT count(*) FROM hand_issues').fetchone()[0],0)
        self.assertEqual(db.execute('SELECT count(*) FROM hand_facts').fetchone()[0],8)
        self.assertEqual(db.execute('SELECT n FROM card_index').fetchone()[0],8)
        self.assertEqual(db.execute('SELECT count(DISTINCT seat) FROM multi_quick WHERE stage=0').fetchone()[0],8)
        self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        self.assertTrue(multi_keys.archived(db,1,partial))
        self.assertFalse(multi_keys.archived(db,1,partial.replace('7h','8s')))
        self.assertEqual(record(db,3,partial),'duplicates')
        self.assertEqual(record(db,3,full),'duplicates')
        self.assertEqual(store.unpack(db.execute('SELECT raw FROM hands').fetchone()[0]).count('Dealt to '),2)

    def test_lead_requires_an_independent_explicit_bet(self):
        for originals in ((lead(True),lead(False)),(lead(False),lead(True))):
            db = self.conflict(*originals)
            self.assertEqual(pkng_views.fix_conflicts(db,None,False,Counter(),Counter(),lambda:False), {2:1})
            row = db.execute('SELECT active,repairs,original,raw FROM hands').fetchone()
            self.assertEqual((row[0],row[1],store.unpack(row[2])), (1,'',lead(True)))
            self.assertEqual([a['action'] for a in store.actions(row[3]) if a['street']=='flop'],
                             ['bet','raise','raise','fold','return'])
            self.assertTrue(multi_keys.archived(db,1,lead(False)))
            self.assertEqual(record(db,2,lead(False)),'duplicates')
        printed = lead(False).replace('105: bets ¥10','104: checks\n105: bets ¥10')
        db = self.conflict(printed,lead(True))
        self.assertFalse(pkng_views.fix_conflicts(db,None,False,Counter(),Counter(),lambda:False))

    def test_restore_clock_conflict_and_cancel(self):
        long_clock = rotate(hand()).replace('12:00:51','23:50:00')
        with patch.object(multi_keys,'MAX_SKEW_SECONDS',120):
            db = self.conflict(hand(),long_clock)
        with self.assertRaises(InterruptedError):
            pkng_views.fix_conflicts(db,None,False,Counter(),Counter(),lambda:True)
        def interrupt_after_reactivation():
            return db.execute('SELECT active FROM hands').fetchone()[0] == 1
        with self.assertRaises(InterruptedError):
            pkng_views.fix_conflicts(db,None,False,Counter(),Counter(),interrupt_after_reactivation)
        self.assertEqual(db.execute('SELECT count(*) FROM perspectives').fetchone()[0],0)
        self.assertEqual(db.execute('SELECT active FROM hands').fetchone()[0],0)
        self.assertEqual(pkng_views.fix_conflicts(db,None,False,Counter(),Counter(),lambda:False),{2:1})
        self.assertEqual(db.execute('SELECT active FROM hands').fetchone()[0],1)

    def test_alias_conflict_absent_seat_and_contradictory_cards_remain_isolated(self):
        linked = self.conflict(omitted('106'),hand())
        for n in (5,6):
            person = store.identity(str(100+n),None,'WPK','101',n)
            linked.execute('INSERT OR IGNORE INTO players VALUES(?,?,?,?)',person)
            linked.execute("INSERT INTO alias_links VALUES(?,'one')",(person[0],))
        for db in (linked, self.conflict(omitted('106'),omitted('107')),
                   self.conflict(omitted('106'),hand().replace('7h','8s'))):
            self.assertFalse(pkng_views.fix_conflicts(db,None,db is linked,Counter(),Counter(),lambda:False))
            self.assertEqual(db.execute('SELECT active FROM hands').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM hand_issues').fetchone()[0],1)

    def test_standalone_repair_preview_apply_and_reimport(self):
        import cash_repair
        db = self.conflict(lead(False), lead(True))
        with db:
            db.execute('UPDATE batches SET seen=1,added=(id=1),conflicts=(id=2)')
        preview = cash_repair.repair(db)
        self.assertEqual((preview['restored'],preview['resolved'],preview['added']), (1,1,0))
        self.assertFalse(preview['changed'])
        self.assertEqual(db.execute('SELECT active FROM hands').fetchone()[0],0)
        self.assertEqual(db.execute('SELECT count(*) FROM hand_issues').fetchone()[0],1)
        applied = cash_repair.repair(db,dry_run=False)
        self.assertTrue(applied['changed'])
        self.assertEqual((applied['restored'],applied['resolved'],applied['added']), (1,1,0))
        self.assertEqual([tuple(r) for r in db.execute(
            'SELECT seen,added,duplicates,conflicts FROM batches ORDER BY id')], [(1,1,0,0),(1,0,1,0)])
        self.assertEqual(db.execute('SELECT count(*),sum(active) FROM hands').fetchone()[:],(1,1))
        self.assertFalse(cash_repair.repair(db,dry_run=False)['changed'])
        self.assertEqual(record(db,2,lead(False)),'duplicates')

    def test_undone_batch_cannot_supply_the_missing_view(self):
        db = self.conflict(lead(False), lead(True))
        db.execute("UPDATE batches SET status='undone' WHERE id=2")
        self.assertFalse(pkng_views.fix_conflicts(db,None,False,Counter(),Counter(),lambda:False))
        self.assertEqual(db.execute('SELECT active FROM hands').fetchone()[0],0)

    def test_live_writer_reconciles_and_reimports_both_orders(self):
        import wpk_archive
        for originals in ((lead(True),lead(False)),(lead(False),lead(True)),
                          (hand(),omitted('106')),(omitted('106'),hand())):
            db = store.connect(':memory:')
            self.addCleanup(db.close)
            multi_store.initialize(db)
            def write(views):
                stream = (('fixture',raw) for raw in views)
                with patch.object(wpk_archive,'iter_texts',return_value=stream):
                    return multi_store.write(db,Path('fixture.txt'),None,lambda _:None,lambda:False,'all')
            first = write(originals)
            self.assertEqual([first[k] for k in ('seen','added','duplicates','errors','conflicts','resolvedHands')],
                             [2,1,1,0,0,1])
            second = write(reversed(originals))
            self.assertEqual([second[k] for k in ('seen','added','duplicates','errors','conflicts','matched')],
                             [2,0,2,0,0,0])
            self.assertEqual(db.execute('SELECT count(*),sum(active) FROM hands').fetchone()[:],(1,1))
            self.assertEqual(db.execute('SELECT count(*) FROM perspectives').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM hand_issues').fetchone()[0],0)


if __name__=='__main__':
    unittest.main()
