"""Bounded OIDC test for the single R44 pilot. Always retire the temporary mount."""
import base64
import json
from pathlib import Path
import secrets
import hashlib
import subprocess
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_dav_live import binding, prepare, probe, tls, state, sid, require, b
from exchange_ready import cloud, a, nc
from exchange_pilot import cloud as web
import nextcloud_external as external

app='lab_exchange_dav'
cmd=['kubectl','-n','lab-cloud','exec','-i','cloud-0','-c','app','--','php','-r']


def php(code,data):
    return subprocess.run(cmd+[code],input=json.dumps(data),text=True,capture_output=True,timeout=60)


def occ(args):
    result=php('''$_SERVER["argv"]=$argv=array_merge(["occ"],json_decode(stream_get_contents(STDIN),true));
        $_SERVER["argc"]=$argc=count($argv);require "console.php";''',args)
    if result.returncode:
        raise external.OccError('OCC failed '+args[0]+' exit '+str(result.returncode))
    return result


def normalize_proxy():
    # Sort before the separate OIDC-path override. No new bypass entries.
    result=php(r"""
        require "lib/base.php";
        $file="config/lab-exchange-proxy.config.php";
        $current=OCP\Server::get(OCP\IConfig::class)->getSystemValue("proxyexclude",[]);
        if(is_array($current))exit(0);
        if(!is_string($current)||file_exists($file))exit(1);
        $items=explode(",",$current);
        if(count($items)!==4)exit(2);
        foreach($items as $item)if(!$item||trim($item)!==$item||str_contains($item,"*"))exit(3);
        $body="<?php\n\$CONFIG = ".var_export(["proxyexclude"=>$items],true).";\n";
        $tmp=$file.".tmp";
        $fp=fopen($tmp,"x");
        if(!$fp||!chmod($tmp,0600)||fwrite($fp,$body)!==strlen($body)||!fclose($fp)||!rename($tmp,$file))exit(4);
    """,[])
    require(result.returncode==0,'proxy normalization failed')
    result=php(r"""
        require "lib/base.php";
        $value=OCP\Server::get(OCP\IConfig::class)->getSystemValue("proxyexclude",[]);
        (static function($value){
            require "config/config.php";
            if(!is_array($value)||implode(",",$value)!==$CONFIG["proxyexclude"])exit(1);
        })($value);
    """,[])
    require(result.returncode==0,'proxy exclusion drift')
    print('PASS original exclusions as array')


def stage():
    require(not json.loads(occ(['status','--output=json']).stdout)['maintenance'],'maintenance')
    source=cloud/'nextcloud/apps'/app
    files={str(p.relative_to(source)):base64.b64encode(p.read_bytes()).decode()
           for p in source.rglob('*') if p.is_file() and p.suffix in ('.php','.xml')}
    require('appinfo/info.xml' in files,'missing app')
    result=php('''
        require "lib/base.php";
        if (OCP\\Server::get(OCP\\IConfig::class)->getSystemValue("allow_local_remote_servers",false)) exit(10);
        $files=json_decode(stream_get_contents(STDIN),true);
        $dest="custom_apps/lab_exchange_dav";
        $new=!file_exists($dest);
        $tmp=$new?"custom_apps/.staging-".bin2hex(random_bytes(8)):$dest;
        foreach($files as $path=>$value){
            $file=$tmp."/".$path;
            if($new){
                if(!is_dir(dirname($file)))mkdir(dirname($file),0700,true);
                file_put_contents($file,base64_decode($value));
            }
            if(is_link($file)||file_get_contents($file)!==base64_decode($value)) exit(11);
        }
        foreach(new RecursiveIteratorIterator(new RecursiveDirectoryIterator($tmp,FilesystemIterator::SKIP_DOTS)) as $f){
            if(!isset($files[substr($f->getPathname(),strlen($tmp)+1)]))exit(12);
        }
        if($new&&!rename($tmp,$dest))exit(13);
        ''',files)
    require(result.returncode==0,'app stage '+str(result.returncode))
    if app not in json.loads(occ(['app:list','--output=json']).stdout)['enabled']:
        occ(['app:enable',app])
    require(not json.loads(occ([app+':list']).stdout),'scopes already present')
    install_ca()


def install_ca():
    cert='exchange-'+sid+'.crt'
    if cert not in occ(['security:certificates']).stdout:
        result=php('''
            [$cert,$pem]=json_decode(stream_get_contents(STDIN),true);
            $dir="/tmp/".bin2hex(random_bytes(12));
            if(!mkdir($dir,0700))exit(1);
            $path=$dir."/".$cert;
            register_shutdown_function(function()use($path,$dir){unlink($path);rmdir($dir);});
            file_put_contents($path,$pem);
            $_SERVER["argv"]=$argv=["occ","security:certificates:import",$path];
            $_SERVER["argc"]=$argc=count($argv);require "console.php";''',[cert,(tls/'ca.pem').read_text()])
        require(result.returncode==0,'certificate import failed')
    require(cert in occ(['security:certificates']).stdout,'CA absent')
    print('PASS exchange CA registered')


def test(on_written=None, roundtrip=None, persistent=False):
    folder=external.MOUNT_NAME
    url=web['nc']+'/remote.php/dav/files/'+b['nc_uid']+'/'+folder+'/'
    plan=json.loads((state/'plan.json').read_text())
    creds=json.loads((state/'nextcloud-credential.json').read_text())
    def direct(filename):
        # Use the same pinned TLS endpoint from Cloud, including after removing the mount.
        result=php('''
        [$url,$ca,$user,$pass]=json_decode(stream_get_contents(STDIN),true);
        $c=curl_init($url);
        curl_setopt_array($c,[CURLOPT_PROXY=>'',CURLOPT_TIMEOUT=>12,CURLOPT_CAINFO_BLOB=>$ca,
            CURLOPT_RETURNTRANSFER=>true,CURLOPT_USERPWD=>$user.':'.$pass,
            CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2]);
        $body=curl_exec($c);
        echo json_encode([curl_errno($c),curl_getinfo($c,CURLINFO_HTTP_CODE),hash('sha256',$body)]);
        ''',[plan['nextcloud']['url']+filename,(tls/'ca.pem').read_text(),creds['username'],creds['password']])
        return json.loads(result.stdout)
    def inspect(s,user):
        require(user['id']==b['nc_uid'],'subject changed')
        s.headers['requesttoken']=s.get(web['nc']+'/csrftoken',timeout=15).json()['token']
        s.headers['X-Requested-With']='XMLHttpRequest'
        def status(want):
            code,perms=web['props'](s,user['id'],folder)
            print('OIDC folder',code,perms)
            require(code==want and (want!=207 or 'C' in (perms or '')),'folder unexpected')
        if persistent:
            require(external.verify_mount(occ,state)['user']==b['nc_uid'],'wrong user')
        else:
            status(404)
        try:
            if not persistent:
                external._scope_allow(occ,plan)
                time.sleep(4)
                external.apply_mount(occ,state)
            status(207)
            filename='r50-pilot-'+secrets.token_hex(12)+'.bin'
            obj=url+filename
            data=secrets.token_bytes(65539)
            reply=s.put(obj,data=data,headers={'If-None-Match':'*'},timeout=30,allow_redirects=False)
            require(reply.status_code==201,'PUT '+str(reply.status_code))
            try:
                r=s.get(obj,timeout=30,allow_redirects=False)
                require(r.status_code==200 and r.content==data,'GET mismatch')
                require(direct(filename)==[0,200,hashlib.sha256(data).hexdigest()],'backing file mismatch')
                print('PASS DAV digest, OIDC PUT and GET',len(data),'bytes')
                if on_written:
                    on_written(filename,hashlib.sha256(data).hexdigest())
                if roundtrip:
                    roundtrip(filename,hashlib.sha256(data).hexdigest(),s,url)
            finally:
                require(s.delete(obj,timeout=30,allow_redirects=False).status_code==204,'probe delete failed')
            require(direct(filename)[:2]==[0,404],'backing file remains')
            print('PASS backing probe file absent')
        finally:
            if not persistent:
                if external.mount_binding.load(state):
                    external.remove_mount(occ,state)
                elif not external._named_for_user(external._global_mounts(occ),b['nc_uid']):
                    external._scope_revoke(occ,plan)
                require(not external._pinned_scope(plan,occ),'scope remains')
                status(404)
                print('PASS temporary mount and scope retired')
    require(nc['login'](a,1,web['nc']+'/apps/user_oidc/code',inspect) is not None,'OIDC login failed')


if __name__=='__main__':
    require(sys.argv[1:] in (['--stage'],['--trial']),'select --stage or --trial')
    binding()
    prepare()
    probe()
    normalize_proxy()
    stage()
    if sys.argv[1]=='--trial':
        test()
