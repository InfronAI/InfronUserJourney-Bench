"""Check each indexed still against the exact paused video frame. Needs ffmpeg and Pillow.

Run on a built viewer or on an extracted offline release. Downsampling and
a conservative brightness threshold detect timing/viewport errors. This does
not test the truth of a UI claim or replace review of the full-resolution frame.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from PIL import Image,ImageChops,ImageStat

ROOT=Path(__file__).resolve().parents[1]
SIZE=(288,180)
FPS=24


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def inspect(movie):
    rec=load(movie.with_suffix('.json'))
    supplementary=(movie.parent/'steps.json').is_file()
    idx=movie.parent if supplementary else movie.parent.parent/'screens'
    stills=load(idx/('steps.json' if supplementary else movie.stem+'.json'))
    assert rec['id']==movie.stem and len(stills)==len(rec['steps'])
    assert hashlib.sha256(movie.read_bytes()).hexdigest()==rec['sha256']
    assert all(0<=f['frame_ms']<rec['video']['duration_ms'] for f in stills)
    # Chrome pauses on the video sample covering the requested time.
    wanted=[s['frame_ms']*FPS//1000 for s in stills]
    keep=sorted(set(wanted))
    select='+'.join(f'eq(n\\,{n})' for n in keep)
    buffer=subprocess.check_output(['ffmpeg','-v','error','-xerror','-threads','1',
        '-filter_threads','1','-i',str(movie),'-vf',f'select={select},scale=288:180:flags=area,format=gray',
        '-fps_mode','passthrough','-f','rawvideo','-'])
    length=SIZE[0]*SIZE[1]
    assert len(buffer)==len(keep)*length,movie
    paused={n:Image.frombytes('L',SIZE,buffer[i*length:(i+1)*length]) for i,n in enumerate(keep)}
    for s,n in zip(stills,wanted,strict=True):
        path=idx/(s['sha256']+'.jpg')
        assert hashlib.sha256(path.read_bytes()).hexdigest()==s['sha256']
        with Image.open(path) as frame:
            jpeg=frame.convert('L').resize(SIZE,Image.Resampling.BOX)
        diff=ImageStat.Stat(ImageChops.difference(jpeg,paused[n])).mean[0]
        yield dict(site=rec['site'],step=s['id'],at=s['frame_ms'],average=round(diff,4))


def main():
    if not __debug__:raise SystemExit('Run without -O')
    parser=argparse.ArgumentParser()
    parser.add_argument('report',type=Path,nargs='?',default=ROOT/'work/live_infron/report')
    parser.add_argument('--out',type=Path,help='Optional per-step diagnostic outside the viewer')
    args=parser.parse_args()
    checks=[]
    base=args.report/'gw'
    runs=load(base/'records.json')
    files=sorted(base.rglob('*.mp4'))
    published=load(base/'Infron-results.json')['rows']
    assert {r['taskId'] for r in runs}==published.keys()
    movies={r['media']['movie'] for r in runs}
    assert movies=={row['recording']['movie'] for row in published.values()}
    movies.update(f['movie'] for f in load(base/'Infron-coverage.json')['films'].values())
    assert {str(p.relative_to(base)) for p in files}==movies
    assert len(files)>=len(runs)>0
    for file in files:
        checks.extend(inspect(file))
    if args.out:
        assert not args.out.resolve().is_relative_to(args.report.resolve())
        args.out.write_text(json.dumps(checks,indent=2)+'\n',encoding='utf-8')
    outliers=[item for item in checks if item['average']>3]
    print(dict(movies=len(files),steps=len(checks),outliers=len(outliers),
               max_luma_error=max(item['average'] for item in checks)))
    assert not outliers,outliers


if __name__=='__main__':
    main()
