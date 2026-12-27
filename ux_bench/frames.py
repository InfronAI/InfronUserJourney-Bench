"""Select existing masked, recorded browser frames. Never synthesize a step image."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from live_scenarios.portal import save_file
from .dataset import ensure


def collect(src, records, reviewed):
    """Only called for a reviewed take. Copy one frame per result from the matching run."""
    src,records=Path(src),Path(records)
    task=reviewed['id']
    camera=reviewed['capture']
    take=json.loads((src/'take.json').read_text())
    ensure(all(reviewed[k]==v for k,v in take.items()) and take['id']==src.name, '录像与采集目录不一致')
    frames=[]
    rejected=set(reviewed.get('frameQA',{}).get('skipped',[]))
    for s in reviewed['steps']:
        choices=[(i,t) for i,t in enumerate(camera['clock']) if i not in rejected and s['visible']<=t<=s['until']]
        ensure(choices,task+' 观察时段没有原始帧')
        target=s['until']-300
        # A full idle sample in the same interval avoids short compositor redraws.
        def distance(p):
            cost=abs(p[1]-target)
            if 'frameQA' in reviewed and camera['kinds'][p[0]]=='idle':
                cost-=275
            return cost
        i,t=min(choices,key=distance)
        jpg=src/f'{i:06}.jpg'
        ensure(not jpg.is_symlink() and jpg.is_file(),'缺少录像帧')
        if reviewed.get('cover'):
            from journey.recording import ffmpeg
            from tempfile import TemporaryDirectory
            x,y,w,h=reviewed['cover']
            with TemporaryDirectory() as tmp:
                output=Path(tmp)/'masked.jpg'
                ffmpeg('-i',str(jpg),'-frames:v','1','-q:v','2','-vf',
                       f'drawbox=x={x}:y={y}:w={w}:h={h}:color=white:t=fill',str(output))
                data=output.read_bytes()
        else:
            data=jpg.read_bytes()
        ensure(data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'),'不是 JPEG')
        digest=sha256(data).hexdigest()
        save_file(records.parent/'screens'/f'{digest}.jpg',data)
        at=datetime.fromtimestamp((camera['start']+t)/1000,timezone.utc).isoformat(timespec='milliseconds')
        frames.append(dict(id=f"{task}-{s['seq']:02}",kind=s['kind'],at=at,action=s['label'],note=s['result'],
                           path=s['path'],width=camera['width'],height=camera['height'],frame_ms=t,sha256=digest))
    save_file(records.parent/'screens'/f'{task}.json',json.dumps(frames,ensure_ascii=False,indent=2))
    return frames
