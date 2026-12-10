"""Exercise the installed OpenHands LLM and verify its actual outgoing body."""
import base64,io,json,sys
from pathlib import Path
from PIL import Image
from api_clients import configure_generator,install_dns,generator_config,install_generator_wire_audit,set_audit_folder
from turnitover.repair import __path__ as repair_path
batch=Path(sys.argv[1]);repair_path.insert(0,str(batch/'code-v2/turnitover/repair'))
from turnitover.repair.openhands_runner import generator_llm
from openhands.sdk import Message,TextContent,ImageContent
configure_generator('gpt');install_dns();install_generator_wire_audit();set_audit_folder(batch/'sdk-probe')
llm=generator_llm(generator_config()).model_copy(update={'reasoning_effort':'none','litellm_extra_body':{'reasoning_effort':'none'}})
images=[]
for color in ('red','blue'):
 f=io.BytesIO();Image.new('RGB',(256,256),color).save(f,format='PNG');images.append('data:image/png;base64,'+base64.b64encode(f.getvalue()).decode())
response=llm.completion([Message(role='user',content=[TextContent(text='Name the colors of these two images in order, using two words only.'),ImageContent(image_urls=images)])])
record=response.model_dump(mode='json')
(batch/'sdk-probe/response.json').write_text(json.dumps(record,indent=2))
wire=[json.loads(x) for x in (batch/'sdk-probe/generator-wire.jsonl').read_text().splitlines()]
assert wire and wire[-1]['reasoning_tokens']==0 and wire[-1]['image_counts_by_message']==[2]
(batch/'sdk-probe/passed.json').write_text(json.dumps({'status':'passed','wire_calls':len(wire),'reasoning_tokens':0}))
print('SDK_WIRE_PROBE_PASSED',flush=True)
