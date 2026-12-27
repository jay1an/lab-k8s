// Exercise Keycloak's actual signed logout notification, not a fabricated token.
// Both browser profiles are for one synthetic student in the loopback fixture.
const assert = require('node:assert/strict')

async function readSession(context, cloud) {
  return (
    await context.request.get(cloud + '/ocs/v2.php/cloud/user?format=json', {
      headers: { 'OCS-APIRequest': 'true', Accept: 'application/json' },
      maxRedirects: 0,
    })
  ).status()
}

async function testCloudLogout(browser, session, row, issuer, password) {
  for (const base of [issuer, row.cloud]) assert.equal(new URL(base).hostname, '127.0.0.1')
  const other = await browser.newContext({ locale: 'zh-CN' })
  try {
    const otherPage = await other.newPage()
    otherPage.setDefaultTimeout(15000)
    await otherPage.goto(row.cloud + '/index.php/apps/user_oidc/login/1')
    assert.equal(new URL(otherPage.url()).origin, issuer)
    await otherPage.locator('#username').fill(row.name)
    await otherPage.locator('#password').fill(password)
    await otherPage.locator('#kc-login').click()
    await otherPage.waitForURL(row.cloud + '/**')
    assert.equal(await readSession(other, row.cloud), 200)
    assert.equal(await readSession(session, row.cloud), 200)
    const logout = await session.newPage()
    logout.setDefaultTimeout(12000)
    const path = issuer + '/realms/lab-candidate/protocol/openid-connect/logout'
    await logout.goto(path + '?client_id=coder')
    const button = logout.locator('#kc-logout')
    const action = await button.evaluate((element) => {
      const url = new URL(element.form.action)
      return url.origin + url.pathname
    })
    assert.equal(action, path + '/logout-confirm')
    await button.click()
    const ended = await readSession(session, row.cloud)
    const retained = await readSession(other, row.cloud)
    console.log('Cloud HTTP after logout (current and other device)', ended, retained)
    assert.equal(ended, 401)
    assert.equal(retained, 200)
    console.log('PASS Keycloak backchannel invalidates only the matching Cloud session')
  } finally {
    await other.close()
  }
}

module.exports = { testCloudLogout }
