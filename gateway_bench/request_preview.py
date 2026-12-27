"""Safe, field-level observations from Infron's public Request Preview response.

Never persist the diagnostic payload. Keep comparisons against this synthetic
fixture only, including the distinction between an omitted and a null value.
"""
import json
from decimal import Decimal

from .protocol import require

PROMPT = "请完全照抄下面这串编号，不要解释，不要加引号。\n693#END"
MODEL = "openai/gpt-4.1-mini"
DOC = "https://infron.ai/docs/models-and-providers-apis/sandbox-api/request-preview"
TEST_TOOLS = [{"type": "function", "function": {
    "name": "read_code", "parameters": {
        "type": "object", "properties": {"code": {"type": "string", "enum": ["693", "694"]}},
        "required": ["code"], "additionalProperties": False
    }
}}]
FIELDS = ("temperature", "top_p", "stop", "stream", "max_tokens", "max_completion_tokens",
          "tools", "tool_choice", "debug_request", "debug_preview")
UNKNOWN = "值已屏蔽"


def same(a, b):
    """Compare JSON values without treating false and 0 as interchangeable."""
    if type(a) in (int, float) and type(b) in (int, float):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def fields(body):
    allowed = {}
    for name in FIELDS:
        if name not in body:
            continue
        v = body[name]
        if name == "tools" and same(v, TEST_TOOLS):
            allowed[name] = "read_code · 嵌套结构一致"
        elif v is None or type(v) is bool or (type(v) in (int, float) and -2 <= v <= 4096):
            allowed[name] = v
        elif name == "stop" and v in (["#"], ["#", "END"], [], "#"):
            allowed[name] = v
        elif name == "tool_choice" and v in ("auto", "none", "required"):
            allowed[name] = v
        else:
            allowed[name] = UNKNOWN
    return allowed


def _object(value):
    if isinstance(value, str) and len(value) < 1_000_000:
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return None
    return value if isinstance(value, dict) else None


def compare(sent, response):
    info = _object(response.get("debug_info")) if isinstance(response, dict) else None
    request = _object(info.get("request")) if info else None
    result = dict(sent=fields(sent), hasInfo=bool(info), hasRequest=request is not None,
                  path=None, observed={}, matched=[], missing=[], changed=[], added=[])
    if not request:
        return result
    path = "debug_info.request"
    body = request
    if isinstance(request.get("http"), dict):
        body = request["http"]
        path += ".http"
    if "body" in body:
        body = _object(body["body"])
        path += ".body"
    if not body or not ("messages" in body or any(k in body for k in FIELDS[:8])):
        return result
    result.update(path=path, observed=fields(body))
    for k in FIELDS[:8]:
        if k in sent:
            group = "missing" if k not in body else "matched" if same(sent[k], body[k]) else "changed"
            result[group].append(k)
        elif k in body:
            result["added"].append(k)
    return result


def validate_preview(preview, receipts):
    """Only publish redacted comparisons backed by this task's settled requests."""
    samples = preview['samples']
    ids = {s['id'] for s in samples}
    require(len(ids) == len(samples) > 0 and ids <= receipts.keys(), '预览样本重复或无回执')
    require(sum(Decimal(receipts[k]['meteredUsd']) for k in ids) == Decimal(preview['amount']),
            '预览金额与账本不符')
    require(sum(bool(s['path']) for s in samples) == preview['parsed'] and
            sum(s['hasRequest'] for s in samples) == preview['received'], '预览样本计数不符')
    for sample in samples:
        source = receipts[sample['id']]
        require(sample['ref'] == source['ref'] and same(sample['sent'], source['configuration'])
                and sample['output'] == source['output'], '参数预览与客户端记录不符')
        for body in (sample['sent'], sample['observed']):
            clean = fields(body)
            if body.get('tools') == 'read_code · 嵌套结构一致':
                clean['tools'] = body['tools']
            require(same(body, clean), '预览包含未获准保存的字段')
        require(not sample['observed'] or (sample['hasRequest'] and sample['path']),
                '缺少转换预览，不能判断字段')


def current_steps(criteria):
    # Only the current publication uses the new procedure. The archived
    # experiment is validated against its own immutable plan.
    from .question_bank import steps
    plan = {
        'setup': '固定模型、供应商和接口，关闭回退与自动重试。仅用合成输入，核对当前路由的 Request Preview 支持情况。',
        'run': '先记录无调试基线，再分别单独传 debug_preview=true 和文档中的 debug_request=true。逐项改变 temperature、top_p、stop、stream、输出上限和嵌套 tools。',
        'compare': '对照客户端发送值与 debug_info.request 中的转换结果，区分省略、0、false、null 和数组顺序。流式请求逐段核对，单列不支持字段和公开映射。',
        'verify': '按请求编号核对 Dashboard 供应商、用量和费用。只保存白名单字段差异，单列上游实收证据，不能用网关预览代替。',
        'recover': '关闭调试复测基线，确认未继承参数。撤销本次临时密钥，清理本机凭据。',
        'proof': '字段路径、预期值与类型、各层实测差异、映射依据和已证实字段数除以计划字段数。',
        'criteria': criteria,
    }
    return [dict(name=name, actions=actions) for name, actions in steps(plan)]
