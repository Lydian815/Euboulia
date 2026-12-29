"""Bounded input-order parsing. Only the caller opens the SQLite database."""
from collections import deque
from concurrent.futures import ProcessPoolExecutor, TimeoutError
import itertools
import json
import multiprocessing
import os
from pathlib import Path
import sys
import time
import zipfile
import archive_tree
import store

# At most one import per worker lifetime. ZIP streams and names stay local to it.
_worker_zip = None
_worker_cache = {}


def _parse(row, source, cache,compact=False,record=None):
    text, mapping = row
    try:
        accounts = json.loads(mapping) if mapping != '{}' else None
        hand, people, seats = store.parse(text, source, accounts, cache,compact=compact,record=record)
        return hand, people, seats, bool(accounts)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
        return None


def _bulk(rows,source,cache,batch):
    import block_import
    def chunks():
        for row in rows:
            record=[]
            item=_parse(row,source,cache,True,record)
            action=b''
            if item and b'Dealt to ' not in item[0][4]:
                drop=record.pop()
                action=block_import.events(record,drop)
            yield item,action
    yield from block_import.pages(chunks(),*batch)

def _worker(task, path, source,compact=False,batch=None):
    global _worker_zip
    if isinstance(task, int):
        if _worker_zip is None:
            _worker_zip = zipfile.ZipFile(path)
        with _worker_zip.open(_worker_zip.infolist()[task]) as stream:
            if batch:return list(_bulk(store._records(stream,'.txt'),source,_worker_cache,batch))
            return [_parse(row, source, _worker_cache,compact) for row in store._records(stream, '.txt')]
    if batch:return list(_bulk(task,source,_worker_cache,batch))
    return [_parse(row, source, _worker_cache,compact) for row in task]


def _blocks(rows):
    block = []
    size = 0
    for row in rows:
        block.append(row)
        size += len(row[0] or '') + len(row[1] or '')
        if len(block) >= 384 or size >= 1_000_000:
            yield block
            block = []
            size = 0
    if block:
        yield block


def _tasks(path, limit, cancel=None):
    # Streaming the exact prefix avoids opening later files beyond a requested cap.
    if limit is not None:
        yield from _blocks(itertools.islice(store.records(path,cancel), limit))
        return
    with zipfile.ZipFile(path) as z:
        for owner,index,info,ext in archive_tree.entries(z,cancel):
            if owner is z and ext == '.txt' and 0 < info.file_size <= 8_000_000:
                yield index
            else:
                # Avoid collecting an entire large member in memory.
                with owner.open(info) as stream:
                    yield from _blocks(store._records(stream, ext))


def memory_available():
    """Best effort only. No dependency on psutil in the embedded runtime."""
    try:
        if os.name=='nt':
            import ctypes
            info=(ctypes.c_ulonglong*8)()
            info[0]=ctypes.sizeof(info)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(info)):return int(info[2])
        if hasattr(os,'sysconf'):return os.sysconf('SC_AVPHYS_PAGES')*os.sysconf('SC_PAGE_SIZE')
    except (ImportError,OSError,ValueError,AttributeError):
        pass
    return None

def _worker_count(path, limit):
    if isinstance(path,archive_tree.Folder):return 0
    if limit is not None and limit < 4096:
        return 0
    if Path(path).suffix.lower() != '.zip' or Path(path).stat().st_size < 600_000:
        return 0
    cpus = getattr(os,'process_cpu_count',os.cpu_count)() or 1
    if cpus < 4 or multiprocessing.current_process().daemon:
        return 0
    if not os.path.isfile(getattr(sys.modules.get('__main__'),'__file__','') or ''):
        return 0
    available=memory_available()
    if available is not None and available<(1536<<20):return 0
    if not zipfile.is_zipfile(path):return 0
    with zipfile.ZipFile(path) as archive:
        size = archive_tree.workload(archive)
    if size < 5_000_000:
        return 0
    # CPU, data volume and free memory are independent upper bounds. The
    # ordered SQLite writer and codec consume part of the machine as well.
    cap=min(12,max(2,cpus-2),max(2,size//6_000_000))
    cap=min(cap,max(1,(available-(768<<20))//(256<<20)) if available else 2)
    if limit is not None:cap=min(cap,max(2,limit//3000))
    return cap if cap>1 else 0


def parsed_records(path, limit, source, cancel, state,*,compact=False,batch=None):
    if batch:
        import native_import
        if native_import.available(path,limit):
            yield from native_import.parsed(path,source,batch,state,cancel)
            return
    count = _worker_count(path, limit)
    pool = None
    state['workers'] = 0
    if count:
        try:
            pool = ProcessPoolExecutor(max_workers=count, mp_context=multiprocessing.get_context('spawn'))
            # Validate embedded runtime and process permissions before consuming any input.
            probe = pool.submit(_worker, [], path, source)
            # No input has been consumed yet. A blocked process bootstrap must
            # not prevent cancellation or the ordinary streaming fallback.
            until = time.monotonic() + 15
            while not probe.done():
                if cancel and cancel():
                    raise store.Cancelled()
                try:
                    probe.result(timeout=.15)
                except TimeoutError:
                    if time.monotonic() >= until:
                        raise
            probe.result()
        except (OSError, RuntimeError, ImportError, store.Cancelled) as exc:
            if pool is not None:
                if hasattr(pool,'terminate_workers'):pool.terminate_workers()
                else:pool.shutdown(wait=False,cancel_futures=True)
            if isinstance(exc, store.Cancelled):
                raise
            pool = None
    if pool is None:
        cache = {}
        if batch:
            yield from _bulk(itertools.islice(store.records(path,cancel),limit),source,cache,batch)
            return
        for row in itertools.islice(store.records(path,cancel), limit):
            yield _parse(row, source, cache,compact)
        return
    state['workers'] = count
    tasks = _tasks(path, limit, cancel)
    pending = deque()
    try:
        while True:
            if cancel and cancel():
                raise store.Cancelled()
            while len(pending) < count + 1:
                task = next(tasks, None)
                if task is None:
                    break
                pending.append(pool.submit(_worker, task, path, source,compact,batch))
            if not pending:
                break
            future = pending.popleft()
            while True:
                try:
                    result_rows = future.result(timeout=.15)
                    break
                except TimeoutError:
                    if future.done():
                        result_rows = future.result()
                        break
                    if cancel and cancel():
                        raise store.Cancelled()
            yield from result_rows
            del result_rows, future
    finally:
        tasks.close()
        pool.shutdown(wait=True, cancel_futures=True)
