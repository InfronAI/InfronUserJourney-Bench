"""Public endpoint references and credential-free recipes for the local routing exercise."""
from datetime import datetime
from urllib.parse import urlsplit
import json
import re

from . import ROOT
from .protocol import content, digest, require, SECRETS

SITES={
    'infron':{
        'origin':'https://llm.onerouter.pro',
        'responses':'https://infron.ai/docs/frameworks-and-integrations/openai-codex-cli',
        'messages':'https://infron.ai/docs/frameworks-and-integrations/claude-code-integration-guide',
        'chat':'https://infron.ai/docs',
        'tip':'先按具体接口核对 /v1 的位置。示例中以环境变量引用凭据，避免把密钥直接写进配置。',
    },
    'openrouter':{
        'origin':'https://openrouter.ai/api',
        'responses':'https://openrouter.ai/docs/cookbook/coding-agents/codex-cli',
        'messages':'https://openrouter.ai/docs/cookbook/coding-agents/claude-code-integration',
        'chat':'https://learn.openrouter.ai/courses/first-request/make-a-request',
        'tip':'保留 /api 前缀。查失败请求时先核实工作区与 Logs → Upstream Requests。只看到空的 Generations 列表仍需继续核对。',
    },
    'requesty':{
        'origin':'https://router.requesty.ai',
        'responses':'https://docs.requesty.ai/integrations/openai-codex',
        'messages':'https://docs.requesty.ai/integrations/claude-code',
        'chat':'https://docs.requesty.ai/quickstart',
        'tip':'推理地址与管理接口分开。复测时固定提供方与模型 ID，记录策略是否自动改选了模型。',
    }
}
CLIENTS={
 'codex':{
    'name':'Codex CLI','task':'A01','protocol':'responses','suffix':'/responses','format':'config.toml',
    'configure':'在独立 CODEX_HOME 的 config.toml 中选定提供方。BENCH_API_KEY 只在当前进程引用测试凭据。',
    'verify':'检查请求的 model 和流式终态。再做一次只读工具往返，核对调用标识、工具结果和最终文本。',
    'debug':'若目录未更新，先核对提供方标识与实际 model。若收到 401，核对变量名、进程作用域和认证方式。',
    'ref':'https://learn.chatgpt.com/docs/config-file/config-reference',
    'specific':{
        'openrouter':'OpenRouter 提醒，env_key 能认证但不自动获取模型目录。手动核实完整模型 ID。',
        'requesty':'Requesty 还提供独立认证文件与 requires_openai_auth 的方案。下方采用本地验证过的 env_key，二者分开配置。',
    },
 },
 'claude':{
    'name':'Claude Code','task':'A02','protocol':'messages','suffix':'/v1/messages','format':'环境变量',
    'configure':'仅在独立会话注入 ANTHROPIC_AUTH_TOKEN。下方列出地址和模型变量，凭据不写入文件。',
    'verify':'检查 Messages 中是否保留工具定义和 tool_use。把匹配的 tool_result 送回后，核对最终 stop_reason。',
    'debug':'出现 404 先查是否把 /v1 写了两次。401 时核对实际采用的认证变量，并排除同时配置两套凭据。',
    'ref':'https://code.claude.com/docs/en/llm-gateway',
    'specific':{'openrouter':'OpenRouter 推荐使用兼容的 Anthropic 模型。核对实际模型与当前工具权限。'},
 },
 'opencode':{
    'name':'OpenCode','task':'A03','protocol':'chat','suffix':'/chat/completions','format':'opencode.json · 1.19.6',
    'configure':'这个配置针对本机 1.19.6，用 bench 作为本地提供方短名。同步替换 model 与 models 下的模型 ID，注入 BENCH_API_KEY。',
    'verify':'先以默认模型开始新会话，再显式选择另一提供方。核对实际路径与回执中的 model，撤掉覆盖后再核对一次。',
    'debug':'若加载失败，先核对本机配置结构。当前官网示例使用 providers 和 settings，本次客户端实测使用 provider 和 options。切勿混用。',
    'ref':'https://opencode.ai/docs/providers/',
    'specific':{'requesty':'升级客户端后，请按 Requesty 的 OpenCode 说明重新核对配置结构。'},
 },
 'python':{
    'name':'OpenAI Python SDK','task':'M01','protocol':'chat','suffix':'/chat/completions','format':'Python · Chat Completions',
    'configure':'预先在隔离环境安装 openai。将测试凭据注入 BENCH_API_KEY。示例会发起一次短文本调用，连接真实平台前先确认价格、工作区和调用范围。',
    'verify':'先核对返回的 model 与 finish_reason。改用 Responses 时同步迁移输入、工具结果和取值位置。',
    'debug':'遇到 400 先检查 messages、model 和必填参数。遇到 404 则对照客户端实际补齐的路径，避免把完整请求地址填到 base_url。',
    'ref':'https://github.com/openai/openai-python',
    'specific':{},
 }
}
MODEL='provider/model-id'
REPORT='connection-checks.json'
FILES=('connections.py','connection_probe.py','client_probe.py','command_probe.py')


def pattern(client,site):
    entry=CLIENTS[client]
    return SITES[site]['origin']+('' if entry['protocol']=='messages' else '/v1')


def sample(client,base):
    if client=='codex':
        return '\n'.join([f'model = "{MODEL}"','model_provider = "bench"','',
            '[model_providers.bench]','name = "Bench"',f'base_url = "{base}"',
            'env_key = "BENCH_API_KEY"','wire_api = "responses"','request_max_retries = 0','stream_max_retries = 0'])
    if client=='claude':
        return f'ANTHROPIC_BASE_URL={base}\nANTHROPIC_MODEL={MODEL}'
    if client=='opencode':
        return json.dumps({'model':'bench/'+MODEL,'enabled_providers':['bench'],
            'permission':'deny','share':'disabled',
            'provider':{'bench':{'name':'Bench','npm':'@ai-sdk/openai-compatible',
            'options':{'baseURL':base,'apiKey':'{env:BENCH_API_KEY}'},'models':{MODEL:{'name':'Bench'}}}}},indent=2)
    if client!='python':raise ValueError('未知客户端')
    return '\n'.join(['import os','from openai import OpenAI','',
        'client = OpenAI(',f'    base_url = "{base}",','    api_key = os.environ["BENCH_API_KEY"],',
        '    max_retries = 0, timeout = 15,',')',
        'reply = client.chat.completions.create(',f'    model = "{MODEL}",',
        '    messages = [{"role": "user", "content": "Reply OK."}],',')',
        'print(reply.model, reply.choices[0].finish_reason)'])


def fingerprints():
    return {f:digest((ROOT/f).read_bytes()) for f in FILES}


def matrix():
    return {key:{site:{
        'base':pattern(key,site),'target':pattern(key,site)+spec['suffix'],
        'source':'https://docs.requesty.ai/integrations/opencode' if (key,site)==('opencode','requesty') else details[spec['protocol']],'sample':sample(key,pattern(key,site)),
        'tip':details['tip'],'extra':spec['specific'].get(site,'')}
        for site,details in SITES.items()} for key,spec in CLIENTS.items()}


def validate(log):
    require(not SECRETS.search(content(log)) and set(log)=={'scope','when','code','results'} and
            log['scope']=='loopback-only' and log['code']==fingerprints() and
            datetime.fromisoformat(log['when']).utcoffset() is not None,'接入配置和本地记录不匹配')
    rows=log['results']
    require(len(rows)==len(SITES)*len(CLIENTS) and
            {(r['client'],r['site']) for r in rows}=={(c,s) for c in CLIENTS for s in SITES},'客户端路径检查不全')
    recipes=matrix()
    for row in rows:
        key=row['client']
        guide=recipes[key][row['site']]
        require(set(row)=={'client','site','version','recipe','endpoint','model','bearer','requests','exit','readback'}
              and isinstance(row['version'],str) and re.search(r'\d+\.\d+\.\d+',row['version']) and
              row['recipe']==digest(guide['sample'].encode()) and row['endpoint']==urlsplit(guide['target']).path
              and row['model'] is True and row['bearer'] is True and row['readback'] is True
              and type(row['requests']) is int and 1<=row['requests']<=3 and row['exit']==0,'路由、模型或回执核对失败')
    return {'clients':CLIENTS,'matrix':recipes,'log':log}


def observations():
    return validate(json.loads((ROOT/REPORT).read_text()))
