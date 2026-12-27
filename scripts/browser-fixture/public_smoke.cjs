const assert = require('node:assert/strict')
const { chromium } = require('playwright')

const base = process.env.PUBLIC_DEMO_URL || 'http://127.0.0.1:8795'

async function main() {
  const browser = await chromium.launch({ headless: true, channel: 'chrome' })
  try {
    const page = await browser.newPage({ viewport: { width: 1280, height: 800 } })
    await page.goto(base)
    await page.getByText('Đặt câu hỏi theo tài liệu').waitFor()
    await page.getByLabel('Câu hỏi').fill('Hủy vé trước 48 tiếng được hoàn bao nhiêu?')
    await page.getByRole('button', { name: 'Tra cứu', exact: true }).click()
    await page.getByText(/80 phần trăm/).first().waitFor()
    assert.match(await page.locator('#source').innerText(), /Đổi và hủy vé/)
    await page.getByLabel('Bộ phận').selectOption('bag')
    await page.locator('#result').getByText(/Không đủ thông tin/i).waitFor()
    assert.equal(await page.locator('#source').isHidden(), true)
    await page.getByLabel('Câu hỏi').fill('Hành lý ký gửi?')
    await page.getByRole('button', { name: 'Tra cứu', exact: true }).click()
    await page.locator('#result').getByText(/20 kg/).waitFor()
    await page.reload()
    await page.locator('#result').getByText(/20 kg/).waitFor()
    await page.getByRole('button', { name: 'Lịch sử tra cứu' }).click()
    assert((await page.locator('#history button').count()) >= 1)
    await page.getByRole('button', { name: 'Đóng' }).click()
    await page.getByRole('button', { name: 'Đặt lại phiên' }).click()
    await page.getByText('Đặt câu hỏi theo tài liệu').waitFor()
    await page.setViewportSize({ width: 390, height: 844 })
    assert.equal(await page.locator('body').evaluate(el => el.scrollWidth <= innerWidth + 1), true)
    console.log('PASS NexusAI Chrome: grounded answer, scoped denial, history, reset, mobile')
  } finally { await browser.close() }
}
main().catch(error => { console.error(error); process.exitCode = 1 })
