"""Curated exports only. No raw capture directories, account state, or diagnostics."""
from tempfile import TemporaryDirectory
import json
from pathlib import Path
from zipfile import ZipFile
from live_scenarios.portal import save_file
from ux_bench.release import _manifest,_write,_read
from . import ROOT,REPORT
from .protocol import require,digest
from .catalog import CATALOG_PACK

CATALOG_SITE='JourneyBench-catalog.zip'



def package(out=REPORT,dest=ROOT.parent/'export'):
    from .build import assemble,build,report_files,scene_catalog
    from .catalog_book import make,NAME
    from .current_round import folder, publish
    current=folder()
    if current:return publish(current,out,dest)
    data,media=assemble()
    assets=report_files(data,media)
    site=CATALOG_SITE
    supplemental=[CATALOG_PACK,'catalog.json','questions.json','infron-guides.json',NAME,'records.json']
    if 'faqRun' in data:
        from .results import NAME as runs
        from .blackbox import REVIEW
        supplemental.extend([runs+'.xlsx',runs+'.json',REVIEW+'.xlsx',REVIEW+'.json'])
    if 'coverageRun' in data:
        from .supplement import NAME as coverage_file
        supplemental.append(coverage_file)
        if 'audit' in data['coverageRun']:
            from .doc_review import NAME as review_file
            supplemental.append(review_file)
    with TemporaryDirectory(prefix='journeybench-workbook-') as tmp:
        make(Path(tmp)/NAME,scene_catalog(data),json.loads(assets['records.json']),data['qaEvidence'],
             data['explorations'],data['supplemental'],data['faq'],data['guides'],data.get('coverageRun'),data.get('blackbox'))
        assets[NAME]=(Path(tmp)/NAME).read_bytes()
    data['catalog_book']=NAME
    build(out,compiled=(data,assets))
    prefix='JourneyBench-gateway/'
    files={'README.md':ROOT/'OFFLINE.md','index.html':out/'index.html'}
    files.update({'gw/'+name:out/'gw'/name for name in assets})
    dest.mkdir(exist_ok=True,parents=True)
    tmp=dest/(site+'.partial')
    hashes={}
    try:
        with ZipFile(tmp,'w',allowZip64=True) as z:
            for name,item in sorted(files.items()):
                _write(z,prefix+name,_read(item),hashes)
            _manifest(z,prefix,hashes)
        with ZipFile(tmp) as z:
            require(z.testzip() is None,'离线包校验失败')
        tmp.replace(dest/site)
        for n in supplemental:
            save_file(dest/n,out/'gw'/n)
        for n in [site,*supplemental]:
            save_file(dest/(n+'.sha256'),digest((dest/n).read_bytes())+'  '+n+'\n')
    finally:
        tmp.unlink(missing_ok=True)
    # Only retire the old generated pair once the replacement zip has passed integrity checks.
    from .faq_run import NAME as obsolete
    for suffix in ('.json','.xlsx'):
        for tail in ('','.sha256'):
            path=dest/(obsolete+suffix+tail)
            if (dest/'Infron-results.json').is_file() and path.is_file() and not path.is_symlink():
                path.unlink()
    for old in ('JourneyBench-catalog-120.zip','JourneyBench-catalog-120.xlsx','JourneyBench-participants-120.zip'):
        for tail in ('','.sha256'):
            path=dest/(old+tail)
            if (dest/old.replace('-120','')).is_file() and path.is_file() and not path.is_symlink():
                path.unlink()
    return dict(site=site,participants=CATALOG_PACK,files=len(hashes))
