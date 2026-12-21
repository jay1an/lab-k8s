"""R52 noisy line orientation classifier. Input is 8x8 grayscale followed by a class byte."""
import hashlib,io,json,os,sys,time
from pathlib import Path
import torch
from torch import nn

name,mode,data_sha=sys.argv[1:]
assert Path.home()==Path('/home/r44qaabf396') and os.getuid()==31101
assert torch.cuda.device_count()==1 and 'T4' in torch.cuda.get_device_name()
torch.manual_seed(52)
torch.backends.cudnn.deterministic=True
root=Path('/exchange')
raw=(root/(name+'.bin')).read_bytes()
digest=lambda b:hashlib.sha256(b).hexdigest()
assert digest(raw)==data_sha
dataset=torch.frombuffer(bytearray(raw),dtype=torch.uint8).reshape(1280,65).cuda()
x=dataset[:,:64].float().reshape(-1,1,8,8)/255
y=dataset[:,64].long()
net=nn.Sequential(nn.Conv2d(1,8,3,padding=1),nn.ReLU(),nn.Conv2d(8,16,3,padding=1),nn.ReLU(),nn.AdaptiveAvgPool2d(1),nn.Flatten(),nn.Linear(16,2)).cuda()
loss_fn=nn.CrossEntropyLoss()
def acc():
    with torch.no_grad():
        return (net(x[1024:]).argmax(1)==y[1024:]).float().mean().item()
home=Path.home()/(name+'.pt')
report=dict(device=torch.cuda.get_device_name(),torch=str(torch.__version__),cuda=torch.version.cuda,mode=mode)
if mode=='train':
    opt=torch.optim.Adam(net.parameters(),lr=.01)
    first=loss_fn(net(x[:1024]),y[:1024]).item()
    start=time.monotonic()
    for epoch in range(8):
        for idx in torch.randperm(1024,device='cuda').split(64):
            opt.zero_grad(set_to_none=True)
            loss=loss_fn(net(x[idx]),y[idx])
            loss.backward()
            opt.step()
    torch.cuda.synchronize()
    final=loss_fn(net(x[:1024]),y[:1024]).item()
    report.update(first=first,final=final,seconds=time.monotonic()-start,steps=128)
    assert final<first and acc()>.95
    buf=io.BytesIO()
    torch.save(net.state_dict(),buf)
    for path in (home,root/home.name):
        with path.open('xb') as f:
            f.write(buf.getvalue())
else:
    assert mode=='reload'
    assert home.read_bytes()==(root/home.name).read_bytes()
    net.load_state_dict(torch.load(home,weights_only=True,map_location='cuda'))
report.update(accuracy=acc(),sha=digest(home.read_bytes()),peak=torch.cuda.max_memory_allocated())
assert report['accuracy']>.95
with (root/(name+'-'+mode+'.json')).open('x') as f:
    json.dump(report,f)
print('R52_SUCCESS',flush=True)
