"""Current report inclusion policy and per-subject media allowlist."""
from datetime import datetime

from .protocol import require


def select_recordings(sources,assets):
    """Choose the most recent qualifying observation independently for each task and subject."""
    chosen={}
    for source in sources:
        for tid,group in source.items():
            for site,record in group.items():
                movie=record.get('movie')
                issues=[item for item in record.get('friction',[]) if (item.get('fix') or '').strip()]
                if not (issues or (record.get('fix') or '').strip()):
                    continue
                if not movie or not movie.endswith('.mp4') or movie not in assets:
                    continue
                path=assets[movie]
                if not path.is_file() or path.is_symlink() or not path.stat().st_size:
                    continue
                require((tid,site)==(record['task'],record['product']),'录像归属不匹配')
                prior=chosen.setdefault(tid,{}).get(site)
                if not prior or datetime.fromisoformat(record['began'])>datetime.fromisoformat(prior['began']):
                    row=dict(record,friction=issues)
                    for key in ('retake','firstStarted','take'):
                        row.pop(key,None)
                    chosen[tid][site]=row
    needed=set()
    for group in chosen.values():
        for site,row in group.items():
            movie=row['movie']
            folder=row.get('mediaDir',site+'/screens/')
            needed.update([movie,row.get('poster',movie[:-4]+'.jpg'),row['record'],
                           row.get('frames',folder+'steps.json')])
            needed.update(folder+step['frame']+'.jpg' for step in row['steps'])
    require(needed<=assets.keys(),'缺少录像对应的日志、封面或原帧')
    return chosen,{name:assets[name] for name in sorted(needed)}
