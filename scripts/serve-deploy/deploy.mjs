// Update the CellGemma app's image on SciLifeLab Serve by driving the official web form
// (Serve has no public write API for Custom App updates — this is the supported path,
// ported from the Mechanome project's scripts/serve-deploy).
//
// Required env: SERVE_EMAIL, SERVE_PASSWORD, NEW_IMAGE_REF
// Optional env: SERVE_BASE_URL, SERVE_PROJECT_SLUG, SERVE_APP_SLUG, SERVE_APP_ID,
//               SERVE_HEALTH_URL, DEPLOY_TIMEOUT_MINUTES
import { chromium } from 'playwright';

const env = process.env;
const baseUrl = env.SERVE_BASE_URL ?? 'https://serve.scilifelab.se';
const projectSlug = env.SERVE_PROJECT_SLUG ?? 'cellgemma';
const appSlug = env.SERVE_APP_SLUG ?? 'customapp';
const appId = env.SERVE_APP_ID ?? '';
const healthUrl = env.SERVE_HEALTH_URL ?? 'https://cellgemma.serve.scilifelab.se/healthz';
const timeoutMinutes = Number(env.DEPLOY_TIMEOUT_MINUTES ?? '30');

function requireEnv(name, value) {
  if (!value) {
    console.error(`Missing required environment variable: ${name}`);
    process.exit(1);
  }
  return value;
}

requireEnv('SERVE_EMAIL', env.SERVE_EMAIL);
requireEnv('SERVE_PASSWORD', env.SERVE_PASSWORD);
requireEnv('SERVE_APP_ID', appId); // set from the app's settings URL after first manual deploy
requireEnv('NEW_IMAGE_REF', env.NEW_IMAGE_REF);

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext();
const page = await context.newPage();

try {
  console.log('Logging in to Serve...');
  await page.goto(`${baseUrl}/accounts/login/`, { waitUntil: 'networkidle' });
  await page.fill('input[name="username"]', env.SERVE_EMAIL);
  await page.fill('input[name="password"]', env.SERVE_PASSWORD);
  await page.click('button[type="submit"], input[type="submit"]');
  await page.waitForLoadState('networkidle');

  if (page.url().includes('/accounts/login/')) {
    const errorText = await page.locator('.errornote, [role="alert"], form p').allInnerTexts();
    throw new Error(`Serve login failed: ${errorText.join(' | ') || 'unknown error'}`);
  }

  const settingsUrl = `${baseUrl}/projects/${projectSlug}/apps/settings/${appSlug}/${appId}`;
  console.log(`Opening app settings: ${settingsUrl}`);
  await page.goto(settingsUrl, { waitUntil: 'networkidle' });

  const imageInput = page.locator('input[name="image"], #id_image').first();
  await imageInput.waitFor({ timeout: 30_000 });
  await imageInput.fill(env.NEW_IMAGE_REF);

  const updateButton = page.getByRole('button', { name: /update/i }).first();
  if (await updateButton.count()) {
    await Promise.all([
      page.waitForURL(/progress|details|settings/i, { timeout: 120_000 }),
      updateButton.click(),
    ]);
  } else {
    await Promise.all([
      page.waitForURL(/progress|details|settings/i, { timeout: 120_000 }),
      page.locator('input[type="submit"][value*="Update" i]').first().click(),
    ]);
  }

  console.log('Serve update submitted. Waiting for CellGemma health...');
} finally {
  await browser.close();
}

const deadline = Date.now() + timeoutMinutes * 60_000;
while (Date.now() < deadline) {
  try {
    // redirect: 'manual' keeps a login-wall 302 visible instead of following it to the
    // login page's 200 (a false positive observed on Mechanome in Nov 2026 when the app's
    // Serve access level was silently reset to "private").
    const response = await fetch(healthUrl, { redirect: 'manual', signal: AbortSignal.timeout(15_000) });
    const contentType = response.headers.get('content-type') || '';
    if (response.status === 200 && contentType.includes('application/json')) {
      const body = await response.json().catch(() => null);
      if (body && body.status === 'ok') {
        console.log('CellGemma is healthy.');
        process.exit(0);
      }
      console.log('Health endpoint returned non-ok JSON; keep polling.');
    } else {
      console.log(`Health not ready yet (status=${response.status} type=${contentType}); keep polling.`);
    }
  } catch {
    // Keep polling while the rollout (and the model cold start) is in progress.
  }
  await new Promise((resolve) => setTimeout(resolve, 30_000));
}

console.error(`CellGemma did not become healthy within ${timeoutMinutes} minutes.`);
process.exit(1);