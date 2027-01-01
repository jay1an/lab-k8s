import pathlib,subprocess,shutil,datetime,re
assert subprocess.check_output(['hostname'],text=True).strip()=='lab-control-01'
backup=pathlib.Path('/root/lab-network-repair-20261125');backup.mkdir(mode=0o700,exist_ok=True)
old='10.0.0.179';new='192.168.1.205'
def edit(p):
 p=pathlib.Path(p)
 if not p.is_file():return
 text=p.read_text();updated=text.replace(old,new)
 if updated!=text:
  saved=backup/str(p).lstrip('/');saved.parent.mkdir(parents=True,exist_ok=True)
  if not saved.exists():shutil.copy2(p,saved)
  p.write_text(updated);print('updated',p,flush=True)
subprocess.run(['systemctl','stop','kubelet'],check=True)
edit('/etc/hosts');edit('/var/lib/kubelet/kubeadm-flags.env');edit('/etc/kubernetes/kubeadm-init.yaml')
for p in pathlib.Path('/etc/kubernetes').glob('*.conf'):edit(p)
for p in pathlib.Path('/etc/kubernetes/manifests').glob('*.yaml'):edit(p)
for phase,files in [('apiserver',('apiserver.crt','apiserver.key')),('etcd-server',('etcd/server.crt','etcd/server.key')),('etcd-peer',('etcd/peer.crt','etcd/peer.key'))]:
 for rel in files:
  p=pathlib.Path('/etc/kubernetes/pki')/rel;saved=backup/'pki'/rel;saved.parent.mkdir(parents=True,exist_ok=True)
  if not saved.exists() and p.exists():shutil.move(p,saved)
 subprocess.run(['kubeadm','init','phase','certs',phase,'--config','/etc/kubernetes/kubeadm-init.yaml'],check=True)
subprocess.run(['systemctl','start','kubelet'],check=True)
print('CONTROL_CORE_CHANGED',flush=True)
