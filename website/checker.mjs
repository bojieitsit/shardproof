import { inspectGitHub, inspectYaml, problem } from "./workflows.mjs"

const $ = id => document.getElementById(id)
const form = $("checker-form")
const submit = $("check-run")
const repository = $("repository")
const yaml = $("workflow")
const status = $("check-status")
const results = $("check-results")
const example = $("check-example")
const clear = $("check-clear")
const help = $("check-help")
const repoHelp = help.textContent
let active = repository
let request

const sample = [
  "jobs:",
  "  e2e:",
  "    runs-on: ubuntu-latest",
  "    strategy:",
  "      matrix:",
  "        browser: [chromium, firefox, webkit]",
  "        shard: [1, 2, 3]",
  "    steps:",
  "      - run: >-",
  "          npx playwright test --project=${{ matrix.browser }}",
  "          --shard=${{ matrix.shard }}/${{ strategy.job-total }}"
].join("\n")
const repaired = sample.replace("${{ strategy.job-total }}", "3")

function element(type, text, className) {
  const node = document.createElement(type)
  node.textContent = text
  if (className) node.className = className
  return node
}

function link(label, href) {
  const node = element("a", label)
  node.href = href
  return node
}

function count(n, label) {
  return n + " " + label + (n === 1 ? "" : "s")
}

function summary(detected, checked) {
  const found = count(detected, "shard command") + " found"
  return detected ? found + " · " + count(checked, "split") + " resolved" : found
}

function reset() {
  request?.abort()
  request = null
  submit.disabled = false
  results.replaceChildren()
  results.hidden = true
  status.textContent = ""
  status.removeAttribute("data-kind")
  active.removeAttribute("aria-invalid")
  clear.hidden = !active.value
  example.hidden = Boolean(yaml.value && ![sample, repaired].includes(yaml.value))
  example.textContent = active === yaml && yaml.value === sample ? "Fix the example" : "Try a broken matrix"
}

function mode(input) {
  active = input
  const paste = active === yaml
  yaml.rows = [sample, repaired].includes(yaml.value) ? 11 : 9
  $("repo-mode").setAttribute("aria-pressed", String(!paste))
  $("yaml-mode").setAttribute("aria-pressed", String(paste))
  $("repo-input").hidden = paste
  $("yaml-input").hidden = !paste
  help.textContent = paste ? "Checked in this tab. Pasted YAML stays on your device. Remove secrets first." : repoHelp
  reset()
}

function showFinding(report, finding) {
  const item = element("article", "", "check-finding")
  item.dataset.kind = finding.severity
  const source = element("div", "", "check-source")
  if (report.url) source.append(link(report.name, report.url), " / ")
  source.append(finding.job, finding.step ? " / step " + finding.step : "")
  item.append(source, element("h3", finding.title), element("p", finding.detail))
  if (finding.schedule) {
    const {total, positions} = finding.schedule
    const grid = element("div", "", "check-grid")
    const missing = []
    for (let n = 1; n <= total; n++) {
      const present = positions.includes(n)
      if (!present) missing.push(n)
      grid.append(element("span", n, present ? "scheduled" : "unscheduled"))
    }
    grid.setAttribute("aria-hidden", "true")
    item.append(grid, element("div", "Missing positions: " + missing.join(", "), "check-gap"))
  }
  if (finding.fix) item.append(element("p", finding.fix, "check-fix"))
  results.append(item)
}

function render({slug, reports, omitted}) {
  const warnings = reports.flatMap(report => (report.findings || []).filter(f => f.severity === "warning"))
  const unresolved = reports.some(r => r.error || r.findings?.some(f => f.severity === "unknown"))
  const checked = reports.reduce((sum, r) => sum + (r.checked || 0), 0)
  const detected = reports.reduce((sum, r) => sum + (r.detected || 0), 0)
  const failed = reports.filter(r => r.error)
  if (warnings.length) {
    status.dataset.kind = "warning"
    status.textContent = count(warnings.length, "potential issue") + " to review"
  } else if (unresolved || omitted) {
    status.dataset.kind = "unknown"
    status.textContent = "The check is incomplete"
  } else if (checked) {
    status.dataset.kind = "ok"
    status.textContent = "No known sharding mistakes found"
  } else {
    status.textContent = "No supported shard commands found"
  }
  const lines = []
  if (slug) lines.push(slug, count(reports.length - failed.length, "workflow") + " read")
  lines.push(summary(detected, checked))
  results.append(element("p", lines.join(" · "), "check-tally"))
  if (omitted) results.append(element("p", "Only the first 24 workflows were requested, prioritizing test jobs. Check other files by direct link."))
  const findings = reports.flatMap(report => (report.findings || []).map(finding => ({report, finding})))
  findings.sort((a, b) => Number(a.finding.severity === "unknown") - Number(b.finding.severity === "unknown"))
  for (const {report, finding} of findings.slice(0, 25)) showFinding(report, finding)
  if (findings.length > 25) results.append(element("p", "Showing the first 25 findings. Check individual workflows for more detail."))
  for (const report of failed) {
    const row = element("p", "", "check-failure")
    row.append(link(report.name, report.url), " — ", report.error)
    results.append(row)
  }
  if (slug && failed.length < reports.length) {
    const details = element("details", "", "check-files")
    details.append(element("summary", "Workflows inspected"))
    for (const report of reports.filter(r => !r.error)) {
      const row = element("p")
      row.append(link(report.name, report.url), " — ", summary(report.detected, report.checked))
      details.append(row)
    }
    results.append(details)
  }
  if (!checked && !unresolved && !warnings.length) {
    results.append(element("p", "Look for a workflow with Playwright --shard or pytest --splits and --group in a run step. This check cannot follow scripts or reusable workflows."))
  }
  const next = element("p", "This checks configuration only. Verify which tests actually ran with ", "check-next")
  next.append(link("Playwright reports", "https://github.com/bojieitsit/shardproof/blob/main/docs/playwright.md#check-your-suite"),
    " or ", link("pytest results", "https://github.com/bojieitsit/shardproof/blob/main/docs/pytest.md#check-a-suite"), ". ",
    link("Share feedback", "https://github.com/bojieitsit/shardproof/issues/new?template=feedback.yml"))
  results.append(next)
  results.hidden = false
}

async function check() {
  reset()
  const controller = new AbortController()
  request = controller
  submit.disabled = true
  const update = message => {
    if (request === controller) status.textContent = message
  }
  const timer = setTimeout(() => controller.abort(), 30000)
  try {
    let result
    if (active === yaml) {
      result = {reports: [inspectYaml(yaml.value)]}
    } else {
      update("Reading public workflows from GitHub…")
      result = await inspectGitHub(repository.value, controller.signal,
        (n, total) => update("Reading workflow " + n + " of " + total + "…"))
    }
    if (request === controller && !controller.signal.aborted) render(result)
  } catch (error) {
    if (request === controller) {
      status.dataset.kind = "warning"
      update(problem(error))
      active.setAttribute("aria-invalid", "true")
    }
  } finally {
    clearTimeout(timer)
    if (request === controller) {
      if (controller.signal.aborted) update("GitHub took too long to respond. Paste the workflow YAML instead.")
      request = null
      submit.disabled = false
      if (status.getBoundingClientRect().bottom > window.innerHeight - 110 ||
          (!results.hidden && results.getBoundingClientRect().bottom > window.innerHeight)) {
        status.scrollIntoView({block: "start"})
      }
    }
  }
}

form.addEventListener("submit", event => {
  event.preventDefault()
  check()
})
$("repo-mode").addEventListener("click", () => mode(repository))
$("yaml-mode").addEventListener("click", () => mode(yaml))
for (const input of [repository, yaml]) input.addEventListener("input", reset)
example.addEventListener("click", () => {
  const fix = active === yaml && yaml.value === sample
  yaml.value = fix ? repaired : sample
  mode(yaml)
  check()
})
clear.addEventListener("click", () => {
  active.value = ""
  reset()
  active.focus()
})
reset()
