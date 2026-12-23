// JSDOM receives inline CSS, so resolve the same relative parts in the
// entrypoint's order. Older revisions contained all rules in styles.css.
const fs = require('node:fs')
const path = require('node:path')

module.exports = function portalStyles(root) {
  const dir = path.join(root, 'web/lab-portal/src')
  const entry = fs.readFileSync(path.join(dir, 'styles.css'), 'utf8')
  return entry.replace(/^@import ['"]\.\/styles\/([\w-]+\.css)['"];$/gm,
    (_, name) => fs.readFileSync(path.join(dir, 'styles', name), 'utf8'))
}
