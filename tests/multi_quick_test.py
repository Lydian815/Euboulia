"""Local decision index regressions for verified multi-room cash hands."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'app' if (ROOT/'app').is_dir() else ROOT))
import identity_bridge
import multi_card
import multi_store
import quick
import store
import wpk_import
import wpk_parser


def sample(site=101, case='river', ante=False):
    n = 3 if case=='button' else 8
    st = 1 if n==3 else 4
    lines = [f"PokerStars Hand #{site}: Hold'em No Limit (¥1/¥2 CNY) - 2026/01/01 12:00:00 UTC",
             f"Table 'PKNGtest' {n}-max Seat #1 is the button"]
    for i in range(1,n+1):
        stack = 50 if i==5 else 200
        lines.append(f"Seat {i}: 10{i} (¥{stack} in chips)")
    if ante:
        lines.extend(f'10{i}: posts the ante ¥0.50' for i in range(1,n+1))
    lines.extend(['102: posts small blind ¥1','103: posts big blind ¥2',
                  f'10{st}: posts straddle ¥4','*** HOLE CARDS ***',f'Dealt to 10{st} [7h 7c]'])
    results = ['folded before Flop']*(n+1)
    board = []
    if case in ('button','bb'):
        if n==8:
            lines.extend(f'10{i}: folds' for i in (5,6,7,8,1))
        lines.extend(['102: folds','103: raises ¥4 to ¥8',f'10{st}: folds',
                      'Uncalled bet (¥4) returned to 103'])
        winner,pot = 3,9
    else:
        lines.extend(['105: raises ¥4 to ¥8','106: calls ¥8' if case=='sq' else '106: folds',
                      '107: folds','108: folds','101: folds','102: folds','103: folds'])
        if case in ('sq','three','four'):
            lines.append('104: raises ¥12 to ¥20')
            if case=='four':
                lines.extend(['105: raises ¥30 to ¥50 and is all-in','104: folds',
                              'Uncalled bet (¥30) returned to 105'])
                winner,pot=5,43
            else:
                lines.append('105: folds')
                if case=='sq':
                    lines.append('106: folds')
                lines.append('Uncalled bet (¥12) returned to 104')
                winner,pot=4,27 if case=='sq' else 19
        else:
            amount = '24.75' if ante else '21.75'
            lines.extend(['104: calls ¥4','*** FLOP *** [Ks 7s 2h]','104: checks','105: bets ¥5',
                          '104: calls ¥5','*** TURN *** [Ks 7s 2h] [9d]','104: checks','105: checks',
                          '*** RIVER *** [Ks 7s 2h 9d] [Qs]','104: checks',f'105: bets ¥{amount}',
                          '104: folds',f'Uncalled bet (¥{amount}) returned to 105'])
            results[4] = 'folded on the River'
            board = ['Board [Ks 7s 2h 9d Qs]']
            winner,pot=5,33 if ante else 29
    results[winner] = f'collected (¥{pot})'
    lines.extend([f'10{winner} collected ¥{pot} from pot','*** SUMMARY ***',
                  f'Total pot ¥{pot} | Rake ¥0',*board])
    lines.extend(f'Seat {i}: 10{i} {results[i]}' for i in range(1,n+1))
    return '\n'.join(lines)


STARS = """PokerStars Zoom Hand #101: Hold'em No Limit ($1/$2 USD) - 2026/01/01 13:00:00 ET
Table 'Star' 2-max Seat #1 is the button
Seat 1: Mint ($100 in chips)
Seat 2: Rose ($200 in chips)
Mint: posts small blind $1
Rose: posts big blind $2
*** HOLE CARDS ***
Dealt to Mint [Jd Ts]
Mint: raises $4 to $6
Rose: folds
Uncalled bet ($4) returned to Mint
Mint collected $4 from pot
*** SUMMARY ***
Total pot $4 | Rake $0
Seat 1: Mint (button) (small blind) collected ($4)
Seat 2: Rose (big blind) folded before Flop"""


class MultiQuick(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(':memory:')
        self.addCleanup(self.db.close)
        multi_store.initialize(self.db)
        self.batch = self.db.execute("INSERT INTO batches(filename,status) VALUES('test','done')").lastrowid

    def ingest(self,*texts):
        with self.db:
            for raw in texts:
                platform,repairs = wpk_import.classify(raw),[]
                if platform=='PKNG':
                    parsed,ccy,zone = wpk_parser.parse(raw,repairs=repairs),'CNY','UTC'
                else:
                    parsed,ccy,zone = wpk_import.parse(raw,platform)
                self.assertEqual(multi_store.save(self.db,self.batch,raw,parsed,ccy,zone,repairs),'added')
        identity_bridge.bind_views(self.db)

    def query(self,scope=None,**q):
        return quick.calculate(self.db,identity_bridge.scope_for(self.db,scope or {}),q)

    def counts(self,**q):
        stats = self.query(**q)['groups'][0].get(0,{})
        return [stats.get('hits',0),stats.get('n',0)]

    def test_wpk_blind_and_relative_seats(self):
        self.ingest(sample(case='bb'),sample(102,'button'))
        self.assertEqual(self.counts(spot='open',action='RFI',me=['ST','BTN/ST']),[0,0])
        self.assertEqual(self.counts(spot='open',action='RFI',me=['BB']),[2,2])
        self.assertEqual(self.counts(spot='blind',me=['ST'],opp=['BB'],relative='IP'),[1,1])
        self.assertEqual(self.counts(spot='vs',me=['BTN/ST'],opp=['BB'],relative='IP'),[1,1])
        self.assertEqual(self.counts(spot='steal',me=['BB']),[0,0])
        self.assertEqual(self.counts(spot='all',scope={'positions':['LJ']}),[1,1])

    def test_exact_sizes_stack_bounds_pot_and_evidence(self):
        self.ingest(sample())
        q = dict(spot='vs',me=['ST'],opp=['UTG'],relative='OOP',action='Call',
                 size=dict(unit='open',lo=4,hi=4,inclusive=True))
        self.assertEqual(self.counts(**q,effective=True,depth=[[25,26]]),[1,1])
        self.assertEqual(self.counts(**q,effective=True,depth=[[0,25]]),[0,0])
        self.assertEqual(self.counts(**q,depth=[[100,None]]),[1,1])
        q = dict(stage=3,spot='any3',action='Fold',me=['ST'],pot='SRP')
        self.assertEqual(self.counts(**q),[0,1])  # First river action was a check.
        q['size'] = dict(unit='pct',lo=75,hi=75,inclusive=True)
        response = self.query(**q)
        self.assertTrue(response['indexed'])
        total = response['groups'][0][0]
        self.assertEqual([total[k] for k in ('hits','n','profit','net','pot')],[1,1,0,-6.5,25.375])
        proof = response['hands'][0]
        self.assertEqual((proof['size'],proof['pos'],proof['board']),(75,'ST','Ks 7s 2h 9d Qs'))
        raw = self.db.execute('SELECT raw FROM hands WHERE id=?',(proof['id'],)).fetchone()[0]
        self.assertEqual(store.actions(raw)[proof['decision']-1]['action'],'fold')
        self.assertEqual(self.counts(**q|dict(size=dict(unit='pct',lo=50,hi=75))),[0,0])
        self.assertEqual(self.counts(**q|dict(pot='3BP')),[0,0])
        self.assertEqual(self.counts(stage=3,spot='vl3',action='Fold'),[1,1])
        self.assertEqual(self.counts(stage=3,spot='v3'),[0,0])

    def test_flop_ante_cards_and_exact_rival(self):
        self.ingest(sample(ante=True))
        q = dict(stage=1,spot='v1',action='Call',me=['ST'])
        response = self.query(**q)
        self.assertEqual(response['hands'][0]['board'],'Ks 7s 2h')
        self.assertEqual(response['groups'][7]['77']['n'],1)
        self.assertEqual(response['groups'][9]['set']['hits'],1)
        self.assertAlmostEqual(response['hands'][0]['size'],500/23)
        self.assertEqual(response['groups'][0][0]['profit'],-2.5)
        ids = dict(self.db.execute('SELECT position,pid FROM seats'))
        self.assertEqual(self.counts(scope={'opponent':{'ids':[ids['UTG']]}},**q),[1,1])
        self.assertEqual(self.counts(scope={'opponent':{'ids':[ids['LJ']]}},**q),[0,0])
        self.assertEqual(self.counts(scope={'potType':'straddled'},**q),[1,1])

    def test_non_overlapping_preflop_spots(self):
        self.ingest(sample(case='three'),sample(102,'four'),sample(103,'sq'))
        self.assertEqual(self.counts(spot='vs',action='3-Bet',me=['ST']),[2,2])
        self.assertEqual(self.counts(spot='sq',action='Squeeze',me=['ST']),[1,1])
        self.assertEqual(self.counts(spot='vsq',action='Fold',me=['UTG']),[1,1])
        self.assertEqual(self.counts(spot='vs3',action='4-Bet',me=['UTG']),[1,2])
        self.assertEqual(self.counts(spot='vs4',action='5-Bet',me=['ST']),[0,0])
        self.assertEqual(self.counts(spot='vs4',action='Fold',me=['ST']),[1,1])
        stats = multi_card.calculate(self.db,{},0)['stats']
        for spot,action,metric in (('vs','3-Bet','three'),('open','RFI','rfi'),
                                   ('sq','Squeeze','sqz'),('vs3','4-Bet','four')):
            self.assertEqual(self.counts(spot=spot,action=action),stats[metric])

    def test_room_window_and_straddle_toggle(self):
        self.ingest(sample(),STARS)
        self.assertEqual({x['source'] for x in self.query()['hands']},{'WPK','PokerStars'})
        self.assertEqual(self.counts(spot='vs',me=['BB'],liveBlind='normal'),[1,1])
        self.assertEqual(self.counts(spot='open',me=['UTG'],liveBlind='straddle'),[1,1])
        self.assertEqual(self.counts(spot='vs',me=['ST'],liveBlind='normal'),[0,0])
        self.assertEqual(self.counts(scope={'source':'PokerStars'},spot='all'),[2,2])
        self.assertEqual(self.counts(scope={'lo':2,'hi':2},spot='vs',me=['ST']),[0,0])
        self.db.execute("UPDATE main.hands SET active=0 WHERE source='PokerStars'")
        self.assertEqual(self.counts(spot='all',liveBlind='normal'),[0,0])
        self.db.execute('DELETE FROM main.hands')
        self.assertEqual(self.db.execute('SELECT count(*) FROM multi_quick').fetchone()[0],0)

    def test_recovered_missing_co_leaves_all_other_seats_intact(self):
        text = sample().replace('108: folds\n','').replace('Seat 8: 108 folded before Flop','Seat 8: 108 lost')
        self.ingest(text)
        self.assertEqual(set(self.query()['groups'][1]),{'UTG','LJ','HJ','BTN','SB','BB','ST'})
        self.assertEqual(self.counts(spot='vs',me=['LJ'],opp=['UTG']),[1,1])
        self.assertEqual(self.counts(spot='vs',me=['ST'],opp=['UTG'],action='Call'),[1,1])
        self.assertEqual(self.counts(spot='open',action='RFI',me=['UTG']),[1,1])

    def test_paging_and_gg_isolation(self):
        self.ingest(*(sample(site,'three') for site in range(1000,1041)))
        self.db.execute("UPDATE main.hands SET raw=X'00'")  # Index queries must not reparse histories.
        page = self.query(spot='vs',me=['ST'],page=1)
        self.assertEqual(page['hands'][0]['site'],'1040')
        self.assertEqual(len(page['hands']),1)
        with self.assertRaises(ValueError):
            quick.filters({'me':['ST']})
        with self.assertRaises(ValueError):
            quick.filters({'liveBlind':'straddle'})
        with self.assertRaises(ValueError):
            quick.filters({'liveBlind':'invalid'},multi=True)


if __name__=='__main__':
    unittest.main()
