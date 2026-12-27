"""Internal frame quality check. Does not draw, crop, or alter the source images.

Occasionally the browser supplies a 1/2-size transient redraw in a full-size
surface, for one compositor tick. Only choose a different *existing* original
frame from the same observation interval. Never interpolate or stretch a frame.
"""
from datetime import datetime,timezone
from functools import lru_cache
import json
from . import WORK,STUDY
from .protocol import require, digest
from .protocol import load as load_text
from live_scenarios.portal import save_file


def load(path):
    return json.loads(load_text(path))


def transient(frame):
    from PIL import Image,ImageStat
    with Image.open(frame) as im:
        im.draft('L',(160,100))
        w,h=im.size
        left=ImageStat.Stat(im.crop((0,0,w//2,h//2)))
        right=ImageStat.Stat(im.crop((w//2+3,0,w,h)))
        lower=ImageStat.Stat(im.crop((0,h//2+3,w,h)))
        return (left.stddev[0]>3 and right.stddev[0]<.8 and lower.stddev[0]<.8
            and abs(right.mean[0]-lower.mean[0])<2)


def different_viewport(frame,cam):
    """CDP can briefly append a right gutter when moving between tabs.

    Accept a proportional compositor sample (including one-pixel rounding).
    Never stretch, crop or paint over a partial capture.
    """
    from PIL import Image
    with Image.open(frame) as im:
        width,height=im.size
    return abs(width*cam['height']-height*cam['width'])>max(cam['width'],cam['height'])


def magnified_updates(src,cam,skipped):
    """Detect a brief 2x top-left redraw using an adjacent full-frame reference.

    Only compare stream updates with independent, full-page samples taken
    less than 100 ms apart. Never use a crop as output or as evidence.
    """
    from PIL import Image,ImageStat,ImageChops
    @lru_cache(maxsize=24)
    def thumb(i):
        with Image.open(src/f'{i:06d}.jpg') as image:
            image.draft('L',(119,65))
            gray=image.convert('L').resize((180,112),Image.Resampling.BOX)
            return gray.resize((90,56),Image.Resampling.BOX),gray.crop((0,0,90,56))
    def error(a,b):
        return ImageStat.Stat(ImageChops.difference(a,b)).mean[0]
    order=sorted((ms,i) for i,ms in enumerate(cam['clock']) if i not in skipped)
    refs=[(ms,i) for ms,i in order if cam['kinds'][i]!='stream']
    flagged=set()
    for ms,i in order:
        if cam['kinds'][i]!='stream':continue
        for delta,j in sorted((abs(at-ms),j) for at,j in refs if abs(at-ms)<100):
            full,_=thumb(i)
            orig,corner=thumb(j)
            direct=error(full,orig)
            if direct>=10 and error(full,corner)<=min(4,.38*direct):
                flagged.add(i)
                break
    thumb.cache_clear()
    # A sustained change may reflect a user's action, not a compositor glitch.
    return [idx for p,(_,idx) in enumerate(order)
            if idx in flagged and p>0 and p+1<len(order)
            and order[p-1][1] not in flagged and order[p+1][1] not in flagged]


def presentation(src,cam):
    """Keep the real clock and exclude only defective compositor updates.

    No synthesized images or interpolated motion. A previous complete image
    remains until the next complete update at its original acquisition time.
    A long interruption must still fail even after removing defective samples.
    """
    require(len(cam['clock'])==len(cam['kinds'])==cam['frames'],'采集计数不符')
    skipped=[]
    changed_shape=[]
    order=sorted(enumerate(cam['clock']),key=lambda p:p[1])
    for i,ms in order:
        frame=src/f'{i:06d}.jpg'
        if cam['kinds'][i]=='stream' and different_viewport(frame,cam):
            skipped.append(i)
            changed_shape.append(i)
        elif cam['kinds'][i]=='stream' and transient(frame):
            skipped.append(i)
    magnified=magnified_updates(src,cam,set(skipped))
    drop=set(skipped).union(magnified)
    skipped=[i for i,ms in order if i in drop]
    kept={ms:i for i,ms in order if i not in drop}
    times=sorted(kept)
    require(len(kept)>2 and times[0]==0 and times[-1]==cam['end']-cam['start'],'缺少首尾实录')
    gap=max(b-a for a,b in zip(times,times[1:]))
    require(gap<=2500,'清除绘制异常后采样间隔超标')
    lines=['ffconcat version 1.0']
    for i,t in enumerate(times):
        lines.extend([f'file {kept[t]:06d}.jpg','option framerate 1000'])
        if i<len(times)-1:
            lines.append(f'duration {(times[i+1]-t)/1000:.3f}')
    (src/'frames.ffconcat').write_text('\n'.join(lines)+'\n')
    result=dict(skipped=skipped,reason='incomplete-compositor-redraw',maxGap=gap,
                sourceFrames=cam['frames'],presentedUpdates=len(times))
    if changed_shape:
        result.update(viewportMismatch=changed_shape,reason='incomplete-redraw-or-viewport-mismatch')
    if magnified:
        result.update(magnifiedUpdates=magnified,reason='incomplete-redraw-or-viewport-mismatch')
    return result


def refine(site,key,folder,write=False,work=WORK):
    from PIL import Image
    report=[]
    frames=load(folder/'screens'/(key+'.json'))
    rec=load(folder/'records'/(key+'.json'))
    cam=rec['capture']
    src=work/'incoming'/site/key
    size=(cam['width'],cam['height'])
    def full(path):
        with Image.open(path) as im:
            return im.size==size and not transient(path)
    for step,f in zip(rec['steps'],frames,strict=True):
        original=folder/'screens'/(f['sha256']+'.jpg')
        require(digest(original.read_bytes())==f['sha256'],'原帧不匹配')
        if full(original):continue
        frame_time=f['frame_ms']
        nearby=sorted((abs(ms-frame_time),i,ms) for i,ms in enumerate(cam['clock'])
            if step['visible']<=ms<=step['until'] and ms!=frame_time)
        for delta,index,ms in nearby:
            jpg=src/('%06d.jpg'%index)
            require(jpg.is_file() and not jpg.is_symlink(),'缺少原帧')
            if not full(jpg): continue
            info=dict(site=site,task=key,step=step['seq'],old=frame_time,at=ms,source_index=index)
            report.append(info)
            if write:
                at=datetime.fromtimestamp((cam['start']+ms)/1000,timezone.utc).isoformat(timespec='milliseconds')
                f.update(at=at,frame_ms=ms,width=size[0],height=size[1],sha256=digest(jpg.read_bytes()))
                save_file(folder/'screens'/(f['sha256']+'.jpg'),jpg)
            break
        else:raise ValueError(f'{site}/{key} 第 {step["seq"]} 步缺少完整采样帧')
    if report and write:save_file(folder/'screens'/(key+'.json'),json.dumps(frames,ensure_ascii=False,indent=2))
    return report


def check_viewport(site,key,study=STUDY,work=WORK):
    """Re-encode the original take after checking for viewport discontinuities."""
    from ux_bench.media import produce,validate
    base=study/site/'records'
    record=validate(load(base/(key+'.json')),base)
    src=work/'incoming'/site/key
    cap=record['capture']
    candidate=presentation(src,cap)
    if record['frameQA']==candidate:return
    indices=set(candidate.get('viewportMismatch',[])).union(candidate.get('magnifiedUpdates',[]))
    require(set(candidate['skipped'])==indices.union(record['frameQA']['skipped']),'与画幅无关的帧被改动')
    dst=work/'playback-check-v2'/site/'records'
    backup=work/'before-playback-check-v2'/site/'records'
    if not (dst/(key+'.json')).exists():
        produce(src,dst,frame_policy=presentation)
    updated=validate(load(dst/(key+'.json')),dst)
    policy=updated['frameQA']
    require(policy==candidate,'转码中的质量检查结果与预检不符')
    for field,val in record.items():
        if field not in ('sha256','posterSha256','frameQA'):
            require(updated[field]==val,'录制过程、画幅、时长或判据有变化')
    kept={ms for i,ms in enumerate(cap['clock']) if i not in set(policy['skipped'])}
    for f in load(study/site/'screens'/(key+'.json')):
        require(f['frame_ms'] in kept,'对应步骤未保留清晰原帧')
    for ext in ['.mp4','.jpg','.json']:
        if not (backup/(key+ext)).exists():save_file(backup/(key+ext),base/(key+ext))
    validate(load(backup/(key+'.json')),backup)
    for ext in ['.mp4','.jpg','.json']:save_file(base/(key+ext),dst/(key+ext))


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('--select',action='store_true',help='选取同时段的完整原帧')
    p.add_argument('--check-viewport',action='store_true',help='排除标签切换时画幅不完整的浏览器更新')
    args=p.parse_args()
    items=[]
    for key,group in load(STUDY/'reviews.json').items():
        for site in group:
            items.extend(refine(site,key,STUDY/site,args.select,WORK))
            if args.check_viewport:check_viewport(site,key,STUDY,WORK)
    print(json.dumps(items,ensure_ascii=False))
    if args.select and items:
        path=WORK/'frame-selection.json'
        save_file(path,json.dumps((load(path) if path.exists() else [])+items,indent=2))
