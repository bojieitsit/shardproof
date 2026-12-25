import assert from "node:assert/strict"
import { resolve } from "node:path"
import { chromium } from "@playwright/test"

const origin = "https://shardproof.test"
const browser = await chromium.launch()
try {
  const page = await browser.newPage({ reducedMotion: "reduce" })
  page.setDefaultTimeout(5000)
  const errors = []
  const remote = []
  page.on("pageerror", error => errors.push(error.message))
  await page.route("**/*", route => {
    const url = new URL(route.request().url())
    if (url.origin === origin) {
      const file = url.pathname === "/" ? "index.html" : url.pathname.slice(1)
      return route.fulfill({ path: resolve("dist/site", file),
        contentType: file.endsWith(".mjs") ? "text/javascript" : undefined })
    }
    remote.push(url.href)
    if (url.hostname === "api.github.com") {
      return route.fulfill({ json: [{ name: "test.yml", type: "file" }] })
    }
    if (url.hostname === "raw.githubusercontent.com") {
      return route.fulfill({ body: "jobs:\n  tests:\n    steps:\n      - run: pnpm test:e2e -- --shard=1/2" })
    }
    return route.abort()
  })
  for (const width of [375, 768, 1440]) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto(origin + "/#check")
    const status = page.locator("#check-status")
    const example = page.locator("#check-example")
    await example.click()
    assert.match(await status.textContent(), /potential issue/)
    assert.equal(await page.locator(".unscheduled").count(), 6)
    await example.click()
    assert.match(await status.textContent(), /No known/)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
  }
  const input = page.getByLabel("GitHub Actions workflow YAML")
  const submit = page.getByRole("button", { name: "Check workflow" })
  await input.fill("secret-key: DO_NOT_ECHO\njobs: [")
  await submit.click()
  assert.match(await page.locator("#check-status").textContent(), /YAML/)
  assert.doesNotMatch(await page.locator("#check-status").textContent(), /DO_NOT_ECHO/)
  assert.equal(await page.locator("#check-results").isVisible(), false)
  await input.fill("jobs: {build: {steps: [{run: 'make test'}]}}")
  await submit.click()
  assert.match(await page.locator("#check-status").textContent(), /No supported/)
  await page.getByRole("button", { name: "GitHub link" }).click()
  assert.deepEqual(remote, [])
  const repository = page.getByLabel("Public GitHub repository or workflow URL")
  await repository.fill("org/sample")
  await repository.press("Enter")
  await page.getByText("pnpm may hide the shard option").waitFor()
  assert.match(await page.locator(".check-tally").textContent(), /1 shard command found · 0 splits resolved/)
  assert.deepEqual(remote, [
    "https://api.github.com/repos/org/sample/contents/.github/workflows",
    "https://raw.githubusercontent.com/org/sample/HEAD/.github/workflows/test.yml"
  ])
  await page.getByRole("button", { name: "Clear", exact: true }).click()
  assert.equal(await repository.inputValue(), "")
  assert.equal(await page.locator("#check-results").isVisible(), false)
  assert.deepEqual(errors, [])
} finally {
  await browser.close()
}
