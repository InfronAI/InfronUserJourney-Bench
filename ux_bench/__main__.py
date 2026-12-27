"""Local CLI. No model or product requests. The report server listens on loopback."""
import argparse
import json
from pathlib import Path
import sys

from .dataset import validate_spec
from .portable import bind,compare
from .protocol import fingerprint, prepare, evaluate_batch


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main(argv=None):
    parser=argparse.ArgumentParser(description='JourneyBench · 准备题面、复核证据、比较单个变量')
    modes=parser.add_subparsers(dest='mode',required=True)
    for action in ['validate','prepare','score','bind','compare']:
        cmd=modes.add_parser(action)
        cmd.add_argument('spec',type=Path,help='JSON 题面。bind 使用公共题面，其余操作使用产品题面')
        if action=='prepare':
            cmd.add_argument('task')
        elif action=='score':
            cmd.add_argument('attempts',type=Path,nargs='+')
        elif action=='bind':
            cmd.add_argument('--product',required=True)
            cmd.add_argument('--origin',required=True)
            cmd.add_argument('--entries',type=Path,help='可选 JSON，按任务编号提供 path 和 via')
        elif action=='compare':
            cmd.add_argument('left',type=Path)
            cmd.add_argument('other_spec',type=Path)
            cmd.add_argument('right',type=Path)
            cmd.add_argument('--axis',choices=('product','agent','model'),default='product')
            cmd.add_argument('--strict',action='store_true',help='固定维度缺少版本时拒绝比较')
        cmd.add_argument('--out',type=Path,help='写入新 JSON 文件，已有文件不会覆盖')
    cmd=modes.add_parser('serve',help='在本机查看已生成的静态报告')
    cmd.add_argument('--port',type=int,default=8788)
    cmd.add_argument('--dir',type=Path,default=Path('work/live_infron/report'))
    args=parser.parse_args(argv)
    try:
        if args.mode=='serve':
            if not 0<=args.port<=65535:raise ValueError('端口无效')
            from live_scenarios.server import serve_report
            serve_report(args.dir,port=args.port)
            return 0
        if args.mode=='bind':
            data=bind(load(args.spec),args.product,args.origin,load(args.entries) if args.entries else None)
        else:
            spec=validate_spec(load(args.spec))
            if args.mode=='prepare':
                data=prepare(spec,args.task)
            elif args.mode=='score':
                data=evaluate_batch(spec,args.attempts)
            elif args.mode=='compare':
                data=compare(spec,args.left,validate_spec(load(args.other_spec)),args.right,args.axis,args.strict)
            else:
                data={'product':spec['product'],'revision':spec['revision'],'scenarios':len(spec['scenarios']),
                      'roles':len(spec['roles']),'tasks':len(spec['tasks']),'spec_sha256':fingerprint(spec)}
        raw=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)
        if getattr(args,'out',None):
            with args.out.open('x',encoding='utf-8') as f:
                f.write(raw+'\n')
        else:
            print(raw)
    except (KeyError,TypeError,ValueError,AttributeError,IndexError,ImportError,OSError) as exc:
        print('无法处理该文件 — '+str(exc),file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':
    raise SystemExit(main())
