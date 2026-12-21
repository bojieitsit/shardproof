import assert from "node:assert/strict"
import { spawnSync } from "node:child_process"
import { copyFileSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join, resolve } from "node:path"
import { pathToFileURL } from "node:url"
import { chromium } from "@playwright/test"

const browser = await chromium.launch()
const project = mkdtempSync(join(tmpdir(), "shardproof site "))
const report = join(project, "existing.json")
try {
  for (const file of ["cart.spec.js", "playwright.config.js"]) {
    copyFileSync(new URL(file, import.meta.url), join(project, file))
  }
  symlinkSync(new URL("node_modules", import.meta.url), join(project, "node_modules"), "dir")
  copyFileSync("dist/shardproof-playwright.pyz", join(project, "shardproof-playwright.pyz"))
  writeFileSync(report, "original")

  const page = await browser.newPage()
  await page.goto(pathToFileURL(resolve("dist/site/index.html")).href + "#playwright")
  const commands = page.locator("#commands")
  const fractions = page.getByLabel("Scheduled shards")
  async function checkSelection(exitCode, expected, missing) {
    const result = spawnSync("bash", ["-c", await commands.textContent()], {
      cwd: project,
      env: { ...process.env, PLAYWRIGHT_JSON_OUTPUT_FILE: report, PLAYWRIGHT_JSON_ONLY_FAILURES: "1" },
      encoding: "utf8",
      timeout: 60000
    })
    assert.equal(readFileSync(report, "utf8"), "original")
    assert.ifError(result.error)
    assert.equal(result.status, exitCode, result.stderr + result.stdout)
    assert.match(result.stdout, new RegExp(`Expected IDs +${expected}\\b`))
    assert.match(result.stdout, new RegExp(`Unselected IDs +${missing}\\b`))
  }

  await checkSelection(0, 10, 0)
  await fractions.fill("1/4 2/4")
  await checkSelection(1, 10, 5)
  await page.locator("#project").fill("chromium")
  await page.getByRole("button", { name: "Try 1/9 2/9 3/9" }).click()
  await checkSelection(1, 5, 2)
  await page.getByRole("button", { name: "Use 1/3 2/3 3/3" }).click()
  await checkSelection(0, 5, 0)
  await fractions.fill("1/2 1/2")
  assert.equal(await commands.textContent(), "")
  await fractions.fill("1/2 2/2")
  await page.locator("#project").fill("invalid'$(name)")
  assert.ok(await page.getByRole("button", { name: "Copy commands" }).isDisabled())
  await page.getByRole("button", { name: "After tests" }).click()
  assert.match(await commands.textContent(), /--reports /)
} finally {
  await browser.close()
  rmSync(project, { recursive: true, force: true })
}
