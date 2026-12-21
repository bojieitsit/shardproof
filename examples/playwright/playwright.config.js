const { defineConfig } = require('@playwright/test');

module.exports = defineConfig({
  fullyParallel: true,
  retries: 1,
  workers: 2,
  projects: [
    { name: 'chromium', use: { browserName: 'chromium' } },
    { name: 'webkit', use: { browserName: 'webkit' } },
  ],
});
