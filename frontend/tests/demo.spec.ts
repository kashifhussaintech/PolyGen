import { test, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'

// One triangle in a valid GLB 2.0 container. No cloud request or saved user asset.
function triangleGlb() {
  const bin = Buffer.alloc(36)
  const vertices = [-1,-1,0, 1,-1,0, 0,1,0]
  vertices.forEach((v, i) => bin.writeFloatLE(v, 4 * i))
  const doc = JSON.stringify({
    asset: { version: '2.0' }, scene: 0, scenes: [{ nodes: [0] }], nodes: [{ mesh: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0 } }] }],
    accessors: [{ bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [-1,-1,0], max: [1,1,0] }],
    bufferViews: [{ buffer: 0, byteLength: bin.length }], buffers: [{ byteLength: bin.length }],
  })
  const json = Buffer.from(doc.padEnd(Math.ceil(doc.length / 4) * 4, ' '))
  const header = Buffer.alloc(20)
  header.write('glTF')
  header.writeUInt32LE(2, 4)
  header.writeUInt32LE(28 + json.length + bin.length, 8)
  header.writeUInt32LE(json.length, 12)
  header.write('JSON', 16)
  const chunk = Buffer.alloc(8)
  chunk.writeUInt32LE(bin.length)
  chunk.write('BIN\0', 4)
  return Buffer.concat([header, json, chunk, bin])
}

test.use({ serviceWorkers: 'block' })

test('image upload, GLB preview, controls and download with a local API fixture', async ({ page, baseURL }) => {
  test.setTimeout(90000)
  const glb = triangleGlb()
  const user = { id: 'fixture', email: 'demo@example.invalid', display_name: 'Fixture' }
  const asset = { id: 'triangle', name: 'Fixture triangle', filename: 'triangle.glb',
    format: 'GLB', size_bytes: glb.length, created_at: '2026-12-19T00:00:00Z' }
  const origin = new URL(baseURL!).origin
  let uploaded = false
  const posts: string[] = []
  await page.addInitScript(({ user, origin }) => {
    if (location.origin === origin) {
      sessionStorage.setItem('polygen.owner.v2', JSON.stringify({ access_token: 'fixture-only', user }))
    }
  }, { user, origin })
  await page.route('**/*', async route => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin !== origin) return route.abort()
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (req.method() === 'POST') posts.push(url.pathname)
    if (req.headers().authorization !== 'Bearer fixture-only') return route.fulfill({ status: 401 })
    switch (url.pathname) {
      case '/api/auth/me': return route.fulfill({ json: user })
      case '/api/providers': return route.fulfill({ json: { gpu_space_configured: true, asset_storage: 'local' } })
      case '/api/jobs/image': {
        const data = req.postDataBuffer()
        uploaded = req.method() === 'POST' && !!data?.includes('name="image"; filename="sample.png"')
        return route.fulfill({ status: uploaded ? 202 : 400, json: { message: 'Fixture accepted' } })
      }
      case '/api/jobs': return route.fulfill({ json: { items: [] } })
      case '/api/assets': return route.fulfill({ json: { items: uploaded ? [asset] : [] } })
      case '/api/assets/triangle/download':
        return route.fulfill({ contentType: 'model/gltf-binary', body: glb })
      default: return route.fulfill({ status: 404 })
    }
  })
  await page.goto('/')
  const preview = page.getByRole('region', { name: '3D preview' })
  await expect(preview.getByText('Film camera')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Generate 3D asset' })).toBeDisabled()
  await page.getByRole('button', { name: 'Lamp', exact: true }).click()
  await expect(page.getByLabel('Asset description')).toHaveValue(/table lamp/)
  await expect(preview.getByText('Table lamp')).toBeVisible()
  await page.getByRole('button', { name: 'Enlarge view' }).click()
  await expect(page.getByRole('button', { name: 'Close enlarged view' })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Clear', exact: true }).click()
  expect(posts).toEqual([])
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.getByRole('button', { name: 'Image-to-3D', exact: true }).click({ timeout: 30000 })
  const png = await page.evaluate(() => {
    const c = document.createElement('canvas')
    c.width = c.height = 64
    c.getContext('2d')!.fillRect(8, 8, 48, 48)
    return c.toDataURL().split(',')[1]
  })
  await page.locator('input[type="file"][accept*="image/png"]').setInputFiles({
    name: 'sample.png', mimeType: 'image/png', buffer: Buffer.from(png, 'base64'),
  })
  await expect(page.getByAltText('Reference upload preview')).toBeVisible()
  await page.getByRole('button', { name: 'Generate from image' }).click()
  await expect(page.locator('.notice')).toContainText('Fixture accepted')
  await expect(page.locator('.scene-stage')).toHaveAttribute('data-model-state', 'ready', { timeout: 30000 })
  await expect(page.locator('.scene-stage canvas')).toBeVisible()
  for (const name of ['Wireframe', 'Solid']) {
    const control = page.getByRole('button', { name, exact: true })
    await control.click()
    await expect(control).toHaveAttribute('aria-pressed', 'true')
  }
  await page.getByRole('button', { name: 'Reset view' }).click()
  await expect(preview.getByText('Fixture triangle')).toBeVisible()
  await page.locator('[data-tab="library"]').click()
  await expect(page).toHaveURL(/#library$/)
  await page.reload()
  const library = page.locator('[data-tab="library"]')
  await expect(library).toHaveAttribute('aria-current', 'page')
  await page.locator('[data-tab="create"]').click()
  await expect.poll(() => new URL(page.url()).hash).toBe('')
  await page.goBack()
  await expect(library).toHaveAttribute('aria-current', 'page')
  await page.getByLabel('Search assets').fill('nonexistent')
  await expect(page.getByText('No matching assets')).toBeVisible()
  await page.getByRole('button', { name: 'Clear filters' }).click()
  const pending = page.waitForEvent('download')
  await page.getByRole('button', { name: 'Download GLB' }).click()
  const download = await pending
  expect(download.suggestedFilename()).toBe('PolyGen-triangle.glb')
  expect(await readFile(await download.path())).toEqual(glb)
  expect(posts).toEqual(['/api/jobs/image'])
})
