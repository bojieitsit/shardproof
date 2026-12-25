import assert from "node:assert/strict"
import test from "node:test"
import {analyzeWorkflow} from "../website/shard-rules.mjs"

const fraction = "${{ matrix.shard }}/3"
const command = "npx playwright test --shard=" + fraction

function check(run, matrix, step = {}) {
  const tests = {strategy: {matrix}, steps: [{uses: "actions/checkout@v6"}, {run, ...step}]}
  return analyzeWorkflow({jobs: {tests}})
}

const clean = {detected: 1, checked: 1, findings: []}

test("FarmersMarketplace counts every browser in the denominator", () => {
  const matrix = {browser: ["chromium", "firefox", "webkit"], shard: [1, 2, 3]}
  const run = "npx playwright test --project=${{ matrix.browser }} --shard=${{ matrix.shard }}/${{ strategy.job-total }}"
  const {checked, findings} = check(run, matrix)
  assert.equal(checked, 1)
  assert.equal(findings.length, 1)
  assert.equal(findings[0].severity, "warning")
  assert.equal(findings[0].step, 2)
  assert.equal(findings[0].job, "tests")
  assert.match(findings[0].detail, /Each project gets only 3 of 9/)
  assert.deepEqual(findings[0].schedule, {total: 9, positions: [1, 2, 3]})
  assert.match(findings[0].fix, /3/)
  assert.deepEqual(check(run.replace("${{ strategy.job-total }}", "3"), matrix), clean)
  assert.deepEqual(check(run.replace("--project=${{ matrix.browser }} ", ""), {shard: matrix.shard}), clean)
})

test("Portifolio and RabbitAITest use a pnpm separator before the shard option", () => {
  for (const [run, matrix] of [
    ["pnpm test:e2e -- --shard=${{ matrix.shardIndex }}/${{ matrix.shardTotal }}", {shardIndex: [1, 2, 3], shardTotal: [3]}],
    ["pnpm test:e2e -- --shard=${{ matrix.shard }}/3", {shard: [1, 2, 3]}],
  ]) {
    const {checked, findings} = check(run, matrix)
    assert.equal(checked, 1)
    assert.equal(findings.length, 1)
    assert.equal(findings[0].severity, "warning")
    assert.match(findings[0].detail, /[Ii]f .*Playwright/)
    assert.match(findings[0].fix, /--/)
    assert.deepEqual(check(run.replace(" -- ", " "), matrix), clean)
    assert.equal(check(run.replace("pnpm", "npm run"), matrix).findings.length, 0)
  }
})

test("DESC reports the missing pytest group per version", () => {
  const matrix = {"jax-version": ["0.6.2", "0.7.0", "0.8.1"], group: [1, 2]}
  const run = "pwd\npython -m pytest -v -m unit \\\n --splits 3 \\\n --group ${{ matrix.group }} \\\n --splitting-algorithm least_duration"
  const {checked, findings} = check(run, matrix)
  assert.equal(checked, 1)
  assert.equal(findings.length, 1)
  assert.match(findings[0].detail, /group.*3/i)
  assert.deepEqual(findings[0].schedule, {total: 3, positions: [1, 2]})
  assert.deepEqual(check(run, {...matrix, group: [1, 2, 3]}), clean)
  assert.deepEqual(check('uv run pytest --group="${{matrix.group}}" --splits=2', matrix), clean)
})

test("checks one-based numbers, missing positions, duplicates and mixed totals", () => {
  for (const [shard, pattern] of [
    [[1, 3], /missing|absent/i], [[1, 2, 2], /duplica|repeat/i],
    [[0, 1, 2], /range|start|invalid/i], [[1, 2, 3, 4], /range|between|invalid/i]
  ]) {
    const result = check(command, {shard})
    assert.equal(result.findings[0].severity, "warning")
    assert.match(result.findings[0].title, pattern)
  }
  assert.deepEqual(check(command, {shard: ["3", "2", "1"]}), clean)
  const fractions = 'pnpm exec playwright test --shard "${{ matrix.slice }}"'
  assert.deepEqual(check(fractions, {slice: ["1/2", "2/2"]}), clean)
  assert.equal(check(fractions, {slice: ["1/2", "2/3"]}).findings[0].severity, "warning")
})

test("unsupported cases stay inconclusive and keep inputs private", () => {
  const marker = "sensitive-private-value"
  for (const result of [
    check(command, {shard: [1, 2], exclude: [{shard: 2}]}),
    check(command, {include: [{shard: 1}]}),
    check(command, "${{ fromJSON(needs.build.outputs.matrix) }}"),
    check(command, {shard: ["${{ inputs.shard }}"]}),
    check(command, {shard: [1, 2, 3]}, {if: "matrix.shard != 1"}),
    check(command, {shard: [marker]}),
    check("npx playwright test --shard=$SHARD/3 --token=" + marker, {}),
    check("npx playwright test --shard=1/3"),
    check("pytest --splits 3 --group ${{ matrix.missing }}", {group: [1, 2, 3]}),
  ]) {
    assert.equal(result.checked, 0)
    assert.equal(result.findings[0].severity, "unknown")
    assert.ok(!JSON.stringify(result).includes(marker))
  }
})

test("comments, non-test commands and unsupported runners do not produce warnings", () => {
  const run = [
    "# " + command, "echo '" + command + "'", "pytest -q # --splits 3 --group 1",
    "pnpm vitest --shard=1/2", "bash custom.sh --shard=1/2", "npx playwright test --grep='--shard=1/2'"
  ].join("\n")
  assert.deepEqual(check(run, {shard: [1]}), {detected: 0, checked: 0, findings: []})
  assert.deepEqual(analyzeWorkflow({jobs: {example: {uses: "org/repo"}}}), {detected: 0, checked: 0, findings: []})
})

test("literal positions and the zero-based job index respect one-based bounds", () => {
  const cmd = "playwright test --shard="
  for (const arg of ["0/3", "3/2", "0/0", "${{ strategy.job-index }}/${{ strategy.job-total }}"]) {
    assert.equal(check(cmd + arg).findings[0].severity, "warning")
  }
  assert.deepEqual(check(cmd + "1/1"), clean)
  assert.equal(check(cmd + "1/2").findings[0].severity, "unknown")
})

test("steps are independent and only job IDs and numeric positions enter the report", () => {
  const secret = "PRIVATE_CI_VALUE"
  const job = {
    name: secret,
    strategy: {matrix: {shard: [1, 2, 3]}},
    steps: [
      {run: command, if: false},
      {run: command, if: true},
      {name: secret, run: "TOKEN=" + secret + " pnpm run test:e2e -- --shard=" + fraction},
      {run: "npx playwright test --shard=${{ secrets.PRIVATE_CI_VALUE || matrix.shard }}/3"},
      {run: "cat <<'EOF'\n" + command + "\nEOF"}
    ]
  }
  const report = analyzeWorkflow({jobs: {ci: job, later: {...job, if: false}}})
  assert.equal(report.checked, 2)
  assert.deepEqual(report.findings.map(item => [item.severity, item.job, item.step]),
    [["warning", "ci", 3], ["unknown", "ci", 4]])
  assert.ok(!JSON.stringify(report).includes(secret))
})

test("avoids guessing about dynamic, oversized or nested matrix values", () => {
  for (const matrix of [
    {shard: [1, 2, 3], os: Array(90).fill("os")},
    {shard: [{toString: "custom"}]},
    {shard: ["1/".repeat(90000)]},
    {shard: [1, 2, 3], total: ["${{ inputs.total }}"]}
  ]) {
    const report = check(command, matrix)
    assert.equal(report.checked, 0)
    assert.equal(report.findings[0].severity, "unknown")
  }
})

test("quoted fractions, comments and continued commands support literal matrix values", () => {
  const matrix = {shard: [1, 2, 3]}
  assert.deepEqual(check('cd e2e && npx playwright test --shard="' + fraction + '" # --shard=1/3', matrix), clean)
  assert.deepEqual(check("npx playwright test --shard=\\\n" + fraction, matrix), clean)
  assert.deepEqual(check("yarn test:e2e --shard=" + fraction, matrix), clean)
  assert.equal(check("npx playwright test -- --shard=" + fraction, matrix).findings[0].severity, "warning")
  assert.equal(check(command + " --shard=2/3", matrix).findings[0].severity, "unknown")
})

test("small schedules contain distinct one-based positions in order", () => {
  const {findings} = check(command, {shard: [3, 1, 1]})
  assert.ok(!("schedule" in findings[0]))
  assert.deepEqual(findings[1].schedule, {total: 3, positions: [1, 3]})
  for (const total of [24, 25]) {
    const result = check(command.replace("/3", "/" + total), {shard: [11, 3, 10]})
    const schedule = result.findings[0].schedule
    if (total === 24) assert.deepEqual(schedule, {total, positions: [3, 10, 11]})
    else assert.equal(schedule, undefined)
  }
})

test("bounds repeated findings and indicates incomplete inspection", () => {
  const run = (command + "\n").repeat(500)
  const result = check(run, {shard: [1]})
  assert.equal(result.findings.length, 65)
  assert.equal(result.findings.at(-1).severity, "unknown")
})

test("Planner maps a step variable directly to a numeric matrix axis", () => {
  const cmd = 'npx playwright test --shard="$SHARD/3"'
  const step = {env: {SHARD: "${{ matrix.shard }}"}}
  assert.deepEqual(check(cmd, {shard: [1, 2, 3]}, step), clean)
  assert.deepEqual(check(cmd, {shard: [1, 3]}, step).findings[0].schedule, {total: 3, positions: [1, 3]})
  for (const [run, env] of [[cmd, {}], [cmd, {SHARD: "${{ secrets.NAME }}"}],
    ["SHARD=1\n" + cmd, step.env], [cmd.replaceAll('"', "'"), step.env]]) {
    assert.equal(check(run, {shard: [1, 2, 3]}, {env}).findings[0].severity, "unknown")
  }
})

test("npm scripts need the separator that pnpm scripts can forward", () => {
  const cmd = "npm run test:e2e --shard=" + fraction
  const matrix = {shard: [1, 2, 3]}
  assert.match(check(cmd, matrix).findings[0].title, /npm may consume/)
  assert.deepEqual(check(cmd.replace(" --shard", " -- --shard"), matrix), clean)
  assert.deepEqual(check(cmd.replace("npm run", "pnpm run"), matrix), clean)
  assert.deepEqual(check("npm exec -- playwright test --shard=" + fraction, matrix), clean)
})

test("conditions that depend on the environment can exclude rows", () => {
  for (const condition of ["env.SHARD == '1'", "${{ false }}"]) {
    assert.equal(check(command, {shard: [1, 2, 3]}, {if: condition}).findings[0].severity, "unknown")
  }
})
