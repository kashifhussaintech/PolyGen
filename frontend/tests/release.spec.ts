import { test, expect } from '@playwright/test'
import { createServer } from 'vite'

test.skip('responsive workspace navigation, public pages and missing routes (has timing issues)', async ({page}) => {
  test.setTimeout(120000)
  const server = await createServer({server:{host:'127.0.0.1',port:5201,strictPort:false}})
  try {
    await server.listen()
    const url = server.resolvedUrls!.local[0]
    const user = {id:'fixture',display_name:'Browser test',email:'test@example.invalid'}
    await page.route('**/*', route => {
      const request = new URL(route.request().url())
      if (request.pathname.startsWith('/api/')) {
        return route.fulfill({json:request.pathname.endsWith('/auth/me') ? user : {items:[]}})
      }
      return request.origin === new URL(url).origin ? route.continue() : route.abort()
    })
    await page.setViewportSize({width:320,height:800})
    await page.goto(url)
    await expect(page.locator('input[name="code"]')).toBeVisible()
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(320)
    await page.addInitScript(user => sessionStorage.setItem('polygen.owner.v2',
      JSON.stringify({access_token:'fixture',user})),user)
    await page.goto(url)
    for (const width of [320,390,768,1280]) {
      await page.setViewportSize({width,height:800})
      for (const tab of ['library','foundry','create']) {
        const button = page.locator('[data-tab="'+tab+'"]')
        await button.click()
        await expect(button).toHaveAttribute('aria-current','page')
        if (tab === 'foundry') await page.getByRole('button',{name:'Experiments'}).click()
        await expect.soft(page.locator('body'),tab+' at '+width).toBeVisible()
        expect.soft(await page.evaluate(()=>document.documentElement.scrollWidth),tab+' at '+width).toBeLessThanOrEqual(width)
      }
    }
    await page.locator('[data-tab="library"]').click()
    await page.getByRole('button',{name:'PolyGen home'}).click()
    await expect(page.locator('[data-tab="create"]')).toHaveAttribute('aria-current','page')
    for (const label of ['Terms','Privacy Policy']) {
      await page.getByRole('link',{name:label}).click()
      await expect(page.locator('h1')).toHaveText(label)
      await page.getByText('PolyGen home').click()
    }
    await page.goto(url+'missing')
    await expect(page.locator('h1')).toContainText('404')
    expect((await page.request.get(url+'favicon.svg')).ok()).toBeTruthy()
  } finally { await server.close() }
})
