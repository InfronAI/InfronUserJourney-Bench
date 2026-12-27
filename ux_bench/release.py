"""Shared deterministic ZIP helpers used by the current gateway release."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo
import re

from live_scenarios.portal import save_file
from .dataset import ensure

PRIVATE=re.compile(rb'andrew\.zheng|@(?:infron|gettrust)\.ai|\bsk-(?:or-)?[a-z0-9_-]{18,}|'
                 rb'\b(?:token|password|session_id|access_token|invite_token)=\S{6,}|/Users/apple/|/var/folders/',re.I)


def _read(file:Path):
    ensure(file.is_file() and not file.is_symlink() and file.resolve()==file.absolute(),'文件无效 '+file.name)
    return file.read_bytes()


def _write(z:ZipFile, name:str, content:bytes, digests:dict):
    ensure(not name.startswith('/') and '..' not in Path(name).parts and name not in digests,'压缩包路径无效')
    ext=Path(name).suffix
    if ext in ('.csv','.html','.json','.md','.txt','.svg'):
        ensure(not PRIVATE.search(content),'附件需要重新检查隐私 '+name)
    entry=ZipInfo(name,(2026,12,20,0,0,0))
    entry.external_attr=0o100644 << 16
    entry.compress_type=ZIP_STORED if ext in ('.jpg','.png','.mp4','.pdf','.zip') else ZIP_DEFLATED
    z.writestr(entry,content)
    digests[name]=sha256(content).hexdigest()


def _manifest(z:ZipFile,prefix:str,digests:dict):
    data=''.join(f"{digest}  {name[len(prefix):]}\n" for name,digest in sorted(digests.items()))
    _write(z,prefix+'SHA256SUMS',data.encode(),digests)

__all__=['_read','_write','_manifest','save_file']
