"""Build the viewer, check the evidence, or create an offline release."""
import argparse
import json
from . import REPORT
from .build import build,assemble


def main():
    p=argparse.ArgumentParser(description='JourneyBench 网关体验基准')
    p.add_argument('action',choices=['build','verify','package','drill','catalog','package-catalog','status'])
    p.add_argument('--task',help='只查看指定题号，例如 R01 或 ZDR03')
    p.add_argument('--find',help='查找目录关键词，例如 SSE')
    args=p.parse_args()
    cmd=args.action
    if (args.task or args.find) and cmd not in ('drill','catalog'):
        p.error('只有 catalog 和 drill 支持查询')
    if cmd in ('drill','catalog'):
        from .catalog import combined,extension
        from . import ROOT
        from .protocol import load_suite
        if cmd=='drill':
            from .recovery import drills
            rows=drills()
        else:
            from . import STUDY
            suite=load_suite(ROOT/'suite.json',json.loads((STUDY/'freeze.json').read_text()))
            catalog=combined(suite,extension(suite))
            extra=catalog['supplemental']
            original={t['id']:t for t in catalog['tasks']}
            rows=[]
            for k,entry in catalog['faq']['items'].items():
                if k in original:
                    item=dict(original[k], **entry, exploration=catalog['missions'][k])
                    item['journey']=dict(item['journey'], steps=entry['steps'])
                else:
                    item=entry.copy()
                    if k.startswith('ZDR'):
                        item.update(references={n:extra['sources'][n] for n in entry['sources']})
                    if entry['protocol']:
                        item.update(model=extra['model'],transport=extra['transport'])
                    if k=='ZDR05':
                        item['matrix']=extra['matrix']
                rows.append(item)
        selected=[r for r in rows if (not args.task or r['id']==args.task.upper())
                  and (not args.find or args.find.casefold() in json.dumps(r,ensure_ascii=False).casefold())]
        if not selected:p.error('未找到匹配题目')
        result={'mode':'offline-simulation' if cmd=='drill' else 'catalog','count':len(selected),'items':selected}
        if cmd=='catalog' and not args.task and not args.find:
            result['groups']=catalog['faq']['groups']
        if cmd=='drill':
            result['passed']=sum(r['passed'] for r in selected)
            if result['passed']!=len(selected):
                print(json.dumps(result,ensure_ascii=False,indent=2))
                raise SystemExit(1)
    elif cmd in ('verify','status') and (REPORT.parent.parent/'active-round.json').exists():
        from .current_round import folder,assemble_current
        data,assets=assemble_current(folder())
        result=dict(round=data['currentRound']['id'],questions=len(data['faq']['items']),
                    records=len(data['faqRun']['rows']),files=len(assets),docs=data['currentRound']['docs'])
    elif cmd in ('package','package-catalog'):
        from .release import package
        result=package()
    elif cmd=='build':
        build()
        result={'page':str(REPORT/'index.html')}
    else:
        data,assets=assemble()
        from .scope import active
        runs=active(data['runs'])
        result={'tasks':len(active(data['journeys'])),
                'tasksWithRecords':len(runs),'records':sum(map(len,runs.values())),
                'explorations':len(active(data['explorations'])),
                'recordings':sum(name.endswith('.mp4') for name in assets),
                'subjects':{k:list(group) for k,group in runs.items()}}
        from collections import Counter
        from . import faq_run
        questions=json.dumps(data['faq'],ensure_ascii=False,indent=2)+'\n'
        result['questions']=len(data['faq']['items'])
        faq_run.include(data,{'questions.json':questions})
        if 'faqRun' in data:
            run=data['faqRun']
            result['faqRun']={'results':Counter(v['status'] for v in active(run['rows']).values()),
                              'http':Counter(e['status'] for e in run['events'].values()),
                              'realtime':run['realtime']['mode'],'budget':run['budget']}
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
