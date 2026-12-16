# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: tests\browser.spec.ts >> PolyGen Browser Check >> Desktop: Load app, check 3D viewport, no console errors
- Location: tests\browser.spec.ts:108:3

# Error details

```
Error: Login failed: 429 {"detail":"Try again later."}
```

# Test source

```ts
  1   | import { test, expect, request } from '@playwright/test';
  2   | import * as crypto from 'crypto';
  3   | 
  4   | const BASE_URL = 'http://127.0.0.1:5173';
  5   | const API_URL = 'http://127.0.0.1:8000';
  6   | 
  7   | // Test owner credentials (from backend enroll_test_owner.py)
  8   | const TEST_EMAIL = 'test@polygen.local';
  9   | const TEST_PASSWORD = '[REDACTED]';
  10  | const TEST_TOTP_SEED = '[REDACTED]';
  11  | 
  12  | // Simple TOTP implementation (RFC 6238)
  13  | function getTotpCode(): string {
  14  |   // Base32 decode (RFC 4648)
  15  |   const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  16  |   let str = TEST_TOTP_SEED.toUpperCase().replace(/[^A-Z2-7]/g, '');
  17  |   let bits = '';
  18  |   for (const char of str) {
  19  |     bits += alphabet.indexOf(char).toString(2).padStart(5, '0');
  20  |   }
  21  |   const bytes = [];
  22  |   for (let i = 0; i + 8 <= bits.length; i += 8) {
  23  |     bytes.push(parseInt(bits.slice(i, i + 8), 2));
  24  |   }
  25  |   const secret = Buffer.from(bytes);
  26  | 
  27  |   const step = Math.floor(Date.now() / 1000 / 30);
  28  |   const timeBuffer = Buffer.alloc(8);
  29  |   timeBuffer.writeUInt32BE(0, 0);
  30  |   timeBuffer.writeUInt32BE(step, 4);
  31  | 
  32  |   const hmac = crypto.createHmac('sha1', secret);
  33  |   hmac.update(timeBuffer);
  34  |   const hash = hmac.digest();
  35  |   const offset = hash[19] & 0xf;
  36  |   const binary = ((hash[offset] & 0x7f) << 24) |
  37  |                  ((hash[offset + 1] & 0xff) << 16) |
  38  |                  ((hash[offset + 2] & 0xff) << 8) |
  39  |                  (hash[offset + 3] & 0xff);
  40  |   const code = binary % 1000000;
  41  |   return code.toString().padStart(6, '0');
  42  | }
  43  | 
  44  | async function loginAndGetToken(): Promise<string> {
  45  |   // Get fresh TOTP code (generated in Node.js context)
  46  |   const code = getTotpCode();
  47  |   console.log('Using TOTP code:', code);
  48  | 
  49  |   // Call login API directly using Playwright's request
  50  |   const apiRequest = await request.newContext();
  51  |   const response = await apiRequest.post(`${API_URL}/api/auth/login`, {
  52  |     data: {
  53  |       email: TEST_EMAIL,
  54  |       password: TEST_PASSWORD,
  55  |       code: code
  56  |     }
  57  |   });
  58  | 
  59  |   console.log('Login response status:', response.status());
  60  | 
  61  |   if (!response.ok()) {
  62  |     const error = await response.text();
  63  |     console.log('Login error:', error);
> 64  |     throw new Error(`Login failed: ${response.status()} ${error}`);
      |           ^ Error: Login failed: 429 {"detail":"Try again later."}
  65  |   }
  66  | 
  67  |   const data = await response.json();
  68  |   console.log('Login success, user:', data.user);
  69  |   return data.access_token;
  70  | }
  71  | 
  72  | function createSessionObject(token: string) {
  73  |   return {
  74  |     access_token: token,
  75  |     expires_in: 3600,
  76  |     user: {
  77  |       id: '8fdf74cf-829e-4712-a22d-31a955ace5cf',
  78  |       email: 'test@polygen.local',
  79  |       display_name: 'Owner',
  80  |       status: 'active',
  81  |       created_at: '2026-12-12 22:56:28'
  82  |     }
  83  |   };
  84  | }
  85  | 
  86  | test.describe('PolyGen Browser Check', () => {
  87  |   test.beforeEach(async ({ page }) => {
  88  |     // Capture console errors
  89  |     page.on('console', msg => {
  90  |       if (msg.type() === 'error') {
  91  |         console.log('CONSOLE ERROR:', msg.text());
  92  |       }
  93  |     });
  94  | 
  95  |     // Capture failed requests
  96  |     page.on('requestfailed', req => {
  97  |       console.log('REQUEST FAILED:', req.url(), req.failure()?.errorText);
  98  |     });
  99  | 
  100 |     // Capture response errors (4xx, 5xx)
  101 |     page.on('response', response => {
  102 |       if (response.status() >= 400) {
  103 |         console.log('RESPONSE ERROR:', response.status(), response.url());
  104 |       }
  105 |     });
  106 |   });
  107 | 
  108 |   test('Desktop: Load app, check 3D viewport, no console errors', async ({ page, context }) => {
  109 |     await page.setViewportSize({ width: 1280, height: 720 });
  110 | 
  111 |     // Login and get token first
  112 |     const token = await loginAndGetToken();
  113 | 
  114 |     // Test /auth/me endpoint directly
  115 |     const apiRequest = await request.newContext();
  116 |     const meResponse = await apiRequest.get(`${API_URL}/api/auth/me`, {
  117 |       headers: { 'Authorization': `Bearer ${token}` }
  118 |     });
  119 |     console.log('Auth/me status:', meResponse.status());
  120 |     const meData = await meResponse.json().catch(() => ({}));
  121 |     console.log('Auth/me data:', meData);
  122 | 
  123 |     // Navigate to main app first
  124 |     await page.goto(BASE_URL, { waitUntil: 'networkidle', timeout: 30000 });
  125 | 
  126 |     // Set sessionStorage immediately after navigation
  127 |     await page.evaluate((token) => {
  128 |       console.log('Setting sessionStorage via page.evaluate');
  129 |       const session = {
  130 |         access_token: token,
  131 |         expires_in: 3600,
  132 |         user: {
  133 |           id: '8fdf74cf-829e-4712-a22d-31a955ace5cf',
  134 |           email: 'test@polygen.local',
  135 |           display_name: 'Owner',
  136 |           status: 'active',
  137 |           created_at: '2026-12-12 22:56:28'
  138 |         }
  139 |       };
  140 |       sessionStorage.setItem('polygen.owner.v2', JSON.stringify(session));
  141 |     }, token);
  142 | 
  143 |     // Reload to trigger app initialization with session
  144 |     await page.reload({ waitUntil: 'networkidle' });
  145 | 
  146 |     // Check sessionStorage
  147 |     const sessionData = await page.evaluate(() => sessionStorage.getItem('polygen.owner.v2'));
  148 |     console.log('sessionStorage after reload:', sessionData);
  149 | 
  150 |     // Debug: print page title and body text
  151 |     const title = await page.title();
  152 |     console.log('Page title:', title);
  153 |     const bodyText = await page.locator('body').textContent();
  154 |     console.log('Body text (first 500 chars):', bodyText?.slice(0, 500));
  155 | 
  156 |     // Wait for the app to load - check for main elements
  157 |     await expect(page.locator('text=Bring your ideas into 3D')).toBeVisible({ timeout: 10000 });
  158 |     await expect(page.locator('text=GENERATIVE 3D WORKSPACE')).toBeVisible();
  159 | 
  160 |     // Check 3D viewport is present (Scene component)
  161 |     await expect(page.locator('text=3D VIEWPORT')).toBeVisible();
  162 | 
  163 |     // Check sidebar navigation
  164 |     await expect(page.locator('text=Create')).toBeVisible();
```