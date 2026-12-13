"""Real Hugging Face routed function calling; no fallback or synthetic answers."""
import os
import httpx
from .tools import schemas, canonical, HF_TOOL_NAMES

URL = 'https://router.huggingface.co/v1/chat/completions'

class ProviderError(RuntimeError):
    pass

class HuggingFace:
    def __init__(self, transport=None):
        self.transport = transport  # injection only for contract tests

    @property
    def model(self):
        return os.getenv('ELLIOT_HF_MODEL','').strip()

    @property
    def configured(self):
        return bool(self.model and os.getenv('HF_TOKEN','').strip())

    async def turn(self, messages, expected_model):
        if not self.configured or self.model != expected_model:
            raise ProviderError('Hugging Face not configured, or approved model changed')
        tools = [{'type':'function','function':{'name':s['name'],'description':s['description'],'parameters':s['inputSchema']}} for s in schemas() if s['name'] in HF_TOOL_NAMES]
        payload = {'model':expected_model,'messages':messages,'tools':tools,'tool_choice':'auto','max_tokens':800,'temperature':0.1,'stream':False}
        try:
            async with httpx.AsyncClient(timeout=30,follow_redirects=False,trust_env=False,transport=self.transport) as c:
                async with c.stream('POST',URL,headers={'Authorization':'Bearer '+os.environ['HF_TOKEN'].strip()},json=payload) as r:
                    r.raise_for_status()
                    raw = bytearray()
                    async for chunk in r.aiter_bytes():
                        raw.extend(chunk)
                        if len(raw)>150000: raise ProviderError('Provider response too large')
            import json
            data=json.loads(raw)
            choice=data['choices'][0]
            if choice.get('finish_reason') in ('length','content_filter','error'):
                raise ProviderError('Provider response incomplete or filtered')
            msg=choice['message']
            if not isinstance(msg,dict): raise ValueError('Invalid message')
            usage=data.get('usage') or {}
            usage={k:v for k,v in usage.items() if k in ('prompt_tokens','completion_tokens','total_tokens') and type(v) is int and v>=0} if isinstance(usage,dict) else {}
            if len(canonical(msg))>40000: raise ProviderError('Provider message too large')
            return msg, {'reported_model':str(data.get('model') or expected_model)[:200],'usage':usage,'provider_response_id':str(data.get('id',''))[:200]}
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
            raise ProviderError('Hugging Face request failed; no answer fabricated') from e
