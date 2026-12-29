"""Exercise the cash library through the same Workspace API as the desktop UI.

Run with the staged runtime/python.exe to test a packaged build, or with
Python from the source checkout. No player database or network is needed.
"""
from contextlib import closing
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

STAGED = Path(sys.executable).resolve().parents[1]
SOURCE = Path(__file__).resolve().parents[1] / 'app'
sys.path.insert(0, str(STAGED if (STAGED / 'multi_store.py').is_file() else SOURCE))
import multi_store
import store
import workspace


# All three sites deliberately use the same hand number. Use different blind
# levels so summing the original amounts would give the wrong result.
WPK = """PokerStars Hand #101: Hold'em No Limit (¥1/¥2 CNY) - 2026/01/01 12:00:00 UTC
Table 'PKNGtest' 8-max Seat #1 is the button
Seat 1: 101 (¥200 in chips)
Seat 2: 102 (¥200 in chips)
Seat 3: 103 (¥200 in chips)
Seat 4: 104 (¥200 in chips)
Seat 5: 105 (¥50 in chips)
Seat 6: 106 (¥200 in chips)
Seat 7: 107 (¥200 in chips)
Seat 8: 108 (¥200 in chips)
102: posts small blind ¥1
103: posts big blind ¥2
104: posts straddle ¥4
*** HOLE CARDS ***
Dealt to 104 [7h 7c]
105: raises ¥4 to ¥8
106: folds
107: folds
108: folds
101: folds
102: folds
103: folds
104: calls ¥4
*** FLOP *** [Ks 7s 2h]
104: checks
105: bets ¥5
104: calls ¥5
*** TURN *** [Ks 7s 2h] [9d]
104: checks
105: checks
*** RIVER *** [Ks 7s 2h 9d] [Qs]
104: checks
105: bets ¥21.75
104: folds
Uncalled bet (¥21.75) returned to 105
105 collected ¥28 from pot
*** SUMMARY ***
Total pot ¥29 | Rake ¥1
Board [Ks 7s 2h 9d Qs]
Seat 1: 101 folded before Flop
Seat 2: 102 folded before Flop
Seat 3: 103 folded before Flop
Seat 4: 104 folded on the River
Seat 5: 105 collected (¥28)
Seat 6: 106 folded before Flop
Seat 7: 107 folded before Flop
Seat 8: 108 folded before Flop"""

PMS = """PokerStars Hand #101: Hold'em No Limit ($1/$2) - 2026/01/02 3:04:05
Table 'PMS789' 6-max Seat #5 is the button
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
*** SHOWDOWN ***
Cygnus collected $12.50 from pot
Cygnus: doesn't show hand
*** SUMMARY ***
Total pot $13 | Rake $0.25 | Jackpot $0.25 | Bingo $0 | Fortune $0 | Tax $0
Board [6d 7s 9c]
Seat 1: Nova Ace (small blind) folded before Flop
Seat 4: Boreal (big blind) folded on the Flop
Seat 5: Cygnus (button) collected ($12.50)"""

STARS = """PokerStars Zoom Hand #101: Hold'em No Limit ($0.50/$1 USD) - 2026/01/02 13:04:05 ET
Table 'Stars 6' 6-max Seat #5 is the button
Seat 1: Opal ($40 in chips)
Seat 4: Mint ($50 in chips)
Seat 5: Ruby ($60 in chips)
Opal: posts small blind $0.50
Mint: posts big blind $1
*** HOLE CARDS ***
Dealt to Ruby [Ac Jc]
Ruby: raises $2 to $3
Opal: folds
Mint: calls $2
*** FLOP *** [6d 7s 9c]
Mint: checks
Ruby: bets $3
Mint: folds
Uncalled bet ($3) returned to Ruby
Ruby collected $6.40 from pot
*** SUMMARY ***
Total pot $6.50 | Rake $0.10
Board [6d 7s 9c]
Seat 1: Opal (small blind) folded before Flop
Seat 4: Mint (big blind) folded on the Flop
Seat 5: Ruby (button) collected ($6.40)"""


class CashWorkspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='cash-test-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ws = workspace.Workspace(self.root / 'home')
        self.addCleanup(self.ws.stop)
        self.ws.call('library-new', dict(name='Cash', multi=True))
        self.db_path = self.ws.path(self.ws.current)
        inner = BytesIO()
        with zipfile.ZipFile(inner, 'w') as archive:
            archive.writestr('zoom.txt', STARS)
        mixed = self.root / 'mixed.zip'
        with zipfile.ZipFile(mixed, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('wpk/cash.txt', WPK + '\n\n' + PMS)
            archive.writestr('stars.zip', inner.getvalue())
        self.request = dict(path=str(mixed), format='all', limit=None)
        self.initial = self.run_import(self.request)
        self.assertEqual(self.initial['added'], 3, self.initial)

    def run_import(self, request):
        self.ws.call('import', request)
        self.ws.worker.join(15)
        job = self.ws.job()
        self.assertEqual(job['state'], 'done', job)
        self.assertEqual((job['errors'], job['conflicts']), (0, 0), job)
        return job

    def read(self, op, scope=None, **data):
        return self.ws.call(op, dict(scope=scope or {}, **data))

    def snapshot(self):
        with closing(store.connect(self.db_path)) as db:
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
            return {name: db.execute('SELECT count(*) FROM ' + name).fetchone()[0]
                    for name in ('hands', 'seats', 'players', 'hand_facts', 'card_index',
                                 'multi_quick', 'hand_issues', 'perspectives')}

    def test_nested_zip_preview_replay_and_folder_dedup(self):
        scan = self.ws.call('preflight', self.request)['sample']
        self.assertEqual([scan[k] for k in ('wpk', 'pms', 'stars', 'valid', 'errors')], [1, 1, 1, 3, 0])
        meta = self.ws.meta()
        self.assertTrue(meta['multi'])
        self.assertEqual((meta['hands'], meta['player_hands'], meta['straddled']), (3, 14, 1))
        originals = {'WPK': WPK, 'PMS': PMS, 'PokerStars': STARS}
        self.assertEqual(set(meta['sources']), set(originals))
        rows = self.read('hands')['rows']
        self.assertEqual({r['site_id'] for r in rows}, {'101'})
        for source, text in originals.items():
            row = next(r for r in rows if r['source'] == source)
            replay = self.ws.call('hand', dict(id=row['id'], pid=row['pid']))
            self.assertEqual(replay['original'].strip(), text)
        before = self.snapshot()
        folder = self.root / 'repeat'
        (folder / 'sub').mkdir(parents=True)
        for source, text in originals.items():
            (folder / 'sub' / (source + '.txt')).write_text(text, encoding='utf-8')
        repeated = self.run_import(dict(self.request, path=str(folder)))
        self.assertEqual((repeated['added'], repeated['duplicates']), (0, 3))
        self.assertEqual(self.snapshot(), before)

    def test_profit_fees_and_drilldowns(self):
        chart = self.read('overview')
        fees = self.read('chart-fees')
        table = self.read('profit-table')
        # WPK 1/2, PMS (.25 + .25)/2, PokerStars .10/1, in BB.
        self.assertAlmostEqual(fees['base'], .725)
        self.assertAlmostEqual(fees['extra'], .125)
        self.assertEqual((fees['players'], fees['covered']), (14, 14))
        self.assertEqual((chart['hands'], chart['player_hands']), (3, 14))
        self.assertAlmostEqual(chart['net'], -.85)
        self.assertAlmostEqual(chart['ev'], chart['net'])
        self.assertAlmostEqual(chart['bb100'], -85 / 14)
        self.assertAlmostEqual(chart['points'][-1]['net'], chart['net'])
        self.assertAlmostEqual(table['summary']['rake100'], 85 / 14)
        self.assertEqual(len(table['stakes']), 3)
        for dim in ('source', 'stakes', 'position', 'month'):
            self.assertEqual(sum(r['players'] for r in table[dim]), 14)
            self.assertAlmostEqual(sum(r['netBB'] for r in table[dim]), -.85)
            self.assertAlmostEqual(sum(r['rake'] for r in table[dim]), .85)
        for source, net in [('WPK', -.5), ('PMS', -.25), ('PokerStars', -.1)]:
            self.assertAlmostEqual(self.read('overview', {'source': source})['net'], net)
        # Observer files can belong to another player. Use the selected
        # roster instead of treating every exposed card as the user's Hero.
        ids = [r['pid'] for r in self.read('hands')['rows']
               if r['player'] in ('104', 'Cygnus', 'Ruby')]
        hero = dict(subject={'ids': ids})
        chart = self.read('overview', hero)
        self.assertEqual(chart['player_hands'], 3)
        self.assertAlmostEqual(chart['net'], -6.5 + 3.25 + 3.4)
        paid = self.read('chart-fees', hero)
        self.assertAlmostEqual(paid['base'], .5 * 13 / 29 + .125 * 6 / 13 + .1 * 3 / 6.5)
        self.assertAlmostEqual(paid['extra'], .125 * 6 / 13)
        self.assertAlmostEqual(self.read('profit-table', hero)['summary']['rake'],
                               paid['base'] + paid['extra'])
        st = dict(source='WPK', positions=['ST'])
        self.assertAlmostEqual(self.read('chart-fees', st)['base'], 13 / 29 / 2)
        pms = self.read('chart-fees', dict(source='PMS', positions=['BB']))
        self.assertAlmostEqual(pms['base'], .125 * 6 / 13)
        self.assertAlmostEqual(pms['extra'], .125 * 6 / 13)
        with self.assertRaises(ValueError):
            self.read('overview', {'unit': 'USD'})

    def test_popup_quick_and_manual_straddle_line(self):
        card = self.read('basic-stats')
        self.assertEqual((card['players'], card['eight'], card['straddled']), (14, 1, 1))
        self.assertAlmostEqual(card['profit'], -.85)
        for metric, spot, action in [('three', 'vs', '3-Bet'), ('rfi', 'open', 'RFI')]:
            quick = self.read('quick', request=dict(spot=spot, action=action))
            self.assertTrue(quick['indexed'])
            total = quick['groups'][0][0]
            self.assertEqual([total['hits'], total['n']], card['stats'][metric])
        self.assertEqual(card['stats']['three.ST'], [0, 1])
        self.assertEqual(card['stats']['vpip.ST'], [1, 1])
        self.assertEqual(card['stats']['pfr.ST'], [0, 1])
        st = dict(source='WPK', positions=['ST'])
        popup = self.read('basic-stats', st)
        self.assertEqual(popup['stats']['srp.callcb.flop'], [1, 1])
        response = self.read('quick', st, request=dict(stage=1, spot='v1', action='Call', relative='OOP'))
        proof = response['hands'][0]
        self.assertEqual((proof['pos'], proof['board']), ('ST', 'Ks 7s 2h'))
        quick = response['groups'][0][0]
        self.assertEqual((quick['net'], quick['profit']), (-6.5, -2.5))
        steps = [dict(street=street, actor=actor, action=action) for street, actor, action in (
            ('flop', 'caller', 'check'), ('flop', 'opener', 'bet'), ('flop', 'caller', 'call'),
            ('turn', 'caller', 'check'), ('turn', 'opener', 'check'),
            ('river', 'caller', 'check'), ('river', 'opener', 'bet'), ('river', 'caller', 'fold'))]
        steps[1]['potPct'] = [25, 40]
        steps[6]['potPct'] = [75, 75]
        request = dict(openers=['UTG'], callers=['ST'], steps=steps, targetStep=3,
                       groupBy=['position', 'in_position', 'starting_class'], requireEnd=True)
        line = self.read('lines', st, request=request)
        self.assertEqual(line['target']['buckets'][0]['key'],
                         dict(position='ST', in_position='oop', starting_class='77'))
        for branch in ('target', 'fullLine'):
            result = line[branch]['overall']
            self.assertEqual((result['hits'], result['opps']), (1, 1))
            self.assertEqual((result['net'], result['profit']), (quick['net'], quick['profit']))
        changed = dict(request, steps=steps[:-1] + [dict(steps[-1], action='call')])
        line = self.read('lines', st, request=changed)
        self.assertEqual(line['target']['overall']['hits'], 1)
        self.assertEqual(line['fullLine']['overall']['hits'], 0)

    def another_batch(self):
        path = self.root / 'second.txt'
        path.write_text(STARS.replace('Hand #101:', 'Hand #202:').replace('Ruby', 'New player') +
                        '\n\n' + WPK.replace('Hand #101:', 'Hand #201:'),
                        encoding='utf-8')
        return dict(self.request, path=str(path))

    def test_cancel_after_write_rolls_back_indexes_and_players(self):
        before = self.snapshot()
        batches = self.read('batches')
        saved, resume = threading.Event(), threading.Event()
        save = multi_store.save

        def pause(*args, **kwargs):
            result = save(*args, **kwargs)
            saved.set()
            if not resume.wait(10):
                raise TimeoutError('job-cancel was not issued')
            return result

        with patch.object(multi_store, 'save', pause):
            self.ws.call('import', self.another_batch())
            try:
                self.assertTrue(saved.wait(10), self.ws.job())
                self.ws.call('job-cancel', {})
            finally:
                resume.set()
                self.ws.worker.join(15)
        self.assertEqual(self.ws.job()['state'], 'cancelled')
        self.assertEqual(self.read('batches'), batches)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.read('overview')['player_hands'], 14)
        self.assertEqual(self.run_import(self.another_batch())['added'], 2)

    def test_undo_batch_cascades_without_losing_prior_hands(self):
        before = self.snapshot()
        added = self.run_import(self.another_batch())
        self.assertEqual(added['added'], 2)
        self.assertEqual(self.read('overview')['player_hands'], 25)
        with closing(store.connect(self.db_path)) as db:
            self.assertEqual(store.undo(db, added['id']), 2)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.read('overview')['player_hands'], 14)
        self.assertEqual(self.read('basic-stats')['stats']['vpip.ST'], [1, 1])
        self.assertEqual(self.read('quick', request=dict(spot='all'))['groups'][0][0]['n'], 14)


if __name__ == '__main__':
    unittest.main()
