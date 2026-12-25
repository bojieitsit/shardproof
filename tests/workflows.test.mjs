import test from "node:test"
import assert from "node:assert/strict"
import { githubTarget, inspectGitHub, inspectYaml, problem } from "../website/workflows.mjs"

const desc = [
  "on: push",
  "jobs:",
  "  unit:",
  "    strategy:",
  "      matrix: {group: [1, 2]}",
  "    steps:",
  "      - run: >-",
  "          python -m pytest -m unit",
  "          --splits 3 --group ${{ matrix.group }}"
].join("\n")

test("GitHub repository and workflow links preserve the intended revision and omit URL extras", () => {
  for (const value of ["org/project", "github.com/org/project.git", "https://github.com/org/project/?tab=readme"]) {
    assert.deepEqual(githubTarget(value), {slug: "org/project"})
  }
  for (const base of ["https://github.com/org/project/blob/", "https://raw.githubusercontent.com/org/project/"]) {
    assert.deepEqual(githubTarget(base + "ci/main/.github/workflows/my%20tests.yaml?raw=true#L9"), {
      slug: "org/project", ref: "ci/main", filename: "my tests.yaml"
    })
  }
})

test("invalid sources never reach fetch", async t => {
  const mock = t.mock.method(globalThis, "fetch", () => { throw new Error("Unexpected request") })
  for (const value of ["", "http://github.com/org/project", "https://github.com@elsewhere.org/a/b",
    "https://example.com/o/r", "https://user@github.com/org/repo", "jobs:\n  name: private",
    "https://github.com/o/r/blob/main/build.yml", "https://github.com/o/r/blob/main/.github/workflows/a%2Fb.yml",
    "https://github.com/o/r/actions/runs/123", "https://github.com/o/r/blob/main/.github/workflows/ci.js"]) {
    await assert.rejects(inspectGitHub(value, new AbortController().signal, () => {}), /public GitHub/)
  }
  assert.equal(mock.mock.callCount(), 0)
})

test("YAML inspection recognizes pytest without evaluating or disclosing the script", () => {
  const result = inspectYaml("env: {TOKEN: hidden}\n" + desc)
  assert.deepEqual(result.findings[0].schedule, {total: 3, positions: [1, 2]})
  assert.equal(result.findings[0].step, 1)
  assert.ok(!JSON.stringify(result).includes("hidden"))
  assert.deepEqual(inspectYaml(desc.replace("[1, 2]", "[1, 2, 3]")), {detected: 1, checked: 1, findings: []})
  assert.deepEqual(inspectYaml("jobs: {build: {uses: ./job.yml}}"), {detected: 0, checked: 0, findings: []})
})

test("rejects malformed, ambiguous or oversized YAML without echoing input", () => {
  for (const yaml of ["", "jobs: []", "jobs: {a: null}", "jobs: {test: {run: no}}",
    "hidden: 1\nhidden: 2\n" + desc, "jobs: [hidden", "a: &hidden 1\nb: *hidden\n" + desc,
    "a: " + "[".repeat(55) + "]".repeat(55) + "\n" + desc,
    "# " + "x".repeat(256 * 1024) + "\n" + desc]) {
    assert.throws(() => inspectYaml(yaml), error => !problem(error).includes("hidden"))
  }
})

test("directory scan restricts downloads, reports partial failure and keeps the original order by name", async t => {
  const requests = []
  t.mock.method(globalThis, "fetch", async (url, options) => {
    requests.push(url)
    assert.equal(options.credentials, "omit")
    assert.equal(options.redirect, "error")
    assert.equal(options.referrerPolicy, "no-referrer")
    if (url.startsWith("https://api.github.com/")) {
      return Response.json(["z.yml","a.yaml","notes.md","../ignored.yml"].map(name =>
        ({type:"file", name, download_url:"https://example.com/file"})))
    }
    return url.endsWith("a.yaml") ? new Response(desc) : new Response("", {status: 404})
  })
  const {reports, omitted} = await inspectGitHub("org/test", new AbortController().signal, () => {})
  assert.equal(omitted, false)
  assert.equal(reports[0].findings.length, 1)
  assert.match(reports[1].error, /could not find/)
  assert.deepEqual(requests.sort(), [
    "https://api.github.com/repos/org/test/contents/.github/workflows",
    "https://raw.githubusercontent.com/org/test/HEAD/.github/workflows/a.yaml",
    "https://raw.githubusercontent.com/org/test/HEAD/.github/workflows/z.yml"
  ])
})

test("repository scan flags a limited result and prioritizes test files", async t => {
  const files = Array.from({length: 35}, (_, i) => ({name: i + ".yml", type: "file"}))
  files.push({name: "playwright.yaml", type: "file"})
  t.mock.method(globalThis, "fetch", async url => url.startsWith("https://api.github.com/")
    ? Response.json(files) : new Response(desc))
  const {reports, omitted} = await inspectGitHub("org/test", new AbortController().signal, () => {})
  assert.equal(omitted, true)
  assert.equal(reports.length, 24)
  assert.ok(reports.some(r => r.name === "playwright.yaml"))
})

test("direct links use one request and report oversized or rate-limited files", async t => {
  const mock = t.mock.method(globalThis, "fetch", async () => new Response("a".repeat(262145)))
  const check = () => inspectGitHub("https://github.com/o/r/blob/main/.github/workflows/ci.yml",
    new AbortController().signal, () => {})
  assert.match((await check()).reports[0].error, /256 KiB/)
  mock.mock.mockImplementation(async () => new Response(null, {status: 429}))
  assert.match((await check()).reports[0].error, /limited/)
  assert.equal(mock.mock.callCount(), 2)
})

test("the public Actions workflow page refers to the default branch", () => {
  assert.deepEqual(githubTarget("https://github.com/org/project/actions/workflows/ci.yml?query=event%3Apush"),
    {slug: "org/project", filename: "ci.yml", ref: "HEAD"})
})
