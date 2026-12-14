import { test, expect } from '@playwright/test'
import { createServer } from 'vite'

test('model progress, failure, retry and successful GLTF parsing', async ({ page }) => {
  test.setTimeout(90000)
  const server = await createServer({
    server: { port: 5198, strictPort: false, host: '127.0.0.1' },
    plugins: [{
      name: 'viewer-test',
      enforce: 'pre',
      load(id) {
        if (id.endsWith('/src/main.tsx')) return `
        import React from 'react'
        import {createRoot} from 'react-dom/client'
        import Scene from '/src/components/Scene.tsx'
        import '/src/styles.css'
        const original = window.fetch
        window.fetch = async (request, options) => {
          if (request.url?.endsWith('/demo.gltf') && !window.failed) {
            window.failed = true
            return new Response(new ReadableStream({start(controller) {
              controller.enqueue(new Uint8Array(25))
              window.failLoad = () => controller.error(new Error('Connection lost'))
            }}), {headers:{'Content-Length':'100'}})
          }
          return original(request, options)
        }
        createRoot(document.getElementById('root')).render(React.createElement(Scene,{modelUrl:'/demo.gltf'}))
      `
      },
    }],
  })
  let attempts = 0
  page.on('pageerror', error => console.error(error.message))
  try {
    await server.listen()
    await page.route('**/demo.gltf', route => {
      attempts++
      return route.fulfill({json:{asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{name:'test'}]}})
    })
    await page.goto(server.resolvedUrls!.local[0], {waitUntil:'domcontentloaded'})
    const state = page.locator('.scene-stage > .model-state')
    await expect(state).toContainText('25%', {timeout:45000})
    await page.getByTitle('Wireframe view').click()
    await page.evaluate(() => (window as any).failLoad())
    await expect(state).toContainText('Could not load')
    await page.getByRole('button',{name:'Retry'}).click()
    await expect.poll(() => attempts).toBe(1)
    await expect(state).toHaveCount(0)
    await expect(page.locator('.scene-stage canvas')).toBeVisible()
  } finally {
    await server.close()
  }
})
