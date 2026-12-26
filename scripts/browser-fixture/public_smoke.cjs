const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const http = require('node:http')
const path = require('node:path')
const {chromium} = require('playwright')

const root = path.resolve(__dirname, '../../public-demo')
const assets = new Map([
  ['/', ['index.html', 'text/html; charset=utf-8']],
  ['/app.js', ['app.js', 'text/javascript; charset=utf-8']],
  ['/style.css', ['style.css', 'text/css; charset=utf-8']],
])

async function main() {
  let server
  let url = process.env.PUBLIC_DEMO_URL?.replace(/\/$/, '')
  if (!url) {
    server = http.createServer(async (request, response) => {
      const asset = assets.get(new URL(request.url, 'http://localhost').pathname)
      if (!asset) { response.writeHead(404); response.end(); return }
      const body = await fs.readFile(path.join(root, asset[0]))
      response.writeHead(200, {'Content-Type': asset[1]})
      response.end(body)
    })
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve))
    url = `http://127.0.0.1:${server.address().port}`
  }
  const browser = await chromium.launch({channel: 'chrome', headless: true})
  try {
    const page = await browser.newPage({viewport: {width: 1440, height: 900}})
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.goto(url)
    assert.match(await page.title(), /NexusAI/)
    assert.match(await page.locator('#result').innerText(), /80 phần trăm/)
    assert.equal(await page.locator('#source').isVisible(), true)

    await page.selectOption('#role', 'bag')
    assert.match(await page.locator('#result').innerText(), /Không đủ thông tin/)
    assert.equal(await page.locator('#source').isVisible(), false)
    await page.fill('#q', 'Hành lý ký gửi?')
    await page.locator('#search').evaluate(form => form.requestSubmit())
    assert.match(await page.locator('#result').innerText(), /20 kg/)
    assert.match(await page.locator('#source').innerText(), /Hành lý/)
    await page.click('#source')
    assert.equal(await page.locator('#pages .selected').count(), 1)

    await page.fill('#q', 'Có bảo hiểm hành lý không?')
    await page.locator('#search').evaluate(form => form.requestSubmit())
    assert.match(await page.locator('#result').innerText(), /Không đủ thông tin/)
    await page.click('#recent')
    assert.equal(await page.locator('#history button').count() >= 2, true)
    await page.click('#close')
    await page.reload()
    assert.equal(await page.inputValue('#role'), 'bag')
    await page.click('#reset')
    assert.equal(await page.inputValue('#role'), 'ticket')
    assert.match(await page.locator('#result').innerText(), /80 phần trăm/)

    await page.setViewportSize({width: 390, height: 844})
    await page.reload()
    assert.equal(await page.locator('#ask').isVisible(), true)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true)
    assert.deepEqual(errors, [])
    console.log('PASS NexusAI public demo browser: role scope, source, abstention, history, reset, mobile')
  } finally {
    await browser.close()
    if (server) await new Promise(resolve => server.close(resolve))
  }
}

main().catch(error => { console.error(error); process.exitCode = 1 })
