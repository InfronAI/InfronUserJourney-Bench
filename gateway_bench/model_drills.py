"""Deterministic local reference exercises for the model and diagnostics catalog.

No API, user document, microphone or audio output is used. Rerun with
python3.11 -m gateway_bench.model_drills after installing the optional lab extra.
"""
from __future__ import annotations

from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
import math
import struct
import sys
import wave


def expect(ok,msg):
    if not ok:raise ValueError(msg)


def outcome(tid,checks,proof,summary,limit):
    expect(len(checks)==3 and all(type(c) is bool for c in checks),'Three checks required')
    return dict(id=tid,mode='local-contract',checks=checks,evidence=proof,summary=summary,limit=limit,requests=0)


def rejection(fn,*args):
    try:fn(*args)
    except ValueError as err:return str(err)
    return ''


def migrate_history(history):
    """Create a new view. Never dispatch a tool from a historical call."""
    out=[]
    for item in history:
        if item['type']=='message':
            out.append(dict(item))
        elif item['type']=='function_call':
            expect(item.get('completed') and 'result' in item,'工具状态待核对，不继续迁移')
            out.append({'type':'message','role':'assistant','text':'已完成，摘要为 '+item['result']})
        else:
            raise ValueError('目标接口不支持内容块 '+item['type'])
    return out


def history():
    h=[{'type':'message','role':'user','text':'限只读并保留来源'},
       {'type':'function_call','completed':True,'result':'命中样本文档乙'}]
    snapshot=json.dumps(h).encode()
    error=rejection(migrate_history,h+[{'type':'annotation'}])
    pending=rejection(migrate_history,[{'type':'function_call','completed':False}])
    migrated=migrate_history(h)
    original=json.loads(snapshot)
    return outcome('A06',['annotation' in error and bool(pending),
        migrated[0]==h[0] and all(x['type']=='message' for x in migrated) and h[-1]['result'] in migrated[-1]['text'],
        h==original and h!=migrated],{'unsupported':error,'pending':pending,
        'priorDigest':sha256(snapshot).hexdigest(),'historyCalls':1,'replayedCalls':sum(x['type']=='function_call' for x in migrated),
        'events':['snapshot','load copy','summarize completed tool','read original']},
        '保留了原用户约束。将已有工具结果折成摘要，没有重放工具。状态未知或碰到不支持的内容块会中止。',
        '本地会话副本迁移，不读取任何产品的真实聊天历史。')


def strict_json():
    from jsonschema import Draft202012Validator
    schema={'type':'object','required':['quantity','callback','due'],'additionalProperties':False,
            'properties':{'quantity':{'type':'integer'},'callback':{'type':'boolean'},
                          'due':{'type':['string','null']}}}
    v=Draft202012Validator(schema)
    sample={'quantity':3,'callback':True,'due':None}
    rows=[json.dumps(x) for x in (sample,dict(sample,callback='true'),dict(sample,extra=4))]
    accepted=[]
    errors=[]
    for i,line in enumerate(rows):
        parsed=json.loads(line)
        issue=next(v.iter_errors(parsed),None)
        if issue:
            field='.'.join(map(str,issue.absolute_path)) or ','.join(sorted(set(parsed)-set(schema['properties'])))
            errors.append({'row':i+1,'field':field,'rule':issue.validator})
        else:accepted.append(parsed)
    return outcome('M03',[len(rows)==3 and len(accepted)<3,len(errors)==2,
                [e['field'] for e in errors]==['callback','extra'] and accepted==[sample]],
        {'syntaxValid':len(rows),'schema':'JSON Schema 2020-12','accepted':len(accepted),'manualReview':errors},
        '三个样本都能解析为 JSON。布尔值写成字符串和多出的 extra 字段分别进入人工复核，只保留合法记录。',
        '实际运行本地模式校验器。服务端是否支持相同结构约束仍需查询具体模型。')


def merge_tools(parts,results):
    calls={}
    for key,name,fragment,final in parts:
        expect(key and name in ('inventory','quote'),'缺少调用标识或工具未注册')
        b=calls.setdefault(key,{'name':name,'pending':'','final':False})
        expect(name==b['name'] and not b['final'],'调用标识重复或工具冲突')
        b['pending']+=fragment
        if final:
            fields=json.loads(b['pending'])
            expect(set(fields)=={'sku'} and type(fields['sku']) is int,'参数类型不符')
            b.update(final=True,sku=fields['sku'])
    expect(all(row['final'] for row in calls.values()),'参数片段未结束')
    out={}
    for key,value,unit in results:
        expect(key in calls and key not in out,'无法配对的结果')
        name=calls[key]['name']
        expect(unit=={'quote':'USD','inventory':'件'}[name],'结果单位不符')
        out[key]={'name':name,'sku':calls[key]['sku'],'value':value,'unit':unit}
    expect(set(out)==set(calls),'缺少工具结果')
    return out


def fragmented():
    pieces=[('P','quote','{"sku":',False),('S','inventory','{"sku":7}',True),('P','quote','7}',True)]
    results=[('S',12,'件'),('P',3.8,'USD')]
    paired=merge_tools(pieces,results)
    guards=[rejection(merge_tools,pieces[:2],[]),rejection(merge_tools,pieces+pieces[:1],results),
            rejection(merge_tools,pieces,results+[results[0]]),rejection(merge_tools,[('','quote','',False)],[])]
    return outcome('M04',[bool(guards[0]) and len(paired)==2,all(guards) and list(paired)==['S','P'],
            paired['P']['value']==3.8 and paired['P']['unit']=='USD' and paired['S']['value']==12 and paired['S']['unit']=='件'],
        {'parts':[v[0] for v in pieces],'resultOrder':list(paired),'paired':paired,'stops':guards},
        '报价参数被拆成两块，库存结果先返回。按调用标识还原库存 12 件、报价 3.80 美元。重复或缺失的标识会被拒绝。',
        '预置两个只读结果，不执行任何真实工具。')


def window():
    # The fixture supplies token counts. No character-to-token conversion is inferred.
    chunks=[('policy',160),('history',7100),('latest',340)]
    total=sum(n for _,n in chunks)
    maximum,reserve,extra=8192,1024,64
    def cut(rows,overhead):
        excess=max(0,sum(n for _,n in rows)+reserve+overhead-maximum)
        out=[]
        for role,amount in rows:
            drop=min(excess,amount) if role=='history' else 0
            out.append((role,amount-drop))
            excess-=drop
        expect(not excess,'受保护消息已超出窗口，停止发送')
        return out
    after=cut(chunks,extra)
    allowed=sum(n for _,n in after)
    guard=rejection(cut,[('policy',7150),('latest',300)],0)
    return outcome('M05',[total+reserve-maximum==432 and total-allowed==496,after[::2]==chunks[::2],
                           bool(guard) and allowed+reserve+extra==maximum],
         {'input':total,'reserved':reserve,'overhead':extra,'window':maximum,'after':allowed,'blocked':guard},
         '按共享窗口计算，原输入超出 432 个令牌。另留 64 个工具令牌后，需压缩历史 496 个，保留 7,104 个输入令牌。',
         '样本计数与开销为预设值。真实分词和工具开销须按实际模型复核。')


def versioning():
    snapshots=[{'at':'t0','alias':'main','actual':'revision-A','text':True,'tool':True,'refusal':True},
               {'at':'t1','alias':'main','actual':'revision-B','text':True,'tool':False,'refusal':True}]
    diffs=[k for k in ('text','tool','refusal') if snapshots[0][k]!=snapshots[1][k]]
    def choose(pin):
        return ('hold',snapshots[0]['actual'] if pin else 'stop') if diffs else ('use',snapshots[-1]['actual'])
    return outcome('M06',[len({v['alias'] for v in snapshots})==1 and len({v['actual'] for v in snapshots})==2,
                          diffs==['tool'],choose(True)==('hold','revision-A') and choose(False)[1]=='stop'],
        {'snapshots':snapshots,'changed':diffs,'pinned':choose(True),'unpinable':choose(False)},
        '别名未变，模拟版本 B 的工具契约失败。文本与拒答对照未变。能固定版本时回到 A，不能固定则暂停切换。',
        '使用两份离线版本快照。真实上游版本是否可固定未验证。')


def rerank(rows,scores):
    expect(len(rows)<=4 and len(scores)<=2,'超出预置输入或返回上限')
    seen=set()
    result=[]
    for i,score in sorted(scores,key=lambda x:-x[1]):
        expect(type(i) is int and 0<=i<len(rows) and i not in seen,'缺失、重复或越界的来源索引')
        seen.add(i)
        result.append({'id':rows[i]['id'],'old':i+1,'new':len(result)+1,'score':score})
    return result


def ranking():
    docs=[{'id':s,'title':t} for s,t in zip('ABCD',['常见问题','索引','常见问题','目录'])]
    result=rerank(docs,[(0,.81),(2,.98)])
    guards=[rejection(rerank,docs,[(bad,.8)]) for bad in (-1,4,None)]
    return outcome('M09',[[(r['old'],r['new']) for r in result]==[(3,1),(1,2)],
             [r['id'] for r in result]==['C','A'] and all(guards),
             result[0]['score']>result[1]['score'] and bool(rejection(rerank,docs+docs,[]))],
        {'limit':4,'top':2,'descending':True,'ranking':result,'guards':guards},
        '两篇同名文档按编号关联。原第 3 条升到第 1，原第 1 条排第 2。缺失和越界索引均阻止引用。',
        '只验证重排回执与来源映射，分数方向和截断数由此样本给定。')


def document():
    from PIL import Image,ImageDraw
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import ImageReader
    from pypdf import PdfReader
    scan=Image.new('RGB',(350,90),'white')
    ImageDraw.Draw(scan).text((22,20),'37.20 USD',fill='black')
    stream=BytesIO()
    writer=canvas.Canvas(stream,pagesize=(400,200),invariant=True)
    writer.drawString(30,150,'Synthetic statement')
    writer.showPage()
    writer.drawImage(ImageReader(scan),25,50,width=350,height=90)
    writer.showPage()
    writer.drawString(30,150,'37.20 kg')
    writer.save()
    pages=PdfReader(stream).pages
    layer=[p.extract_text().strip() for p in pages]
    images=[len(p.images) for p in pages]
    sample={2:'37.20 USD',3:'37.20 kg'}
    # A fixed recognition sample, only used if the generated scan is present in that position.
    valid=pages[1].images[0].image.convert('RGB').tobytes()==scan.tobytes()
    compare=[{'page':i+1,'text':bool(s),'images':images[i],'reference':sample.get(i+1)} for i,s in enumerate(layer)]
    return outcome('M11',[len(pages)==3 and images==[0,1,0],not layer[1] and valid and
            layer[2]==sample[3] and sample[2].split()[1]!=sample[3].split()[1],
            sum(images)==1 and sum(bool(t) for t in layer)==2],
        {'pages':compare,'bytes':len(stream.getvalue()),'imageMatches':valid,'processing':'in-memory only',
         'priceInputs':{'pages':3,'scanPages':1,'modelTokens':None,'parserCharge':None,'modelCharge':None}},
        '生成三页合成 PDF 并实际读取文本层。第二页只有扫描图，第三页相同数字的单位为 kg，不能当成第二页的美元金额。',
        '扫描页内容来自预置参考，未验证 OCR 识别精度。解析与模型费率都未知。')


def align(segments):
    result=[]
    for offset,duration,tokens in segments:
        for start,end,word in tokens:
            expect(0<=start<end<=duration,'缺少可用的片段时间')
            fixed=(start+offset,end+offset,word)
            if any(t[2]==word and max(fixed[0],t[0])<min(fixed[1],t[1]) for t in result):continue
            result.append(fixed)
    return sorted(result)


def transcript():
    segments=[(0,31,[(28,29,'prior'),(29.5,30,'overlap'),(30,31,'boundary')]),
              (29,31,[(.5,1,'overlap'),(1,2,'boundary'),(2.25,3,'after'),(4,5,'after')])]
    items=align(segments)
    words=[s[2] for s in items]
    count=sum(q[1] for q in segments)
    wall=max(t+n for t,n,_ in segments)
    return outcome('M13',[items[3][0]==31.25,words==['prior','overlap','boundary','after','after'],
                 wall==60 and count==62],
        {'units':'s','segments':[[a,n] for a,n,_ in segments],'timeline':items,'original':wall,'submitted':count},
        '第二段从 29 秒起算。重叠的两个词只记一次，时间不同的重复词保留。原时长 60 秒，分段合计 62 秒。',
        '回放两段合成转写数据，没有录音或调用识别模型。计费是否扣除重叠另查账单。')


def playback():
    rate=16000
    raw=struct.pack('<'+'h'*(3*rate),*(int(800*math.sin(440*math.tau*i/rate)) for i in range(3*rate)))
    buf=BytesIO()
    with wave.open(buf,'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(raw)
    with wave.open(BytesIO(buf.getvalue()),'rb') as w:
        ok=(w.getnchannels(),w.getsampwidth(),w.getframerate())==(1,2,rate)
        decoded=w.readframes(w.getnframes())
    runs=[]
    for fmt,body in [('WAV',buf.getvalue()),('PCM16LE',raw)]:
        # The WAV fixture starts with a 44-byte header, split across two deliveries.
        prefix=len(body)-len(raw)
        expect(prefix in (0,44),'unexpected header size')
        blocks=[(0,body[:20]),(20,body[20:prefix+rate])]
        blocks.extend((i*500,body[prefix+rate*i:prefix+rate*(i+1)]) for i in range(1,6))
        incoming=bytearray()
        first=None
        for at,part in blocks:
            if at>=2000:break
            incoming.extend(part)
            if first is None and len(incoming)-prefix>=2:first=at
        payload=incoming[prefix:]
        runs.append({'format':fmt,'firstByteMs':blocks[0][0],'firstPlayableMs':first,
                    'stopMs':2000,'framesAccepted':len(payload)//2,'exact':payload==raw[:rate*4]})
    return outcome('M14',[ok and decoded==raw and all(r['exact'] for r in runs),
            [r['firstPlayableMs'] for r in runs]==[20,0],all(r['framesAccepted']==32000 for r in runs)],
        {'rateHz':rate,'channels':1,'runs':runs,'serverCancel':None,'charge':None},
        '同一段合成信号分别按 WAV 和裸 PCM 解码。模拟时钟下两组首字节均为 0 毫秒，首个可播放采样分别在 20 和 0 毫秒。第 2 秒停收。',
        '只在内存中核对解码与取消，未连接音箱。首响基于预设送达时间，无法推断服务端取消或扣费。')


def sample_log():
    failed={7,23,91}
    events=[{'sequence':n,'failed':n in failed} for n in range(1,101)]
    periodic=[e for e in events if e['sequence']%10==0]
    preferred=[e for e in events if e['sequence']%10==0 or e['failed']]
    def stats(subset):
        return {'events':len(subset),'failures':[e['sequence'] for e in subset if e['failed']],
                'bytes':len(json.dumps(subset,separators=(',',':')).encode())}
    rows=[stats(a) for a in (events,periodic,preferred)]
    return outcome('T04',[len(events)==100 and [e['events'] for e in rows]==[100,10,13],
                 not rows[1]['failures'] and rows[0]['failures']==rows[2]['failures']==sorted(failed),
                 all(set(item)=={'sequence','failed'} for item in preferred)],
        {'all':rows[0],'every10':rows[1],'failuresPlusEvery10':rows[2],'encoding':'compact JSON, UTF-8'},
        '固定每十条留一条，100 条中只留 10 条，漏掉全部 3 次失败。增加失败必留后保留 13 条，3 次失败都能定位。',
        '网页是否支持失败优先采样仍要现场核对。可在应用侧另存脱敏失败索引，字节数只计本地 JSON。')


def reproduce():
    source={'auth':'dummy','customer':'DEMO-CUSTOMER','body':'DEMO-BODY',
        'url':'local-only','stream':True,'batch':True,'adapter':'demo-v1','elapsedMs':18}
    def test(row):
        return 'conflict(stream,batch)' if row['stream'] and row['batch'] else 'ok'
    draft={k:source[k] for k in ('adapter','elapsedMs','stream','batch')}
    after=dict(draft,batch=False)
    removed=set(source)-set(draft)
    return outcome('T12',[test(source)=='conflict(stream,batch)',test(draft)==test(source)
            and not any(source[k] in json.dumps(draft) for k in removed),
            test(after)=='ok' and set(after)==set(draft)],
        {'draft':draft,'removed':sorted(removed),'before':test(source),'replayed':test(draft),'corrected':test(after),
         'handoff':'本地适配器维护人 · 只交接脱敏草稿和两次校验结果'},
        '用字段白名单移除客户信息、认证占位、正文和地址，仍能复现参数冲突。只关闭批量选项后校验通过。',
        '冲突是示例适配器的本地规则。没有上传文件，也没有提交支持工单。')


CASES={'A06':history,'M03':strict_json,'M04':fragmented,'M05':window,'M06':versioning,
       'M09':ranking,'M11':document,'M13':transcript,'M14':playback,'T04':sample_log,'T12':reproduce}


def main(keys):
    rows=[CASES[k]() for k in keys]
    versions={p:version(p) for p in ('pillow','reportlab','pypdf','jsonschema')}
    print(json.dumps({'scope':'local-contract','versions':versions,'cases':rows},ensure_ascii=False,indent=2))
    return 0 if all(all(r['checks']) for r in rows) else 2


if __name__=='__main__':sys.exit(main(sys.argv[1:] or CASES))
