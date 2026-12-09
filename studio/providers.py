"""Opt-in local provider adapters. No paid API or remote fallback."""
import json, urllib.request, urllib.error, urllib.parse
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
class LocalAPI:
    def __init__(self,base):
        u=urllib.parse.urlsplit(base)
        if u.scheme!='http' or u.hostname not in ('127.0.0.1','localhost','::1') or u.username or u.password or u.path not in ('','/') or u.query or u.fragment: raise ValueError('loopback HTTP endpoint required')
        self.base=base.rstrip('/')
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(self,path,payload=None):
        data=None if payload is None else json.dumps(payload).encode()
        req=urllib.request.Request(self.base+path,data=data,headers={'Content-Type':'application/json'})
        with self.opener.open(req,timeout=120) as response:
            raw=response.read(8*1024*1024+1)
        if len(raw)>8*1024*1024: raise ValueError('response too large')
        return json.loads(raw)
class Ollama(LocalAPI):
    def __init__(self,base='http://127.0.0.1:11434'): super().__init__(base)
    def draft(self,model,idea):
        result=self.request('/api/generate',{'model':model,'prompt':'Write an original scene-by-scene screenplay with dialogue, character IDs and shot descriptions. Idea: '+idea,'stream':False})
        if not isinstance(result.get('response'),str) or not result['response'].strip(): raise ValueError('missing draft')
        return result['response']
class ComfyUI(LocalAPI):
    def __init__(self,base='http://127.0.0.1:8188'): super().__init__(base)
    def submit(self,workflow):
        if not isinstance(workflow,dict) or not workflow: raise ValueError('API-format workflow required')
        # Only operator-reviewed workflows; custom nodes can have arbitrary side effects.
        result=self.request('/prompt',{'prompt':workflow})
        if not isinstance(result.get('prompt_id'),str) or result.get('node_errors'): raise ValueError('workflow rejected')
        return result['prompt_id']
    def history(self,prompt_id): return self.request('/history/'+urllib.parse.quote(prompt_id,safe=''))
