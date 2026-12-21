const { test, expect } = require('@playwright/test');

for (const customer of ['guest', 'member']) {
  test.describe(customer, () => {
    test('opens the cart', async ({ page }) => {
      await page.setContent('<button>Cart</button>');
      await expect(page.getByRole('button', { name: 'Cart' })).toBeVisible();
    });
  });
}

test('offers a refund', async ({ page }) => {
  await page.setContent('<button>Refund</button>');
  await expect(page.getByRole('button', { name: 'Refund' })).toBeEnabled();
});

test('succeeds on retry', async ({ page }, testInfo) => {
  await page.setContent('<h1>Checkout</h1>');
  expect(testInfo.retry).toBe(1);
  await expect(page.getByRole('heading')).toHaveText('Checkout');
});

test.skip('redeems a gift card', async () => {});
