"""Exercise both student folders with short-lived, exclusively created probe files."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_students import select, require, pilot


def verify(owner,peer):
    select(owner)
    import exchange_cloud_live as cloud
    account,=[a for a,roles in pilot.cloud['accounts']() if roles=={pilot.cloud['student']} and a['username']==peer]
    def check(filename,digest):
        def inspect(s,user):
            require(user['id']!=cloud.b['nc_uid'],'duplicate login')
            s.headers['requesttoken']=s.get(cloud.web['nc']+'/csrftoken',timeout=15).json()['token']
            s.headers['X-Requested-With']='XMLHttpRequest'
            folder=cloud.external.MOUNT_NAME
            require(cloud.web['props'](s,user['id'],folder)[0]==207,'peer directory missing')
            for uid in (user['id'],cloud.b['nc_uid']):
                url=cloud.web['nc']+'/remote.php/dav/files/'+uid+'/'+folder+'/'+filename
                with s.get(url,stream=True,timeout=15,allow_redirects=False) as response:
                    print('peer HTTP',response.status_code)
                    require(response.status_code in (403,404),'peer read not denied')
        require(cloud.nc['login'](account,1,cloud.web['nc']+'/apps/user_oidc/code',inspect) is not None,'peer login')
    cloud.test(on_written=check,persistent=True)


if __name__=='__main__':
    users={'r22a':'r22b','r22b':'r22a'}
    verify(sys.argv[1],users[sys.argv[1]])
