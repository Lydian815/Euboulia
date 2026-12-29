"""End-to-end local import tests. Fixtures are invented, including table names."""
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Run with the embedded Python of the build under test (native SQLite modules).
build = Path(sys.executable).resolve().parents[1]
if (build/'wpk_import.py').is_file():
    sys.path.insert(0, str(build))
    import workspace
    import wpk_import
from wpk_parser_test import walk, allin, eight
import stars_parser
import wpk_import


def stars():
    return """PokerStars Hand #900001: Hold'em No Limit ($1/$2 USD) - 2026/01/02 3:04:05 ET
Table 'Comet' 6-max Seat #5 is the button
Seat 1: Nova Ace ($40 in chips)
Seat 4: Boreal ($50 in chips)
Seat 5: Cygnus ($60 in chips)
Nova Ace: posts small blind $1
Boreal: posts big blind $2
*** HOLE CARDS ***
Dealt to Cygnus [Ac Jc]
Cygnus: raises $4 to $6
Nova Ace: folds
Boreal: calls $4
*** FLOP *** [6d 7s 9c]
Boreal: checks
Cygnus: bets $5
Boreal: folds
Uncalled bet ($5) returned to Cygnus
Cygnus collected $12.50 from pot
Cygnus: doesn't show hand
*** SUMMARY ***
Total pot $13 | Rake $0.50
Board [6d 7s 9c]
Seat 1: Nova Ace (small blind) folded before Flop
Seat 4: Boreal (big blind) folded on the Flop
Seat 5: Cygnus (button) collected ($12.50)"""


def zoom():
    return (stars().replace('Hand #900001', 'Zoom Hand #900005')
            .replace(' USD)', ')').replace(' ET', ' CET [2026/01/01 21:04:05 ET]'))


def pms():
    return (stars().replace("Table 'Comet'", "Table 'PMS789'").replace(' USD)', ')')
            .replace(' ET\n', '\n').replace('Cygnus collected', '*** SHOWDOWN *** \nCygnus collected')
            .replace('Rake $0.50', 'Rake $0.25 | Jackpot $0.25 | Bingo $0 | Fortune $0 | Tax $0'))


def heads_up():
    return """PokerStars Zoom Hand #900006: Hold'em No Limit ($1/$2 USD) - 2026/01/02 03:04:05 UTC
Table 'Corona' 2-max Seat #1 is the button
Seat 1: Alfa ($20 in chips)
Seat 2: Beta ($20 in chips)
Alfa: posts small blind $1
Beta: posts big blind $2
*** HOLE CARDS ***
Dealt to Alfa [Ac Ah]
Alfa: raises $18 to $20 and is all-in
Beta: calls $18 and is all-in
*** FLOP *** [6d 7s 9c]
*** TURN *** [6d 7s 9c] [Js]
*** RIVER *** [6d 7s 9c Js] [Qs]
*** SHOW DOWN ***
Alfa: shows [Ac Ah] (a pair of Aces)
Beta: mucks hand
Alfa collected $39 from pot
*** SUMMARY ***
Total pot $40 | Rake $1
Board [6d 7s 9c Js Qs]
Seat 1: Alfa (button) (small blind) showed [Ac Ah] and won ($39) with a pair of Aces
Seat 2: Beta (big blind) mucked [8c 8s]"""


class Trial(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.library = wpk_import.TrialLibrary(self.root)
        self.source = self.root/'sample.txt'

    def call(self, op, **body):
        if op in ('preview', 'import'):
            body.setdefault('path',str(self.source))
        return self.library.handle('wpk-'+op,body,threading.Event(),Path)

    def write(self,*records):
        self.source.write_bytes(('\ufeff'+'\r\n\r\n'.join(records)).encode())

    def test_mixed_preview_limit_and_currency(self):
        self.write('Poker Hand #gg: other',pms(),walk(),stars(),zoom(),heads_up())
        p = self.call('preview')
        self.assertEqual((p['gg'],p['pms'],p['wpk'],p['stars'],p['valid']), (1,1,1,3,5))
        self.assertFalse(self.library.path.exists())
        s = self.call('import', format='PokerStars',limit=1)
        self.assertEqual((s['selected'],s['added'],s['truncated']), (1,1,True))
        s = self.call('import')
        self.assertEqual((s['added'],s['duplicates'],s['errors']), (4,1,0))
        self.assertEqual(self.call('list',site='#900001')['total'],3)
        self.assertEqual(self.call('list',format='PKNG',site='900001')['total'],1)
        self.assertEqual(self.call('status')['ready'],5)
        for row in self.call('list')['rows']:
            h = self.call('hand', id=row['id'])
            if h['platform']=='PMS':
                self.assertEqual((h['currency'],h['zone'],h['rake'],h['fees']),('$','',.25,.5))
                self.assertFalse(any(p['showdown'] for p in h['participants']))
            if h['site']=='900005':
                self.assertEqual((h['ts'], h['zone']),('2026-01-02 03:04:05','CET'))
            self.assertAlmostEqual(sum(p['net'] for p in h['participants'])*h['bb'],-h['fees'])
            self.assertAlmostEqual(sum(a['amount']*(-1 if a['action']=='return' else 1) for a in h['actions']),h['pot'])
        self.assertEqual(self.call('import')['added'],0)

    def test_wpk_views_conflict_and_origins(self):
        self.write(walk(),walk().replace('101 [As Ah]','102 [2s 2c]'))
        s = self.call('import')
        self.assertEqual((s['added'],s['duplicates'],s['readyDelta']), (1,1,1))
        h = self.call('hand',id=1)
        self.assertEqual(sum(bool(p['dealt']) for p in h['participants']),1)
        self.assertIsNone(h['participants'][1]['cards'])
        self.write(walk().replace('101 [As Ah]','102 [As 3d]'))
        s = self.call('import')
        self.assertEqual((s['conflicts'],s['readyDelta']),(1,-1))
        self.assertEqual(self.call('status')['ready'],0)
        self.assertEqual(self.call('list',issues=True)['total'],3)
        with self.assertRaises(ValueError):
            self.call('hand',id=1)
        self.assertEqual(self.call('hand',issues=True,id=1)['raw'],walk())

    def test_recover_invalid_after_upgrade(self):
        self.write(pms())
        with patch.object(stars_parser,'parse',side_effect=ValueError('unsupported_pms')):
            self.assertEqual(self.call('import')['errors'],1)
        self.assertEqual(self.call('import')['added'],1)
        self.assertEqual(self.call('status')['issues'],0)
        self.assertEqual(self.call('hand',id=1)['platform'],'PMS')

    def test_atomic_cancel_and_bad_crc(self):
        self.write(allin(),walk())
        event = threading.Event()
        save = wpk_import._save
        def cancel(*args):
            result = save(*args)
            event.set()
            return result
        with patch.object(wpk_import,'_save',cancel),self.assertRaises(InterruptedError):
            self.library.handle('wpk-import',dict(path=str(self.source)),event,Path)
        self.assertEqual(self.call('status')['ready'],0)
        self.source = self.root/'two.zip'
        with zipfile.ZipFile(self.source,'w') as z:
            z.writestr('a.txt',walk())
            z.writestr('b.txt',stars())
        self.source.write_bytes(self.source.read_bytes().replace(b'Cygnus',b'CygNus',1))
        with self.assertRaises((ValueError,zipfile.BadZipFile)):
            self.call('import')
        self.assertEqual(self.call('status')['ready'],0)

    def test_game_header_encoding_and_explicit_pms(self):
        for c,sym in (('EUR','€'),('GBP','£')):
            raw = stars().replace('$',sym).replace('USD',c).replace('Hand #','Game #')
            self.source.write_bytes(raw.encode('cp1252'))
            self.assertEqual(self.call('preview')['valid'],1)
        raw = pms().replace('$2)', '$2 USD)').replace('3:04:05','3:04:05 UTC')
        self.write(raw)
        self.assertEqual(self.call('import')['added'],1)
        h = self.call('hand',id=1)
        self.assertEqual((h['currency'],h['zone']),('USD','UTC'))

    def test_original_and_delayed_refund(self):
        self.write(allin(),eight(),heads_up())
        self.assertEqual(self.call('import')['readyDelta'],3)
        h = self.call('hand',id=1)
        self.assertEqual(h['raw'],allin())
        self.assertEqual([a['street'] for a in h['actions'] if a['action']=='return'],['preflop'])
        self.assertEqual([p['position'] for p in self.call('hand',id=2)['participants']],
                         ['BTN','SB','BB','ST','UTG','LJ','HJ','CO'])
        self.assertEqual(self.call('hand',id=3)['participants'][0]['made'],'one_pair')
        self.assertIsNone(self.call('hand',id=3)['participants'][1]['dealt'])

    def test_reject_impossible_payout_seat_cards_or_syntax(self):
        for broken in [heads_up().replace('8c 8s','Ac 8s'), heads_up().replace('8c 8s','bad text'),
                       heads_up().replace('pot $40 |','pot $40 Main pot $70. Side pot $1. |'),
                       stars().replace('(button)','(big blind)'), stars().replace('calls $4','calls $3'),
                       stars().replace('Rake $0.50','Rake $0.99'), stars().replace('USD','GBP'),
                       stars().replace(' USD','').replace(' ET',''), stars().replace('USD','CNY')]:
            with self.subTest(broken=broken[:60]),self.assertRaises(ValueError):
                stars_parser.parse(broken)

    @unittest.skipUnless((build/'wpk_import.py').is_file(), 'Run with the built WPK preview')
    def test_workspace_gg_unchanged(self):
        home = self.root/'isolated'
        app = workspace.Workspace(home)
        self.addCleanup(app.stop)
        before = app.call('meta',{})
        self.write(walk(),pms(),stars())
        self.assertEqual(app.call('wpk-import',dict(path=str(self.source)))['added'],3)
        after = app.call('meta',{})
        for key in ('library','generation','hands','sources'):
            self.assertEqual(before[key],after[key])
        self.assertEqual(app.call('wpk-status',{})['ready'],3)


if __name__=='__main__':
    unittest.main()
