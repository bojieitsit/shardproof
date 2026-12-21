# Check XCTest and Swift Testing jobs

To see which tests disappeared between two builds, [compare their result bundles or exported JSON](diff.md#compare-xcode-results).

Use Shardproof when separate `xcodebuild` jobs should cover one test plan exactly once. Keep your existing splitter. Shardproof compares the enabled test functions in a full enumeration with the functions recorded in each job's result bundle. It runs locally and requires no app dependency, test observer or signing change.

## Install on macOS

```bash
brew tap bojieitsit/shardproof https://github.com/bojieitsit/shardproof.git
brew install bojieitsit/shardproof/shardproof-xcode
shardproof-xcode --demo
```

The demo replays sanitized local SnapKit results offline and exits successfully when it catches the deliberate overlap. The formula uses the Python interpreter supplied with Apple's developer tools. To check a suite in GitHub Actions, [add a verification step](github-actions-xcode.md) after collecting the test artifacts.

## Other installation options

- Download [shardproof-xcode.pyz](https://github.com/bojieitsit/shardproof/releases/download/v0.1.0b11/shardproof-xcode.pyz) and run `python3 -IS shardproof-xcode.pyz --demo`. It needs Python 3.9+ and the standard library.
- If you use the [pytest package](https://pypi.org/project/pytest-shardproof/0.1.0b11/), run `shardproof xcode --demo`. Both commands accept the same inputs.

## Compare test plans

When a PR changes a test plan, a test can disappear from the plan and every job. Compare the old and new selections before you run the jobs. This reads two JSON files locally and needs no build, simulator or Xcode. Use the standalone checker or replace `shardproof-xcode` with `shardproof xcode` in the Python package.

Try the [two sample plans](../examples/plans) from the repository root with Shardproof 0.1.0b6 or later.

```bash
shardproof-xcode --compare-plans examples/plans/base.xctestplan examples/plans/current.xctestplan
```

The proposed plan still selects `CartTests/testEmpty()` but drops `CartTests/testCheckout()`. Expect one removal and a warning. Reverse the files to see a passing addition. In a pull request, use the target branch as the baseline. [Run the check in GitHub Actions](github-actions-xcode.md#compare-test-plans) or [replay real plan changes](field-checks.md#sentry-cocoa).

| Verdict | Meaning | Default exit | Strict exit |
| --- | --- | ---: | ---: |
| `PASSED` | No selectors removed. New method selectors are allowed. | 0 | 0 |
| `MISMATCH` | At least one method selector disappeared. Review the change, including possible renames. | 0 | 1 |
| `INCOMPLETE` | The plans cannot be compared safely. | 2 | 2 |

Use two separate regular files. Each version 1 plan must have the same targets, configurations and other settings, with a nonempty `selectedTests` array of strings for every enabled target. All targets must be enabled. Order within `testTargets` and `selectedTests` does not matter. Shardproof compares exact `Suite/method` strings within each target, including its container and identifier. The same method in another target cannot hide a removal.

An unchanged whole-suite selector counts as one entry. Shardproof cannot see membership changes inside it. Changes to whole-suite selectors, overlapping suite and method selections, nested paths, duplicate entries, exclusions via `skippedTests`, unsupported formats and changes outside the selection lists produce `INCOMPLETE`. Use a full enumeration and job reports to verify execution. A passing comparison cannot establish that selectors resolve to real tests.

Add `--strict` to fail on removals, `--summary-only` to hide names in the terminal or `--markdown summary.md` for counts only. The optional `--json changes.json` report uses `shardproof.xcode.plan.v1`. Its `removed` and `added` arrays identify the container, identifier, target and selector. Both arrays and the selector counts are `null` for an incomplete comparison. Keep detailed reports private. Use separate invocations for `--compare-plans` and `--plan`.

## Try it in a checkout

From the repository root, build the checker and try the mixed XCTest and Swift Testing exports.

```bash
python3 scripts/build_xcode.py
reports=examples/ios/exports
python3 dist/shardproof-xcode.pyz --plan "$reports/plan.json" --shards 2 \
  --results "$reports/cart.json" "$reports/shipping.json" --strict
```

Expect four unique test IDs and exit code 0. Now substitute the output of a job that used an overlapping selector.

```bash
python3 dist/shardproof-xcode.pyz --plan "$reports/plan.json" --shards 2 \
  --results "$reports/cart.json" "$reports/drift.json" --strict
```

Both jobs passed two functions. Verification exits with code 1. `CheckoutTests/ShippingTests/threshold()` is missing, and `CheckoutTests/CartTests/testTwoItems()` ran twice. These are sanitized [iOS simulator exports](../examples/ios/README.md) from a small checkout suite using both frameworks.

For a [Swift Testing UI example](../examples/ios-ui/README.md), run `python3 -IS scripts/check_xcode.py --ui --replay`. It checks recorded reports from two jobs that both passed without ever tapping **Add item**. Omit `--ui` to replay the checkout suite above.

## Check your project

**1. Enumerate once.** Use the same build, scheme, test plan, configuration and destination as your jobs. Keep filters shared by every job. Leave out shard-specific selectors. For example, from a project with an `App` scheme and a simulator selected in `SIMULATOR_UDID`, run the following command.

```bash
xcodebuild test -scheme App -destination "id=$SIMULATOR_UDID" \
  -enumerate-tests -test-enumeration-style flat \
  -test-enumeration-format json -test-enumeration-output-path "$PWD/plan.json"
```

Use `test-without-building` if you already have test products from `build-for-testing`. A `.xctestplan` file describes configuration and cannot substitute for the enumerated IDs.

**2. Keep the results.** Add `-resultBundlePath "$PWD/first.xcresult"` to the first test job and use a distinct fresh path for each remaining job. Retain the original exit status of every `xcodebuild` command, even when you upload results after a failure.

**3. Compare the jobs.** Download the plan and all results from this CI attempt. Set `--shards` to the expected job count from the CI matrix. Result paths are numbered from 1 in the order supplied.

```bash
shardproof-xcode --plan plan.json --shards 2 \
  --results first.xcresult second.xcresult --strict \
  --json detail.json --markdown summary.md
```

On macOS, the checker invokes [Apple's xcresulttool](https://developer.apple.com/documentation/xcode/xcode-command-line-tool-reference). To verify on another platform or avoid transferring bundles, export one JSON file per job on its Mac and pass the JSON paths to `--results`.

```bash
xcrun xcresulttool get test-results tests --path first.xcresult > first.json
```

| Verdict | Default | With `--strict` | Meaning |
| --- | ---: | ---: | --- |
| PASSED | 0 | 0 | Every planned ID has one recorded attempt. |
| MISMATCH | 0 | 1 | Results show missing, unexpected or repeated IDs. |
| INCOMPLETE | 2 | 2 | Results are absent, unreadable or incompatible. The missing count is unknown. |

Invalid arguments or an unusable plan exit with code 2. Use `--summary-only` for counts in public logs. The Markdown summary omits test IDs. Treat raw exports, bundles and detailed JSON as private artifacts.

### Empty XCTest classes

If a missing ID names a base class with no test methods, collect a **hierarchical** plan. Xcode's flat list can include empty classes and gives no type information. Starting with 0.1.0b2, the CLI and the action in this repository accept either format through the same plan input.

```bash
xcodebuild test -scheme App -destination "id=$SIMULATOR_UDID" \
  -enumerate-tests -test-enumeration-style hierarchical \
  -test-enumeration-format json -test-enumeration-output-path "$PWD/hierarchy.json"
shardproof-xcode --plan hierarchy.json --shards 2 \
  --results first.xcresult second.xcresult --strict
```

Keep the same build, scheme and shared filters. Shardproof counts enabled `test` nodes, including top-level Swift tests and functions in nested suites. It skips disabled branches. Flat plans still check every enabled ID. Removing short IDs by hand can hide real tests.

In a local run of [Swift Collections 1.3.0](https://github.com/apple/swift-collections/tree/7b847a3b7008b2dc2f47ca3110d8c782fb2e5c7e/Tests/DequeTests) on Xcode 27.3, the flat list contained 55 entries for `DequeTests`. The hierarchy identified `CollectionTestCase` as an empty class. All 54 test methods matched the unfiltered target run.

## What Shardproof checks

We checked original `.xcresult` bundles and exported JSON on iPhone simulators. Each example includes a clean split and a deliberate overlap.

| Example | Xcode versions tested |
| --- | --- |
| [XCTest and Swift Testing unit tests](../examples/ios/README.md) | [16.4 on Intel](https://github.com/bojieitsit/shardproof/actions/runs/49535131566/job/152509331447), [26.6 on Apple silicon](https://github.com/bojieitsit/shardproof/actions/runs/49535131566/job/152509330594), 27.2 and 27.3 locally |
| [Swift Testing UI tests with XCUIAutomation](../examples/ios-ui/README.md) | 27.3 locally on iOS 27.3 |

- Use one plan and one nonempty result per job. Use a single test configuration and matching simulator model, architecture and OS across jobs. Simulator names and UDIDs may differ.
- The identity is the bundle name plus the case's `nodeIdentifier`. Swift display names can differ from function names. A [parameterized test](https://developer.apple.com/documentation/testing/parameterizedtesting) counts once per function, including its argument labels. Missing individual argument values are outside this check.
- Passed, failed, skipped and expected failures all count as attempts. Always require the original test jobs. A successful distribution check can contain a test failure.
- Run separate checks for each matrix configuration. Explicit repetitions, retry nodes and multi-destination reports produce `INCOMPLETE`. Do not merge bundles before verification.
- Xcode exports do not bind a job to a specific Shardproof run. Store artifacts by commit, run and attempt. The checker cannot prove freshness, detect every interruption or identify tests excluded from the full enumeration.

### Swift arguments with the same display label

Two different inputs can both appear as `2 bytes` in a Swift Testing report. On Xcode 27.3, the export can group those inputs under one `Arguments` node and label each entry `Repetition`. Shardproof 0.1.0b2 rejects that report as `INCOMPLETE`.

Starting with 0.1.0b3, Shardproof counts the function once when the entries identify distinct arguments of that function and carry no iteration marker. If those grouped repetitions share an argument ID or the evidence is ambiguous, the result stays `INCOMPLETE`. The check compares functions across jobs and cannot detect a missing argument within a function.

## Local experiment with SnapKit

We ran the unchanged Swift package sources and tests from [SnapKit 5.7.1](https://github.com/SnapKit/SnapKit/tree/2842e6e84e82eb9a8dac0100ca90d9444b0307f4) on an iPhone 18 Pro simulator. The `SnapKit-Package` scheme enumerated 31 test functions. An unsplit run passed all 31.

| Selection from the flat list, numbered from 1 | Job 1 | Job 2 | Total passes | Unique IDs |
| --- | --- | --- | ---: | ---: |
| Control | 1–16 | 17–31 | 31 | 31 |
| Deliberate overlap | 1–16 | 16 and 18–31 | 31 | 30 |

We replaced [testHorizontalVerticalEdges()](https://github.com/SnapKit/SnapKit/blob/2842e6e84e82eb9a8dac0100ca90d9444b0307f4/Tests/SnapKitTests/Tests.swift#L63) in the second job with [testHorizontalVerticalDirectionalEdges()](https://github.com/SnapKit/SnapKit/blob/2842e6e84e82eb9a8dac0100ca90d9444b0307f4/Tests/SnapKitTests/Tests.swift#L83) from the first. The raw XCTest logs independently confirmed the exact missing and duplicate IDs. We chose the selectors for this experiment. We have no evidence of a fault in SnapKit's own CI.
