import { test, expect } from '@playwright/test';

// End-to-end checks against the web app in MOCK mode (no model weights needed).
// The reference drug example (Panobinostat on A549/tahoe) is prefilled in the form.

test.describe('CellGemma app', () => {
  test('loads with the four tabs and the mock banner', async ({ page }) => {
    await page.goto('/');
    await expect(page).toHaveTitle(/CellGemma/);
    for (const tab of ['Predict', 'Screens', 'Control profiles', 'API and help']) {
      await expect(page.getByRole('tab', { name: tab })).toBeVisible();
    }
    await expect(page.locator('#mockBanner')).toBeVisible();
    await expect(page.locator('#modelName')).toHaveText(/mock/);
  });

  test('runs the prefilled reference example and renders top genes', async ({ page }) => {
    await page.goto('/');
    await page.locator('#predictBtn').click();
    // mock answers instantly; the gene table fills with at least one row
    await expect(page.locator('#geneTable tr').first()).toBeVisible({ timeout: 20_000 });
    await expect(page.locator('#predictSummary')).not.toHaveText('');
  });

  test('shows the exact training-format prompt on preview', async ({ page }) => {
    await page.goto('/');
    await page.locator('#previewPrompt').click();
    // the preview is the unwrapped CellGemma prompt (the server applies the turn wrapper)
    await expect(page.locator('#promptPreview')).toContainText("Examine how the single-cell sample");
    await expect(page.locator('#promptPreview')).toContainText('Drug name: Panobinostat');
    await expect(page.locator('#promptPreview')).toContainText('Target:');
  });

  test('screens tab lists jobs (empty) without error', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('tab', { name: 'Screens' }).click();
    await expect(page.locator('#jobsTable')).toBeVisible();
  });
});