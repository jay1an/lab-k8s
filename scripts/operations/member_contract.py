"""Names shared by Keycloak enrollment, Coder lookup and the student operator."""

REALM = '/admin/realms/lab-candidate'
CLIENT = 'lab-member-provisioner'
GROUP = {'student': '/lab-students', 'teacher': '/lab-teachers'}
CODER = 'lab-coder-official'
DOMAIN = '@users.coder.invalid'
ISSUER = 'https://idp.lab.apple1ab.site/realms/lab-candidate'
