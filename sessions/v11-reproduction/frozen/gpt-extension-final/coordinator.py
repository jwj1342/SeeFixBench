"""Execute the frozen API or local-verifier method group inside its allocation."""
from pathlib import Path
import json,os,subprocess,sys,time
root,batch=map(Path,sys.argv[1:3]);group=sys.argv[3]
python=root/'repair-venv/bin/python'
assert json.loads((batch/'formal-readiness.json').read_text())['status']=='passed'
if group=='local':
 started=time.monotonic()
 while not (batch/'servers-ready.json').exists():
  if (batch/'server-failed.txt').exists():raise RuntimeError('Local model service failed')
  if time.monotonic()-started>1800:raise TimeoutError('Model service did not become ready')
  time.sleep(5)
 configs=[('gpt',m) for m in ('ordinary','evidence','4b-rest','4b-sweep')]
else:
 assert group=='api'
 configs=[('qwen','gpt-sweep')]+[('gpt',m) for m in ('none','pixel','gpt-sweep','gold')]
logs=batch/('job-'+os.environ['SLURM_JOB_ID']);logs.mkdir(exist_ok=False)
workers=[];handles=[]
try:
 for gen,condition in configs:
  f=(logs/(gen+'-'+condition+'.log')).open('w');handles.append(f)
  workers.append(subprocess.Popen([str(python),str(batch/'code-v2/worker.py'),str(root),str(batch),condition,'--generator',gen],stdout=f,stderr=subprocess.STDOUT))
 while any(p.poll() is None for p in workers):time.sleep(5)
 if any(p.returncode for p in workers):raise RuntimeError('Worker process failure')
 print('GROUP_FINISHED',group,flush=True)
finally:
 for p in workers:
  if p.poll() is None:p.terminate()
 if group=='local':(batch/'stop-servers').touch()
 for f in handles:f.close()
