import { test, expect } from '@playwright/test';

const viewports = [
  { name: 'desktop', width: 1280, height: 720 },
  { name: '320px', width: 320, height: 568 },
  { name: '390px', width: 390, height: 844 },
];

test.describe('PolyGen UI Audit', () => {
  // Only layout checks use a local fixture. Auth and API integration run in browser.spec.
  test.beforeEach(async ({page, baseURL}, info) => {
    if (!info.title.includes('requires auth')) return
    const user = {id:'layout', email:'layout@example.invalid', display_name:'Layout'}
    await page.addInitScript(({user, origin}) => {
      if (location.origin === origin) sessionStorage.setItem('polygen.owner.v2',
        JSON.stringify({access_token:'layout-only',user}))
    }, {user,origin:new URL(baseURL!).origin})
    await page.route('**/api/**', route => {
      const path = new URL(route.request().url()).pathname
      return route.fulfill({json:path === '/api/auth/me' ? user :
        path === '/api/providers' ? {gpu_space_configured:false} : {items:[]}})
    })
  })
  for (const viewport of viewports) {
    test.describe(`Viewport: ${viewport.name} (${viewport.width}x${viewport.height})`, () => {
      test.use({ viewport: { width: viewport.width, height: viewport.height } });

      test('Sign-in page loads without horizontal scroll', async ({ page }) => {
        await page.goto('/');
        await page.waitForLoadState('networkidle');

        // Check for horizontal overflow
        const bodyWidth = await page.evaluate(() => document.body.scrollWidth);
        expect(bodyWidth).toBeLessThanOrEqual(viewport.width + 1);

        // Check key elements are visible
        await expect(page.locator('h2:has-text("Sign in")')).toBeVisible();
        await expect(page.locator('input[type="email"]')).toBeVisible();
        await expect(page.locator('input[type="password"]')).toBeVisible();
        await expect(page.locator('input[placeholder="6-digit code"]')).toBeVisible();
        await expect(page.locator('button:has-text("Sign in")')).toBeVisible();

        // Check footer links
        await expect(page.locator('footer a:has-text("Privacy Policy")')).toBeVisible();
        await expect(page.locator('footer a:has-text("Terms")')).toBeVisible();
      });

      test('Generation screen loads without horizontal scroll (requires auth)', async ({ page }) => {
        await page.goto('/#create');
        await page.waitForLoadState('networkidle');

        const bodyWidth = await page.evaluate(() => document.body.scrollWidth);
        expect(bodyWidth).toBeLessThanOrEqual(viewport.width + 1);

        // Check key elements
        await expect(page.locator('h1:has-text("Bring your ideas")')).toBeVisible();
        await expect(page.locator('textarea[aria-label="Asset description"]')).toBeVisible();
        await expect(page.locator('button:has-text("Generate 3D asset")')).toBeVisible();
        await expect(page.locator('h2:has-text("Recent generations")')).toBeVisible();
        await expect(page.locator('h2:has-text("3D VIEWPORT")')).toBeVisible();
      });

      test('Library page loads without horizontal scroll (requires auth)', async ({ page }) => {
        await page.goto('/#library');
        await page.waitForLoadState('networkidle');

        const bodyWidth = await page.evaluate(() => document.body.scrollWidth);
        expect(bodyWidth).toBeLessThanOrEqual(viewport.width + 1);

        await expect(page.locator('h1:has-text("Asset library")')).toBeVisible();
        await expect(page.locator('button:has-text("New generation")')).toBeVisible();
      });

      test('Foundry page loads without horizontal scroll (requires auth)', async ({ page }) => {
        await page.goto('/#foundry');
        await page.waitForLoadState('networkidle');

        const bodyWidth = await page.evaluate(() => document.body.scrollWidth);
        expect(bodyWidth).toBeLessThanOrEqual(viewport.width + 1);

        await expect(page.locator('h1:has-text("AI Model Foundry")')).toBeVisible();
      });
    });
  }

  test.describe('Keyboard navigation', () => {
    test.use({ viewport: { width: 1280, height: 720 } });

    test('Tab order on sign-in page', async ({ page }) => {
      await page.goto('/');
      await page.waitForLoadState('networkidle');

      // Wait for the form to be ready and focus the first input
      await page.locator('input[type="email"]').focus();
      await expect(page.locator('input[type="email"]')).toBeFocused();

      // Tab through form elements
      await page.keyboard.press('Tab'); // Password input
      await expect(page.locator('input[type="password"]')).toBeFocused();

      await page.keyboard.press('Tab'); // Code input
      await expect(page.locator('input[placeholder="6-digit code"]')).toBeFocused();

      await page.keyboard.press('Tab'); // Sign in button
      await expect(page.locator('button:has-text("Sign in")')).toBeFocused();

      await page.keyboard.press('Tab'); // Privacy link
      await expect(page.locator('footer a:has-text("Privacy Policy")')).toBeFocused();

      await page.keyboard.press('Tab'); // Terms link
      await expect(page.locator('footer a:has-text("Terms")')).toBeFocused();
    });

    test('Escape key dismisses notice (requires auth)', async ({ page }) => {
      await page.goto('/#create');
      await page.waitForLoadState('networkidle');

      const notice = page.locator('.notice');
      await expect(notice).toHaveCount(0)
      await page.getByTitle('Help', {exact:true}).click()
      await expect(notice).toBeVisible()
      await page.keyboard.press('Escape')
      await expect(notice).toHaveCount(0)
    });

    test('Focus visible on interactive elements (requires auth)', async ({ page }) => {
      await page.goto('/#create');
      await page.waitForLoadState('networkidle');

      const generateBtn = page.locator('button:has-text("Generate 3D asset")');
      await page.locator('textarea[aria-label="Asset description"]').fill('a red ceramic bowl')
      await generateBtn.focus();

      // Check focus ring is applied (via CSS)
      const focusRing = await generateBtn.evaluate(el =>
        window.getComputedStyle(el).outlineWidth
      );
      expect(focusRing).not.toBe('0px');
    });
  });

  test.describe('Reduced motion', () => {
    test.use({ viewport: { width: 1280, height: 720 }, reducedMotion: 'reduce' });

    test('Sign-in page animations disabled when reduced motion preferred', async ({ page }) => {
      await page.goto('/');
      await page.waitForLoadState('networkidle');

      // Check that foundry-auth-card animation is disabled
      // The studio-enter animation should not run with prefers-reduced-motion: reduce
      const animationDuration = await page.evaluate(() => {
        const el = document.querySelector('.foundry-auth-card');
        return el ? window.getComputedStyle(el).animationDuration : null;
      });

      // With prefers-reduced-motion: reduce, animations should be 0s or not set
      expect(animationDuration).toBeTruthy();
      expect(animationDuration).not.toBe('0.24s'); // studio-enter duration
    });
  });

  test.describe('Touch targets (mobile)', () => {
    test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

    test('Sign-in form inputs are large enough for touch', async ({ page }) => {
      await page.goto('/');
      await page.waitForLoadState('networkidle');

      const emailInput = page.locator('input[type="email"]');
      const passwordInput = page.locator('input[type="password"]');
      const codeInput = page.locator('input[placeholder="6-digit code"]');
      const signInBtn = page.locator('button:has-text("Sign in")');

      for (const el of [emailInput, passwordInput, codeInput, signInBtn]) {
        const box = await el.boundingBox();
        expect(box?.height).toBeGreaterThanOrEqual(44);
        expect(box?.width).toBeGreaterThanOrEqual(44);
      }
    });

    test('Generate button is large enough for touch (requires auth)', async ({ page }) => {
      await page.goto('/#create');
      await page.waitForLoadState('networkidle');

      const generateBtn = page.locator('button:has-text("Generate 3D asset")');
      const box = await generateBtn.boundingBox();
      expect(box?.height).toBeGreaterThanOrEqual(44);
      expect(box?.width).toBeGreaterThanOrEqual(44);
    });

    test('Scene inspector buttons are large enough for touch (requires auth + asset)', async ({ page }) => {
      await page.goto('/#create');
      await page.waitForLoadState('networkidle');

      // Wait for 3D viewer to be ready - may need to wait for canvas
      await page.waitForSelector('canvas', { state: 'visible', timeout: 15000 });
      await page.waitForSelector('.scene-inspector', { state: 'visible', timeout: 10000 });

      const inspectorBtns = page.locator('.scene-inspector button');
      const count = await inspectorBtns.count();
      expect(count).toBeGreaterThanOrEqual(3)

      for (let i = 0; i < count; i++) {
        const box = await inspectorBtns.nth(i).boundingBox();
        if (box) {
          expect(box.height).toBeGreaterThanOrEqual(44);
          expect(box.width).toBeGreaterThanOrEqual(44);
        }
      }
    });
  });

  test.describe('3D Viewer', () => {
    test.use({ viewport: { width: 1280, height: 720 } });

    test('3D viewport canvas is present (requires auth + provider)', async ({ page }) => {
      await page.goto('/#create');
      await page.waitForLoadState('networkidle');

      // Wait for canvas to be rendered
      await page.waitForSelector('canvas', { state: 'visible', timeout: 15000 });

      const canvas = page.locator('canvas').first();
      await expect(canvas).toBeVisible();

      const box = await canvas.boundingBox();
      expect(box?.width).toBeGreaterThan(100);
      expect(box?.height).toBeGreaterThan(100);
    });

    test('Scene inspector controls are present (requires auth + provider)', async ({ page }) => {
      await page.goto('/#create');
      await page.waitForLoadState('networkidle');

      await page.waitForSelector('.scene-inspector', { state: 'visible', timeout: 10000 });

      await expect(page.locator('.scene-inspector button:has-text("Solid")')).toBeVisible();
      await expect(page.locator('.scene-inspector button:has-text("Wireframe")')).toBeVisible();
      await expect(page.locator('.scene-inspector button:has-text("Reset view")')).toBeVisible();
    });
  });

  test.describe('Error and empty states', () => {
    test.use({ viewport: { width: 1280, height: 720 } });

    test('Empty state shown when no jobs (requires auth)', async ({ page }) => {
      await page.goto('/#create');
      await page.waitForLoadState('networkidle');

      // Check for empty state or jobs list
      const jobList = page.locator('.job-list, .empty-state');
      await expect(jobList.first()).toBeVisible();
    });

    test('Library empty state when no assets (requires auth)', async ({ page }) => {
      await page.goto('/#library');
      await page.waitForLoadState('networkidle');

      await expect(page.locator('text=Your library is waiting')).toBeVisible();
    });
  });

  test.describe('Contrast and readability', () => {
    test.use({ viewport: { width: 1280, height: 720 } });

    test('Text meets minimum font size (requires auth)', async ({ page }) => {
      await page.goto('/#create');
      await page.waitForLoadState('networkidle');

      // Check various text elements have reasonable font sizes
      const checks = [
        { selector: '.job-info b', minSize: 12 },
        { selector: '.job-info small', minSize: 11 },
        { selector: '.viewport-foot b', minSize: 12 },
        { selector: '.muted-label', minSize: 10 },
        { selector: '.pipeline-step b', minSize: 12 },
        { selector: '.pipeline-step small', minSize: 11 },
        { selector: '.asset-card b', minSize: 12 },
        { selector: '.asset-card small', minSize: 11 },
      ];

      for (const check of checks) {
        const fontSize = await page.evaluate((sel) => {
          const el = document.querySelector(sel);
          return el ? parseFloat(window.getComputedStyle(el).fontSize) : null;
        }, check.selector);

        if (fontSize !== null) {
          expect(fontSize).toBeGreaterThanOrEqual(check.minSize);
        }
      }
    });
  });
});