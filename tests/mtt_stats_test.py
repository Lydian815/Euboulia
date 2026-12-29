"""Synthetic GG tournaments, assessed in chips and per-hand big blinds."""
import json
import os
from pathlib import Path
import sys
import unittest

STAGED = Path(sys.executable).resolve().parents[1]
SOURCE = Path(__file__).resolve().parents[1] / 'app'
sys.path.insert(0,os.environ.get('EUBOULIA_TEST_APP') or str(
    STAGED if (STAGED/'mtt_stats.py').is_file() else SOURCE))

import mtt_import
import mtt_stats
import multi_store
import results
import store


OPEN = """Poker Hand #TM1001: Tournament #210, Sunday Trial Hold'em No Limit - Level 4 (50/100(10)) - 2026/06/01 12:00:00
Table '1' 3-max Seat #1 is the button
Seat 1: Hero (1000 in chips)
Seat 2: Small (2000 in chips)
Seat 3: Other (2000 in chips)
Hero: posts the ante 10
Small: posts the ante 10
Other: posts the ante 10
Small: posts small blind 50
Other: posts big blind 100
*** HOLE CARDS ***
Dealt to Hero [As Qs]
Hero: raises 890 to 990 and is all-in
Small: folds
Other: folds
Uncalled bet (890) returned to Hero
*** SHOWDOWN ***
Hero collected 280 from pot
*** SUMMARY ***
Total pot 280 | Rake 0
Seat 1: Hero (button) collected (280)
Seat 2: Small (small blind) folded before Flop
Seat 3: Other (big blind) folded before Flop"""
RESHOVE = """Poker Hand #TM1002: Tournament #211, Evening Trial Hold'em No Limit - Level 4 (100/200(20)) - 2026/06/02 12:00:00
Table '2' 3-max Seat #1 is the button
Seat 1: Other (3000 in chips)
Seat 2: Small (2000 in chips)
Seat 3: Hero (1800 in chips)
Hero: posts the ante 20
Small: posts the ante 20
Other: posts the ante 20
Small: posts small blind 100
Hero: posts big blind 200
*** HOLE CARDS ***
Dealt to Hero [As Qs]
Other: raises 200 to 400
Small: folds
Hero: raises 1380 to 1780 and is all-in
Other: folds
Uncalled bet (1380) returned to Hero
*** SHOWDOWN ***
Hero collected 960 from pot
*** SUMMARY ***
Total pot 960 | Rake 0
Seat 1: Other (button) folded before Flop
Seat 2: Small (small blind) folded before Flop
Seat 3: Hero (big blind) collected (960)"""


class TournamentReport(unittest.TestCase):
    def setUp(self):
        db = self.db = store.connect(':memory:')
        self.addCleanup(db.close)
        mtt_import.initialize(db)
        db.execute("INSERT INTO batches(id,status) VALUES(1,'done')")
        for raw in (RESHOVE, OPEN):
            result = mtt_import._save(db,False,1,raw,*mtt_import.parse(raw))
            self.assertEqual(result,'added')
        multi_store.bind(db)

    def report(self,**scope):
        return mtt_stats.calculate(self.db,dict(_multi=True,**scope))

    def test_hero_chips_and_depth_boundaries(self):
        r = self.report(heroOnly=True)
        json.dumps(r,allow_nan=False)
        s = r['summary']
        self.assertEqual((s['hands'],s['n'],s['chips'],s['chipEV']),(2,2,710,710))
        self.assertAlmostEqual(s['bb100'],220)
        self.assertAlmostEqual(s['ev100'],220)
        self.assertEqual(s['depth'],9.5)
        self.assertEqual([row['lo'] for row in r['depths']],[5,10])
        self.assertEqual([row['positions'][0]['position'] for row in r['depths']],['BB','BTN'])
        self.assertEqual([row['blind'] for row in r['levels']],[100,200])
        self.assertEqual([row['tournament'] for row in r['tournaments']],['211','210'])
        self.assertEqual(r['curve'],[[0,0,0],[1,170,170],[2,710,710]])
        for k in ('rfi','openJam','rejam','three'):
            self.assertEqual(s['stats'][k],[1,1],k)
        for k in ('vpip','pfr'):
            self.assertEqual(s['stats'][k],[2,2],k)
        self.assertEqual(s['stats']['callJam'],[0,0])

    def test_pool_and_filtered_opportunities(self):
        s = self.report()['summary']
        self.assertEqual((s['n'],s['hands'],s['chips']),(6,2,0))
        self.assertEqual(s['stats']['openJam'],[1,2])
        self.assertEqual(s['stats']['rejam'],[1,2])
        self.assertEqual(s['stats']['foldJam'],[3,3])
        self.assertEqual(s['stats']['callJam'],[0,3])
        # A sole remaining BB versus a shove can only call or fold.
        self.assertEqual(s['stats']['three'],[1,3])
        self.assertEqual(self.report(heroOnly=True,positions=['BTN'])['summary']['chips'],170)
        self.assertEqual(self.report(heroOnly=True,minStack=10)['summary']['chips'],170)
        self.assertEqual(self.report(heroOnly=True,lo=2,hi=2)['summary']['chips'],540)
        other = self.db.execute("SELECT id FROM players WHERE name='Small'").fetchone()[0]
        r = self.report(heroOnly=True,opponentIds=[other])['summary']
        self.assertEqual(r['n'],2)
        self.assertEqual(r['stats']['rejam'],[0,0])

    def test_missing_ev_and_old_library_fallback(self):
        self.db.execute("UPDATE main.seats SET ev=NULL WHERE seat=3")
        r = self.report(heroOnly=True)
        s = r['summary']
        self.assertEqual((s['known'],s['evKnown'],s['chips'],s['chipEV']),(2,1,710,170))
        self.assertAlmostEqual(s['ev100'],170)
        self.assertIsNone(r['depths'][0]['ev100'])
        self.db.execute('DROP TABLE mtt_decisions')
        self.db.execute('PRAGMA query_only=ON')
        self.assertEqual(self.report(heroOnly=True),r)

    def test_tournament_and_level_intersect_existing_filters(self):
        self.db.execute("UPDATE mtt_hands SET level=5 WHERE tournament='211'")
        for scope,expected in ((dict(tournament='210'),170),(dict(level=5),540),
                               (dict(tournament='210',level=5),None),
                               (dict(tournament='210',positions=['BB']),None),
                               (dict(level=5,bb=200),540)):
            with self.subTest(scope=scope):
                r = self.report(heroOnly=True,**scope)['summary']
                self.assertEqual(r['chips'],expected)
                normal = results.positions(self.db,dict(heroOnly=True,_multi=True,**scope))
                self.assertEqual(sum(x['hands'] for x in normal['rows']),r['n'])

    def test_inactive_hand_and_cascade(self):
        self.db.execute("UPDATE main.hands SET active=0 WHERE site_id='TM1001'")
        self.assertEqual(self.report(heroOnly=True)['summary']['chips'],540)
        self.db.execute('DELETE FROM main.hands')
        self.assertEqual(self.db.execute('SELECT count(*) FROM mtt_decisions').fetchone()[0],0)
        s = self.report()['summary']
        self.assertEqual((s['n'],s['hands'],s['bb100'],s['chipEV']),(0,0,None,None))


class TournamentDecisions(unittest.TestCase):
    def events(self,stacks,*actions):
        moves = [('preflop',i,a,d*100,t*100,jam) for i,a,d,t,jam in actions]
        tape = mtt_stats._events(100,dict(enumerate(stacks,1)),moves)
        return mtt_stats._decisions(tape,None)

    def test_short_forced_post_and_capped_call(self):
        r = self.events([1000,80,600],
            (2,'ante',80,0,True),(2,'fold',0,0,False),(3,'bb',100,100,False),
            (1,'raise',1000,1000,True),(3,'call',500,600,True))
        self.assertNotIn(2,r)
        self.assertEqual(dict(r[3]),{'callJam':True,'foldJam':False})

    def test_limp_and_squeeze_not_direct_reshoves(self):
        r = self.events([1200,1400,1000],
            (3,'bb',100,100,False),(1,'call',100,100,False),
            (2,'raise',1400,1400,True),(3,'fold',0,0,False),(1,'call',1100,1200,True))
        self.assertEqual(dict(r[1]),{'openJam':False,'rfi':False,'callJam':True,'foldJam':False})
        self.assertNotIn('openJam',dict(r[2]))
        r = self.events([1000,900,800],
            (3,'bb',100,100,False),(1,'raise',200,200,False),
            (2,'call',200,200,False),(3,'raise',700,800,True))
        self.assertNotIn('rejam',dict(r[3]))
        self.assertNotIn('three',dict(r[3]))

    def test_short_raise_and_postflop_jam(self):
        r = self.events([125,800,1000],
            (3,'bb',100,100,False),(1,'raise',125,125,True),(2,'call',125,125,False))
        self.assertTrue(dict(r[1])['openJam'])
        self.assertEqual(dict(r[2]),{'callJam':True,'foldJam':False})
        tape = mtt_stats._events(100,{1:900,2:1000},[
            ('preflop',2,'bb',10000,10000,False),('preflop',1,'call',10000,10000,False),
            ('preflop',2,'check',0,10000,False),('flop',1,'bet',80000,80000,True),
            ('flop',2,'call',80000,80000,False)])
        self.assertNotIn('callJam',dict(mtt_stats._decisions(tape,None)[2]))


if __name__ == '__main__':
    unittest.main()
