import { test, expect, type Page } from '@playwright/test';
const BASE_URL = 'http://127.0.0.1:5174';
const API_URL = 'http://127.0.0.1:8002';

// Use a short-lived, dedicated test session. Never store owner MFA material here.
async function openStudio(page: Page) {
  const session = process.env.POLYGEN_BROWSER_SESSION
  if (!session) throw new Error('Set POLYGEN_BROWSER_SESSION privately for this test run')
  const response = await fetch(API_URL + '/api/auth/me', {
    headers: {Authorization: 'Bearer ' + session}, redirect: 'error'
  })
  if (!response.ok) throw new Error('Test session expired or invalid')
  const user = await response.json()
  await page.addInitScript(({origin, data}) => {
    if (location.origin === origin && window === window.top) {
      sessionStorage.setItem('polygen.owner.v2', JSON.stringify(data))
    }
  }, {origin: new URL(BASE_URL).origin, data: {access_token: session, user}})

  await page.goto(BASE_URL, { waitUntil: 'domcontentloaded' })
  await expect(page.locator('button[data-tab="create"]')).toBeVisible({ timeout: 20000 })
}

test.use({ trace: 'off', screenshot: 'off', video: 'off' })
test.describe('PolyGen Browser Check', () => {
  test.skip(!process.env.POLYGEN_BROWSER_SESSION, 'Requires a dedicated test session on port 8002')

  test('Desktop: Load app and check 3D viewport', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 720 });
    await openStudio(page)
    // Wait for the app to load - check for main elements
    await expect(page.getByRole('heading', { name: 'Create model' })).toBeVisible({ timeout: 10000 });
    await expect(page.getByRole('group', { name: 'Generation mode' })).toBeVisible();

    // Check 3D viewport is present (Scene component) - use the header, not the loading text
    await expect(page.getByRole('region', { name: '3D preview' })).toBeVisible();

    // Check workspace navigation - use specific nav buttons
    await expect(page.locator('button[data-tab="create"]')).toBeVisible();
    await expect(page.locator('button[data-tab="library"]')).toBeVisible();
    await expect(page.locator('button[data-tab="foundry"]')).toBeVisible();
  });

  test('Mobile (390px): Load app, check layout', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openStudio(page)
    // Wait for the app to load
    await expect(page.getByRole('heading', { name: 'Create model' })).toBeVisible({ timeout: 10000 });
    await expect(page.getByRole('region', { name: '3D preview' })).toBeVisible();

    // Check mobile layout - use nav button
    await expect(page.locator('button[data-tab="create"]')).toBeVisible();
  });

  test('Main flow: Submit text-to-3D generation', async ({ page }, testInfo) => {
    test.skip(process.env.POLYGEN_LIVE_GENERATION !== '1' || testInfo.project.name !== 'chromium' || testInfo.retry > 0,
      'A single real submission requires explicit opt-in')
    await page.setViewportSize({ width: 1280, height: 720 });
    await openStudio(page)
    // Wait for app to load
    await expect(page.getByRole('heading', { name: 'Create model' })).toBeVisible({ timeout: 10000 });

    // Enter a prompt
    const textarea = page.locator('textarea[aria-label="Asset description"]');
    await textarea.fill('A simple test cube');

    // Click generate button
    const generateBtn = page.locator('button:has-text("Generate 3D asset")');
    const submitted = page.waitForResponse(response =>
      new URL(response.url()).pathname === '/api/jobs' && response.request().method() === 'POST')
    await generateBtn.click()
    expect((await submitted).ok()).toBeTruthy()
  })

  test('Check API health endpoint', async ({ page }) => {
    const response = await page.request.get(`${API_URL}/api/health`);
    expect(response.ok()).toBeTruthy();
    const data = await response.json();
    // Health endpoint returns plain string "ok" per Phase A simplification
    expect(data).toBe('ok');
  });
});
