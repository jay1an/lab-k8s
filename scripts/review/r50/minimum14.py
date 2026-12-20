"""Compare candidate Pod requests to the actual pilot LimitRange, without writes."""
import json
from pathlib import Path
import subprocess
import sys
import yaml

root=Path(__file__).resolve().parents[3]
source=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else root
b=json.loads((root/'target/r50-acceptance/binding.json').read_text())
ns='coder-u-'+b['coder_uuid']
limits=json.loads(subprocess.check_output(['kubectl','-n',ns,'get','limitrange','-o','json']))
rule,=[r for obj in limits['items'] for r in obj['spec']['limits'] if r['type']=='Container']
assert rule['min']=={'cpu':'100m','memory':'128Mi'}, 'review updated cluster minimum'
bootstrap=json.loads((source/'deploy/platform/exchange_longhorn/tests/bootstrap-pod.example.json').read_text())['pod']
dav=yaml.safe_load((source/'deploy/coder-candidate/r50/cloud/examples/fixture-nc-1/manifests/deployment.yaml').read_text())
fail=[]
for name,spec in [('bootstrap',bootstrap['spec']),('DAV',dav['spec']['template']['spec'])]:
    container,=spec['containers']
    r=container['resources']
    print(name,r)
    if r['requests']!={**rule['min'],'ephemeral-storage':'64Mi'} or r['limits']!=dict(cpu='250m',memory='256Mi',**{'ephemeral-storage':'128Mi'}):
        fail.append(name)
if fail:
    raise SystemExit('incompatible request or limit: '+', '.join(fail))
