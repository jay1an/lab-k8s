"""Small, reversible realm presentation changes. Names and password rules stay intact."""
from copy import deepcopy
import json

from authority import REALM, require

# The first R77 deployment still offered a reset form even though the
# lab realm has no mail service. Recognize only that exact earlier wording.
INITIAL = {
    'zh-CN': {'usernameOrEmail': '账号', 'username': '账号', 'invalidUserMessage': '账号或密码不正确。',
              'invalidUsernameOrPasswordMessage': '账号或密码不正确。',
              'doForgotPassword': '忘记密码？请联系管理员', 'emailForgotTitle': '联系管理员重置密码',
              'emailInstruction': '请将账号告诉实验室管理员。拿到新密码后返回登录。'},
    'en': {'usernameOrEmail': 'Username', 'username': 'Username', 'invalidUserMessage': 'Incorrect username or password.',
           'invalidUsernameOrPasswordMessage': 'Incorrect username or password.',
           'doForgotPassword': 'Forgot password? Contact the lab administrator',
           'emailForgotTitle': 'Contact the lab administrator',
           'emailInstruction': 'Tell the lab administrator your username. Return to sign in with your new password.'},
}
MESSAGES = {
    'zh-CN': '账号或密码不正确。忘记密码请联系实验室管理员。',
    'en': 'Incorrect username or password. Contact the lab administrator for a new password.',
}
LABELS = {lang: dict(labels, invalidUserMessage=MESSAGES[lang],
                     invalidUsernameOrPasswordMessage=MESSAGES[lang]) for lang, labels in INITIAL.items()}
PROFILE = REALM + '/users/profile'
HIDDEN = {'view': ['admin'], 'edit': ['admin']}


def email_permissions(profile):
    item, = [v for v in profile['attributes'] if v['name'] == 'email']
    return item['permissions']


def before(api):
    """Return just the reversible managed fields. Never save a realm export."""
    return dict(recovery=api('GET', REALM)['resetPasswordAllowed'],
                permissions=email_permissions(api('GET', PROFILE)),
                labels={language: api('GET', REALM+'/localization/'+language) for language in LABELS})


def recovery(api, original, *, restore=False):
    """Only toggle anonymous e-mail recovery. Keep first-login change and password policy."""
    realm = api('GET', REALM)
    target = original['recovery'] if restore else False
    require(isinstance(target, bool) and not realm.get('smtpServer'), 'review mail recovery configuration')
    require(realm['resetPasswordAllowed'] in (False, original['recovery']), 'unexpected password recovery setting')
    if realm['resetPasswordAllowed'] != target:
        update = dict(resetPasswordAllowed=target)
        api('PUT', REALM, json.dumps(update))
        require(api('GET', REALM) == realm | update, 'unexpected login settings change')


def configure(api, original):
    profile = api('GET', PROFILE)
    perms = email_permissions(profile)
    require(perms in (original['permissions'], HIDDEN), 'profile changed before apply')
    if perms != HIDDEN:
        perms.update(deepcopy(HIDDEN))
        api('PUT', PROFILE, json.dumps(profile))
    for language, changes in LABELS.items():
        path = REALM + '/localization/' + language
        prior = original['labels'][language]
        now = api('GET', path)
        require(now in (prior, prior | INITIAL[language], prior | changes), 'localized messages changed')
        if now != prior | changes:
            api('POST', path, json.dumps(prior | changes))
    recovery(api, original)
    check(api)


def check(api):
    require(api('GET', REALM)['resetPasswordAllowed'] is False, 'unexpected mail reset form')
    require(email_permissions(api('GET', PROFILE)) == HIDDEN, 'internal identifier must be admin managed')
    for language, changes in LABELS.items():
        saved = api('GET', REALM+'/localization/'+language)
        require(all(saved.get(key) == value for key, value in changes.items()), 'login labels differ')


def restore(api, original):
    profile = api('GET', PROFILE)
    perms = email_permissions(profile)
    require(perms in (original['permissions'], HIDDEN), 'changed profile requires review')
    for language, changes in LABELS.items():
        path = REALM + '/localization/' + language
        prior = original['labels'][language]
        now = api('GET', path)
        require(now in (prior, prior | INITIAL[language], prior | changes), 'changed translations require review')
        if now != prior:
            for key in changes.keys() - prior.keys():
                api('DELETE', path+'/'+key)
            if prior:
                api('POST', path, json.dumps(prior))
    if perms != original['permissions']:
        perms.update(original['permissions'])
        api('PUT', PROFILE, json.dumps(profile))
    recovery(api, original, restore=True)
    require(before(api) == original, 'profile rollback differs')
