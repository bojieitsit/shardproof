function* commands(run) {
  const script = run.replace(/\\\r?\n/g, "").replace(/\$\{\{([^{}\r\n]*)\}\}/g,
    (_, key) => /^[\w.-]+$/.test(key.trim()) ? "${{" + key.trim() + "}}" : "$dynamic")
  let token = ""
  let quote = ""
  let words = []
  for (let i = 0; i <= script.length; i++) {
    const char = script[i] ?? "\n"
    if (char === "\\" && quote !== "'" && i + 1 < script.length) {
      token += script[++i]
    } else if (quote) {
      if (char === quote) quote = ""
      else token += char
    } else if (char === "'" || char === '"') {
      quote = char
    } else if (char === "<" && script[i + 1] === "<") {
      return
    } else if (!token && char === "#") {
      const end = script.indexOf("\n", i)
      i = (end === -1 ? script.length : end) - 1
    } else if (/[\s;|&]/.test(char)) {
      if (token) words.push(token)
      token = ""
      if (words.length && "\n;|&".includes(char)) {
        yield words
        words = []
      }
    } else {
      token += char
    }
  }
}

function option(words, flag) {
  let value
  for (let i = 0; i < words.length; i++) {
    if (words[i] === flag || words[i].startsWith(flag + "=")) {
      if (value !== undefined) return ""
      value = words[i] === flag ? words[i + 1] ?? "" : words[i].slice(flag.length + 1)
    }
  }
  return value
}

function selection(words) {
  const start = words.findIndex(word => !/^[a-zA-Z_]\w*=/.test(word))
  const args = words.slice(start)
  const [runner, subcommand, target] = args
  const pytest = runner === "pytest" ||
    (/^python(?:3(?:\.\d+)?)?$/.test(runner) && subcommand === "-m" && target === "pytest") ||
    (["poetry", "uv", "pipenv"].includes(runner) && subcommand === "run" && target === "pytest")
  if (pytest) {
    const total = option(args, "--splits")
    if (total !== undefined) return {kind: "group", index: option(args, "--group"), total}
    return
  }
  const shard = option(args, "--shard")
  if (shard === undefined) return
  const script = subcommand === "run" ? target : subcommand
  const npmExec = runner === "npm" && subcommand === "exec" && target === "--" && args[3] === "playwright"
  const direct = /(?:^|\/)playwright$/.test(runner) ||
    npmExec ||
    (["npx", "pnpm", "yarn", "bunx", "npm"].includes(runner) &&
      (subcommand === "playwright" || (subcommand === "exec" && target === "playwright")))
  const wrapper = ["pnpm", "npm", "yarn"].includes(runner) &&
    /(?:^|[:_-])(?:e2e|playwright|pw|test)(?:$|[:_-])/i.test(script)
  if (!direct && !wrapper) return
  const separator = args.indexOf("--", npmExec ? 3 : 0)
  const forwarded = separator >= 0 && separator < args.findIndex(arg => /^--shard(?:=|$)/.test(arg))
  const [index, total, extra] = shard.split("/")
  return {
    kind: "shard", index: extra === undefined ? index : "", total,
    project: dimension(option(args, "--project")),
    separator: !forwarded ? (runner === "npm" && wrapper ? "npm" : null) :
      direct ? "direct" : runner === "pnpm" ? "script" : null
  }
}

function dimension(expression) {
  return /^\$\{\{matrix\.([\w-]+)\}\}$/.exec(expression)?.[1]
}

function matrixReference(value, step) {
  const variable = /^\$(?:([a-zA-Z_]\w*)|\{([a-zA-Z_]\w*)\})$/.exec(value)
  if (!variable || !step.env || /['\\;&|\n]/.test(step.run.trim()) || step.shell) return value
  const name = variable[1] || variable[2]
  const expression = Object.hasOwn(step.env, name) && step.env[name]
  if (typeof expression !== "string" || expression.length > 128) return value
  const match = /^\$\{\{\s*(matrix\.[\w-]+|strategy\.job-total)\s*\}\}$/.exec(expression)
  return match ? "${{" + match[1] + "}}" : value
}

function numeric(value) {
  return (typeof value === "string" || typeof value === "number") &&
    /^(0|[1-9]\d{0,4})$/.test(value) && Number(value) <= 10000
}

function matrixShape(matrix = {}) {
  if (!matrix || typeof matrix !== "object" || Array.isArray(matrix)) return
  let size = 1
  for (const [key, values] of Object.entries(matrix)) {
    if (key === "include" || key === "exclude" || !Array.isArray(values) || !values.length) return
    size *= values.length
    if (size > 256 || values.some(value =>
      typeof value === "object" || (typeof value === "string" && value.includes("${{")))) return
  }
  return {matrix, size}
}

function resolve({index, total}, {matrix, size}) {
  const axis = dimension(index)
  const indexes = index === "${{strategy.job-index}}"
    ? Array.from({length: size}, (_, position) => position)
    : axis && Object.hasOwn(matrix, axis) ? matrix[axis] : [index]
  const countAxis = dimension(total)
  if (countAxis) {
    if (!Object.hasOwn(matrix, countAxis) || matrix[countAxis].length !== 1) return
    total = matrix[countAxis][0]
  }
  const jobTotal = total === "${{strategy.job-total}}"
  if (jobTotal) total = size
  const scheduled = []
  const totals = new Set()
  for (const value of indexes) {
    if (typeof value !== "number" && (typeof value !== "string" || value.length > 11)) return
    const [position, denominator, extra] = String(value).split("/")
    const count = total ?? denominator
    if (extra !== undefined || (total !== undefined && denominator !== undefined)) return
    if (!numeric(position) || !numeric(count)) return
    scheduled.push(Number(position))
    totals.add(Number(count))
  }
  return {scheduled, totals, jobTotal, fixed: numeric(index)}
}

function inspect(spec, shape, report) {
  const {kind, separator} = spec
  if (separator === "npm") {
    report("warning", "npm may consume the shard option",
      "npm can parse --shard itself when the script arguments have no separator.",
      "For npm run, add a standalone -- before the script options. Check the selection with --list.")
  } else if (separator === "script") {
    report("warning", "pnpm may hide the shard option",
      "If this script runs Playwright directly, pnpm forwards the extra -- and Playwright can ignore --shard.",
      "Remove the standalone -- before --shard for a direct script. Compare the selections with --list.")
  } else if (separator === "direct") {
    report("warning", "The shard option follows --",
      "Playwright can stop parsing options before it reaches --shard.",
      "Move --shard ahead of the standalone -- and compare the selections with --list.")
  }
  const plan = shape && resolve(spec, shape)
  if (!plan) {
    report("unknown", "Cannot resolve the split",
      "The command or matrix needs more context. Expressions, conditional rows and include or exclude rules can change the schedule.",
      "Compare the full test list with one list or report per scheduled job.")
    return false
  }
  const {scheduled, totals, jobTotal, fixed} = plan
  if (totals.size !== 1) {
    report("warning", "Mixed shard totals",
      "The selected fractions have different denominators.",
      "Use the same total for every shard of a test suite.")
    return true
  }
  const [count] = totals
  const unit = kind === "group" ? "pytest group" : "Playwright shard"
  if (count === 0 || scheduled.some(value => value === 0 || value > count)) {
    report("warning", "Invalid " + unit + " range",
      "The schedule uses zero or a position beyond the declared total.",
      "Use a positive total and number each " + kind + " from 1 through that total.")
    return true
  }
  if (fixed && count > 1) {
    report("unknown", "Only one " + kind + " is visible here",
      "A fixed position may be part of a split across other steps or jobs.",
      "Check that the remaining positions are scheduled exactly once for the same suite.")
    return false
  }
  const unique = new Set(scheduled)
  if (unique.size < scheduled.length) {
    report("warning", "Repeated " + unit + " number",
      "At least two entries in the same matrix axis select the same position.",
      "List each " + kind + " number once per suite and check for gaps.")
  }
  if (unique.size < count) {
    const schedule = count <= 24 ? {total: count, positions: [...unique].sort((a, b) => a - b)} : undefined
    if (jobTotal && count > scheduled.length) {
      const byProject = spec.project && shape.matrix[spec.project]?.length > 1 &&
        spec.project !== dimension(spec.index) && shape.matrix[spec.project].length * scheduled.length === count
      const scope = byProject ? "Each project" : "Each combination of the other axes"
      report("warning", "The " + kind + " total counts other matrix axes",
        `strategy.job-total counts all ${count} jobs. ${scope} gets only ${unique.size} of ${count} ${kind}s.`,
        `If each combination runs its own suite, use ${scheduled.length} as the total and number its ${kind}s from 1 to ${scheduled.length}.`, schedule)
    } else {
      let missing = 1
      while (unique.has(missing)) missing++
      report("warning", "Missing " + unit,
        `The matrix covers ${unique.size} of ${count} positions. The first missing ${kind} is ${missing}.`,
        `If this matrix owns the full suite, schedule every ${kind} from 1 through ${count} once.`, schedule)
    }
  }
  return true
}

export function analyzeWorkflow(workflow) {
  const findings = []
  let checked = 0
  let detected = 0
  for (const [job, config] of Object.entries(workflow?.jobs ?? {})) {
    if (!Array.isArray(config?.steps) || config.if === false) continue
    const shape = matrixShape(config.strategy?.matrix)
    for (const [i, step] of config.steps.entries()) {
      if (typeof step?.run !== "string" || step.if === false) continue
      const conditional = step.if !== undefined && step.if !== true
      for (const words of commands(step.run)) {
        const spec = selection(words)
        if (!spec) continue
        spec.index = matrixReference(spec.index, step)
        spec.total = matrixReference(spec.total, step)
        const report = (severity, title, detail, fix, schedule) => {
          const item = {severity, job, step: i + 1, title, detail, fix}
          if (schedule) item.schedule = schedule
          findings.push(item)
        }
        detected++
        if (inspect(spec, conditional ? undefined : shape, report)) checked++
        if (findings.length > 64) {
          findings.length = 64
          report("unknown", "More commands remain", "This workflow reached the limit of 64 findings.",
            "Check smaller groups of jobs separately.")
          return {detected, checked, findings}
        }
      }
    }
  }
  return {detected, checked, findings}
}
