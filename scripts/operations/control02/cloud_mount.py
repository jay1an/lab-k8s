"""Stream after cloud_runtime_target.py definitions over SSH to 02."""


def enable():
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-02' and
          Path('/etc/machine-id').read_text().strip()=='06ad7c7d67d14b999bf0a196f0142435',
          'wrong host')
    os.umask(0o077)
    mounts()
    path=base/'live-data'
    source='192.168.1.201:/nas/research-archive/nextcloud-data'
    body=unit('research-archive').replace('read-only NAS research-archive','private Nextcloud user data')
    body=body.replace('Where='+str(base/'research-archive'),'Where='+str(path))
    body=body.replace('What=192.168.1.201:/nas/research-archive','What='+source).replace('Options=ro,','Options=rw,')
    def label(p):
        return out('systemd-escape','-p','--suffix=mount',str(p))
    target=Path('/etc/systemd/system')/label(path)
    check(not path.is_symlink() and not target.is_symlink(),'unsafe mount path')
    if not target.exists():
        check(not path.is_mount() and not out('systemctl','show',target.name,'-p','FragmentPath','--value'),
              'unmanaged mount')
        with target.open('x') as f:
            f.write(body)
        target.chmod(0o644)
    check(target.read_text()==body and target.stat().st_uid==0 and not target.stat().st_mode&0o022,
          'unit changed')
    if not path.is_mount():
        path.mkdir(mode=0o700,exist_ok=True)
        check(not any(path.iterdir()),'mount hides files')
    subprocess.run(['systemd-analyze','verify',str(target)],check=True,timeout=45)
    out('systemctl','daemon-reload')
    out('systemctl','start',target.name)
    row=out('findmnt','-n','-M',str(path),'-o','SOURCE,FSTYPE,OPTIONS').split()
    check(row[:2]==[source,'nfs4'] and {'hard','rw','nosuid','nodev','noexec'}<=set(row[2].split(',')),
          'unexpected data export')
    check(any((path/n).is_file() for n in ('.ncdata','.ocdata')),'missing data marker')
    units=[label(base/n) for n in names]+[target.name]
    out('systemctl','enable',*units)
    check(all(out('systemctl','is-enabled',u)=='enabled' for u in units),'mount enable failed')
    print('PASS 02 mounts enabled, only nextcloud-data writable. No application started.')
