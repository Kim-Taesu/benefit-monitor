"""Authenticated private-state encryption and allowlisted runtime archives."""
import gzip
import io
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import stat
import tempfile
import tarfile

from scripts.install_age import safe_path,verify_installation
from .trial_budget import secure_open

# Expanded size. Raised 32 -> 64 MiB (approved 2026-11-14): nine days of runs passed the 24 MiB preflight
# and stopped every paid step. The real storage bound is the 8 MiB encrypted file, which is unchanged.
MAX_RUNTIME_BYTES=64*1024*1024
# Daily multi-document research retains several small artifacts per request.
# The file count has a separate limit from the expanded and encrypted byte limits.
MAX_FILES=16384
CONTROL_FILES={'.tools/claude-trial/live/budget.json','cache/ai_daily/days.json'}
FOLDERS=('.tools/claude-trial/live/','.tools/ai-inputs/','.tools/ai-topic-inputs/',
         'cache/ai_review/','cache/ai_topics/','cache/ai_daily/','cache/ai_publish/',
         # Measurement rows (variant_trial): counts the approved measured days across runs.
         'cache/variant_trial/',
         # Stage 2 tab checks (2026-11-20): notice reasons and festival checks are kept so only new titles
         # and changed festival texts are sent again.
         'cache/tab_checks/',
         # Discovery search (2026-11-25): leads stay candidates for 14 days and the day's search runs once.
         'cache/discovery_search/',
         # Operations review (2026-11-28): the once-a-day record; saved again after the review (cloud_daily).
         'cache/ops_review/')
# Packed elsewhere (2026-11-27): the Claude response cache lives in half-month files (response_archive).
# Restore still accepts old archives that carry it.
EXCLUDED=('.tools/claude-trial/live/responses/',)
# Carry verification rotation across runners without archiving findings or locks.
FILES={'cache/ai_verify/state.json','report.json','cache/operational_state.json','cache/verified_items.json',
       'cache/district_candidates.json','cache/district_more_pages.json','cache/collection_log.json'}


def _allowed(name):
    path=PurePosixPath(name)
    if path.is_absolute() or path.as_posix()!=name or '..' in path.parts or '\\' in name or name in CONTROL_FILES:return False
    if (path.name.startswith('.env') or path.name in ('token.json','identity.txt')
            or path.suffix in ('.pem','.key','.p12','.pfx')):return False
    return name in FILES or any(name.startswith(folder) for folder in FOLDERS)


def _entries(root):
    root=Path(root).resolve();paths=set()
    for relative in FOLDERS:
        folder=safe_path(root,relative)
        if folder.exists():paths.update(folder.rglob('*'))
    paths.update(safe_path(root,name) for name in FILES)
    entries=[];total=0
    for path in sorted(paths):
        if path.is_symlink():raise ValueError('runtime archive cannot contain links')
        if not path.is_file():continue
        name=path.relative_to(root).as_posix()
        if name in CONTROL_FILES or path.name.startswith('.lock') or name.startswith(EXCLUDED):continue
        if not _allowed(name):raise ValueError('forbidden runtime path')
        total+=path.stat().st_size
        if total>MAX_RUNTIME_BYTES or len(entries)>=MAX_FILES:raise ValueError('runtime archive too large')
        entries.append((name,path))
    return entries,total


def pack_runtime(root):
    entries,_=_entries(root)
    output=io.BytesIO()
    with tarfile.open(fileobj=output,mode='w') as archive:
        for name,path in entries:archive.add(path,arcname=name,recursive=False)
    return gzip.compress(output.getvalue(),mtime=0)


RUN_ID=re.compile(r'[0-9a-f]{64}')
SAFE_PART=re.compile(r'[A-Za-z0-9._-]{1,40}')


def _group(name):
    """Allowlisted folder or file a runtime member counts toward; one level deeper for the trial folder, whose
    runs, caches and probe records are the usual suspects (2026-11-27: the runtime was back at 98%)."""
    for folder in FOLDERS:
        if name.startswith(folder):
            part=name[len(folder):].split('/',1)[0]
            if folder=='.tools/claude-trial/live/':
                return folder+(part if SAFE_PART.fullmatch(part) and not RUN_ID.fullmatch(part) else '*')
            return folder
    return name


def runtime_breakdown(root):
    """[{group, files, bytes, packed}] largest packed first: what each part adds to the packed runtime.
    Names are code allowlist folders, so it is public-safe; packed is each group gzipped on its own, an estimate."""
    groups={}
    for name,path in _entries(root)[0]:
        groups.setdefault(_group(name),[]).append(path)
    rows=[]
    for group,paths in groups.items():
        raw=b''.join(p.read_bytes() for p in paths)
        rows.append(dict(group=group,files=len(paths),bytes=len(raw),packed=len(gzip.compress(raw,mtime=0))))
    return sorted(rows,key=lambda r:-r['packed'])


# Paid work starts only with room for a full day of new runtime files under every limit.
PREFLIGHT_FILES=MAX_FILES*3//4
PREFLIGHT_BYTES=MAX_RUNTIME_BYTES*3//4
# 6 -> 7.5 MiB (approved 2026-11-16). The 0.5 MiB left is the margin for one run; its real growth per run
# is not measured, so read the packed size from the next runs before raising this again.
# 7.5 -> 15 MiB (approved 2026-11-29) with the encrypted file limit 8 -> 16 MiB (cloud_state.MAX_CIPHER); the same
# 1 MiB margin per run as a share of the cap.
PREFLIGHT_PACKED=15*1024*1024  # The encrypted file limit is 16 MiB.


def runtime_headroom(root):
    """None when the packed runtime leaves margin for today's run, else a short reason code."""
    try:
        entries,total=_entries(root)
        if len(entries)>PREFLIGHT_FILES:return 'runtime_files_near_limit'
        if total>PREFLIGHT_BYTES:return 'runtime_bytes_near_limit'
        if len(pack_runtime(root))>PREFLIGHT_PACKED:return 'runtime_packed_near_limit'
    except ValueError:
        return 'runtime_over_limit'
    return None


def restore_runtime(root,raw):
    root=Path(root).resolve()
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:plain=stream.read(MAX_RUNTIME_BYTES+MAX_FILES*2048+1)
        if len(plain)>MAX_RUNTIME_BYTES+MAX_FILES*2048:raise ValueError('runtime archive expands beyond limit')
        entries={};total=0
        with tarfile.open(fileobj=io.BytesIO(plain),mode='r:') as archive:
            for item in archive:
                if (not item.isfile() or not _allowed(item.name) or item.name in entries
                        or len(entries)>=MAX_FILES):raise ValueError('unsafe runtime archive member')
                target=safe_path(root,item.name)
                if target.exists():
                    info=target.stat()
                    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid():
                        raise ValueError('unsafe existing runtime destination')
                total+=item.size
                if total>MAX_RUNTIME_BYTES:raise ValueError('runtime archive too large')
                entries[item.name]=archive.extractfile(item).read()
        # Validate the entire archive before restoring any file.
        for name,content in entries.items():
            path=safe_path(root,name);path.parent.mkdir(parents=True,exist_ok=True)
            fd,temporary=tempfile.mkstemp(dir=path.parent,prefix='.restore-')
            try:
                with os.fdopen(fd,'wb') as stream:
                    stream.write(content);stream.flush();os.fsync(stream.fileno())
                os.replace(temporary,path)
            finally:
                if os.path.exists(temporary):os.unlink(temporary)
    except (OSError,EOFError,tarfile.TarError):raise ValueError('invalid runtime archive') from None


class AgeState:
    def __init__(self,root,identity):
        self.root=Path(root).resolve();self.identity=safe_path(self.root,identity)
        with os.fdopen(secure_open(self.identity,os.O_RDONLY)) as stream:raw=stream.read(4097)
        lines=[line for line in raw.splitlines() if line and not line.startswith('#')]
        if len(raw)>4096 or len(lines)!=1 or not re.fullmatch(r'AGE-SECRET-KEY-1[A-Z0-9]+',lines[0]):
            raise ValueError('invalid state identity')
        self.binary=verify_installation(self.root)
        if self.binary is None:raise ValueError('verified project-local age is required')
        keygen=self.binary.with_name('age-keygen')
        result=self._run([str(keygen),'-y',str(self.identity)])
        self.recipient=result.decode().strip()
        if not re.fullmatch(r'age1[a-z0-9]{20,200}',self.recipient):raise ValueError('invalid state recipient')

    @staticmethod
    def _run(args,raw=None):
        env={k:os.environ[k] for k in ('PATH','LANG','LC_ALL','TMPDIR') if k in os.environ}
        process=subprocess.run(args,input=raw,env=env,capture_output=True,timeout=60)
        if process.returncode:raise ValueError('private-state cryptographic operation failed')
        return process.stdout

    def encrypt(self,raw):
        if len(raw)>MAX_RUNTIME_BYTES:raise ValueError('private state too large')
        return self._run([str(self.binary),'--encrypt','--recipient',self.recipient],raw)

    def decrypt(self,cipher):
        if len(cipher)>MAX_RUNTIME_BYTES:raise ValueError('encrypted state too large')
        plain=self._run([str(self.binary),'--decrypt','--identity',str(self.identity)],cipher)
        if len(plain)>MAX_RUNTIME_BYTES:raise ValueError('decrypted state too large')
        return plain
