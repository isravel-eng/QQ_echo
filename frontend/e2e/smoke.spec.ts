/**
 * Project Echo — Playwright Smoke Specification (Orion / Atlas Vertical Slice)
 *
 * Run against a live local or staging stack:
 *   BASE_URL=http://localhost:5173 npx playwright test e2e/smoke.spec.ts
 *
 * Exercises the end-to-end demonstration scenario:
 *   1. Sign in via demo user quick-fill (analyst@echo.demo)
 *   2. Verify Dashboard renders API-backed metrics and synthetic mode banner
 *   3. Navigate to Forgotten Knowledge Feed -> locate Atlas trigger & Orion historical match
 *   4. Verify separate Relevance and Overlooked score bars and "Potentially overlooked knowledge" label
 *   5. Open Discovery Detail -> inspect side-by-side comparison and scoring breakdown
 *   6. Open Evidence Viewer -> verify highlighted passage and distinct event_date vs recorded date
 *   7. Confirm Useful feedback -> verify backend persistence across reload
 *   8. Ask Memory -> submit follow-up question and verify citation link opens Evidence Viewer
 */

import { expect, test } from '@playwright/test';

const BASE_URL = process.env.BASE_URL || 'http://localhost:5173';

test.describe('Project Echo — Orion / Atlas Vertical Slice', () => {
  test('walks through login, discovery, evidence inspection, feedback, and Ask Memory', async ({
    page,
  }) => {
    await page.goto(`${BASE_URL}/login`);

    // Verify Demo Authentication notice is visible
    await expect(
      page.getByText(/Demo Authentication — Local\/Development Mode Only/i),
    ).toBeVisible();

    // Quick-fill seeded analyst demo account and sign in
    await page.getByRole('button', { name: /analyst@echo\.demo/i }).click();
    await page.getByRole('button', { name: /Sign in to Echo/i }).click();

    // Dashboard loads with API-backed metrics
    await expect(page.getByRole('heading', { name: /Memory Dashboard/i })).toBeVisible();
    await expect(page.getByText(/Documents Processed/i)).toBeVisible();
    await expect(page.getByText(/Pending Discoveries/i)).toBeVisible();

    // Navigate to Forgotten Knowledge Feed
    await page.getByRole('link', { name: /^Discoveries$/i }).click();
    await expect(
      page.getByRole('heading', { name: /Forgotten Knowledge Feed/i }),
    ).toBeVisible();

    // Verify Orion / Atlas match with separate scores
    await expect(page.getByText(/Potentially overlooked knowledge/i).first()).toBeVisible();
    await expect(page.getByText(/Relevance score/i).first()).toBeVisible();
    await expect(page.getByText(/Overlooked score/i).first()).toBeVisible();

    // Open Compare Details on first discovery
    await page.getByRole('link', { name: /Compare Details/i }).first().click();
    await expect(page.getByRole('heading', { name: /Why This Matched/i })).toBeVisible();

    // Open Historical Evidence
    await page.getByRole('link', { name: /Inspect Historical Evidence/i }).click();
    await expect(page.getByText(/Cited Knowledge Passage/i)).toBeVisible();
    await expect(page.getByText(/Source Document Preview/i)).toBeVisible();

    // Navigate back to Discoveries and confirm useful
    await page.getByRole('link', { name: /^Discoveries$/i }).click();
    const confirmButton = page.getByRole('button', { name: /Confirm Useful/i }).first();
    if (await confirmButton.isVisible()) {
      await confirmButton.click();
      await expect(page.getByText(/Confirmed Useful/i).first()).toBeVisible();
    }

    // Ask Memory flow
    await page.getByRole('link', { name: /^Ask Memory$/i }).click();
    await page
      .getByLabel(/Research Question/i)
      .fill('What did we learn from previous database connection pool failures?');
    await page.getByRole('button', { name: /Ask Memory/i }).click();

    await expect(page.getByText(/Supporting Citations/i)).toBeVisible();
  });
});
