"""Check path safety, archive content and every checksum in published packages."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

RELEASE=Path(__file__).resolve().parents[1]/'export'


def checked_zip(source,folder=None):
    with ZipFile(source) as z:
        names=z.namelist()
        assert len(set(names))==len(names)
        assert all(not Path(n).is_absolute() and '..' not in Path(n).parts for n in names)
        assert z.testzip() is None
        entries=[n for n in names if n.endswith('/SHA256SUMS')]
        assert len(entries)==1
        prefix=entries[0].removesuffix('SHA256SUMS')
        actual=set(names)-set(entries)
        listed=set()
        for line in z.read(entries[0]).decode().splitlines():
            checksum,rel=line.split('  ',1)
            name=prefix+rel
            assert name not in listed
            listed.add(name)
            assert sha256(z.read(name)).hexdigest()==checksum,name
        assert actual==listed
        print(prefix,len(actual),'checked files')
        if folder is not None:
            z.extractall(folder)
            return folder/prefix
        return len(listed)


def load(path):
    return json.loads(path.read_text(encoding='utf8'))


if __name__=='__main__':
    from tests.gateway_catalog_delivery import main
    main()
