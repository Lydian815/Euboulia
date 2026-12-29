"""Synthetic GG NLHE tournament fixtures only. No player history is required."""
from contextlib import closing
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import evmath
import mtt_import
import multi_store
import store


def pack(*members):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in members:
            archive.writestr(name, data)
    return out.getvalue()


def walk(site=1):
    return f"""Poker Hand #TM{site}: Tournament #1001, Demo $1 Hold'em No Limit - Level3(50/100(10)) - 2026/01/02 03:04:05
Table 'A' 9-max Seat #1 is the button
Seat 1: Hero (2,000 in chips)
Seat 3: Alice (1,000 in chips)
Seat 6: Bob (800 in chips)
Seat 7: Away (100 in chips) is sitting out
Alice: posts the ante 10
Hero: posts the ante 10
Bob: posts the ante 10
Alice: posts small blind 50
Bob: posts big blind 100
*** HOLE CARDS ***
Dealt to Hero [Ah Ac]
Dealt to Alice
Dealt to Bob
Hero: raises 100 to 200
Alice: folds
Bob: folds
Uncalled bet (100) returned to Hero
*** SHOWDOWN ***
Hero collected 280 from pot
*** SUMMARY ***
Total pot 280 | Rake 0 | Jackpot 0 | Bingo 0 | Fortune 0 | Tax 0
Seat 1: Hero (button) collected (280)
Seat 3: Alice (small blind) folded before Flop
Seat 6: Bob (big blind) folded before Flop
Seat 7: Away is sitting out"""


def side():
    return """Poker Hand #TM20: Tournament #2002, Example Hold'em No Limit - Level2(50/100(10)) - 2026/01/02 03:05:06
Table 'B' 6-max Seat #1 is the button
Seat 1: Hero (1,010 in chips)
Seat 2: Alice (110 in chips)
Seat 3: Bob (60 in chips)
Hero: posts the ante 10
Alice: posts the ante 10
Bob: posts the ante 10
Alice: posts small blind 50
Bob: posts big blind 50
*** HOLE CARDS ***
Dealt to Hero [Kh Kc]
Hero: calls 100
Alice: calls 50 and is all-in
Alice: shows [7c 7h]
Bob: shows [Ad Ah]
Hero: shows [Kh Kc]
*** FLOP *** [2c 3d 4s]
*** TURN *** [2c 3d 4s] [8c]
*** RIVER *** [2c 3d 4s 8c] [Td]
*** SHOWDOWN ***
Bob collected 180 from pot
Hero collected 100 from pot
*** SUMMARY ***
Total pot 280 | Rake 0
Board [2c 3d 4s 8c Td]
Seat 1: Hero (button) showed [Kh Kc] and won (100)
Seat 2: Alice (small blind) showed [7c 7h] and lost
Seat 3: Bob (big blind) showed [Ad Ah] and won (180)"""


class TournamentImport(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = store.connect(':memory:')
        self.addCleanup(self.db.close)
        mtt_import.initialize(self.db)

    def load(self, path, limit=None, cancel=lambda: False):
        return mtt_import.write(self.db, path, limit, lambda _: None, cancel)

    def single(self, text):
        path = self.root / 'hands.TXT'
        path.write_text(text, encoding='utf8', newline='')
        return self.load(path)

    def one(self, sql):
        return tuple(self.db.execute(sql).fetchone())

    def test_chips_antes_refund_original_and_indexes(self):
        text = walk().replace('\n', '\r\n')
        self.assertEqual(self.single(text)['added'], 1)
        self.assertEqual(self.one('SELECT tournament,title,level,sb,bb,ante FROM mtt_hands'),
                         ('1001', 'Demo $1', 3, 50, 100, 10))
        self.assertEqual(self.one('SELECT source,site_id,currency,bb,pot,rake,balanced FROM hands'),
                         ('GG MTT', 'TM1', 'CHIPS', 100, 280, 0, 1))
        raw, original = self.one('SELECT raw,original FROM hands')
        self.assertEqual(store.unpack(original), text)
        self.assertEqual(store.actions(raw)[-1]['amount'], 100)
        self.assertEqual(self.one('SELECT count(*),sum(net) FROM seats'), (3, 0))
        self.assertEqual(self.one('SELECT stack,net,ev,position FROM seats WHERE seat=1'),
                         (2000, 170, 170, 'BTN'))
        self.assertEqual(self.one('SELECT paid FROM hand_facts WHERE seat=1'), (110,))
        self.assertEqual(self.one('SELECT before,sunk FROM multi_quick WHERE seat=1'), (18000, 1000))
        for table in ('card_index', 'mtt_decisions'):
            self.assertEqual(self.one(f'SELECT count(*) FROM {table}'), (1,))
        self.assertEqual(self.db.execute('PRAGMA foreign_key_check').fetchall(), [])
        store.undo(self.db, 1)
        self.assertEqual(self.one('SELECT count(*) FROM mtt_hands'), (0,))
        self.assertEqual(self.one('SELECT count(*) FROM mtt_decisions'), (0,))

    def test_nested_zip_folder_limit_and_duplicate_names(self):
        (self.root / 'one.ZIP').write_bytes(pack(('hands.txt', walk(1)), ('._bad.zip', b'junk')))
        sub = self.root / 'sub'
        sub.mkdir()
        (sub / 'two.zip').write_bytes(pack(('child.ZIP', pack(('hands.TXT', walk(2)+'\n\n'+walk(1))))))
        (sub / 'other.txt').write_text("Poker Hand #RC99: Hold'em No Limit\n\n"+walk(3), encoding='utf8')
        sample = mtt_import.preview(self.root, None, self.root)['sample']
        self.assertEqual((sample['mtt'], sample['valid'], sample['archives'], sample['ignored']), (4, 4, 3, 1))
        self.assertEqual(self.load(self.root, 2)['seen'], 2)
        self.assertEqual(self.load(self.root)['seen'], 4)
        result = self.load(self.root)
        self.assertEqual((result['added'], result['duplicates'], result['errors']), (0, 4, 0))
        self.assertEqual(self.one('SELECT count(*) FROM mtt_hands'), (3,))

    def test_short_blind_side_pots_and_chip_ev(self):
        # Deterministic equity stub verifies main/side amounts and dead cards.
        text = (side().replace('Hero (1,010', 'Hero (110')
                .replace('Hero: calls 100', 'Hero: calls 100 and is all-in'))
        with patch.object(evmath, 'equity', side_effect=[(.25, .25, .5), (.5, .5)]) as eq:
            self.assertEqual(self.single(text)['added'], 1)
        self.assertEqual(eq.call_count, 2)
        self.assertEqual(eq.call_args_list[1].args[2], evmath.cards('Ad Ah'))
        self.assertEqual(self.one('SELECT net,ev FROM seats WHERE seat=1'), (-10, -15))
        self.assertEqual(self.one('SELECT net,ev,vpip,pfr FROM seats WHERE seat=3'), (120, 30, None, None))
        self.assertEqual(self.one('SELECT sum(net),sum(ev) FROM seats'), (0, 0))
        self.assertEqual(self.one('SELECT before,can_raise FROM multi_quick WHERE seat=1'), (13000, 0))
        events = json.loads(zlib.decompress(self.one('SELECT events FROM card_index')[0]))
        self.assertNotIn('1', events)

    def test_short_ante_auto_fold_is_not_a_decision(self):
        text = (walk().replace('Bob (800', 'Bob (8').replace('Bob: posts the ante 10', 'Bob: posts the ante 8')
                .replace('Bob: posts big blind 100', 'Bob: posts big blind 0')
                .replace('Uncalled bet (100)', 'Uncalled bet (150)').replace('280', '128'))
        self.assertEqual(self.single(text)['added'], 1)
        self.assertEqual(self.one('SELECT net,vpip,pfr FROM seats WHERE seat=6'), (-8, None, None))
        self.assertEqual(self.one('SELECT count(*) FROM multi_quick WHERE seat=6'), (0,))
        self.assertEqual(self.one('SELECT before FROM multi_quick WHERE seat=1'), (7800,))
        self.assertEqual(self.one('SELECT count(*) FROM multi_quick WHERE seat=1 AND can_raise=1'), (1,))
        events = json.loads(zlib.decompress(self.one('SELECT events FROM card_index')[0]))
        self.assertNotIn('6', events)
        self.assertNotIn(6, self.one('SELECT events FROM mtt_decisions')[0][::3])

    def test_invalid_records_quarantined_and_cash_isolated(self):
        text = '\n\n'.join([walk(), walk(2).replace('Total pot 280', 'Total pot 281'),
                             walk(3).replace('Ah Ac', 'Ah Ah'),
                             walk(4).replace('ante 10', 'ante 9', 1),
                             walk(5).replace("Hold'em No Limit", "Omaha Pot Limit")])
        batch = self.single(text)
        self.assertEqual((batch['added'], batch['errors']), (1, 4))
        self.assertEqual(self.one('SELECT count(*) FROM hand_issues'), (4,))
        self.assertEqual(self.one('SELECT count(*) FROM mtt_hands'), (1,))
        with self.assertRaises(ValueError):
            self.single("Poker Hand #RC99: Hold'em No Limit")
        with self.assertRaises(ValueError):
            store.parse(walk())
        with closing(store.connect(':memory:')) as db:
            multi_store.initialize(db)
            with self.assertRaises(ValueError):
                mtt_import.write(db, self.root, None, lambda _: None, lambda: False)

    def test_metadata_conflict_and_cancellation(self):
        self.assertEqual(self.single(walk())['added'], 1)
        self.assertEqual(self.single(walk().replace('#1001', '#1002'))['conflicts'], 1)
        self.assertEqual(self.one('SELECT active FROM hands'), (0,))
        (self.root/'more.txt').write_text(walk(8)+'\n'+walk(9), encoding='utf8')
        cancel = lambda: self.one('SELECT count(*) FROM mtt_hands')[0] > 1
        with self.assertRaises(InterruptedError):
            self.load(self.root, cancel=cancel)
        self.assertEqual(self.one('SELECT count(*) FROM mtt_hands'), (1,))


if __name__ == '__main__':
    unittest.main()
