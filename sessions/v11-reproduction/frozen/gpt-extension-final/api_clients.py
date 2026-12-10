"""Separate coding-generator and GPT-verifier clients with checked reasoning controls."""
import base64,json,os,socket,time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from turnitover.models.client import ModelResult
from batch_common import dump

_audit_folder=None
def set_audit_folder(folder):
    global _audit_folder
    _audit_folder=Path(folder)

def install_generator_wire_audit():
    """Check actual SDK HTTP payloads without retaining headers or image data."""
    import httpx
    original=httpx.Client.send
    def send(client,request,*args,**kwargs):
        if request.method!='POST' or not request.url.path.endswith('/chat/completions'):
            return original(client,request,*args,**kwargs)
        body=json.loads(request.content)
        if body.get('model')!='gpt-6.1-terra':return original(client,request,*args,**kwargs)
        assert body.get('reasoning_effort')=='none','SDK did not disable GPT reasoning'
        assert body.get('max_completion_tokens',body.get('max_tokens'))==8192,'SDK changed output budget'
        assert not body.get('stream',False)
        started=time.monotonic();response=original(client,request,*args,**kwargs);response.read()
        value=response.json() if response.status_code==200 else {}
        usage=value.get('usage',{});reasoning=(usage.get('completion_tokens_details') or {}).get('reasoning_tokens')
        record={'http_status':response.status_code,'requested_model':body['model'],'returned_model':value.get('model'),
            'reasoning_effort':body.get('reasoning_effort'),'reasoning_tokens':reasoning,
            'max_completion_tokens':body.get('max_completion_tokens'),'max_tokens':body.get('max_tokens'),
            'temperature':body.get('temperature'),'usage':usage,'elapsed_seconds':time.monotonic()-started,
            'image_counts_by_message':[sum(isinstance(x,dict) and x.get('type')=='image_url' for x in m.get('content',[])) if isinstance(m.get('content'),list) else 0 for m in body.get('messages',[])]}
        assert _audit_folder is not None
        _audit_folder.mkdir(parents=True,exist_ok=True)
        with (_audit_folder/'generator-wire.jsonl').open('a') as f:f.write(json.dumps(record)+'\n')
        if response.status_code==200:
            assert reasoning==0,'GPT generator used reasoning tokens'
            assert value.get('model')=='gpt-6.1-terra-2026-10-26','Served GPT generator model changed'
        return response
    httpx.Client.send=send

def configure_generator(kind):
    prefix='TIO_GPT' if kind=='gpt' else 'TIO_QWEN'
    for suffix in ('BASE_URL','MODEL','API_KEY','RESOLVED_IP'):
        os.environ['TIO_GENERATOR_'+suffix]=os.environ[prefix+'_'+suffix]

def install_dns():
    original=socket.getaddrinfo
    addresses={urlsplit(os.environ[p+'_BASE_URL']).hostname:os.environ[p+'_RESOLVED_IP'] for p in ('TIO_QWEN','TIO_GPT')}
    socket.getaddrinfo=lambda host,*a,**kw:original(addresses.get(host,host),*a,**kw)

def generator_config():
    return SimpleNamespace(validate=lambda:None,provider='openai_compatible',model=os.environ['TIO_GENERATOR_MODEL'],
        base_url=os.environ['TIO_GENERATOR_BASE_URL'],api_key=os.environ['TIO_GENERATOR_API_KEY'],request_interval=0,
        enable_thinking=None,max_tokens=8192,timeout=180,max_retries=0,stream=False,supports_vision=True)

def gpt_judge(prompt,images,request_file):
    content=[{'type':'text','text':prompt}]+[{'type':'image_url','image_url':{'url':'data:image/png;base64,'+base64.b64encode(Path(p).read_bytes()).decode()}} for p in images]
    body={'model':os.environ['TIO_GPT_MODEL'],'messages':[{'role':'user','content':content}],
          'max_completion_tokens':512,'temperature':0,'reasoning_effort':'none','stream':False}
    req=Request(os.environ['TIO_GPT_BASE_URL'].rstrip('/')+'/chat/completions',data=json.dumps(body).encode(),
                headers={'Authorization':'Bearer '+os.environ['TIO_GPT_API_KEY'],'Content-Type':'application/json'})
    started=time.monotonic()
    try:
        with urlopen(req,timeout=180) as response:value=json.load(response)
    except HTTPError as exc:raise RuntimeError(f'GPT verifier HTTP {exc.code}') from None
    choice=value['choices'][0];message=choice['message'];usage=value.get('usage',{})
    reasoning=(usage.get('completion_tokens_details') or {}).get('reasoning_tokens')
    dump(request_file.with_name('api-verifier-metadata.json'),{'requested_model':body['model'],'returned_model':value.get('model'),
        'reasoning_effort':'none','reasoning_tokens':reasoning,'max_completion_tokens':512,'temperature':0,'image_count':len(images),'usage':usage})
    assert reasoning==0 and not message.get('reasoning_content'),'GPT verifier reasoning must be disabled'
    assert value.get('model')=='gpt-6.1-terra-2026-10-26','Served GPT model version changed'
    text=message.get('content') or ''
    assert isinstance(text,str)
    return ModelResult(text,value['model'],usage,choice.get('finish_reason'),(time.monotonic()-started)*1000)
