# Check a GitHub Actions workflow

[Open the workflow checker](https://bojieitsit.github.io/shardproof/#check) and choose **Try a broken matrix**. The example creates nine jobs from three browsers and three shards. Each browser only gets positions 1, 2 and 3 out of 9. Choose **Fix the example** to use a total of 3 per browser and compare the results.

## Try your own configuration

- **GitHub link** accepts a public repository, an `owner/repo` pair, a link to a workflow file on GitHub, a raw GitHub file URL or the workflow page under Actions. Use a file link pinned to a commit to inspect a specific revision. Repository and Actions links use the default branch.
- **Paste YAML** reads the workflow in your current tab. Include the top-level `jobs` key, matrix and test steps. Omit secrets. Clear the field when finished.

A repository check requests the public directory listing from the GitHub API and reads up to 24 YAML files directly from GitHub, prioritizing common test filenames. Requests omit credentials. Use a direct file link for larger repositories. If GitHub limits requests, paste the workflow instead. Each file can be up to 256 KiB. Expand aliases before pasting. Pasted YAML stays in the browser. The checker has no analytics, sends no reports and never runs project code.

## What the results mean

- **Potential issue** highlights a command and suggests what to review. A partial matrix can be intentional if another workflow schedules the remaining shards.
- **No known sharding mistakes found** covers the recognized commands only. Compare the number of commands found with the jobs you expected. A split is resolved when the checker can evaluate its numeric positions, even if some are missing.
- **Incomplete** means at least one file or split could not be evaluated. Dynamic values, conditional steps and matrix `include` or `exclude` may require more context.
- **No supported shard commands found** means the checker could not identify a split. It does not open package scripts, called workflows or composite actions.

The checker reads common Playwright `--shard` and pytest-split `--splits` / `--group` arguments in shell steps. It looks for missing, repeated and out-of-range positions, mismatched totals, and cases where `strategy.job-total` counts other matrix dimensions. It also checks for likely argument forwarding mistakes. A direct Playwright script invoked with [pnpm](playwright.md#when-every-job-lists-the-full-suite) can receive an extra `--`, while [npm run](https://docs.npmjs.com/cli/v11/commands/npm-run/) uses that separator to pass options to a script. Check what the script actually invokes.

Static checks cannot tell which tests ran. To measure selection, [compare Playwright lists](playwright.md#check-selection-before-running-tests) or [collect a pytest plan](pytest.md#check-a-suite). For execution evidence, compare each job's reports with that independent plan. A green check does not establish that the plan itself is complete.

## Run the website locally

From the repository root, use Python 3.9+ and Node.js 22+.

```bash
node --test tests/*.test.mjs
python3 -IS scripts/build_site.py
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist/site
```

Open [the local checker](http://127.0.0.1:8000/#check). The browser imports [js-yaml 5.6.1](https://www.npmjs.com/package/js-yaml/v/5.6.1) from the site itself. The copy in `website/vendor` comes from the npm package's `dist/browser/js-yaml.esm.min.mjs`, with build annotations and source map references removed. The [MIT license](../website/vendor/js-yaml-LICENSE.txt) is included alongside it.
