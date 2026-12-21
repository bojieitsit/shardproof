# What passing CI jobs can miss

Sentry Cocoa's TestServer jobs passed with 12 methods missing from the new Xcode plan. LiteLLM's Python jobs passed while recording 2,284 test IDs twice. You can replay both checks from public files without building either project.

We checked the files locally. These examples don't imply that the projects use Shardproof.

## Sentry Cocoa

We found the gap by manually comparing the TestServer plans and CI logs. As the team [explained in the fix](https://github.com/getsentry/sentry-cocoa/pull/10147), new tests went into V9 while V10 kept the older selection. The gap mattered when the V9 job retired.

To replay the comparison with [Shardproof for Xcode](xcode.md) 0.1.0b6 or later, download both plans from the same commit into an empty directory. No Mac is required.

```bash
repo=https://raw.githubusercontent.com/getsentry/sentry-cocoa
rev=0411e4fed070890994a28b8058b9e4f40138ca4c
curl -fsSL "$repo/$rev/Plans/SentrySPM_TestServer.xctestplan" -o v9.xctestplan
curl -fsSL "$repo/$rev/Plans/SentrySPM_TestServer_v10.xctestplan" -o v10.xctestplan
shardproof-xcode --compare-plans v9.xctestplan v10.xctestplan --strict --summary-only
```

Expect **12 removed selectors, zero additions and exit 1**. V9 lists 18 selectors and V10 lists 6. One selector in each plan covers an entire class. Check the CI logs for execution counts.

After [our report](https://github.com/getsentry/sentry-cocoa/issues/10141), the team restored the same 12 methods. Compare the corrected plan against V9 in the same shell. Expect zero differences and exit 0.

```bash
fix=b3b632fd70d48b3bfaa08113ee6c2f1d4ce82512
curl -fsSL "$repo/$fix/Plans/SentrySPM_TestServer.xctestplan" -o fixed.xctestplan
shardproof-xcode --compare-plans v9.xctestplan fixed.xctestplan --strict --summary-only
```

The [before](https://github.com/getsentry/sentry-cocoa/actions/runs/49550135438) and [after](https://github.com/getsentry/sentry-cocoa/actions/runs/49795955395) logs show network tracker passes rising from 5 to 15 on macOS and from 5 to 17 on Mac Catalyst. Two Session Replay tests ran only on Catalyst.

**Try an addition-only change.** Save ComiNavi's [earlier](https://github.com/cominavi/ios/blob/5391f6a541370599f3de44717a6ee571d55bbd63/TestPlans/UISmoke.xctestplan) and [later](https://github.com/cominavi/ios/blob/504925229aafc8b005aff32746576b60aca0b7b1/TestPlans/UISmoke.xctestplan) UI smoke plans as separate files. Compare them in that order. All 22 original selectors remain, 27 were added and strict mode exits 0.

## Datadog

Datadog's RUM plan grew **from 27 to 34 selectors** in [PR #2485](https://github.com/DataDog/dd-sdk-ios/pull/2485). Seven new methods came in, but an existing selector lost a letter. The [plan](https://github.com/DataDog/dd-sdk-ios/blob/7bab7bd087fc27d031a98e1e91ca26d7ff897758/IntegrationTests/xctestplans/RUM.xctestplan#L54) said `Acion` where the [Swift class](https://github.com/DataDog/dd-sdk-ios/blob/7bab7bd087fc27d031a98e1e91ca26d7ff897758/IntegrationTests/IntegrationScenarios/Scenarios/RUM/RUMTapActionScenarioTests.swift#L69-L70) said `Action`. The team [identified and corrected the typo](https://github.com/DataDog/dd-sdk-ios/commit/bc8e0f25359b06af48f2ee5e9ee5d21f1a0372f3) in [PR #2612](https://github.com/DataDog/dd-sdk-ios/pull/2612).

Replay both merges against the [same original plan](https://github.com/DataDog/dd-sdk-ios/blob/6649478956bcc6bdf19170b6263c18715c445cbc/IntegrationTests/xctestplans/RUM.xctestplan).

```bash
repo=https://raw.githubusercontent.com/DataDog/dd-sdk-ios
plan=IntegrationTests/xctestplans/RUM.xctestplan
curl -fsSL "$repo/6649478956bcc6bdf19170b6263c18715c445cbc/$plan" -o base.xctestplan
curl -fsSL "$repo/7bab7bd087fc27d031a98e1e91ca26d7ff897758/$plan" -o pr2485.xctestplan
curl -fsSL "$repo/22f8e1fbaf9cc6e18729d73acc76a735fca3317e/$plan" -o pr2612.xctestplan
shardproof-xcode --compare-plans base.xctestplan pr2485.xctestplan --strict --summary-only
shardproof-xcode --compare-plans base.xctestplan pr2612.xctestplan --strict --summary-only
```

The first comparison flags one removal and eight additions (exit 1). The second retains all 27 original selectors and adds nine (exit 0). Comparing the two merges directly also flags a removal because the fix drops the misspelled selector. Review the diff before drawing conclusions about test execution.

## LiteLLM

We [reported an overlap](https://github.com/BerriAI/litellm/issues/58805) after checking [an earlier run](https://github.com/BerriAI/litellm/actions/runs/49578958921). The team [assigned ten files to one shard each](https://github.com/BerriAI/litellm/pull/58820). We independently checked both runs from the fix.

| Python 3.12 run | XML files | Test case rows | Distinct IDs | IDs in multiple jobs | Strict exit |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Baseline](https://github.com/BerriAI/litellm/actions/runs/49601863906) | 53 | 176,711 | 174,427 | 2,284 | 1 |
| [Pull request](https://github.com/BerriAI/litellm/actions/runs/49608301022) | 53 | 174,456 | 174,456 | 0 | 0 |

**All 2,284 formerly duplicated IDs appear exactly once in the PR reports.** Totals alone can't show this. The baseline also had 35 IDs absent from the PR, and the PR introduced 64 other IDs.

For each run, take attempt 1 and select `junit-<shard>-<run ID>-1` artifacts. Exclude `python-310` and `lens-python-310`. Save one XML per job under a unique filename in a fresh `reports/` directory. Run the [JUnit checker](junit.md#check-your-reports) separately for each run. Keep the detailed JSON private.

```bash
python3 -IS shardproof-junit.pyz --reports 'reports/*.xml' --shards 53 \
  --strict --summary-only --json detail.json
```

To check the fix independently, count each exact `(classname, name)` pair in the PR XML and look up every pair from the baseline JSON's `duplicates` array. Use the actual rows. Two reports in each run had suite counters that differed from their row counts. Without an independent inventory, tests absent from every report remain unknown.

To [compare the two runs](diff.md), keep the 53 XML files from each run in separate directories. We checked the archived files and counted the rows independently before allowing the four counter discrepancies.

```bash
shardproof diff junit --base 'baseline/*.xml' --current 'pr/*.xml' \
  --reports-per-run 53 --allow-count-mismatch --summary-only
```

The comparison reports 35 missing IDs, 64 additions and zero new skips. These runs came from different revisions. Review the changes before treating any missing ID as a regression.

## Yep Anywhere

On December 18, 2026, [run 50309035609](https://github.com/kzahel/yepanywhere/actions/runs/50309035609) and [run 50344687078](https://github.com/kzahel/yepanywhere/actions/runs/50344687078) each recorded 671 distinct IDs, including 14 skips. The [workflow](https://github.com/kzahel/yepanywhere/blob/a638138392334f0692afd9e674b6c2568c52b10c/.github/workflows/ci.yml#L435-L482) assigns files to four jobs using `--test-list`. The JSON reports lack native shard numbers, so we compared each job with its counterpart.

While the artifacts are available, save `e2e-report.json` from `e2e-report-shard-3-1` in each run as `base.json` and `current.json`, respectively. Use Shardproof 0.1.0b9 or later.

```bash
shardproof diff playwright --base base.json --current current.json --strict
```

Job 3 reported **176 IDs on both sides, two missing, two added and zero newly skipped** (exit 1). The other three pairs matched. We also combined the IDs across all four jobs in each run to rule out moves between jobs. The [change to the spec](https://github.com/kzahel/yepanywhere/commit/ad098d494c28396010588730a12e4ee94daa2e32) updated both the titles and assertions for the desktop and mobile layouts. Review these changes before treating a missing ID as a regression.

## AudioRouter

The [December 20](https://github.com/MrDesjardins/audiorouter/actions/runs/50609283288) and [December 21](https://github.com/MrDesjardins/audiorouter/actions/runs/50788110694) runs in 2026 each uploaded [four native Playwright shards](https://github.com/MrDesjardins/audiorouter/blob/6013c6b4c2e23516b07fadb5bfd9c938fd82f1a7/.github/workflows/ci.yml#L413-L442). Extract the JSON files from `playwright-report-1` through `playwright-report-4` into `base/` for the first run and `current/` for the second.

```bash
shardproof diff playwright --reports-per-run 4 \
  --base 'base/*.json' --current 'current/*.json' --summary-only --strict
```

The four shards reported 279, 260, 270 and 265 IDs in each run. All **1,074 distinct IDs** matched, including 1,053 passes and 21 skips. The comparison returned 0. To check for IDs absent from both runs, [compare each run with an independent test list](playwright.md#check-your-suite).

## PDFAlgoPro

[This Xcode run](https://github.com/Algorythmos-AI/pdf-algo-pro/actions/runs/49746458316) includes an independent inventory and four result exports. The project already [checks its own distribution](https://github.com/Algorythmos-AI/pdf-algo-pro/blob/a3e9b772a475319603a890aff1086aa42656cd33/.github/workflows/ci.yml#L751-L770).

Take `inventory.json` from `ios-shard-unit`. Save the `tests.json` files from that artifact and `ios-shard-ui-1` through `ios-shard-ui-3` in the order shown.

```bash
shardproof-xcode --plan inventory.json --shards 4 \
  --results unit.json ui1.json ui2.json ui3.json --strict --summary-only
```

All **1,152 planned IDs** had exactly one record. The results included 1,136 passes, 11 skips and 5 expected failures.

## JUnit controls

Repeat the [JUnit command](#litellm) with the file count in each row. Each run had zero IDs shared across reports.

| Run | Reports to use | Files | Rows | Distinct IDs |
| --- | --- | ---: | ---: | ---: |
| [AutoGPT](https://github.com/Significant-Gravitas/AutoGPT/actions/runs/49807198071) | Backend Python 3.12 JUnit only | 7 | 51,507 | 51,507 |
| [angr-management](https://github.com/angr/angr-management/actions/runs/49386937027) | Both pytest-split groups | 2 | 753 | 753 |
| [AG Grid push](https://github.com/ag-grid/ag-grid/actions/runs/49797738898) | Vitest workspace shards 1–3 | 3 | 20,382 | 20,347 |
| [AG Grid PR](https://github.com/ag-grid/ag-grid/actions/runs/49803809988) | Vitest workspace shards 1–3 | 3 | 20,544 | 20,509 |
| [Baserow](https://github.com/baserow/baserow/actions/runs/49795213535) | All frontend Vitest shards | 4 | 353 | 353 |

In each AG Grid run, 35 IDs repeated **within** a report. As a separate local experiment, we replaced the second push report with a copy of the first. The file count stayed at three, but Shardproof flagged 6,258 IDs across files and exited 1.

We checked the exported reports with Shardproof 0.1.0b5. Use one run attempt and one environment per check. GitHub artifact downloads require access and expire. The pinned Sentry and ComiNavi plans remain available through Git history.
