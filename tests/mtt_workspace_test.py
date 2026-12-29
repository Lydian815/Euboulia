"""Desktop integration for GG MTT. Local loopback and synthetic histories only.

Use the built runtime or point EUBOULIA_TEST_APP at the staged app with its
native libraries and web assets. Never open the desktop user's workspace.
"""
import csv
from http.client import HTTPConnection
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
APP = Path(os.environ.get('EUBOULIA_TEST_APP') or HERE.parent / 'out' / 'Euboulia')
sys.path[:0] = [str(APP),str(HERE)]
import server
import workspace
from mtt_stats_test import OPEN, RESHOVE
from multi_cash_test import STARS
# The fixture modules also support source-only runs. Keep this build first
# when the workspace later imports a query engine on demand.
sys.path.insert(0,str(APP))


# Two different tournaments share level 4. Tournament 210 also has a
# level 5 with the same blinds as tournament 211's level 4.
NEXT = (RESHOVE.replace('TM1002','TM1003')
        .replace('#211, Evening Trial','#210, Sunday Trial')
        .replace('Level 4','Level 5').replace('06/02','06/01').replace('12:00:00','12:20:00'))
HERO = {'hero':True}
LINE = dict(steps=[dict(street='preflop',actor=p,action=a)
                   for p,a in [('BTN','raise'),('SB','fold'),('BB','raise'),('BTN','fold')]],
            targetStep=3,groupBy=['position'],requireEnd=True)


class TournamentWorkspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='mtt-workspace-')
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.home = root / 'isolated'
        self.ws = workspace.Workspace(self.home)
        self.addCleanup(lambda:self.ws.stop())
        self.cash = self.ws.call('meta',{})['library']
        new = self.ws.call('library-new',dict(name='赛事 · QA',mtt=True))
        self.tournament = new['library']
        self.empty_generation = new['generation']
        mixed = root / '对局.ZIP'
        with ZipFile(mixed,'w',ZIP_DEFLATED) as z:
            z.writestr('A/first.txt',OPEN+'\n\n'+NEXT)
            z.writestr('B/second.TXT',RESHOVE)
            z.writestr('C/cash.txt',STARS)
        self.request = dict(path=str(mixed))
        sample = self.ws.call('preflight',self.request)['sample']
        self.assertEqual((sample['mtt'],sample['valid'],sample['ignored']),(3,3,1))
        self.run_import(3,0)

    def run_import(self,added,duplicates):
        self.ws.call('import',self.request)
        self.ws.worker.join(30)
        job = self.ws.call('job',{})
        self.assertEqual(job['state'],'done',job)
        self.assertEqual([job[k] for k in ('seen','added','duplicates','errors','conflicts')],
                         [3,added,duplicates,0,0],job)

    def read(self,op,scope=None,**kwargs):
        return self.ws.call(op,dict(scope=scope or {},**kwargs))

    def test_startup_remembers_separate_cash_and_mtt_targets(self):
        # WPK and MTT use the same storage engine but belong to different modes.
        other=self.ws.call('library-new',dict(name='Other tournament',mtt=True))
        stars=self.ws.call('library-new',dict(name='WPK & Stars',multi=True))
        self.ws.call('library-switch',dict(id=self.tournament))
        self.ws.stop()
        self.ws=workspace.Workspace(self.home)
        meta=self.ws.call('meta',{})
        self.assertEqual(meta['lastModeLibrary'],dict(cash=stars['library'],mtt=self.tournament))
        self.assertEqual({l['id'] for l in meta['libraries'] if l['mtt']},
                         {other['library'],self.tournament})
        self.assertEqual({l['id'] for l in meta['libraries'] if not l['mtt']},
                         {self.cash,stars['library']})
        self.assertEqual(meta['hands'],3)

    def test_reopen_and_reimport(self):
        before = self.read('mtt-stats',dict(subject=HERO))
        self.assertEqual(before['summary']['chips'],1250)
        self.ws.stop()
        self.ws = workspace.Workspace(self.home)
        meta = self.ws.call('meta',{})
        self.assertTrue(meta['mtt'] and meta['multi'] and meta['hasHero'])
        self.assertEqual((meta['library'],meta['hands']),(self.tournament,3))
        self.assertNotIn('ST',meta['positions'])
        self.assertEqual(self.read('mtt-stats',dict(subject=HERO)),before)
        self.run_import(0,3)
        self.assertEqual(self.read('mtt-stats',dict(subject=HERO)),before)
        batches = self.ws.call('batches',{})['rows']
        self.assertEqual([(b['added'],b['duplicates']) for b in batches],[(0,3),(3,0)])

    def test_filters_across_reports_and_replay(self):
        for filters,hands,net,shoves in [
            ({},3,1250,2),
            (dict(tournament='210'),2,710,1),
            (dict(level=4),2,710,1),
            (dict(level=4,mttSB=50,bb=100,mttAnte=10),1,170,0),
            (dict(mttSB=100),2,1080,2),
            (dict(mttAnte=0),0,None,0),
            (dict(mttAnte=20),2,1080,2),
            (dict(tournament='210',level=5),1,540,1),
            (dict(tournament='210',level=4),1,170,0),
            (dict(tournament='211',level=5),0,None,0)
        ]:
            with self.subTest(filters=filters):
                scope = dict(filters,subject=HERO)
                summary = self.read('mtt-stats',scope)['summary']
                self.assertEqual((summary['hands'],summary['n'],summary['chips']),(hands,hands,net))
                self.assertEqual(summary['stats']['rejam'],[shoves,shoves])
                self.assertEqual(self.read('basic-stats',scope)['players'],hands)
                self.assertEqual(self.read('overview',scope)['hands'],hands)
                self.assertEqual(self.read('hands',scope)['total'],hands)
                self.assertEqual(sum(r['hands'] for r in self.read('positions',scope)['rows']),hands)
                quick = self.read('quick',scope,request=dict(spot='vs',action='3-Bet'))
                self.assertEqual(quick['scanned'],hands)
                self.assertEqual(sum(r['hits'] for r in quick['groups'][0].values()),shoves)
                line = self.read('lines',scope,request=LINE)
                self.assertEqual(line['scanned'],hands)
                self.assertEqual(line['fullLine']['overall']['hits'],shoves)
        selected = dict(tournament='210',level=5,subject=HERO)
        row, = self.read('hands',selected)['rows']
        self.assertEqual(row['site_id'],'TM1003')
        detail = self.read('hand',selected,id=row['id'],pid=row['pid'])
        self.assertEqual(detail['mtt'],dict(tournament='210',title='Sunday Trial',level=5,
                                            sb=100,bb=200,ante=20))
        self.assertEqual(detail['position'],'BB')
        self.assertEqual(detail['net'],2.7)
        with self.assertRaises(ValueError):
            self.read('hand',dict(selected,level=4),id=row['id'],pid=row['pid'])

    def test_csv_separates_chips_from_bb(self):
        scope = dict(subject=HERO,tournament='210',level=5)
        for english,columns in (
                (True,['Tournament ID','Tournament','Level','Small blind','Ante','Net chips','Chip EV']),
                (False,['赛事编号','赛事名称','盲注级别','小盲','前注','净筹码','筹码 EV'])):
            with self.subTest(english=english):
                data = self.read('export',scope,english=english)
                header,row = csv.reader(io.StringIO(data.decode('utf-8-sig')))
                self.assertEqual(header[-7:],columns)
                self.assertEqual(header[10:12],['Big blind (chips)','Pot (chips)'] if english
                                 else ['大盲（筹码）','底池（筹码）'])
                self.assertEqual(row[0:2],['GG MTT','TM1003'])
                self.assertEqual(row[-7:-2],['210','Sunday Trial','5','100','20'])
                self.assertEqual([float(row[i]) for i in (8,10,11,13,-2,-1)],[2.7,200,960,2.7,540,540])

    def test_player_directory_and_groups(self):
        for filters,n in (({},3),(dict(tournament='210'),2),(dict(level=4),2),
                          (dict(tournament='210',level=5),1),(dict(tournament='211',level=5),0)):
            directory = self.read('players',filters,mode='label')
            self.assertEqual(directory['counts']['all_player_hands'],2*n)
            self.assertEqual(directory['total'],2 if n else 0)
        scope = dict(tournament='210',level=5)
        other, = self.read('players',scope,mode='label',q='Other')['rows']
        self.assertEqual((other['name'],other['hands'],other['net']),('Other',1,-2.1))
        group = self.ws.call('save-group',dict(name='QA',ids=[other['id']]))
        for subject in ({'ids':[other['id']]},{'group':group['id']}):
            r = self.read('mtt-stats',dict(scope,subject=subject))['summary']
            self.assertEqual((r['n'],r['chips'],r['stats']['foldJam']),(1,-420,[1,1]))

    def test_cash_and_tournament_libraries_are_separate(self):
        for bad in (dict(unit='USD'),dict(level=0),dict(level=True),dict(tournament='#210')):
            with self.assertRaises(ValueError):
                self.read('mtt-stats',bad)
        with self.assertRaises(ValueError):
            self.ws.call('cash-repair',dict(dryRun=True))
        for op,body in [('library-switch',dict(id=self.cash)),('library-new',dict(name='Cash',multi=True))]:
            cash = self.ws.call(op,body)
            self.assertFalse(cash['mtt'])
            self.assertEqual(cash['hands'],0)
            with self.assertRaises(ValueError):
                self.read('mtt-stats')
            with self.assertRaises(ValueError):
                self.read('hands',dict(tournament='210'))
        self.ws.call('import',self.request)
        self.ws.worker.join(30)
        self.assertEqual(self.ws.call('job',{})['added'],1)
        self.assertEqual({r['source'] for r in self.read('hands')['rows']},{'PokerStars'})
        back = self.ws.call('library-switch',dict(id=self.tournament))
        self.assertEqual((back['mtt'],back['hands']),(True,3))
        with self.assertRaises(workspace.Stale):
            self.ws.call('mtt-stats',dict(generation=cash['generation']))
        self.assertEqual(self.read('mtt-stats')['summary']['n'],9)

    def test_local_routes_and_generation(self):
        http = server.LocalServer(('127.0.0.1',0),server.Handler)
        self.addCleanup(http.server_close)
        http.workspace,http.home,http.updates = self.ws,self.home,None
        worker = threading.Thread(target=http.serve_forever,kwargs={'poll_interval':.05},daemon=True)
        worker.start()
        self.addCleanup(worker.join,3)
        self.addCleanup(http.shutdown)

        def fetch(path,body=None,expected=200):
            conn = HTTPConnection(*http.server_address,timeout=10)
            try:
                if body is None:
                    conn.request('GET',path)
                else:
                    conn.request('POST',path,json.dumps(body),{'Content-Type':'application/json'})
                reply = conn.getresponse()
                data = reply.read()
                self.assertEqual(reply.status,expected,data[:300])
                return data
            finally:
                conn.close()

        index = fetch('/mtt')
        self.assertEqual(index,fetch('/mtt-hud'))
        self.assertIn(b'mtt.css',index)
        self.assertIn(b'modes.css',index)
        self.assertIn(b'themes.css',index)
        js=fetch('/themes.js')
        css=fetch('/themes.css')
        for skin in ('sand','forest','rose','midnight','graphite','carbon'):
            self.assertIn(("['"+skin+"',").encode(),js)
            self.assertIn(('data-theme-choice='+skin+']').encode(),css)
            value={'theme':skin}
            self.assertEqual(json.loads(fetch('/api/theme',value)),value)
            page=fetch('/')
            self.assertIn(f'data-theme="{skin}"'.encode(),page)
            self.assertEqual(b' data-dark' in page,skin in ('midnight','graphite','carbon'))
        fetch('/api/theme',{'theme':'other'},400)
        self.assertIn(b'data-theme="carbon"',fetch('/'))
        self.assertIn(b'showModes',fetch('/modes.js'))
        for mode in ('cash','mtt'):
            self.assertIn(b'<svg',fetch('/mode-'+mode+'.svg'))
        self.assertIn(b'renderMTT',fetch('/mtt.js'))
        self.assertIn(b'.mt-report',fetch('/mtt.css'))
        data = json.loads(fetch('/api/mtt-stats',dict(scope=dict(level=5,subject=HERO))))
        self.assertEqual((data['summary']['n'],data['summary']['chips']),(1,540))
        fetch('/api/mtt-stats',dict(scope=dict(generation=self.empty_generation)),409)
        fetch('/api/mtt-stats',dict(scope=dict(tournament=-1)),400)


if __name__ == '__main__':
    unittest.main()
