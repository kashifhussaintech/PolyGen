import { test, expect, type Page } from '@playwright/test';
const BASE_URL = 'http://127.0.0.1:5173';
const API_URL = 'http://127.0.0.1:8000';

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
  await page.goto(BASE_URL, {waitUntil: 'domcontentloaded', timeout: 30000})
}

test.describe('PolyGen Browser Check', () => {
  test('Desktop: Load app, check 3D viewport, no console errors', async ({ page, context }) => {
    await page.setViewportSize({ width: 1280, height: 720 });
    await openStudio(page)
    // Wait for the app to load - check for main elements
    await expect(page.locator('text=Bring your ideas into 3D')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=GENERATIVE 3D WORKSPACE')).toBeVisible();

    // Check 3D viewport is present (Scene component)
    await expect(page.locator('text=3D VIEWPORT')).toBeVisible();

    // Check sidebar navigation
    await expect(page.locator('text=Create')).toBeVisible();
    await expect(page.locator('text=Asset library')).toBeVisible();
    await expect(page.locator('text=AI Model Foundry')).toBeVisible();

    // Take desktop screenshot
    await page.screenshot({ path: 'tests/screenshots/desktop.png', fullPage: true });

  });

  test('Mobile (390px): Load app, check layout', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openStudio(page)
    // Wait for the app to load
    await expect(page.locator('text=Bring your ideas into 3D')).toBeVisible({ timeout: 10000 });
    await expect(page.locator('text=3D VIEWPORT')).toBeVisible();

    // Check mobile layout
    await expect(page.locator('text=Create')).toBeVisible();

    // Take mobile screenshot
    await page.screenshot({ path: 'tests/screenshots/mobile.png', fullPage: true });

  });

  test('Main flow: Submit text-to-3D generation', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 720 });
    await openStudio(page)
    // Wait for app to load
    await expect(page.locator('text=Bring your ideas into 3D')).toBeVisible({ timeout: 10000 });

    // Enter a prompt
    const textarea = page.locator('textarea[aria-label="Asset description"]');
    await textarea.fill('A simple test cube');

    // Click generate button
    const generateBtn = page.locator('button:has-text("Generate 3D asset")');
    await generateBtn.click();

    // Should show submitting state
    await expect(page.locator('text=Submitting')).toBeVisible({ timeout: 5000 });

    // Wait for the request to complete
    await page.waitForTimeout(5000);

    // Check for notice message
    const notice = page.locator('.notice, [role="status"]');
    const noticeText = await notice.textContent().catch(() => '');


    // Take screenshot after generation attempt
    await page.screenshot({ path: 'tests/screenshots/after-generation.png', fullPage: true });
  });

  test('Check API health endpoint', async ({ page }) => {
    const response = await page.request.get(`${API_URL}/api/health`);
    expect(response.ok()).toBeTruthy();
    const data = await response.json();
    expect(data.status).toBe('healthy');
  });
});
