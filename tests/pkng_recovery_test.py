"""No real accounts or histories. Assert strict ledger and cross-view recovery."""
from pathlib import Path
import sys,unittest
from unittest.mock import patch
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parent))
from multi_cash_test import WPK
import store, multi_store, wpk_parser, pkng_recovery


def missing():
    return (WPK.replace('105: bets ¥5\n','').replace('¥28','¥24')
            .replace('¥29 | Rake ¥1','¥24 | Rake ¥0'))


def ambiguous():
    return WPK.split('105: raises')[0].replace('108 (¥200','108 (¥40')+"""105: folds
106: folds
107: folds
101: raises ¥12 to ¥16
102: folds
103: folds
104: folds
108: raises ¥24 to ¥40 and is all-in
101: folds
Uncalled bet (¥24) returned to 108
108 collected ¥39 from pot
*** SUMMARY ***
Total pot ¥39 | Rake ¥0
Seat 1: 101 folded before Flop
Seat 2: 102 folded before Flop
Seat 3: 103 folded before Flop
Seat 4: 104 folded before Flop
Seat 5: 105 folded before Flop
Seat 6: 106 folded before Flop
Seat 7: 107 folded before Flop
Seat 8: 108 collected (¥39)"""


def load(db,*hands):
    with patch('wpk_archive.iter_texts',return_value=(('test.txt',h) for h in hands)):
        return multi_store.write(db,Path('test.txt'),None,lambda progress:None,lambda:False,'all')


class Recover(unittest.TestCase):
    def test_missing_bet_and_truncated_pot(self):
        flags=[]
        hand,_,seats,_=wpk_parser.parse(missing(),repairs=flags)
        self.assertIn('flop_bet:5',flags)
        self.assertIn('105: bets $5.00',store.unpack(hand[4]))
        self.assertEqual(hand[7],29)
        self.assertEqual(sum(s[4] for s in seats),0)
        with self.assertRaises(ValueError):
            wpk_parser.parse(missing().replace('¥24','¥23'))

    def test_different_legal_sequences_cannot_be_guessed(self):
        with self.assertRaises(ValueError) as ex:wpk_parser.parse(ambiguous())
        self.assertEqual(pkng_recovery.diagnose(ambiguous(),str(ex.exception)),'ambiguous_price')
        possible=list(pkng_recovery._variants(ambiguous()))
        self.assertGreaterEqual(len(possible),2)
        self.assertEqual(len({tuple(r[4] for r in x[2]) for x in possible}),1)

    def test_other_viewpoint_in_either_order(self):
        lost=ambiguous()
        complete=lost.replace('101: raises ¥12','108: raises ¥4 to ¥8\n101: raises ¥8')
        for first,second in ((lost,complete),(complete,lost)):
            with closing(store.connect(':memory:')) as db:
                multi_store.initialize(db)
                previous=load(db,first)
                self.assertEqual(previous['errors'],int(first==lost))
                self.assertEqual(load(db,second)['matched'],1)
                self.assertEqual(db.execute('SELECT count(*) FROM hands').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM hand_issues').fetchone()[0],0)
                self.assertEqual(db.execute('SELECT count(*) FROM perspectives').fetchone()[0],1)

    def test_same_number_is_insufficient(self):
        lost=ambiguous()
        complete=lost.replace('101: raises ¥12','108: calls ¥4\n101: raises ¥12')
        with closing(store.connect(':memory:')) as db:
            multi_store.initialize(db)
            job=load(db,lost,complete.replace('PKNGtest','PKNGelse'))
            self.assertEqual((job['added'],job['errors'],job['matched']),(1,1,0))

    def test_alias_collision_rolls_back_one_record(self):
        with closing(store.connect(':memory:')) as db:
            multi_store.initialize(db)
            members=wpk_parser.parse(WPK)[1][:2]
            db.executemany('INSERT INTO players VALUES(?,?,?,?)',members)
            db.executemany('INSERT INTO alias_links VALUES(?,?)',[(row[0],'same') for row in members])
            good=WPK.replace('101','999')
            job=load(db,WPK,good)
            self.assertEqual((job['added'],job['errors']),(1,1))
            self.assertEqual(db.execute('SELECT count(*) FROM seats').fetchone()[0],8)
            self.assertEqual(db.execute('SELECT reason FROM hand_issues').fetchone()[0],'same_hand_alias_conflict')
            self.assertEqual(list(db.execute('PRAGMA foreign_key_check')),[])


if __name__=='__main__':unittest.main()
