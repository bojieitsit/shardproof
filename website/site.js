const select = selector => document.querySelector(selector)
const all = selector => document.querySelectorAll(selector)
const icon = id => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg")
  const use = document.createElementNS(svg.namespaceURI, "use")
  use.setAttribute("href", "#" + id)
  svg.setAttribute("aria-hidden", "true")
  svg.append(use)
  return svg
}

function drawSplit(repeated, missing, lost) {
  const top = select("#upper-label")
  const bottom = select("#lower-label")
  for (const tile of all("[data-test]")) {
    const id = tile.dataset.test
    let ref = "#block"
    if (repeated === id) {
      ref = "#pair"
      const x = Number(tile.getAttribute("x"))
      const y = Number(tile.getAttribute("y")) - 86
      const rise = Math.min(71, y - 40)
      const side = rise < 25
      top.setAttribute("transform", "translate(" + x + " " + y + ")")
      top.querySelector("path").setAttribute("d", side ? "M0 0H44" : "M0 0 V" + -rise / 2 + " L35 " + -rise + " H57")
      const label = top.querySelector("text")
      label.setAttribute("x", side ? 55 : 57)
      label.setAttribute("y", side ? 6 : -rise - 12)
      label.setAttribute("text-anchor", side ? "start" : "end")
    } else if (missing === id) ref = "#gap"
    else if (lost && Number(id) > 8) ref = "#unknown"
    tile.setAttribute("href", ref)
  }
  top.style.display = repeated ? "" : "none"
  bottom.style.display = repeated || lost ? "" : "none"
  bottom.querySelector("text").textContent = lost ? "No report" : "Missing"
  bottom.style.color = lost ? "var(--soft)" : "var(--coral)"
  select(".illustration").setAttribute("aria-label", lost
    ? "Eight results are known. The second report is unavailable."
    : repeated
      ? "Test " + repeated + " ran twice. Test " + missing + " is missing."
      : "All sixteen planned tests ran once.")
}

function setupPlayground(scenarios) {
  const first = select("#first")
  const second = select("#second")
  const change = select("#change")
  let duplicate = "04"
  let mode = "overlap"
  let savedMode = mode
  for (let i = 1; i <= 8; i++) {
    const id = String(i).padStart(2, "0")
    const tile = document.createElement("button")
    tile.type = "button"
    tile.className = "tile"
    tile.textContent = id
    tile.setAttribute("aria-label", "Repeat test " + id + " in job 2")
    tile.addEventListener("click", () => {
      const undo = mode === "overlap" && duplicate === id
      duplicate = id
      show(undo ? "clean" : "overlap")
    })
    first.append(tile)
  }

  function show(next) {
    if (mode !== "missing") savedMode = mode
    mode = next
    const summary = scenarios[mode === "overlap" ? duplicate : mode]
    const lost = summary.status === "incomplete"
    const overlap = summary.status === "mismatch"
    const repeated = Object.keys(summary.duplicates)[0]
    const missing = summary.missing[0]
    const status = summary.status
    drawSplit(repeated, missing, lost)
    select("#demo").dataset.state = status
    for (const button of all("[data-mode]")) {
      button.setAttribute("aria-pressed", String(mode === button.dataset.mode))
    }
    for (const button of first.children) {
      button.setAttribute("aria-pressed", String(button.textContent === repeated))
      button.disabled = lost
    }
    second.replaceChildren()
    if (lost) {
      const message = document.createElement("span")
      message.className = "absent"
      message.textContent = "Report unavailable"
      second.append(message)
    } else {
      for (let i = 9; i <= 16; i++) {
        const cell = document.createElement("span")
        const id = String(i).padStart(2, "0")
        cell.className = "tile"
        cell.textContent = id
        if (id === missing) {
          cell.textContent = repeated
          cell.classList.add("repeated")
        }
        second.append(cell)
      }
    }
    select("#hint").replaceChildren(icon(lost ? "reset" : "pointer"), lost
      ? "Restore the report to check all 16 tests."
      : "Pick a test in Job 1 to replace test 16.")
    select("#status").textContent = status[0].toUpperCase() + status.slice(1)
    select("#counts").textContent = summary.outcomes.passed + " passed · " + summary.unique + " unique"
    const report = select("#report")
    if (overlap) {
      const gap = document.createElement("span")
      const twice = document.createElement("span")
      gap.textContent = "Test " + missing + " missing"
      twice.textContent = "Test " + repeated + " duplicated"
      report.replaceChildren(gap, " ", twice)
    } else {
      report.textContent = lost
        ? "1 of 2 reports. Missing count unknown."
        : "Every planned test ran exactly once."
    }
    change.replaceChildren(icon(overlap || lost ? "reset" : "jobs"),
      lost ? "Restore report" : overlap ? "Fix the split" : "Break the split")
  }

  for (const button of all("[data-mode]")) {
    button.addEventListener("click", () => show(button.dataset.mode))
  }
  change.addEventListener("click", () => show(mode === "missing" ? savedMode : mode === "clean" ? "overlap" : "clean"))
  show(mode)
  select("#demo .modes").hidden = false
  select(".simulation").hidden = false
  select("#fallback").hidden = true
}

async function loadPlayground() {
  try {
    const response = await fetch("scenarios.json")
    if (!response.ok) throw new Error("Missing demo data")
    setupPlayground(await response.json())
  } catch {
    const retry = document.createElement("button")
    retry.className = "change"
    retry.textContent = "Retry demo"
    retry.addEventListener("click", () => {
      retry.disabled = true
      loadPlayground()
    })
    select("#fallback").replaceChildren("The test reports couldn’t load. ", retry)
  }
}

function shardSchedule(value) {
  const parts = value.trim().split(/\s+/)
  let total
  for (const part of parts) {
    const [index, count] = part.split("/").map(Number)
    if (!/^[1-9]\d*\/[1-9]\d*$/.test(part)) {
      return {error: "Use spaces between fractions, like 1/2 2/2."}
    }
    if (count > 10000) return {error: "Playwright checks support up to 10,000 shards."}
    if (index > count) return {error: "The shard number cannot exceed the total."}
    if (total && total !== count) return {error: "Use the same shard total for every job."}
    total = count
  }
  if (new Set(parts).size !== parts.length) return {error: "Each shard number must be unique."}
  return {parts, total}
}

function listCommands(parts, project) {
  const filter = project ? ` --project='${project}'` : ""
  const jobs = parts.map((part, i) => `  list_tests job-${i + 1} --shard=${part}`)
  return `(
  out=$(mktemp -d) || exit 2
  trap 'rm -r -- "$out"' EXIT
  unset PLAYWRIGHT_JSON_ONLY_FAILURES
  unset PLAYWRIGHT_JSON_OUTPUT_FILE
  list_tests() {
    file=$1
    shift
    PLAYWRIGHT_JSON_OUTPUT_NAME="$out/$file.json" \\
      ./node_modules/.bin/playwright test --list \\
      --reporter=json${filter} "$@" >/dev/null || exit 2
  }
  list_tests full
${jobs.join("\n")}
  python3 -IS shardproof-playwright.pyz \\
    --plan "$out/full.json" --shards ${parts.length} \\
    --lists "$out/job-*.json" --strict --summary-only
)`
}

function setupInstall() {
  const commands = select("#commands")
  const copy = select("#copy-code")
  const feedback = select("#copy-result")
  const guide = select("#guide")
  const detail = select("#install-detail")
  const download = select("#download")
  const switchExample = select("#switch-example")
  const matrix = select("#matrix")
  const fractions = select("#fractions")
  const project = select("#project")
  const sample = select("#sample-split")
  const example = "1/9 2/9 3/9"
  const release = select(".version").textContent
  const checks = {xcode: "results", pytest: "collection"}
  const reports = "  --shards 2 \\\n  --reports first.xml second.xml"
  const choices = {
    xcode: [commands.textContent, detail.textContent, "Xcode guide", guide.href, "shardproof-xcode.pyz"],
    results: [
      "python3 -IS shardproof-xcode.pyz \\\n  --plan plan.json --shards 2 \\\n  --results first.xcresult second.xcresult",
      "On a Mac with Xcode, download the checker and run it with your test list and two result bundles. Replace the sample paths with yours.",
      "Get the plan and results", guide.href + "#check-your-project", "shardproof-xcode.pyz"
    ],
    plans: [
      "shardproof-xcode --compare-plans \\\n  base.xctestplan \\\n  current.xctestplan --strict",
      "Use the Homebrew CLI to compare methods listed in selectedTests. Both plans need matching settings and no skippedTests.",
      "Test plan guide", "https://github.com/bojieitsit/shardproof/blob/main/docs/xcode.md#compare-test-plans", "shardproof-xcode.pyz"
    ],
    pytest: [
      `python -m pip install "pytest-shardproof[parallel]==${release.slice(1)}"\nshardproof demo --all --xdist`,
      "Try a clean split, a duplicate and a lost report in a Python 3.11+ virtual environment.",
      "pytest guide", "https://github.com/bojieitsit/shardproof/blob/main/docs/pytest.md#check-a-suite"
    ],
    collection: [
      "python3 -IS shardproof-junit.pyz \\\n  --pytest-collection collected.txt \\\n" + reports,
      "Find missing and duplicate tests with Python 3.9+. Download the checker, then point it at your saved pytest collection and two JUnit XML reports.",
      "Collect the full suite", "https://github.com/bojieitsit/shardproof/blob/main/docs/junit.md#check-a-pytest-collection", "shardproof-junit.pyz"
    ],
    junit: [
      "python3 -IS shardproof-junit.pyz \\\n" + reports,
      "Find duplicates with Python 3.9+. Download the checker and replace first.xml and second.xml with paths to two reports from the same run.",
      "JUnit XML guide", "https://github.com/bojieitsit/shardproof/blob/main/docs/junit.md", "shardproof-junit.pyz"
    ],
    selection: [
      "",
      "Enter your CI jobs’ --shard values. Use Playwright’s --list to check which tests they select before launching a browser.",
      "Playwright selection guide", "https://github.com/bojieitsit/shardproof/blob/main/docs/playwright.md#check-selection-before-running-tests", "shardproof-playwright.pyz"
    ],
    playwright: [
      "python3 -IS shardproof-playwright.pyz \\\n  --plan list.json \\\n  --reports first.json second.json \\\n  --shards 2",
      "Find missing and duplicate Playwright tests with Python 3.9+. Download the checker and compare the full test list with one JSON report per shard.",
      "Playwright guide", "https://github.com/bojieitsit/shardproof/blob/main/docs/playwright.md", "shardproof-playwright.pyz"
    ],
    diff: [
      "python3 -IS shardproof-diff.pyz junit \\\n  --base main.xml --current pr.xml",
      "Find missing and newly skipped tests, even with one CI job. Download the checker and compare two complete runs of the same suite with Python 3.9+.",
      "Compare two runs", "https://github.com/bojieitsit/shardproof/blob/main/docs/diff.md", "shardproof-diff.pyz"
    ],
    actions: [
      `- uses: bojieitsit/shardproof@${release}\n  with:\n    plan: plan.json\n    shards: 2\n    results: |\n      first.json\n      second.json\n    strict: true`,
      "Add this step after downloading the Xcode plan and both job reports. Keep the original test jobs required.",
      "GitHub Actions guide", "https://github.com/bojieitsit/shardproof/blob/main/docs/github-actions-xcode.md"
    ]
  }
  let timer
  function clearFeedback() {
    clearTimeout(timer)
    feedback.textContent = ""
    copy.replaceChildren(icon("copy"))
  }
  let environment = "xcode"
  let ownFiles = false
  let stage = "selection"
  function updateSelection() {
    clearFeedback()
    const {parts, total, error} = shardSchedule(fractions.value)
    const name = project.value.trim()
    const invalid = /[^a-zA-Z0-9._ -]/.test(name)
    fractions.setAttribute("aria-invalid", String(Boolean(error)))
    project.setAttribute("aria-invalid", String(invalid))
    select("#project-error").textContent = invalid ? "Use letters A–Z, digits, spaces, dots, underscores or hyphens." : ""
    const status = select("#schedule")
    status.textContent = error || `${parts.length} of ${total} ${total === 1 ? "shard" : "shards"} scheduled.`
    status.classList.toggle("warning", Boolean(error) || parts.length < total)
    sample.textContent = fractions.value.trim() === example ? "Use 1/3 2/3 3/3" : "Try " + example
    copy.disabled = Boolean(error) || invalid
    commands.textContent = copy.disabled ? "" : listCommands(parts, name)
  }
  function show(env, useFiles) {
    environment = env
    ownFiles = useFiles
    clearFeedback()
    const isPlaywright = env === "playwright"
    const choice = isPlaywright ? stage : (ownFiles && checks[env]) || env
    const [code, text, label, url, archive] = choices[choice]
    for (const item of all("[data-env]")) item.setAttribute("aria-pressed", String(item.dataset.env === env))
    select("#timing").hidden = !isPlaywright
    for (const item of all("[data-stage]")) item.setAttribute("aria-pressed", String(item.dataset.stage === stage))
    matrix.hidden = choice !== "selection"
    copy.disabled = false
    commands.textContent = code
    if (!matrix.hidden) updateSelection()
    commands.parentElement.scrollLeft = 0
    detail.textContent = text
    guide.replaceChildren(label, icon("external"))
    guide.href = url
    download.hidden = !archive
    if (archive) {
      download.href = `https://github.com/bojieitsit/shardproof/releases/download/${release}/${archive}`
      download.textContent = "Download " + archive
    }
    switchExample.hidden = !checks[env]
    switchExample.textContent = ownFiles ? "Try a sample" : "Check your own reports"
    for (const note of all(".cli-note")) note.hidden = note.id !== choice + "-cli"
    select("#start-title").textContent = isPlaywright ? "Check Playwright" : env === "actions" ? "Check your CI" : "Run it locally"
  }
  matrix.addEventListener("input", updateSelection)
  sample.addEventListener("click", () => {
    fractions.value = fractions.value.trim() === example ? "1/3 2/3 3/3" : example
    updateSelection()
  })
  for (const option of all("[data-stage]")) {
    option.addEventListener("click", () => {
      stage = option.dataset.stage
      show("playwright", ownFiles)
    })
  }
  for (const option of all("[data-env]")) {
    option.addEventListener("click", () => {
      show(option.dataset.env, ownFiles)
      if (environment === "playwright") {
        history.replaceState(null, "", "#playwright")
        if (select("#timing").getBoundingClientRect().top < 0) select("#install").scrollIntoView()
      } else if (location.hash === "#playwright") history.replaceState(null, "", "#install")
    })
  }
  for (const link of all("[data-check]")) {
    link.addEventListener("click", () => {
      stage = "selection"
      show(link.dataset.check, true)
    })
  }
  switchExample.addEventListener("click", () => show(environment, !ownFiles))
  window.addEventListener("hashchange", () => {
    if (location.hash === "#playwright") {
      stage = "selection"
      show("playwright", true)
    }
  })
  show(location.hash === "#playwright" ? "playwright" : environment, ownFiles)
  copy.addEventListener("click", async () => {
    clearFeedback()
    const code = commands.textContent
    try {
      await navigator.clipboard.writeText(code)
      if (code !== commands.textContent) return
      copy.replaceChildren(icon("checkmark"))
      feedback.textContent = "Copied"
    } catch {
      if (code !== commands.textContent) return
      const range = document.createRange()
      range.selectNodeContents(commands)
      const selection = window.getSelection()
      selection.removeAllRanges()
      selection.addRange(range)
      feedback.textContent = "Copy the selected text"
    }
    timer = setTimeout(clearFeedback, 2600)
  })
  select(".options").hidden = false
  select(".next-step").hidden = false
  copy.hidden = false
}
setupInstall()
loadPlayground()
