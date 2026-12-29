"""GG folder regression through the desktop preflight and import operations.

Run with the Windows build's embedded Python, or set EUBOULIA_TEST_APP to
the application directory on macOS. All fixtures and libraries are temporary.
"""
from io import BytesIO, StringIO
from pathlib import Path
import csv
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
APP = Path(os.environ.get('EUBOULIA_TEST_APP') or ROOT / 'out' / 'Euboulia')
sys.path.insert(0, str(APP))
import archive_tree
import workspace


def hand(i):
    # Give each hand a unique table as well as a unique hand number. Both
    # keys matter to the real importer, including its body-hash deduplication.
    return f"""Poker Hand #QA{i:06d}: Hold'em No Limit ($0.50/$1.00) - 2025/01/02 04:05:06
Table 'Testing {i}' 6-max Seat #1 is the button
Seat 1: Hero ($100 in chips)
Seat 2: A ($100 in chips)
Seat 3: B ($100 in chips)
Seat 4: C ($100 in chips)
Seat 5: D ($100 in chips)
Seat 6: E ($100 in chips)
A: posts small blind $0.50
B: posts big blind $1
*** HOLE CARDS ***
Dealt to Hero [As Ad]
C: folds
D: folds
E: folds
Hero: raises $1.50 to $2.50
A: folds
B: folds
Uncalled bet ($1.50) returned to Hero
Hero collected $2.50 from pot
*** SUMMARY ***
Total pot $2.50 | Rake $0 | Jackpot $0 | Bingo $0 | Fortune $0 | Tax $0
Seat 1: Hero (button) collected ($2.50)
"""


def csv_hands(*ids):
    stream=StringIO(newline='')
    writer=csv.writer(stream)
    writer.writerow(['raw'])
    for i in ids:
        writer.writerow([hand(i)])
    return stream.getvalue().encode('utf-8-sig')


def archive(*items, compression=zipfile.ZIP_DEFLATED):
    buf=BytesIO()
    with zipfile.ZipFile(buf,'w',compression=compression) as z:
        for name,data in items:
            z.writestr(name,data)
    return buf.getvalue()


class FolderImport(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='gg-folder-')
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.folder=self.root/'GG 牌谱'
        self.folder.mkdir()
        self.ws=workspace.Workspace(self.root/'isolated')
        self.addCleanup(self.ws.stop)

    def preview(self,files,archives,depth,expanded,physical):
        request=dict(source='GG',path=str(self.folder))
        before=self.ws.call('meta',{})
        info=self.ws.call('preflight',request)
        self.assertTrue(info['directory'])
        self.assertEqual([info[k] for k in ('handFiles','archiveCount','archiveDepth')],
                         [files,archives,depth])
        self.assertEqual(info['expandedBytes'],expanded)
        self.assertEqual(info['sizeBytes'],physical)
        self.assertGreaterEqual(info['estimatedBytes'],expanded)
        self.assertTrue(info['enough'])
        after=self.ws.call('meta',{})
        self.assertEqual(after['generation'],before['generation'])
        self.assertEqual(after['hands'],before['hands'])

    def load(self,seen,added,duplicates,expected,path=None,limit=None,stamp=None):
        request=dict(source='GG',path=str(path or self.folder),limit=limit)
        if stamp is not None:
            request['sourceStamp']=stamp
        self.ws.call('import',request)
        self.ws.worker.join(60)
        job=self.ws.job()
        self.assertEqual(job['state'],'done',job)
        self.assertEqual([job[k] for k in ('seen','added','duplicates','errors','conflicts')],
                         [seen,added,duplicates,0,0],job)
        self.assertEqual(job['filename'],(path or self.folder).name)
        meta=self.ws.call('meta',{})
        self.assertEqual(meta['hands'],len(expected))
        self.assertTrue(job['buildReady'],job)
        self.assertEqual(meta['quickIndex']['hands'],len(expected))
        rows=self.ws.call('hands',dict(scope={'positions':['BTN']}))['rows']
        actual={r['site_id'] for r in rows}
        sites={f'QA{i:06d}' for i in expected}
        self.assertEqual(len(actual),min(len(sites),50))
        self.assertLessEqual(actual,sites)
        result=self.ws.call('quick',dict(scope={},request=dict(spot='open',action='RFI',me=['BTN'])))
        self.assertTrue(result['indexed'])
        self.assertEqual(result['groups'][0][0]['hits'],len(expected))

    def assert_rejected(self,request,message,op='import'):
        before=self.ws.call('meta',{})
        with self.assertRaises(ValueError) as error:
            self.ws.call(op,request)
        self.assertEqual(str(error.exception),message)
        self.assertIsNone(self.ws.worker)
        after=self.ws.call('meta',{})
        self.assertEqual((after['generation'],after['hands']),(before['generation'],0))

    def test_folder_changed_between_preview_and_confirmation(self):
        (self.folder/'a.zip').write_bytes(archive(('one.txt',hand(1))))
        nested=self.folder/'子目录'
        nested.mkdir()
        second=nested/'b.ZIP'
        second.write_bytes(archive(('two.txt',hand(2))))
        renamed=nested/'renamed.zip'
        extra=nested/'new.csv'
        request=dict(source='GG',path=str(self.folder))
        stamp=self.ws.call('preflight',request)['sourceStamp']
        self.assertTrue(stamp)
        # Each changed inventory remains importable. A stale confirmation
        # must be rejected even if member counts and byte sizes match.
        for change,modify in (
            ('rename',lambda:second.rename(renamed)),
            ('replace',lambda:renamed.write_bytes(archive(('three.txt',hand(3)),compression=zipfile.ZIP_STORED))),
            ('add',lambda:extra.write_bytes(csv_hands(4))),
            ('remove',extra.unlink),
        ):
            with self.subTest(change=change):
                modify()
                self.assert_rejected(dict(request,sourceStamp=stamp),'导入期间源文件发生变化，请重新选择文件夹。')
                fresh=self.ws.call('preflight',request)['sourceStamp']
                self.assertNotEqual(fresh,stamp)
                stamp=fresh
        # Non-history files do not change the manifest approved by the user.
        (nested/'.DS_Store').write_bytes(b'ignored')
        self.load(2,2,0,{1,3},stamp=stamp)

    def test_zero_limit_rejected_before_start(self):
        (self.folder/'hands.zip').write_bytes(archive(('one.txt',hand(1)),('two.txt',hand(2))))
        request=dict(source='GG',path=str(self.folder))
        stamp=self.ws.call('preflight',dict(request,limit=1))['sourceStamp']
        self.assert_rejected(dict(request,limit=0),'手数上限需为正整数。',op='preflight')
        self.assert_rejected(dict(request,limit=0,sourceStamp=stamp),'手数上限需为正整数。')
        self.load(1,1,0,{1},limit=1,stamp=stamp)

    def test_only_zip_files_and_repeat_import(self):
        # Both archives have the same member name. A duplicate hand in
        # different archives must not hide the other hands in either file.
        a=(hand(1)+'\n'+hand(2)).encode()
        b=(hand(2)+'\n'+hand(3)).encode()
        one=self.folder/'A.ZIP'
        two=self.folder/'B.zip'
        one.write_bytes(archive(('history.txt',a)))
        two.write_bytes(archive(('history.txt',b)))
        single=self.ws.call('preflight',dict(source='GG',path=str(one)))
        self.assertEqual(single['handFiles'],1)
        self.preview(2,2,1,len(a)+len(b),one.stat().st_size+two.stat().st_size)
        self.load(4,3,1,{1,2,3})
        self.load(4,0,4,{1,2,3})
        self.load(2,0,2,{1,2,3},path=two)

    def test_mixed_files_nested_archives_and_one_limit(self):
        folder=self.folder/'b 子目录'/'nested'
        folder.mkdir(parents=True)
        txt=hand(1).encode('utf-8-sig')
        outside=csv_hands(5,6)
        inside=csv_hands(3,4)
        entry=hand(2).encode()
        child=archive(('目录/牌谱.CsV',inside),('ignored.log',b'ignored'),
                      ('__MACOSX/._copy.zip',b'not an archive'),('目录/._meta.TXT',b'ignored'))
        outer=archive(('deeper/HAND.TXT',entry),('inner.ZiP',child),compression=zipfile.ZIP_STORED)
        (self.folder/'a.TxT').write_bytes(txt)
        (folder/'hands.zIP').write_bytes(outer)
        (self.folder/'c.CSV').write_bytes(outside)
        (self.folder/'unrelated.bin').write_bytes(b'ignored')
        (self.folder/'._extra.zip').write_bytes(b'not an archive')
        (self.folder/'__MACOSX').mkdir()
        (self.folder/'__MACOSX'/'more.txt').write_bytes(b'ignored')
        self.preview(4,2,2,sum(map(len,(txt,entry,inside,outside))),sum(map(len,(txt,outer,outside))))
        # Limit is per import, applied to the ordered stream across files.
        self.load(3,3,0,{1,2,3},limit=3)
        self.load(6,3,3,{1,2,3,4,5,6})

    def test_zip_depth_matches_direct_file(self):
        leaf=hand(1).encode()
        blob=archive(('history.txt',leaf))
        for _ in range(archive_tree.MAX_DEPTH-1):
            blob=archive(('more.zip',blob))
        path=self.folder/'deep.zip'
        path.write_bytes(blob)
        direct=self.ws.call('preflight',dict(source='GG',path=str(path)))
        self.assertEqual(direct['archiveDepth'],archive_tree.MAX_DEPTH)
        self.preview(1,archive_tree.MAX_DEPTH,archive_tree.MAX_DEPTH,len(leaf),len(blob))
        self.load(1,1,0,{1})
        path.write_bytes(archive(('excess.zip',blob)))
        with self.assertRaises(ValueError):
            self.ws.call('preflight',dict(source='GG',path=str(self.folder)))

    def test_unusable_archive_never_causes_partial_import(self):
        path=self.folder/'empty.zip'
        path.write_bytes(archive(('ignore.png',b'not a history')))
        request=dict(source='GG',path=str(self.folder))
        with self.assertRaises(ValueError):
            self.ws.call('preflight',request)
        (self.folder/'a.txt').write_bytes(hand(1).encode())
        (self.folder/'z.ZIP').write_bytes(b'truncated')
        for op in ('preflight','import'):
            with self.assertRaises((ValueError,zipfile.BadZipFile)):
                self.ws.call(op,request)
        self.assertEqual(self.ws.call('meta',{})['hands'],0)

    def test_bad_member_crc_rolls_back_and_can_retry(self):
        previous=self.root/'previous.txt'
        previous.write_bytes(hand(1).encode())
        self.load(1,1,0,{1},path=previous)
        before=self.ws.call('meta',{})
        (self.folder/'01.zip').write_bytes(archive(('good.txt',hand(2))))
        good=archive(('last.txt',hand(3)),compression=zipfile.ZIP_STORED)
        last=self.folder/'02.zip'
        # Preserve central-directory metadata but damage the member. Only
        # streaming the actual data can detect this failure.
        last.write_bytes(good.replace(b'Testing 3',b'Testing 9',1))
        request=dict(source='GG',path=str(self.folder))
        self.assertEqual(self.ws.call('preflight',request)['handFiles'],2)
        self.ws.call('import',request)
        self.ws.worker.join(60)
        job=self.ws.job()
        self.assertEqual((job['state'],job['added']),('failed',0),job)
        after=self.ws.call('meta',{})
        self.assertEqual((after['generation'],after['hands']),(before['generation'],1))
        last.write_bytes(good)
        self.load(2,2,0,{1,2,3})

    def test_many_queued_members_across_root_archives(self):
        # Above the native threaded reader's 2 MB threshold. A queued
        # member must keep its own archive alive while later ZIPs open.
        expanded=physical=0
        ids=range(1,4801)
        for group in range(12):
            items=[]
            for member in range(4):
                start=group*400+member*100+1
                data='\n'.join(hand(i) for i in range(start,start+100)).encode()
                expanded+=len(data)
                items.append((f'{member}.txt',data))
            blob=archive(*items)
            physical+=len(blob)
            (self.folder/f'{group:02}.zip').write_bytes(blob)
        self.assertGreater(expanded,2_000_000)
        self.preview(48,12,1,expanded,physical)
        self.load(len(ids),len(ids),0,ids)


if __name__=='__main__':
    unittest.main()
