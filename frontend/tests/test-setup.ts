import { FullConfig } from '@playwright/test';

// This global setup assumes the backend is already running with a test database
// and the POLYGEN_BROWSER_SESSION env var is set externally.
// We just verify the token is available.

async function globalSetup(config: FullConfig) {
  const token = process.env.POLYGEN_BROWSER_SESSION;
  if (!token) {
    console.error('POLYGEN_BROWSER_SESSION not set. Run the test setup script first.');
    process.exit(1);
  }
  console.log('Test setup verified. Token:', token.substring(0, 10) + '...');
}

export default globalSetup;