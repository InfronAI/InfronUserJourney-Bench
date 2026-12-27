"""A17. Exercise Dify's two real model adapters against fixed local responses.

Run in its own interpreter. dify-plugin changes the socket implementation at import.
The retrieval step, vector data, replies and token counts are local test fixtures.
"""
from importlib.metadata import version
import json

DOCUMENTS = {
    'D1': 'Cloudbox has a 2 GB starter plan.',
    'D2': 'Tinbox stores snapshots for 7 days.',
    'D3': 'Leafbox supports daily exports.',
}
QUESTION = 'How long does Tinbox store snapshots?'
VECTORS = dict(zip([*DOCUMENTS.values(), QUESTION],
                   [[1., 0., 0.], [0., 1., 0.], [0., 0., 1.], [0., .95, .05]], strict=True))


def reference(docs, vectors, query):
    if len(docs) != len(vectors) or not query or not docs:
        raise ValueError('Missing index or query')
    scores = {key: sum(x*y for x,y in zip(v, query, strict=True))
              for key,v in zip(docs, vectors, strict=True)}
    return max(scores, key=scores.get)


def run():
    import dify_plugin
    from dify_plugin.entities.model import EmbeddingInputType
    from dify_plugin.entities.model.message import UserPromptMessage
    from gevent.pywsgi import WSGIServer

    seen = []

    def stub(environ, send):
        if (environ['REMOTE_ADDR'] != '127.0.0.1' or environ['REQUEST_METHOD'] != 'POST' or
                len(seen) >= 7 or not 0 < int(environ.get('CONTENT_LENGTH') or 0) <= 5000):
            send('400 Bad Request', [])
            return []
        req = json.loads(environ['wsgi.input'].read(int(environ['CONTENT_LENGTH'])))
        path, name = environ['PATH_INFO'], req['model']
        if path == '/v1/embeddings' and name == 'vec-3':
            texts = req['input']
            data = [{'object':'embedding','embedding':VECTORS[t],'index':i}
                    for i,t in enumerate(texts)]
            reply = {'object':'list', 'data':data, 'usage':{'total_tokens':5*len(data)}}
        elif path == '/v1/chat/completions' and name in ('chat-1', 'chat-2') and not req.get('stream'):
            expected = '[D2] '+DOCUMENTS['D2']
            prompt = req['messages'][0]['content']
            if prompt != QUESTION+'\n'+expected:
                send('422 Unprocessable Entity', [])
                return []
            reply = {'id':'chatcmpl-local','model':name,'object':'chat.completion','created':123,
                     'choices':[{'finish_reason':'stop','message':{'role':'assistant','content':'7 days [D2]'},
                                 'index':0}],
                     'usage':{'prompt_tokens':12,'completion_tokens':4,'total_tokens':16}}
        else:
            send('404 Not Found', [])
            return []
        seen.append({'model':name,'path':path,'tokens':reply['usage']['total_tokens']})
        send('200 OK', [('Content-Type','application/json')])
        return [json.dumps(reply).encode('utf-8')]

    http = WSGIServer(('127.0.0.1',0), stub, log=None)
    http.start()
    try:
        api = {'endpoint_url':f'http://127.0.0.1:{http.server_port}/v1',
               'api_key':'local-example','mode':'chat'}
        vector = dify_plugin.OAICompatEmbeddingModel([])
        chat = dify_plugin.OAICompatLargeLanguageModel([])
        initial = vector.invoke('vec-3',dict(api),list(DOCUMENTS.values()))
        runs = []
        for name in ('chat-1','chat-2'):
            lookup = vector.invoke('vec-3',dict(api),[QUESTION],input_type=EmbeddingInputType.QUERY)
            doc = reference(DOCUMENTS,initial.embeddings,lookup.embeddings[0])
            query = UserPromptMessage(content=f'{QUESTION}\n[{doc}] {DOCUMENTS[doc]}')
            chunk, = chat.invoke(name,dict(api),[query],stream=False)
            delta = chunk.delta
            runs.append({'retrieved':doc,'model':chunk.model,'citation':'['+doc+']' in delta.message.content,
                         'queryTokens':lookup.usage.total_tokens,'replyTokens':delta.usage.total_tokens})
    finally:
        http.stop(timeout=1)

    checks = [[v['model'] for v in seen]==['vec-3']*4+['chat-1','vec-3','chat-2'] and
              all(len(row)==3 for row in initial.embeddings) and len(initial.embeddings)==3,
              [r['retrieved'] for r in runs]==['D2','D2'] and [r['model'] for r in runs]==['chat-1','chat-2'],
              all(r['citation'] and r['queryTokens']==5 and r['replyTokens']==16 for r in runs)
              and initial.usage.total_tokens==15]
    return {'id':'A17','mode':'local-sdk','client':'Dify Plugin','version':version('dify-plugin'),
            'checks':checks,'requests':len(seen),
            'evidence':{'indexTokens':initial.usage.total_tokens,'dimensions':len(initial.embeddings[0]),
                        'documents':len(initial.embeddings),'requests':seen,'runs':runs},
            'summary':'插件用同一个嵌入模型建索引和查询。更换回答模型后，两次检索都命中 D2，回答带有对应引用。3 次建索引请求共用 15 个令牌，每轮查询用 5 个，回答阶段各用 16 个。',
            'limit':'使用 Dify 插件的兼容接口。三份文档、向量、用量与模型回复均为固定样本，检索在内存中完成。未连接 Dify 控制台或线上知识库。'}


if __name__=='__main__':
    row=run()
    print(json.dumps({'versions':{k:version(k) for k in ('gevent','greenlet','tiktoken')},
                      'cases':[row]},ensure_ascii=False,indent=2))
    raise SystemExit(0 if all(row['checks']) else 1)
