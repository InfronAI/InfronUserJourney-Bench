"""Verify compositor time, then encode real browser frames as seekable H.264."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import argparse

from journey.recording import encode, frame_list, ffmpeg, probe


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def validate(take, root):
    sid = take['id']
    if not re.fullmatch('[A-Z][0-9]{1,2}', sid):
        raise ValueError('Invalid task id')
    cap = take['capture']
    duration = cap['end'] - cap['start']
    if take['kind'] != 'chromium-tab-screencast' or cap['streamed'] < 2:
        raise ValueError('Not a browser recording')
    if abs(datetime.fromisoformat(take['recorded']).timestamp()*1000 - cap['start']) > 1:
        raise ValueError('Inconsistent clock')
    clock = sorted(cap['clock'])
    if (cap['frames'] != len(clock) or len(clock) != len(cap['kinds'])
            or cap['kinds'].count('stream') != cap['streamed'] or clock[0] != 0 or clock[-1] != duration
            or max(t-s for s, t in zip(clock, clock[1:])) > 2500):
        raise ValueError('Incomplete frame stream')
    last = 0
    if not take['steps'] or take['steps'][0]['kind'] != 'open':
        raise ValueError('No entrance')
    for i, step in enumerate(take['steps'], 1):
        if step['seq'] != i or not last <= step['ms'] <= step['visible'] <= step['until'] <= duration:
            raise ValueError('Step timing mismatch')
        last = step['until']
        if not (step['result'] and step['label'] and step['why']):
            raise ValueError('Missing observation')
        if any(not step['ms'] <= e['at'] <= last for e in step['inputs']):
            raise ValueError('Input outside of action')
    if any(not (1 <= c['step'] <= len(take['steps']) and type(c['pass']) is bool) for c in take['checks']):
        raise ValueError('Bad check')
    movie = root / (sid + '.mp4')
    poster = root / (sid + '.jpg')
    if movie.is_symlink() or poster.is_symlink() or digest(movie) != take['sha256'] or digest(poster) != take['posterSha256']:
        raise ValueError('Media does not match the take')
    info = probe(movie)
    if (info != take['video'] or abs(info['duration_ms'] - duration) > 45
            or info['width'] != cap['width'] or info['height'] != cap['height']):
        raise ValueError('Video duration or dimensions mismatch')
    return take


def produce(src, dest, *, frame_policy=None):
    raw = json.loads((src/'take.json').read_text())
    sid = raw['id']
    if not re.fullmatch('[A-Z][0-9]{1,2}', sid) or sid != src.name:
        raise ValueError('Unexpected take')
    cap = raw['capture']
    begin = cap['start']
    actual = [int(line)-begin for line in (src/'frames.jsonl').read_text().splitlines()]
    if actual != cap['clock']:
        raise ValueError('Bad capture times')
    n, gap = frame_list(src, {**cap, 'presented':begin, 'feedback':[],
        'interactions':[{'at':s['ms']+begin,'kind':s['kind']} for s in raw['steps']]})
    if gap > 2500 or n != cap['frames']:
        raise ValueError(f'{sid} gap {gap}')
    if frame_policy is not None:
        raw['frameQA']=frame_policy(src,cap)
    # Earlier desktop takes predate the workspace-name DOM mask. Redact that
    # entire navigation block on every frame, including the poster and step stills.
    if raw.get('site')=='openrouter' and not raw.get('redaction'):
        if (cap['width'],cap['height'])!=(1440,900):
            raise ValueError('No verified privacy rectangle for these dimensions')
        raw['cover']=[0,0,372,140]
    info = encode(src, cap['end']-begin,cover=raw.get('cover'))
    dest.mkdir(exist_ok=True, parents=True)
    path = dest / (sid+'.mp4')
    (src/'capture.mp4').replace(path)
    ffmpeg('-v','error','-xerror','-i',str(path),'-f','null','-')
    poster = dest / (sid+'.jpg')
    hero = raw['steps'][min(1,len(raw['steps'])-1)]
    ffmpeg('-ss',str((hero['visible']+420)/1000),'-i',str(path),'-frames:v','1',
           '-vf',r'scale=min(980\,iw):-2','-q:v','3',str(poster))
    raw.update(video=info,sha256=digest(path),posterSha256=digest(poster),maxGap=gap)
    validate(raw, dest)
    (dest / (sid+'.json')).write_text(json.dumps(raw, ensure_ascii=False, separators=(',',':')))
    print(sid, info['duration_ms'], 'ms', cap['streamed'], 'compositor frames, max gap', gap,
          'ms', path.stat().st_size//1024, 'KiB', flush=True)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--site',choices=['infron','openrouter'],default='infron')
    parser.add_argument('tasks',nargs='+')
    args=parser.parse_args()
    root=Path('work/video-1219')
    if args.site!='infron':
        root=root/args.site
    for task in args.tasks:
        if not re.fullmatch('[A-Z][0-9]{1,2}',task):
            parser.error('Invalid task')
        folder=root/'incoming'/task
        if json.loads((folder/'take.json').read_text()).get('site','infron')!=args.site:
            parser.error('Recording belongs to another site')
        produce(folder,root/'qa')
