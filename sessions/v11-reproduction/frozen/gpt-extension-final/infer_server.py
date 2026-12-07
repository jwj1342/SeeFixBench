"""Serve frozen 2B Evidence and zero-shot 4B; common joint-image inference."""
import argparse,json,time,traceback,hashlib
from pathlib import Path
import torch
from PIL import Image
from peft import PeftModel
from transformers import AutoProcessor,GenerationConfig,Qwen3VLForConditionalGeneration
from turnitover.oracle.training import tokenize_prompt

def write(p,v):
    temp=p.with_suffix('.tmp');temp.write_text(json.dumps(v),encoding='utf-8');temp.replace(p)

def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('batch',type=Path);a=p.parse_args()
    four=a.root.parent/'v11-qwen3vl-4b-flow-20261116/Qwen3-VL-4B-Instruct'
    specs=[('ordinary',a.root/'Qwen3-VL-2B-Instruct',a.root/'runs/ordinary-20261013/checkpoint','Qwen3-VL-2B/ordinary-20261013'),
           ('evidence',a.root/'Qwen3-VL-2B-Instruct',a.root/'runs/evidence-20261013/checkpoint','Qwen3-VL-2B/evidence-20261013'),
           ('4b',four,None,'Qwen3-VL-4B-Instruct/zero-shot')]
    services=[]
    for key,basepath,adapter,label in specs:
        queue=a.batch/(key+'-queue');queue.mkdir(exist_ok=True)
        processor=AutoProcessor.from_pretrained(basepath,local_files_only=True,trust_remote_code=False)
        model=Qwen3VLForConditionalGeneration.from_pretrained(basepath,local_files_only=True,trust_remote_code=False,torch_dtype=torch.bfloat16,attn_implementation='sdpa').to('cuda')
        if adapter:model=PeftModel.from_pretrained(model,adapter,local_files_only=True)
        model.eval()
        generation=GenerationConfig.from_pretrained(basepath,local_files_only=True);generation.max_new_tokens=512;generation.do_sample=False
        metadata={'status':'ready','model':label,'base':str(basepath),'adapter':str(adapter) if adapter else None,'max_new_tokens':512,'do_sample':False}
        if adapter:metadata['adapter_sha256']=hashlib.sha256((adapter/'adapter_model.safetensors').read_bytes()).hexdigest()
        write(queue/'ready.json',metadata)
        services.append((queue,processor,model,generation,label))
    write(a.batch/'servers-ready.json',{'status':'ready','models':[x[-1] for x in services]})
    while not (a.batch/'stop-servers').exists():
        for queue,processor,model,generation,label in services:
            for path in sorted(queue.glob('*.request.json')):
                response=path.with_name(path.name.replace('.request.json','.response.json'))
                if response.exists():continue
                try:
                    job=json.loads(path.read_text());r=json.loads(Path(job['request']).read_text())
                    images=[]
                    for name in r['image_paths']:
                        with Image.open(name) as img:images.append(img.convert('RGB'))
                    _,inputs=tokenize_prompt(processor,r['record'],images);inputs=inputs.to(model.device)
                    with torch.inference_mode():generated=model.generate(**inputs,generation_config=generation)
                    n=inputs['input_ids'].shape[1];suffix=generated[:,n:]
                    raw=processor.batch_decode(suffix,skip_special_tokens=True,clean_up_tokenization_spaces=False)[0]
                    eos=generation.eos_token_id;eos=[eos] if isinstance(eos,int) else eos or []
                    finish='stop' if int(suffix[0,-1]) in eos else 'length' if suffix.shape[1]>=512 else 'stop'
                    write(response,{'status':'complete','model':label,'raw':raw,'input_tokens':n,'output_tokens':suffix.shape[1],'finish_reason':finish,'image_count':len(images)})
                except Exception as exc:
                    write(response,{'status':'error','error_type':type(exc).__name__,'error':str(exc),'traceback':traceback.format_exc()})
        time.sleep(.1)
    print('SERVERS_STOPPED',flush=True)
if __name__=='__main__':
    try:main()
    except Exception:
        import sys
        Path(sys.argv[2],'server-failed.txt').write_text(traceback.format_exc())
        raise
