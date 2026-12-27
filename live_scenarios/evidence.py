"""Captures are bound to a single run. A user-supplied video is not proof of model identity."""

from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from journey.recording import encode, ffmpeg, frame_list
from .grading import site_url

REQUIRED = {
    'L01': 'click_partner_route click_partner_route switch_tab switch_tab switch_tab navigate_explore',
    'L02': 'goto_redirect check_footer_deeplink',
    'L03': 'type_slug_no_enter press_enter_search empty_state_probe clear_recover',
    'L04': 'click_video_tab click_image_tab click_free_models',
    'L05': 'switch_table_view open_filters',
    'L06': 'search_filter open_detail browser_back',
    'L07': 'enter_discounted toggle_table filter_in_collection breadcrumb_back',
    'L08': 'search_provider open_provider_detail',
    'L09': 'copy_model_id jump_quickstart open_model_family',
    'L10': 'inspect_standard inspect_flex',
    'L11': 'inspect_drawer inspect_drawer inspect_drawer',
    'L12': 'check_std_quickstart check_flex_quickstart switch_code_tabs switch_api_reference',
    'L13': 'switch_locale_zh restore_locale_en',
    'L14': 'switch_routing_strategy switch_routing_strategy switch_routing_strategy modify_budget toggle_panel reset_routing_settings',
    'L15': 'open_routing_library inspect_prism_catalog inspect_prism_experiments quick_guide',
    'L16': 'open_search_modal search_docs_query open_routing_doc',
    'L17': 'check_llms_txt switch_doc_section switch_doc_section switch_doc_section switch_doc_section switch_doc_section',
    'L18': 'inspect_login_href inspect_login_href inspect_login_href',
    'L19': 'goto_video_tab inspect_video_detail',
    'L20': 'check_mobile_models check_mobile_detail mobile_drawer_open mobile_drawer_cycle'
}


def timestamps_valid(item):
    try:
        start, end = (datetime.fromisoformat(item[k]) for k in ('started_utc', 'ended_utc'))
        elapsed = item['elapsed_ms']
        steps = item['steps']
        return bool(steps and start.tzinfo and end.tzinfo and type(elapsed) is int and elapsed > 0
                    and abs((end-start).total_seconds()*1000-elapsed) <= 2
                    and all(type(s['ms']) is int and (steps[i-1]['ms'] if i else 0) <= s['ms'] <= elapsed
                            and s['seq'] == i+1 and site_url(s['url']) and str(s['action']).strip()
                            for i, s in enumerate(steps)))
    except (TypeError, KeyError, ValueError, IndexError):
        return False


def witnessed(snapshot):
    """Independently rebuild comparable values from the two observed rows."""
    if not isinstance(snapshot, dict):
        return {}
    result = {'standard_provider_count': snapshot.get('standard'), 'flex_provider_count': snapshot.get('flex')}
    for rank, row in enumerate(snapshot.get('rows', [])[:2], 1):
        value = row.get('raw', '')
        if row.get('name'):
            value = (f"{row['name']} ({row.get('discount')}% off, "
                     f"Input {row.get('input')}/M, Output {row.get('output')}/M)")
        result[f'flex_rank{rank}_provider'] = value
    return result


def encode_stream(folder, item):
    cap = item['capture']
    if not cap.get('closed') or not cap.get('streamed') or cap.get('interrupted'):
        raise ValueError('缺少连续浏览器帧流')
    start = cap['start']
    if (abs(datetime.fromisoformat(item['started_utc']).timestamp()*1000-start) > 1
            or cap['end'] - start != item['elapsed_ms']):
        raise ValueError('录像时钟与任务不一致')
    n, gap = frame_list(folder, {**cap, 'presented': start, 'feedback': [],
                                 'interactions': [{'at': start+s['ms'], 'kind':s['action']} for s in item['steps']]})
    if n != cap['frames'] or gap > 2500:
        raise ValueError('帧清单不完整或录制间隔超过 2.5 秒')
    info = encode(folder, item['elapsed_ms'])
    return {**info, 'source_frames':n, 'max_gap_ms':gap, 'streamed':cap['streamed'],
            'frame_ms':[int(x)-start for x in (folder/'frames.jsonl').read_text().splitlines()]}


def content_hash(sid, started, ended, steps, output, shot, video, observation):
    record = [sid, started, ended, steps, output, sha256(shot or b'').hexdigest(),
              sha256(video or b'').hexdigest(), observation]
    return sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def attachment(root, name):
    """Imports are portable bundles, with paths relative to the JSON file."""
    path = Path(name)
    resolved = (root/path).resolve()
    if not resolved.is_relative_to(root.resolve()) or not resolved.is_file():
        raise ValueError('附件需与提交文件位于同一目录树')
    return resolved


def inspect_import(path):
    # Browser exports can use different time bases, frame rates and audio.
    # Only import a video stream, with no unrelated tracks.
    proc = subprocess.run(['ffprobe','-v','error','-protocol_whitelist','file',
                           '-show_entries','stream=codec_type,codec_name,width,height,duration:'
                           'format=format_name:packet=pts_time','-of','json',str(path)],
                          capture_output=True,timeout=60,check=True)
    data = json.loads(proc.stdout)
    streams = data.get('streams',[])
    if (path.suffix.lower() != '.mp4' or 'mp4' not in data['format']['format_name']
            or len(streams)!=1 or streams[0].get('codec_name')!='h264'
            or streams[0].get('codec_type')!='video'):
        raise ValueError('外部录像须为单路无声 H.264 MP4')
    v=streams[0]
    pts=sorted(round(float(p['pts_time'])*1000) for p in data['packets'])
    duration=round(float(v['duration'])*1000)
    if len(pts)<3 or abs(pts[0])>80 or max(b-a for a,b in zip(pts,pts[1:]+[duration]))>2500:
        raise ValueError('外部录像时间戳不连续')
    return {'width':v['width'],'height':v['height'],'duration_ms':duration,'source_frames':len(pts)}


def collect(item, root, evaluation, *, internal=False):
    reasons = []
    sid = item['scenario_id']
    capture = item.get('capture') if internal else None
    shot = video = None
    info = {}
    clock = timestamps_valid(item)
    if not clock:
        reasons.append('缺少完整的起止时间或单调递增的步骤时间轴')
    if internal and evaluation['status']=='PASS':
        seq = iter(s['action'] for s in item.get('steps',[]))
        if not all(action in seq for action in REQUIRED[sid].split()):
            reasons.append('缺少关键操作或操作顺序不符')
        if sid == 'L10' and not evaluation.get('pricing_checked'):
            reasons.append('无当次价格表')
    try:
        if capture or (not internal and item.get('screenshot_path')):
            path = root/(sid+'.jpg') if internal else attachment(root,item['screenshot_path'])
            data = path.read_bytes()
            if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
                raise ValueError('截图不是完整 JPEG')
            shot = data
    except (OSError, ValueError, TypeError):
        reasons.append('JPEG 附件无效或超出目录')
    if not shot:
        reasons.append('无截图')
    try:
        if capture:
            folder = root/sid
            info = encode_stream(folder,item)
            path = folder/'capture.mp4'
        elif not internal and item.get('video_path'):
            path = attachment(root,item['video_path'])
            info = inspect_import(path)
        else:
            raise ValueError(item.get('capture_error') if internal and item.get('capture_error') else '无全程 MP4')
        ffmpeg('-xerror','-protocol_whitelist','file','-i',str(path),'-f','null','-')
        video = path.read_bytes()
        if abs(info['duration_ms']-item.get('elapsed_ms',0))>80 or 'variable_timing' in info:
            reasons.append('录像时长或帧时间不符')
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.SubprocessError, ArithmeticError) as exc:
        reasons.append(str(exc)[:180] if isinstance(exc,ValueError) else '无法验证录像')
    if not internal:
        reasons.append('外部提交，来源未经独立验证')
    if evaluation['status']=='BLOCKED':
        reasons.append('任务受阻')
    evaluation['evidence'] = {
        'verified': bool(video and shot and internal and not reasons),
        'reasons':reasons, 'timeline_valid':clock, 'video':info if video else None,
        'source':'browser' if internal else 'external', 'identity_verified':False,
        'sha256':content_hash(sid,item.get('started_utc'),item.get('ended_utc'),item.get('steps',[]),
                              item.get('output',{}),shot,video,evaluation.get('pricing_snapshot')),
    }
    return shot,video
