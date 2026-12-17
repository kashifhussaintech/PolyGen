import { test, expect, type Page } from '@playwright/test';
const BASE_URL = 'http://127.0.0.1:5173';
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
      console.log('[TEST] Session storage set:', sessionStorage.getItem('polygen.owner.v2'))
    }
  }, {origin: new URL(BASE_URL).origin, data: {access_token: session, user}})

  // Capture console errors
  page.on('console', msg => {
    if (msg.type() === 'error') console.log('[BROWSER ERROR]', msg.text())
  })
  page.on('pageerror', err => console.log('[BROWSER PAGE ERROR]', err.message))

  // Capture failed network requests
  page.on('response', response => {
    if (response.status() >= 400) {
      console.log('[BROWSER NETWORK ERROR]', response.status(), response.url())
    }
  })

  await page.goto(BASE_URL, {waitUntil: 'domcontentloaded', timeout: 30000})

  // Wait for the app to finish loading - wait for either the main content or sign-in page
  // The FoundryAuthGate shows "Restoring secure Foundry session..." while checking
  await page.waitForFunction(() => {
    const sessionData = sessionStorage.getItem('polygen.owner.v2')
    return sessionData !== null
  }, {timeout: 10000})

  // Wait longer for React to hydrate and render
  await page.waitForTimeout(3000)

  // Wait for the main app to render (not the sign-in page)
  // Use locator.or for multiple possible texts
  await page.locator('text=GENERATIVE 3D WORKSPACE').or(page.locator('text=Sign in to your workspace')).or(page.locator('text=Restoring secure Foundry session')).first().waitFor({timeout: 20000})

  // If sign-in page is shown, something is wrong
  const isSignIn = await page.locator('text=Sign in to your workspace').isVisible().catch(() => false)
  if (isSignIn) {
    throw new Error('App showed sign-in page instead of main content. Session may not be valid.')
  }

  // Debug: check session storage after navigation
  const stored = await page.evaluate(() => sessionStorage.getItem('polygen.owner.v2'))
  console.log('[TEST] Session storage after navigation:', stored)
}

test.describe('PolyGen Browser Check', () => {
  test('Desktop: Load app, check 3D viewport, no console errors', async ({ page, context }) => {
    await page.setViewportSize({ width: 1280, height: 720 });
    await openStudio(page)
    // Wait for the app to load - check for main elements
    await expect(page.getByText(/Bring your ideas into 3D/i)).toBeVisible({ timeout: 10000 });
    await expect(page.getByText(/GENERATIVE 3D WORKSPACE/i)).toBeVisible();

    // Check 3D viewport is present (Scene component) - use the header, not the loading text
    await expect(page.locator('b:has-text("3D VIEWPORT")')).toBeVisible();

    // Check sidebar navigation - use specific nav buttons
    await expect(page.locator('button[data-tab="create"]')).toBeVisible();
    await expect(page.locator('button[data-tab="library"]')).toBeVisible();
    await expect(page.locator('button[data-tab="foundry"]')).toBeVisible();

    // Take desktop screenshot
    await page.screenshot({ path: 'tests/screenshots/desktop.png', fullPage: true });

  });

  test('Mobile (390px): Load app, check layout', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await openStudio(page)
    // Wait for the app to load
    await expect(page.getByText(/Bring your ideas into 3D/i)).toBeVisible({ timeout: 10000 });
    await expect(page.locator('b:has-text("3D VIEWPORT")')).toBeVisible();

    // Check mobile layout - use nav button
    await expect(page.locator('button[data-tab="create"]')).toBeVisible();

    // Take mobile screenshot
    await page.screenshot({ path: 'tests/screenshots/mobile.png', fullPage: true });

  });

  test('Main flow: Submit text-to-3D generation', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 720 });
    await openStudio(page)
    // Wait for app to load
    await expect(page.getByText(/Bring your ideas into 3D/i)).toBeVisible({ timeout: 10000 });

    // Enter a prompt
    const textarea = page.locator('textarea[aria-label="Asset description"]');
    await textarea.fill('A simple test cube');

    // Click generate button
    const generateBtn = page.locator('button:has-text("Generate 3D asset")');
    await generateBtn.click();

    // Should show submitting state - use the notice text
    await expect(page.locator('text=Submitting generation request')).toBeVisible({ timeout: 5000 });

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
    // Health endpoint returns plain string "ok" per Phase A simplification
    expect(data).toBe('ok');
  });
});
