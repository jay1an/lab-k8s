"""Small synthetic linear regression for the dedicated CPU-to-GPU acceptance run."""
import json
import os
from pathlib import Path
import sys
import time

mode,proof=sys.argv[1:]
assert Path('/input/proof.txt').read_text()==proof
assert os.statvfs('/input').f_flag & os.ST_RDONLY
assert not any(Path(p).exists() for p in ('/source','/exchange','/var/run/secrets/kubernetes.io/serviceaccount/token'))
if mode=='error':
    print('R58_EXPECTED_ERROR')
    sys.exit(17)
if mode in ('ok','hold'):
    from boltons.iterutils import first
    assert first([42])==42

import torch
assert torch.cuda.device_count()==1 and 'T4' in torch.cuda.get_device_name()
torch.manual_seed(58)
x=torch.linspace(-1.,1.,1024,device='cuda').reshape(-1,1)
y=3*x+2
net=torch.nn.Linear(1,1,device='cuda')
optimizer=torch.optim.SGD(net.parameters(),lr=.3)
for step in range(24):
    optimizer.zero_grad()
    loss=((net(x)-y)**2).mean()
    if not step:
        initial=loss.item()
    loss.backward()
    optimizer.step()
final=loss.item()
assert final<initial*.001
torch.save(net.state_dict(),'result.pt')
net.load_state_dict(torch.load('result.pt',weights_only=True))
Path('result.json').write_text(json.dumps(dict(initial=initial,final=final,mode=mode,proof=proof)))
print('R58_TRAINED',mode,initial,final,flush=True)
if mode=='hold':
    time.sleep(100)
elif mode in ('cancel','revoke','timeout'):
    time.sleep(155)
print('R58_FINISHED',mode,flush=True)
