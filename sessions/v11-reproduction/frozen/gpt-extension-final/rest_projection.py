"""Restrict only the verifier to the first frozen rest reference/candidate pair."""
import copy,json
from pathlib import Path

def project_request(full_request, first_cell):
    assert first_cell['state'] in ('rest','zero')
    result=copy.deepcopy(full_request)
    record=result['record']
    prefix,raw=record['messages'][0]['content'].rsplit('\n',1)
    payload=json.loads(raw)
    names=[first_cell['reference_image'],first_cell['candidate_image']]
    paths=dict(zip(record['images'],result['image_paths']))
    # The first reference is a task image outside history in the frozen episodes.
    history=[r for r in payload['history'] if r.get('image_ref') in names]
    assert history and any(r['image_ref']==names[1] for r in history)
    for i,row in enumerate(history):row['step']=i
    payload['history']=history
    payload['image_order']=names
    payload['context']['views']=[first_cell['view_id']]
    payload['remaining']=0
    record['images']=names
    record['messages'][0]['content']=prefix+'\n'+json.dumps(payload)
    result['image_paths']=[paths[n] for n in names]
    return result,payload,{row['step']:0 for row in history}

def rest_observer(full_observe,first_cell):
    def observe(source,folder):
        evidence=full_observe(source,folder)
        if 'pairs' not in evidence:return evidence
        from batch_common import read,dump
        original=evidence['public_record']['request']
        projected,payload,steps=project_request(read(original),first_cell)
        path=Path(folder)/'rest-request.json';dump(path,projected)
        full_pairs=evidence['pairs']
        assert full_pairs[0].state.endswith('/'+first_cell['state'])
        return {**evidence,'pairs':full_pairs[:1],'generator_pairs':full_pairs,
                'public_record':{'request':path,'payload':payload,'steps':steps}}
    return observe
