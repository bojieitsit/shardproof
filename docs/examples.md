# How passing jobs can lose tests

These checks use public CI evidence or local experiments. A project appearing here does not imply it uses Shardproof.

[Playwright](#playwright-examples) · [Sentry Cocoa](#sentry-cocoa) · [Swift Atomics](#swift-atomics-on-an-iphone-simulator) · [Swift UI tests](#swift-testing-ui-tests-in-xcode-273) · [LiteLLM](#litellm-example) · [DESC](pytest.md#desc-example) · [SymPy](pytest.md#sympy-example)

## Playwright examples

**FarmersMarketplace** used a [matrix with three browsers and three shards](https://github.com/zeekman/FarmersMarketplace/blob/a80f0fafc4c4efbdda75358e608d7952078c186d/.github/workflows/e2e.yml#L11-L18). Each browser received only `1/9`, `2/9` and `3/9` because the [command](https://github.com/zeekman/FarmersMarketplace/blob/a80f0fafc4c4efbdda75358e608d7952078c186d/.github/workflows/e2e.yml#L91-L93) used the total number of jobs across all browsers. In a [local Playwright list comparison](https://github.com/zeekman/FarmersMarketplace/issues/1924), each browser selected 35 of 82 tests. Changing the denominator to three selected all 82 once per browser.

Use the [workflow checker](https://bojieitsit.github.io/shardproof/#check) to look for configuration mistakes. For exact counts, [compare Playwright lists](playwright.md#check-selection-before-running-tests) to see what the jobs select, then [check the execution reports](playwright.md#check-your-suite) to see what they recorded.

**Smart Sentinel Eye** had [four green jobs](https://github.com/smartsolutionslab/smart-sentinel-eye/actions/runs/35758153549/attempts/2) that each ran all 67 tests. The team [removed an extra `--` before `--shard`](https://github.com/smartsolutionslab/smart-sentinel-eye/pull/2535). We compared the CI logs and counted **268 executions before the fix and [79 after](https://github.com/smartsolutionslab/smart-sentinel-eye/actions/runs/35779659160/attempts/1)**. All 61 primary tests ran once each after the fix. Only the six [setup and cleanup tests](https://github.com/smartsolutionslab/smart-sentinel-eye/blob/eb10a2d8d502b35c700cc242dae4856aa49775e8/playwright.config.ts#L34-L95) repeated as intended.

We compared public JSON reports locally with `shardproof diff playwright`.

- **[Yep Anywhere](field-checks.md#yep-anywhere)** had two green runs with **671 distinct IDs** each. Between the [first run](https://github.com/kzahel/yepanywhere/actions/runs/50309035609) and the [second](https://github.com/kzahel/yepanywhere/actions/runs/50344687078), two IDs disappeared and two new ones appeared. The team [rewrote the desktop and mobile tests](https://github.com/kzahel/yepanywhere/commit/ad098d494c28396010588730a12e4ee94daa2e32) for a new read-only view.
- **[AudioRouter](field-checks.md#audiorouter)** reported **1,074 distinct IDs** across four shards in both the [December 20](https://github.com/MrDesjardins/audiorouter/actions/runs/50609283288) and [December 21](https://github.com/MrDesjardins/audiorouter/actions/runs/50788110694) runs. All IDs matched, with the same 21 skips. A diff cannot detect tests missing from both runs.

## Sentry Cocoa

Both TestServer jobs passed after the move from V9 to V10, but **12 network tracker tests were missing from the V10 plan**. We found the gap by manually comparing Sentry's Xcode test plans and public CI logs. The V9 runs showed which tests had passed on each platform.

After [our report](https://github.com/getsentry/sentry-cocoa/issues/10141), the Sentry team [restored all 12 selectors](https://github.com/getsentry/sentry-cocoa/pull/10147). Ten tests returned on both platforms. Mac Catalyst also regained two Session Replay tests.

| Platform | Passed before the fix | Passed with the fix |
| --- | ---: | ---: |
| macOS | [5](https://github.com/getsentry/sentry-cocoa/actions/runs/49550135438/job/152566243480) | [15](https://github.com/getsentry/sentry-cocoa/actions/runs/49795955395/job/153419235501) |
| Mac Catalyst | [5](https://github.com/getsentry/sentry-cocoa/actions/runs/49550135438/job/152566243501) | [17](https://github.com/getsentry/sentry-cocoa/actions/runs/49795955395/job/153419235440) |

[Replay the original plans and the fix](field-checks.md#sentry-cocoa) with `--compare-plans`. Keep a separate expected list for each platform to check actual results.

## SnapKit on an iPhone simulator

We deliberately replaced one selection in the second job with a similarly named test from the first. [Both versions of the split](xcode.md#local-experiment-with-snapkit) produced 31 passes. The second version covered only 30 tests.

![Local SnapKit experiment. The second job repeated testHorizontalVerticalDirectionalEdges() and missed testHorizontalVerticalEdges().](snapkit.gif)

## Swift Atomics on an iPhone simulator

We split [Swift Atomics 1.3.1](https://github.com/apple/swift-atomics/tree/0442cb5a3f98ab802acb777929fdb446bda11a34) into two local jobs. One passed 987 tests and the other passed 985. Shardproof confirmed all 1,972 ran exactly once.

We deliberately changed the selector for `test_bitwiseAndThenLoad_acquiring()` in the second job from `BasicAtomicInt32Tests` to `BasicAtomicInt16Tests`. Xcode still reported **1,972 passes**. Shardproof found **1,971 distinct tests** and flagged the missing Int32 test and the duplicate Int16 test.

## Swift Testing UI tests in Xcode 27.3

**Two jobs passed. Neither tapped Add item.** In our [SwiftUI cart example](../examples/ios-ui/README.md), we deliberately ran the empty-cart check in both jobs. Shardproof flagged `startsEmpty()` as a duplicate and `tapAddsItem()` as missing.

Replay the actual simulator exports from the repository root with Python 3.9+ alone.

```bash
python3 -IS scripts/check_xcode.py --ui --replay
```

Expect `PASSED` for the control and `MISMATCH` for the overlap. The replay exits successfully when both verdicts and the exact IDs match.

## LiteLLM example

We ran Shardproof locally on 53 public JUnit reports from [a successful LiteLLM run](https://github.com/BerriAI/litellm/actions/runs/49578958921). The Python 3.12 jobs recorded 176,699 test cases and 174,415 distinct IDs. We [reported 2,284 IDs that each appeared in two jobs](https://github.com/BerriAI/litellm/issues/58805).

One file accounted for 1,620 of them. The workflow listed `test_mcp_server_manager.py` in both [mcp-elicitation](https://github.com/BerriAI/litellm/blob/fddc281d141f37b1eff1466741e609cbb378273f/.github/workflows/test-unit.yml#L707-L716) and [mcp-oauth](https://github.com/BerriAI/litellm/blob/fddc281d141f37b1eff1466741e609cbb378273f/.github/workflows/test-unit.yml#L974-L984). We found the same overlap in the eight affected jobs from [a second run](https://github.com/BerriAI/litellm/actions/runs/49503790950).

LiteLLM [merged a fix](https://github.com/BerriAI/litellm/pull/58820) that assigned each of the ten affected files to one shard and added a CI check for overlapping file selections. The team compared all 53 Python 3.12 shards in two runs. **The number of test IDs recorded in multiple shards fell from 2,284 in the [baseline run](https://github.com/BerriAI/litellm/actions/runs/49601863906) to zero in the [PR run](https://github.com/BerriAI/litellm/actions/runs/49608301022).**

We independently checked all 106 reports. [Every one of the 2,284 previously duplicated IDs still appears exactly once in the PR reports](field-checks.md#litellm).
