"""Bounded Hugging Face and loopback OpenAI-compatible function calling.

No silent fallback, remote endpoint supplied by a client, or synthetic answer.
"""
import os
import httpx
from urllib.parse import urlsplit
from .tools import schemas, canonical, HF_TOOL_NAMES

URL = 'https://router.huggingface.co/v1/chat/completions'

class ProviderError(RuntimeError):
    pass

class HuggingFace:
    kind = 'huggingface'
    label = 'Hugging Face'

    def __init__(self, transport=None):
        self.transport = transport  # injection only for contract tests

    @property
    def model(self):
        return os.getenv('ELLIOT_HF_MODEL','').strip()

    @property
    def configured(self):
        return bool(self.model and os.getenv('HF_TOKEN','').strip())

    @property
    def endpoint(self):
        return URL

    @property
    def identity(self):
        return {'kind':self.kind,'model':self.model,'endpoint':self.endpoint}

    def headers(self):
        return {'Authorization':'Bearer '+os.environ['HF_TOKEN'].strip()}

    async def turn(self, messages, expected_model):
        if not self.configured or self.model != expected_model:
            raise ProviderError(self.label+' not configured, or approved model changed')
        tools = [{'type':'function','function':{'name':s['name'],'description':s['description'],'parameters':s['inputSchema']}} for s in schemas() if s['name'] in HF_TOOL_NAMES]
        payload = {'model':expected_model,'messages':messages,'tools':tools,'tool_choice':'auto','max_tokens':800,'temperature':0.1,'stream':False}
        # Ollama supports tools but not every OpenAI tool_choice variant.
        if self.kind == 'local': payload.pop('tool_choice')
        try:
            async with httpx.AsyncClient(timeout=30,follow_redirects=False,trust_env=False,transport=self.transport) as c:
                async with c.stream('POST',self.endpoint,headers=self.headers(),json=payload) as r:
                    r.raise_for_status()
                    raw = bytearray()
                    async for chunk in r.aiter_bytes():
                        raw.extend(chunk)
                        if len(raw)>150000: raise ProviderError('Provider response too large')
            import json
            data=json.loads(raw)
            if not isinstance(data,dict) or not isinstance(data.get('choices'),list) or not data['choices']:
                raise ValueError('Missing completion choices')
            choice=data['choices'][0]
            if not isinstance(choice,dict): raise ValueError('Invalid completion choice')
            if choice.get('finish_reason') in ('length','content_filter','error'):
                raise ProviderError('Provider response incomplete or filtered')
            msg=choice['message']
            if not isinstance(msg,dict): raise ValueError('Invalid message')
            usage=data.get('usage') or {}
            usage={k:v for k,v in usage.items() if k in ('prompt_tokens','completion_tokens','total_tokens') and type(v) is int and v>=0} if isinstance(usage,dict) else {}
            if len(canonical(msg))>40000: raise ProviderError('Provider message too large')
            return msg, {'provider':self.kind,'reported_model':str(data.get('model') or expected_model)[:200],'usage':usage,'provider_response_id':str(data.get('id',''))[:200]}
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, RecursionError) as e:
            raise ProviderError(self.label+' request failed; no answer fabricated') from e


class LocalModel(HuggingFace):
    """Operator-configured local server, suitable for Ollama or llama.cpp.

    Restrict endpoints to literal loopback addresses or localhost and /v1. No
    redirects, proxy environment, URL credentials, arbitrary paths or queries.
    """
    kind = 'local'
    label = 'Local model'

    @property
    def model(self):
        return os.getenv('ELLIOT_LOCAL_MODEL','').strip()

    @property
    def endpoint(self):
        raw=os.getenv('ELLIOT_LOCAL_BASE_URL','http://127.0.0.1:11434/v1').strip()
        try:
            parsed=urlsplit(raw)
            if (parsed.scheme not in ('http','https') or parsed.hostname not in ('127.0.0.1','localhost','::1')
                    or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment
                    or parsed.path.rstrip('/')!='/v1' or (parsed.port is not None and not 1<=parsed.port<=65535)):
                raise ValueError('Invalid endpoint')
        except ValueError as e:
            raise ProviderError('Local model URL must use a loopback host and /v1 without credentials, query or fragment') from e
        return raw.rstrip('/')+'/chat/completions'

    @property
    def configured(self):
        try: return bool(self.model and self.endpoint)
        except ProviderError: return False

    def headers(self):
        key=os.getenv('ELLIOT_LOCAL_API_KEY','').strip()
        return {'Authorization':'Bearer '+key} if key else {}


def configured_provider():
    kind=os.getenv('ELLIOT_MODEL_PROVIDER','huggingface').strip().lower()
    if kind == 'local': return LocalModel()
    if kind != 'huggingface': raise ValueError('ELLIOT_MODEL_PROVIDER must be huggingface or local')
    return HuggingFace()

