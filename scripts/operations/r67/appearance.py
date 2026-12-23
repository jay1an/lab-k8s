"""Only native branding and localized recovery text. Never replace a realm representation."""
import json

BRAND = {'displayName': '实验室门户', 'loginTheme': 'keycloak.v2'}
# The lab has no outbound SMTP. These are realm-wide facts in the two supported
# languages. Undo the recovery overrides if email recovery is configured later.
RECOVERY = {
    'zh-CN': {
        'doForgotPassword': '忘记密码？请联系管理员',
        'emailForgotTitle': '联系管理员重置密码',
        'emailInstruction': '实验室暂未开通邮件重置。请把用户名告诉管理员，无需提供密码。',
    },
    'en': {
        'doForgotPassword': 'Forgot password? Ask an admin',
        'emailForgotTitle': 'Contact your lab admin',
        'emailInstruction': 'Email reset is unavailable. Tell your lab admin your username. Keep your password private.',
    },
}


def ensure(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def current(call, realm):
    obj = call('GET', realm)
    texts = {lang: call('GET', realm + '/localization/' + lang) for lang in RECOVERY}
    return obj, texts


def check_fields(before, now):
    unexpected = [k for k in (set(before) | set(now)) - set(BRAND) if before.get(k) != now.get(k)]
    ensure(not unexpected, 'another realm field changed')


def matches(pair, brand, texts):
    obj, loc = pair
    return (all((obj.get(k) or '') == v for k, v in brand.items()) and
            all(all(loc[lang].get(k) == texts.get(lang, {}).get(k) for k in RECOVERY[lang]) for lang in RECOVERY))


def fresh(pair):
    obj, texts = pair
    ensure(not obj.get('displayNameHtml') and obj.get('defaultLocale') == 'zh-CN' and
           set(obj.get('supportedLocales', [])) == set(RECOVERY) and obj.get('internationalizationEnabled') and
           obj.get('loginWithEmailAllowed') and obj.get('resetPasswordAllowed') and not obj.get('smtpServer', {}).get('host'),
           'realm locale, mail or recovery configuration differs')
    ensure(matches(pair, {k: '' for k in BRAND}, {}), 'appearance already configured')
    ensure(all(isinstance(d, dict) and not d for d in texts.values()), 'existing locale, skip write')


def apply(call, realm, snapshot):
    fresh(snapshot)
    ensure(current(call, realm) == snapshot, 'settings changed since review')
    call('PUT', realm, json.dumps(BRAND).encode())
    for lang, values in RECOVERY.items():
        # Keycloak merges the named messages. POST only on an empty locale.
        ensure(not call('GET', realm + '/localization/' + lang), 'locale changed')
        call('POST', realm + '/localization/' + lang, json.dumps(values).encode())
    after = current(call, realm)
    check_fields(snapshot[0], after[0])
    ensure(matches(after, BRAND, RECOVERY) and after[1] == RECOVERY, 'appearance readback failed')


def undo(call, realm, mail_only=False):
    # Only clear exact values shipped in this release. Never delete a whole locale.
    before, texts = current(call, realm)
    for lang, values in RECOVERY.items():
        for k, v in values.items():
            ensure(texts[lang].get(k) in (None, v), 'translation edited, do not overwrite')
    if not mail_only:
        ensure(all((before.get(k) or '') in ('', v) for k, v in BRAND.items()), 'branding edited')
    for lang, values in RECOVERY.items():
        for k, v in values.items():
            if texts[lang].get(k) == v:
                call('DELETE', realm + '/localization/' + lang + '/' + k)
    expected = {k: before.get(k) or '' for k in BRAND} if mail_only else {k: '' for k in BRAND}
    if not mail_only and any(before.get(k) for k in BRAND):
        call('PUT', realm, json.dumps(expected).encode())
    final = current(call, realm)
    check_fields(before, final[0])
    ensure(matches(final, expected, {}), 'incomplete appearance rollback')
