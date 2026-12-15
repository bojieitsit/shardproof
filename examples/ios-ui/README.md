# Two passing UI tests, one missing tap

The [SwiftUI cart](App/CartApp.swift) opens empty. Tapping **Add item** shows an item and disables the button. The [UI tests](Tests/CartUITests.swift) use Swift Testing and XCUIAutomation, a combination [introduced in Xcode 27.3](https://developer.apple.com/documentation/xcode-release-notes/xcode-27_3-release-notes).

We ran the empty-cart check in job 1. For the control, job 2 tapped the button. Then we deliberately changed job 2's selector to run the empty-cart check again.

| Split | Job 1 | Job 2 | Passing results | Unique functions |
| --- | --- | --- | ---: | ---: |
| Control | `startsEmpty()` | `tapAddsItem()` | 2 | 2 |
| Overlap | `startsEmpty()` | `startsEmpty()` | 2 | 1 |

Shardproof compares the planned function IDs with those in the result bundles. It can tell that the test responsible for tapping the button is missing. It cannot inspect which actions a test performed.

## Replay the reports offline

From the repository root, run this with Python 3.9 or later. No Xcode, simulator, pip packages or network access are required.

```bash
python3 -IS scripts/check_xcode.py --ui --replay
```

The script builds the standalone checker in a temporary directory. It expects `PASSED` for the control and `MISMATCH` for the overlap, then exits with 0 if the counts, outcomes and IDs match.

```text
Missing:
  'CartUITests/AddItem/tapAddsItem()'

Duplicate:
  'CartUITests/EmptyCart/startsEmpty()' (shards: 1, 2)
```

To see the strict exit code that a CI job would receive, use the [installed checker](../../docs/xcode.md#install-on-macos) directly.

```bash
reports=examples/ios-ui/exports
shardproof-xcode --plan "$reports/plan.json" --shards 2 \
  --results "$reports/empty.json" "$reports/repeat.json" --strict
```

This command exits with 1. Replace `repeat.json` with `add.json` for the passing control.

## Run the UI tests on a simulator

We used Xcode 27.3 (27C47), an iPhone 18 Pro simulator running iOS 27.3, [XcodeGen](https://github.com/yonaskolb/XcodeGen) 2.48.0 and Shardproof 0.1.0b1. XcodeGen creates the sample project. Your own app needs no Shardproof dependency.

Choose an available iPhone running iOS 27.3 from `xcrun simctl list devices available`. From the repository root, replace the placeholder with its UDID.

```bash
SIMULATOR_UDID="<your-simulator-udid>" /usr/bin/python3 -IS scripts/check_xcode.py --ui
```

The script builds once, enumerates both functions, then runs three separate `test-without-building` commands. It checks both splits against the original bundles and their JSON exports, then removes the temporary project and results.

The [recorded exports](exports) come from independent simulator runs. We replaced the device name and UDID before committing them. The two empty-cart reports have the same test ID because the selector ran twice. Keep your own raw reports private.
