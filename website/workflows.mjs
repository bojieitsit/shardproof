import { load, CORE_SCHEMA } from "./vendor/js-yaml-5.6.1.mjs"
import { analyzeWorkflow } from "./shard-rules.mjs"

const maxBytes = 256 * 1024
const maxFiles = 24
const directory = ".github/workflows/"
const invalidURL = "Enter a public GitHub repository or a link to a .yml or .yaml file in .github/workflows."
const tooLarge = "This workflow exceeds 256 KiB. Paste a smaller workflow with just the relevant jobs."
const unsupported = "Expected a workflow with a jobs mapping. Paste the YAML file, including its jobs section."

class CheckError extends Error {}

function mapping(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value)
}

export function inspectYaml(text) {
  if (new TextEncoder().encode(text).length > maxBytes) throw new CheckError(tooLarge)
  if (!text.trim()) throw new CheckError("Paste a GitHub Actions workflow to check.")
  let workflow
  try {
    workflow = load(text, {schema: CORE_SCHEMA, maxAliases: 0, maxDepth: 40})
  } catch (error) {
    const where = Number.isInteger(error.mark?.line) ? " near line " + (error.mark.line + 1) : ""
    const reason = error.reason?.includes("maxAliases")
      ? "Expand YAML aliases before checking."
      : "Check the indentation, syntax and duplicate keys."
    throw new CheckError("Could not read YAML" + where + ". " + reason)
  }
  if (!mapping(workflow?.jobs) || !Object.keys(workflow.jobs).length) throw new CheckError(unsupported)
  for (const [id, job] of Object.entries(workflow.jobs)) {
    if (!/^[a-zA-Z_][\w-]*$/.test(id) || !mapping(job) ||
        !(Array.isArray(job.steps) || typeof job.uses === "string")) {
      throw new CheckError("Each job needs a valid job ID and either steps or a reusable workflow.")
    }
  }
  return analyzeWorkflow(workflow)
}

function fileName(name) {
  return typeof name === "string" && !/[\\/\x00-\x1f]/.test(name) && /\.ya?ml$/i.test(name)
}

function parseURL(value) {
  let input = value.trim()
  if (/^[\w.-]+\/[\w.-]+\/?$/.test(input)) input = "https://github.com/" + input
  if (/^(?:github\.com|raw\.githubusercontent\.com)\//i.test(input)) input = "https://" + input
  if (!/^https:\/\//i.test(input) || /[\s\\]/.test(input) || input.length > 2048) throw new CheckError(invalidURL)
  const url = new URL(input)
  const raw = url.hostname === "raw.githubusercontent.com"
  if ((!raw && url.hostname !== "github.com") || url.port || url.username || url.password) throw new CheckError(invalidURL)
  const [owner, name, ...path] = url.pathname.replace(/\/$/, "").slice(1).split("/").map(decodeURIComponent)
  const repo = name?.replace(/\.git$/, "")
  if (!/^[a-z\d][a-z\d-]*$/i.test(owner) || !repo || !/^[\w.-]+$/.test(repo) || /^\.+$/.test(repo)) {
    throw new CheckError(invalidURL)
  }
  const slug = owner + "/" + repo
  if (!raw && !path.length) return {slug}
  if (!raw && path.length === 3 && path[0] === "actions" && path[1] === "workflows" && fileName(path[2])) {
    return {slug, filename: path[2], ref: "HEAD"}
  }
  if (!raw && path.shift() !== "blob") throw new CheckError(invalidURL)
  const filename = path.pop()
  if (!fileName(filename) || path.pop() !== "workflows" || path.pop() !== ".github" ||
      !path.length || path.some(part => !part || /^\.+$/.test(part) || /[\\/\x00-\x1f]/.test(part))) {
    throw new CheckError(invalidURL)
  }
  return {slug, filename, ref: path.map(encodeURIComponent).join("/")}
}

export function githubTarget(value) {
  try {
    return parseURL(value)
  } catch {
    throw new CheckError(invalidURL)
  }
}

function file(slug, filename, ref) {
  const path = ref + "/" + directory + encodeURIComponent(filename)
  return {
    name: filename,
    url: "https://github.com/" + slug + "/blob/" + path,
    raw: "https://raw.githubusercontent.com/" + slug + "/" + path
  }
}

async function download(url, signal, limit) {
  const response = await fetch(url, {credentials: "omit", referrerPolicy: "no-referrer", redirect: "error", signal})
  if ([403, 429].includes(response.status)) throw new CheckError("GitHub limited this request. Paste the YAML instead or try again later.")
  if (response.status === 404) throw new CheckError("GitHub could not find a public workflow here. Check the URL or paste the YAML.")
  if (!response.ok) throw new CheckError("GitHub could not return this file. Try pasting the YAML.")
  const reader = response.body.getReader()
  const decoder = new TextDecoder("utf-8", {fatal: true})
  let text = ""
  let size = 0
  while (true) {
    const {value, done} = await reader.read()
    if (done) return text + decoder.decode()
    size += value.byteLength
    if (size > limit) {
      await reader.cancel()
      throw new CheckError(limit === maxBytes ? tooLarge : "Too many files to list. Enter a direct workflow link.")
    }
    text += decoder.decode(value, {stream: true})
  }
}

function priority(name) {
  return /(?:test|e2e|playwright|shard|^ci\.)/i.test(name) ? 0 : 1
}

async function listFiles({slug, filename, ref}, signal) {
  if (filename) return {files: [file(slug, filename, ref)], omitted: false}
  const index = await download("https://api.github.com/repos/" + slug + "/contents/.github/workflows", signal, 3 * 1024 * 1024)
  const entries = JSON.parse(index)
  const files = entries.filter(entry => entry.type === "file" && fileName(entry.name))
    .sort((a, b) => priority(a.name) - priority(b.name))
  if (!files.length) throw new CheckError("No workflow files found on the default branch. Try a direct file link or paste YAML.")
  return {
    files: files.slice(0, maxFiles).map(entry => file(slug, entry.name, "HEAD")),
    omitted: files.length > maxFiles || entries.length >= 1000
  }
}

export function problem(error) {
  return error instanceof CheckError ? error.message : "The check could not finish. Check your connection or paste the workflow YAML."
}

export async function inspectGitHub(value, signal, progress) {
  const target = githubTarget(value)
  const {files, omitted} = await listFiles(target, signal)
  const reports = []
  let next = 0
  async function run() {
    while (next < files.length && !signal.aborted) {
      const current = files[next++]
      try {
        const text = await download(current.raw, signal, maxBytes)
        reports.push({...current, ...inspectYaml(text)})
      } catch (error) {
        if (signal.aborted) throw error
        reports.push({...current, error: problem(error)})
      }
      progress(reports.length, files.length)
    }
  }
  await Promise.all(Array.from({length: Math.min(4, files.length)}, run))
  reports.sort((a, b) => a.name.localeCompare(b.name))
  return {slug: target.slug, reports, omitted}
}
