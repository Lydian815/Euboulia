"""Synthetic, local-only coverage for the streaming WPK input reader."""
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import wpk_archive as reader
import archive_tree
import messages


def zipped(*members, method=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(buf, 'w', method) as archive:
        warnings.filterwarnings('ignore', 'Duplicate name:')
        for name, data in members:
            archive.writestr(name, data)
    return buf.getvalue()


def damaged(data, offset):
    data = bytearray(data)
    start = data.index(b'PK\x01\x02') + offset
    value, = struct.unpack_from('<I', data, start)
    struct.pack_into('<I', data, start, value + 1)
    return data


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / 'input.zip'
        self.stats = {}

    def read(self, data, **options):
        self.path.write_bytes(data)
        return list(reader.iter_texts(self.path, None, self.stats, **options))

    def test_zip64_nested_order_and_duplicates(self):
        with patch.object(zipfile, 'ZIP_FILECOUNT_LIMIT', 1), patch.object(zipfile, 'ZIP64_LIMIT', 1):
            inside = zipped(('手牌.TXT', b'a'), ('dup.txt', b'1'), ('dup.txt', b'2'))
            outer = zipped(('dir/', b''), ('inner.ZIP', inside), ('extra.rar', b''),
                           ('ignore.csv', b''), ('../end.txt', b'\xef\xbb\xbf3'),
                           method=zipfile.ZIP_STORED)
        self.assertIn(zipfile.stringEndArchive64, outer)
        self.assertIn(zipfile.stringEndArchive64, inside)
        with patch.object(reader, 'CHUNK', 67), patch.object(reader, 'ZIP_RAM', 1):
            rows = self.read(b'prefix' + outer)
        self.assertEqual(rows, [('inner.ZIP!/手牌.TXT', 'a'), ('inner.ZIP!/dup.txt', '1'),
                                ('inner.ZIP!/dup.txt', '2'), ('../end.txt', '3')])
        self.assertEqual([self.stats[k] for k in ('files', 'archives', 'rar', 'skipped', 'bytes')],
                         [4, 2, 1, 1, 7])
        self.assertFalse(self.stats['truncated'])

    def test_directory_files_encodings_and_empty(self):
        sub = self.root / 'sub'
        sub.mkdir()
        (sub / 'a.txt').write_bytes('人民币\r\r\n'.encode('gb18030'))
        (sub / 'b.txt').write_bytes('€0.10 EUR'.encode('cp1252'))
        (sub / 'skip.txt').write_bytes(b'\xff')
        self.path.write_bytes(zipped(('empty.txt', b'')))
        rows = dict(reader.iter_texts(self.root, None, self.stats))
        self.assertEqual(rows, {'sub/a.txt': '人民币\r\r\n', 'sub/b.txt': '€0.10 EUR',
                                'input.zip!/empty.txt': ''})
        self.assertEqual(self.stats['undecodable'], 1)
        self.assertEqual(self.stats['skipped'], 1)

    def test_mac_metadata_in_folders_and_nested_zips(self):
        metadata = b'AppleDouble, not ZIP data'
        sub = self.root / 'sub'
        sub.mkdir()
        (sub / '._pack.zip').write_bytes(metadata)
        (sub / '._a.txt').write_bytes(metadata)
        (sub / '__MACOSX').mkdir()
        (sub / '__MACOSX' / 'bad.zip').write_bytes(metadata)
        (sub / 'pack.zip').write_bytes(zipped(('a.txt', b'a')))
        child = zipped(('dir/._history.txt', metadata), ('dir/._inner.zip', metadata),
                       (r'dir\__MACOSX\bad.zip', metadata), ('dir/b.txt', b'b'))
        self.path.write_bytes(zipped(('__MACOSX/bad.zip', metadata), ('._child.zip', metadata),
                                     ('child.zip', child), ('__MACOSX_notes.txt', b'c')))
        for preview in (True, False):
            with self.subTest(preview=preview):
                rows = list(reader.iter_texts(self.root, None, self.stats, preview=preview))
                self.assertCountEqual(rows, [('sub/pack.zip!/a.txt', 'a'),
                                             ('input.zip!/child.zip!/dir/b.txt', 'b'),
                                             ('input.zip!/__MACOSX_notes.txt', 'c')])
                self.assertEqual([self.stats[k] for k in ('files', 'archives', 'skipped', 'bytes')],
                                 [3, 3, 8, 3])
        (sub / 'broken.zip').write_bytes(metadata)
        with self.assertRaises(reader.ArchiveError):
            list(reader.iter_texts(self.root, None, self.stats))

    def test_crc_and_actual_size_before_first_yield(self):
        for method in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
            for name, data in [('bad.txt', b'A' * 40000), ('child.zip', zipped(('a.txt', b'A')))]:
                for offset in (16, 24):
                    with self.subTest(method=method, name=name, offset=offset):
                        self.path.write_bytes(damaged(zipped((name, data), method=method), offset))
                        with self.assertRaises(reader.ArchiveError):
                            next(reader.iter_texts(self.path, None, self.stats))
                        self.assertEqual(self.stats['files'], 0)

    def test_false_prefix_length_with_matching_crc(self):
        fake = bytearray(zipped(('sample.txt', b'abc plus more')))
        central = fake.index(b'PK\x01\x02')
        struct.pack_into('<I', fake, central + 16, zlib.crc32(b'abc'))
        struct.pack_into('<I', fake, central + 24, 3)
        with self.assertRaises(reader.ArchiveError):
            self.read(fake)

    def test_large_file_keeps_whole_hands_and_line_endings(self):
        lines = [b'PokerStars Hand #', b'PokerStars Zoom Hand #', b'PokerStars Game #',
                 b'PokerStars Zoom Game #', b'Poker Hand #']
        data = b''.join(line + b'123: abc\r\r\nmore\n' for line in lines * 10)
        with patch.object(reader, 'TEXT_RAM', 100), patch.object(reader, 'CHUNK', 47):
            rows = self.read(zipped(('big.txt', data)))
        self.assertGreater(len(rows), 1)
        self.assertTrue(all(text.startswith('Poker') for _, text in rows))
        self.assertEqual(''.join(x[1] for x in rows).encode(), data)
        self.assertEqual((self.stats['files'], self.stats['bytes']), (1, len(data)))

    def test_preview_caps_and_complete_records(self):
        first = ('a.txt', b'a')
        for key, value, second in [
            ('PREVIEW_ENTRIES', 1, ('ignore.htm', b'')),
            ('PREVIEW_FILES', 1, ('b.txt', b'b')),
            ('PREVIEW_BYTES', 2, ('b.txt', b'bbb')),
            ('PREVIEW_COMPRESSED', 4, ('b.txt', b'b')),
            ('PREVIEW_METADATA', 55, ('b.txt', b'b')),
            ('PREVIEW_NESTED', 1, ('sub.zip', zipped(('b.txt', b'b')))),
        ]:
            with self.subTest(key=key), patch.object(reader, key, value):
                self.assertEqual(self.read(zipped(first, second), preview=True), [('a.txt', 'a')])
                self.assertTrue(self.stats['truncated'])
                self.assertEqual((self.stats['files'], self.stats['bytes']), (1, 1))

    def test_cancellation_during_directory_and_staging(self):
        for data, counter, limit in [
            (zipped(*[(f'{i}.html', b'') for i in range(200)]), 'entries', 10),
            (zipped(('a.txt', b'abcd' * 50000)), 'bytes', 8192),
            (zipped(('sub.zip', zipped(('a.txt', b'd' * 50000), method=0))), 'nestedBytes', 4096),
        ]:
            with self.subTest(counter=counter), patch.object(reader, 'CHUNK', 4096):
                self.path.write_bytes(data)
                with self.assertRaises(InterruptedError):
                    list(reader.iter_texts(self.path, lambda: self.stats[counter] >= limit, self.stats))
                self.assertEqual(self.stats[counter], limit)
                self.assertEqual(self.stats['files'], 0)

    def test_hard_limits_and_corrupt_directories(self):
        sample = zipped(('sub.zip', zipped(('a.txt', b'abc'))))
        for key, value in [('MAX_DEPTH', 1), ('MAX_BYTES', 2), ('MAX_ENTRIES', 1)]:
            with self.subTest(key=key), patch.object(reader, key, value):
                with self.assertRaises(reader.ArchiveError):
                    self.read(sample)
        with self.assertRaises(reader.ArchiveError):
            self.read(sample[:-8])

    def test_bulk_wpk_stops_before_gg_zip_allocation(self):
        histories = [(f'{i}.txt', f"\ufeff\r\r\nPokerStars Hand #{i}: synthetic\r\r\nTable '{room}123' 8-max")
                     for i, room in enumerate(['PKNG', 'PMS', 'PKNG', 'PMS'])]
        self.path.write_bytes(zipped(('dir/', b''), ('child.zip', zipped()), *histories))
        # Small WPK sets keep the old GG behavior, even with the same contents.
        self.assertFalse(reader.bulk_wpk(self.path, self.path.stat().st_size))
        with patch.object(reader, '_BULK_ENTRIES', 4), patch.object(
                zipfile.ZipFile, '_RealGetContents', side_effect=AssertionError('eager ZIP')):
            with self.assertRaisesRegex(archive_tree.ArchiveError, 'WPK / PokerStars') as error:
                archive_tree.inventory(self.path)
        self.assertIn('WPK / PokerStars library', messages.message(str(error.exception)))

    def test_gg_filename_and_mixed_content_do_not_redirect(self):
        gg = b"Poker Hand #RC123: synthetic\nTable 'PKNG' 6-max"
        wpk = b"PokerStars Hand #123: synthetic\nTable 'PKNG' 8-max"
        with patch.object(reader, '_BULK_ENTRIES', 3):
            for i, samples in enumerate([(gg, gg, gg), (wpk, wpk, wpk, gg),
                                         (wpk, wpk, wpk, b'unknown'), (wpk, wpk, wpk, wpk + b'\n' + gg)]):
                source = self.root / f'PMS_{i}.zip'
                source.write_bytes(zipped(*[(f'PKNG_{n}.txt', data) for n, data in enumerate(samples)]))
                self.assertEqual(archive_tree.inventory(source).files, len(samples))


if __name__ == '__main__':
    unittest.main()
