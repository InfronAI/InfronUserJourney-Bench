"""Private intake of real browser recordings. Only reviewed takes can be published."""
import json
import re
import sys
from pathlib import Path
from hashlib import sha256
from ux_bench.media import produce, validate
from ux_bench.frames import collect
from journey.recording import ffmpeg
from live_scenarios.portal import save_file
from . import STUDY, WORK, ROOT
from .quality import presentation


def load(p):
    return json.loads(p.read_text(encoding='utf8'))


def intake(site,key,work=WORK,study=STUDY):
    if site not in load(ROOT/'products.json') or not re.fullmatch('G[0-9]{2}',key):
        raise ValueError('Unknown study or task')
    src=work/'incoming'/site/key
    qa=work/'qa'/site/'records'
    take=load(src/'take.json')
    if take['site']!=site or take['id']!=key:raise ValueError('Product mismatch')
    if take['suiteSha256']!=load(study/'freeze.json')['sha256']:raise ValueError('Suite mismatch')
    if not (qa/(key+'.json')).is_file():produce(src,qa,frame_policy=presentation)
    record=validate(load(qa/(key+'.json')),qa)
    frames=collect(src,qa,record)
    v=work/'review'/site/key
    v.mkdir(mode=0o700,parents=True,exist_ok=True)
    for i,frame in enumerate(frames,1):
        save_file(v/('s%02d.jpg'%i),qa.parent/'screens'/(frame['sha256']+'.jpg'))
    ffmpeg('-i',str(qa/(key+'.mp4')),'-vf','fps=1','-q:v','3',str(v/'t%03d.jpg'))
    n=len(frames)
    ffmpeg('-reinit_filter','0','-i',str(v/'s%02d.jpg'),'-vf',f'scale=480:300,tile=2x{(n+1)//2}:padding=3:margin=1:color=0xe5e9f0','-frames:v','1','-q:v','3',str(v.parent/(key+'.jpg')))


def approve(site,key,work=WORK,study=STUDY):
    folder=work/'qa'/site
    dest=study/site
    record=validate(load(folder/'records'/(key+'.json')),folder/'records')
    if record['site']!=site or record['id']!=key:raise ValueError('Product mismatch')
    frames=load(folder/'screens'/(key+'.json'))
    for f in frames:
        blob=(folder/'screens'/(f['sha256']+'.jpg')).read_bytes()
        if sha256(blob).hexdigest()!=f['sha256']:raise ValueError('Still mismatch')
        save_file(dest/'screens'/(f['sha256']+'.jpg'),blob)
    for name in ['screens/'+key+'.json','records/'+key+'.json','records/'+key+'.mp4','records/'+key+'.jpg']:
        save_file(dest/name,folder/name)


if __name__=='__main__':
    mode,site,key,*extra=sys.argv[1:]
    if extra:raise ValueError('Unexpected extra arguments')
    if mode=='intake':intake(site,key)
    elif mode=='approve':approve(site,key)
    else:raise ValueError('Unknown stage')
