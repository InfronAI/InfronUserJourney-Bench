"""Publish only timing and billing facts needed to reproduce the two R2 console lookups."""
from datetime import datetime
import json
import re

from . import ROOT
from .protocol import content, require, SECRETS
from .onsite import released_events
from .retests import ROUNDS

FILE='request-examples.json'
WORKSPACES={'openrouter':'JB-20261220-Test-A','requesty':'JB-20261220-R2-A'}
TIMING=('status','at','stream','headers_ms','elapsed_ms','first_fragment_ms','usage_ms','done_ms',
        'events','fragments','done_sentinel','finish','usage')


def project(events):
    def event(name):
        return events[name+'.json']['fields']
    pairs={}
    for site,workspace in WORKSPACES.items():
        for tid in ('G03','G11'):
            trace=event('live/'+site+'-'+tid)
            require(trace['site']==site and trace['task']==tid,'请求站点或题号不符')
            data={k:trace.get(k) for k in TIMING}
            data.update(site=site,task=tid,workspace=workspace)
            if site=='openrouter':
                source=event('workspaces/openrouter-upstream-pair')
                costs=event(f'workspaces/openrouter-{tid}-reconcile')
                row,=[r for r in source['rows'] if r['task']==tid]
                require(row['matched'] and source['matchedBy']=='sha256' and row['status']==trace['status'] and
                        row['model'] and source['workspace']==costs['workspace']==workspace and costs['empty'] and
                        costs['zeroSpend'] and re.fullmatch(r'\d+ms',row['elapsed']),'上游日志与客户端或账单不匹配')
                data.update(view=source['view'],log_ms=int(row['elapsed'][:-2]),provider=row['provider'],
                            match='digest',charge='workspace-zero')
            else:
                source=event('workspaces/requesty-A-logs')
                detail=event(f'workspaces/requesty-{tid}-detail')
                proof=event(f'workspaces/requesty-{tid}-reconciled')
                row,=[r for r in source['rows'] if r['task']==tid]
                require(source['workspace']==detail['workspace']==proof['workspace']==workspace and
                        all(row[v] for v in ('provider','target','success','sameClock','testKey','sameUsage','sameCharge'))
                        and (row['latency']==detail['total']) and detail['loggingOff'],'请求详情与控制台不匹配')
                label='digest' if proof['matchedBySHA256']==['Response'] else 'time-model-key-usage'
                def ms(v):
                    require(re.fullmatch(r'\d+(\.\d+)?m?s',v),'日志计时单位不明确')
                    return round(float(v[:-2])) if v.endswith('ms') else round(1000*float(v[:-1]))
                data.update(view='Logs',log_ms=ms(detail['total']),log_first_ms=ms(detail['first']),
                            provider='Google',match=label,charge='receipt-zero',reasoning=int(detail['tokens']))
            pairs[site+'-'+tid]=data
    return {'run':ROUNDS[1][0],'scope':'single-observation','rows':pairs}


def examples():
    path=ROOT/FILE
    require(path.is_file() and not path.is_symlink(),'缺少本轮请求计时记录')
    obs=json.loads(path.read_text())
    require(not SECRETS.search(content(obs)) and set(obs)=={'run','scope','rows'} and
            obs['run']==ROUNDS[1][0] and obs['scope']=='single-observation','不正确的请求样本')
    expected={'openrouter-G03':429,'openrouter-G11':400,'requesty-G03':200,'requesty-G11':200}
    require(obs['rows'].keys()==expected.keys(),'请求样本范围不完整')
    for key,row in obs['rows'].items():
        site,tid=key.split('-')
        rq=site=='requesty'
        require(set(row)==set(TIMING)|{'site','task','workspace','view','log_ms','provider','match','charge'}|
                ({'reasoning','log_first_ms'} if rq else set()),'请求字段范围错误')
        require(row['site']==site and row['task']==tid and row['workspace']==WORKSPACES[site] and
                row['status']==expected[key] and row['stream']==(tid=='G11') and
                datetime.fromisoformat(row['at']).tzinfo is not None and
                0<row['headers_ms']<=row['elapsed_ms'] and row['log_ms']>0,'请求摘要与原始时间不一致')
        if rq:
            u=row['usage']
            require(set(u)=={'input','output','total','usd'} and u['input']+u['output']==u['total']
                    and u['usd']==0 and row['reasoning']<=u['output'] and row['finish']=='stop'
                    and row['fragments']==1 and row['headers_ms']<=row['first_fragment_ms']<=row['usage_ms']
                    <=row['elapsed_ms'],'请求用量或计时缺失')
            if row['stream']:
                require(row['events']>1 and row['done_sentinel'] and row['usage_ms']<=row['done_ms']
                        <=row['elapsed_ms'],'流式终态无效')
        else:
            require(row['usage'] is None and not row['fragments'] and row['first_fragment_ms'] is None and
                    row['charge']=='workspace-zero','不能为失败回执补填单次用量')
    events=released_events()
    if events is not None:require(obs==project(events),'控制台摘要和已发布回执不一致')
    return obs


if __name__=='__main__':
    from .build import safe
    out=safe(project(released_events()))
    (ROOT/FILE).write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print('checked',len(examples()['rows']),'requests')
