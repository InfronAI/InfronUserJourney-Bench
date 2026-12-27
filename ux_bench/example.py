"""Publish a portable, independently rescorable attempt for every verified movie."""
from .dataset import specification, ensure
from .paired import save
from .protocol import prepare, score, fingerprint


def export_attempts(out,data,pairs,site):
    ctx=data['run']['execution']
    dest=out if site=='infron' else out/site
    spec=specification(data)
    attempts=[]
    for task in data['tasks']:
        task_id=task['id']
        movie=task.get('movie')
        if not movie:continue  # Missing prerequisites are not zero-second attempts.
        review=pairs[task_id]['left' if site=='infron' else 'right']
        if not review:continue
        rec=prepare(spec,task_id)
        cap=movie['capture']
        outcome=review.get('outcome',task['outcome'])
        rec.update(id=movie['run_id'],operator='ai',agent=ctx['agent']['name'],agent_version=ctx['agent']['version'],
            model=ctx['model']['name'],model_version=ctx['model']['version'],version_source=ctx['model']['source'],
            session_id=ctx['id'],started=movie['recorded'],duration_ms=movie['video']['duration_ms'],
            environment=f"{ctx['browser']} · {cap['width']} × {cap['height']} · {ctx['mode']}",note=review['review'],
            scope=movie['scope'],entry=movie['entry'],device=task['device'],
            blocked_reason=task.get('blocked_reason','') if outcome=='blocked' else '',
            comparison_exclusion=review.get('confound') or task.get('confound',''),
            detour_reason=review['review'] if outcome=='detour' else '',
            attachments=[dict(id='film',file='records/'+task_id+'.mp4',sha256=movie['sha256'])],
            steps=[dict(seq=s['seq'],ms=s['ms'],action=s['label'],expect=s['why'],observed=s['result'],evidence='film')
                   for s in movie['steps']],
            judgments=[dict(criterion=i,met=n>0 if n else None,step=abs(n) if n else None)
                       for i,n in enumerate(review['results'],1)])
        result=score(spec,rec,dest)
        ensure(result['outcome']==outcome,'实录评分和审核结论不符 '+task_id)
        if task_id=='D2' and pairs[task_id]['paired']:
            save(dest,'example-D2.json',rec)
        attempts.append(rec)
    if attempts:
        save(dest,'attempts.json',dict(format='ux-attempts-1',spec_sha256=fingerprint(spec),attempts=attempts))
    return len(attempts)
