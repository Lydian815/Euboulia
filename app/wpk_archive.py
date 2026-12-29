"""Bounded WPK source reader. Archive member names are labels, never paths."""
from __future__ import annotations

import io
import os
from pathlib import Path
import re
import shutil
import struct
import tempfile
import zipfile
import zlib


CHUNK = 1 << 20
TEXT_RAM = 8 << 20
ZIP_RAM = 2 << 20
MAX_DEPTH = 12
MAX_ENTRIES = 16_000_000
MAX_BYTES = 256 << 30
MAX_MEMBER = 8 << 30
PREVIEW_ENTRIES = 8192
PREVIEW_FILES = 2048
PREVIEW_BYTES = 32 << 20
PREVIEW_NESTED = 16 << 20
PREVIEW_METADATA = 8 << 20
PREVIEW_COMPRESSED = 64 << 20
_BULK_ENTRIES = 500_000
_WPK_PREFIX = re.compile(rb"PokerStars(?: Zoom)? (?:Hand|Game) #[0-9]+:[^\r\n]*[\r\n]+Table '(?:PKNG|PMS)[^'\r\n]*'")
_HEADER = re.compile(rb'\n[ \t]*(?:\xef\xbb\xbf)?(?:PokerStars(?: Zoom)? (?:Hand|Game)|Poker Hand) #')
_WESTERN = re.compile(rb'\b(?:EUR|GBP)\b')
_CENTRAL = struct.Struct(zipfile.structCentralDir)
_EXTRA_CRC = zipfile.ZipInfo._decodeExtra.__code__.co_argcount > 1


class ArchiveError(ValueError):
    pass


class _PreviewEnd(Exception):
    pass


class _Directory(io.RawIOBase):
    """Reposition only on buffer refill, even when member reads move the file."""
    def __init__(self, fp, start, size):
        self.fp, self.pos, self.remaining = fp, start, size

    def readable(self):
        return True

    def readinto(self, buf):
        if not self.remaining:
            return 0
        self.fp.seek(self.pos)
        n = self.fp.readinto(memoryview(buf)[:self.remaining])
        if not n:
            raise ArchiveError('ZIP 中央目录不完整。')
        self.remaining -= n
        self.pos += n
        return n


class _Zip(zipfile.ZipFile):
    """Read-only. Keep the standard local-header checks, inflater and CRC."""
    def _RealGetContents(self):
        # ZipFile ordinarily reads the entire central directory before returning.
        end = zipfile._EndRecData(self.fp)
        if not end:
            raise ArchiveError('ZIP 结束记录无效。')
        self.count = end[zipfile._ECD_ENTRIES_TOTAL]
        if (end[zipfile._ECD_DISK_NUMBER] or end[zipfile._ECD_DISK_START]
                or end[zipfile._ECD_ENTRIES_THIS_DISK] != self.count):
            raise ArchiveError('不支持分卷 ZIP。')
        self.directory_size = end[zipfile._ECD_SIZE]
        offset = end[zipfile._ECD_OFFSET]
        # Newer CPython already adjusts _ECD_LOCATION for the ZIP64 trailer.
        if hasattr(zipfile, '_handle_prepended_data'):
            offset, self.prefix = zipfile._handle_prepended_data(end)
        else:
            self.prefix = end[zipfile._ECD_LOCATION] - self.directory_size - offset
            if end[zipfile._ECD_SIGNATURE] == zipfile.stringEndArchive64:
                self.prefix -= zipfile.sizeEndCentDir64 + zipfile.sizeEndCentDir64Locator
        self.start_dir = offset + self.prefix
        if self.prefix < 0 or self.count * _CENTRAL.size > self.directory_size:
            raise ArchiveError('ZIP 中央目录范围无效。')

    def members(self, reader):
        window = _Directory(self.fp, self.start_dir, self.directory_size)
        left = self.directory_size
        with io.BufferedReader(window, CHUNK) as directory:
            for _ in range(self.count):
                reader.entry()
                fields = _CENTRAL.unpack(directory.read(_CENTRAL.size))
                n, extra, comment = fields[12:15]
                length = _CENTRAL.size + n + extra + comment
                if fields[0] != zipfile.stringCentralDir or length > left or fields[15]:
                    raise ArchiveError('ZIP 中央目录条目无效。')
                left -= length
                reader.metadata += length
                if reader.preview and reader.metadata > PREVIEW_METADATA:
                    raise _PreviewEnd()
                raw = directory.read(n)
                if not raw or b'\0' in raw:
                    raise ArchiveError('ZIP 成员名称无效。')
                info = zipfile.ZipInfo(raw.decode('utf8' if fields[5] & 0x800 else 'cp437'))
                info.flag_bits, info.compress_type, info._raw_time = fields[5:8]
                info.CRC, info.compress_size, info.file_size = fields[9:12]
                info.header_offset = fields[18]
                info.extra = directory.read(extra)
                if comment:
                    directory.read(comment)
                if info.extra:
                    if _EXTRA_CRC:
                        info._decodeExtra(zlib.crc32(raw))
                    else:
                        info._decodeExtra()
                info.header_offset += self.prefix
                if info.header_offset + 30 + n + info.compress_size > self.start_dir:
                    raise ArchiveError('ZIP 成员数据越界。')
                if hasattr(info, '_end_offset'):
                    info._end_offset = self.start_dir
                yield info
            if left:
                raise ArchiveError('ZIP 中央目录计数不符。')


class _Reader:
    def __init__(self, cancel, stats, preview):
        self.cancel, self.stats, self.preview = cancel, stats, preview
        self.metadata = 0
        self.compressed = 0
        stats.update(files=0, archives=0, rar=0, skipped=0, bytes=0, entries=0,
                     nestedBytes=0, truncated=False, undecodable=0)

    def check(self):
        if self.cancel and self.cancel():
            raise InterruptedError('已取消读取。')

    def entry(self):
        self.check()
        if self.preview and self.stats['entries'] >= PREVIEW_ENTRIES:
            raise _PreviewEnd()
        if self.stats['entries'] >= MAX_ENTRIES:
            raise ArchiveError('目录条目超过读取上限。')
        self.stats['entries'] += 1

    def kind(self, name):
        ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
        if ext in ('txt', 'zip'):
            return ext
        self.stats['rar' if ext == 'rar' else 'skipped'] += 1
        return None

    def skip_mac_metadata(self, name):
        # AppleDouble files inherit the real file's extension, including .zip.
        if '._' not in name and '__MACOSX' not in name:
            return False
        if any(part == '__MACOSX' or part.startswith('._') for part in name.replace('\\', '/').split('/')):
            self.stats['skipped'] += 1
            return True
        return False

    def budget(self, size, nested=False):
        s = self.stats
        if self.preview:
            if nested:
                if s['nestedBytes'] + size > PREVIEW_NESTED:
                    raise _PreviewEnd()
            elif (size > TEXT_RAM or s['files'] >= PREVIEW_FILES
                  or s['bytes'] + size > PREVIEW_BYTES):
                raise _PreviewEnd()
        if size > MAX_MEMBER or s['bytes'] + s['nestedBytes'] + size > MAX_BYTES:
            raise ArchiveError('文件或累计展开体积超过读取上限。')

    def copy(self, src, dst, size, counter):
        # Always consume the complete member before publishing any text, even
        # when the consumer stops immediately after its first hand.
        deflated = isinstance(src, zipfile.ZipExtFile) and src._compress_type == zipfile.ZIP_DEFLATED
        if deflated:
            # ZipExtFile silently trims the output to the declared size. A
            # one-byte sentinel detects a longer stream even with a prefix CRC.
            src._left += 1
        total = 0
        while True:
            self.check()
            buf = src.read(CHUNK)
            if not buf:
                break
            total += len(buf)
            if total > size:
                raise ArchiveError('读取时文件长度发生变化。')
            self.stats[counter] += len(buf)
            dst.write(buf)
        if total != size or (deflated and not src._decompressor.eof):
            raise ArchiveError('成员实际长度与声明长度不符。')
        dst.seek(0)

    @staticmethod
    def buffer(size, ram):
        if size <= ram:
            return io.BytesIO()
        directory = tempfile.gettempdir()
        if shutil.disk_usage(directory).free < size + (128 << 20):
            raise ArchiveError('临时磁盘空间不足。')
        return tempfile.TemporaryFile(dir=directory)

    def blocks(self, stream):
        # A few exports contain hundreds of MB of hands in one TXT. Preserve
        # the original CR/LF sequence and never split a hand between yields.
        carry = b''
        while True:
            self.check()
            chunk = stream.read(CHUNK)
            if not chunk:
                if carry:
                    yield carry
                return
            buf = carry + chunk
            end = 0
            for match in _HEADER.finditer(buf):
                end = match.start() + 1
            if end:
                yield buf[:end]
            carry = buf[end:]
            if len(carry) > TEXT_RAM:
                raise ArchiveError('单手过大或大文本没有可识别的手牌边界。')

    def text(self, src, size, name):
        with self.buffer(size, TEXT_RAM) as data:
            self.copy(src, data, size, 'bytes')
            self.stats['files'] += 1
            parts = (data.getvalue(),) if size <= TEXT_RAM else self.blocks(data)
            for part in parts:
                try:
                    text = part.decode('utf-8-sig')
                except UnicodeDecodeError:
                    try:
                        if _WESTERN.search(part):
                            try:
                                text = part.decode('cp1252')
                            except UnicodeDecodeError:
                                text = part.decode('gb18030')
                        else:
                            text = part.decode('gb18030')
                    except UnicodeDecodeError:
                        self.stats['undecodable'] += 1
                        self.stats['skipped'] += 1
                        if size > TEXT_RAM:
                            raise ArchiveError('大文本包含无法解码的内容。') from None
                        return
                yield name, text

    def archive(self, fp, prefix, depth):
        self.check()
        if depth > MAX_DEPTH:
            raise ArchiveError('ZIP 嵌套层数超过读取上限。')
        with _Zip(fp) as archive:
            self.stats['archives'] += 1
            for info in archive.members(self):
                if info.is_dir() or self.skip_mac_metadata(info.filename):
                    continue
                kind = self.kind(info.filename)
                if not kind:
                    continue
                name = prefix + info.filename
                self.budget(info.file_size, kind == 'zip')
                if self.preview:
                    self.compressed += info.compress_size
                    if self.compressed > PREVIEW_COMPRESSED:
                        raise _PreviewEnd()
                if info.flag_bits & 1:
                    raise ArchiveError('ZIP 包含加密成员，请先解密。')
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise ArchiveError('仅支持存储或 Deflate 压缩的 ZIP 成员。')
                if info.compress_type == zipfile.ZIP_STORED and info.compress_size != info.file_size:
                    raise ArchiveError('ZIP 存储成员长度不一致。')
                with archive.open(info) as src:
                    if kind == 'txt':
                        yield from self.text(src, info.file_size, name)
                    else:
                        with self.buffer(info.file_size, ZIP_RAM) as child:
                            self.copy(src, child, info.file_size, 'nestedBytes')
                            yield from self.archive(child, name + '!/', depth + 1)

    def walk(self, path, name, depth=0):
        self.check()
        if self.skip_mac_metadata(path.name):
            return
        if path.is_dir():
            if depth > 64:
                raise ArchiveError('文件夹层数超过读取上限。')
            with os.scandir(path) as items:
                for item in items:
                    self.entry()
                    if item.is_symlink() or getattr(item.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400:
                        self.stats['skipped'] += 1
                        continue
                    if item.is_file(follow_symlinks=False) or item.is_dir(follow_symlinks=False):
                        label = name + '/' + item.name if name else item.name
                        yield from self.walk(Path(item.path), label, depth + 1)
            return
        kind = self.kind(name)
        if not kind:
            return
        with path.open('rb', buffering=CHUNK) as src:
            if kind == 'zip':
                yield from self.archive(src, name + '!/' if depth else '', 1)
            else:
                size = os.fstat(src.fileno()).st_size
                self.budget(size)
                yield from self.text(src, size, name)


def iter_texts(path, cancel, stats, *, preview=False):
    """Yield (label, text) in source order. Large files repeat their label.

    Preview stops only between files. The caller may close the iterator at any
    yield to release all open directories, ZIP files and temporary streams.
    """
    path = Path(path)
    reader = _Reader(cancel, stats, preview)
    try:
        yield from reader.walk(path, '' if path.is_dir() else path.name)
    except _PreviewEnd:
        stats['truncated'] = True
    except (zipfile.BadZipFile, EOFError, zlib.error, struct.error,
            UnicodeDecodeError, NotImplementedError) as exc:
        raise ArchiveError('ZIP 损坏或格式不支持。' + str(exc)[:200]) from exc


def bulk_wpk(path, length):
    """Conservative routing hint for GG preflight, never used for importing.

    Only inspect short prefixes of direct TXT members. An ambiguous sample
    leaves the usual GG importer in control, including its error handling.
    """
    if length < _BULK_ENTRIES * _CENTRAL.size:
        return False
    hits = 0
    try:
        with _Zip(path) as archive:
            if archive.count < _BULK_ENTRIES:
                return False
            for index, info in enumerate(archive.members(_Reader(None, {}, True))):
                if index >= 128:
                    break
                if info.filename.lower().endswith('.csv'):
                    return False
                if not info.filename.lower().endswith('.txt') or not info.file_size:
                    continue
                if (info.flag_bits & 1 or info.compress_size > CHUNK or
                        info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    return False
                with archive.open(info) as src:
                    head = src.read(4096).removeprefix(b'\xef\xbb\xbf').lstrip()
                if b'Poker Hand #' in head or not _WPK_PREFIX.match(head):
                    return False
                hits += 1
                if hits == 8:
                    break
    except (ArchiveError, _PreviewEnd, zipfile.BadZipFile, EOFError, zlib.error,
            struct.error, UnicodeDecodeError, NotImplementedError):
        return False
    return hits >= 3
