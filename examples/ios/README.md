# Run the iOS checkout example

The [test source](Tests/CheckoutTests.swift) contains two XCTest methods and two Swift Testing functions. One Swift function takes two arguments in separate invocations. The Xcode enumeration lists four functions. The [exports](exports) come from actual simulator runs with timing fields removed and simulator identifiers replaced.

For an offline check, follow the [Xcode guide](../../docs/xcode.md). To generate new bundles, use Xcode, a local iOS simulator and [XcodeGen](https://github.com/yonaskolb/XcodeGen). XcodeGen only creates this sample project. It is optional for verifying your own project.

## Check a local Xcode installation

Set `SIMULATOR_UDID` to an available iPhone simulator from `xcrun simctl list devices available`. Run this command from the repository root.

```bash
SIMULATOR_UDID="$SIMULATOR_UDID" /usr/bin/python3 -IS scripts/check_xcode.py
```

The script builds the sample once, enumerates its test functions, and runs three selections. It checks both the original bundles and exported JSON. The control must pass. The overlap must return exit code 1 with the exact missing and duplicate IDs described below. The script exits with 0 when all checks agree and removes its temporary project and results.

The manual [Xcode compatibility workflow](../../.github/workflows/xcode-compatibility.yml) runs the same check on GitHub-hosted Macs. Each job prints the Xcode and `xcresulttool` versions.

## Inspect the bundles yourself

Run the following in Bash from the repository root with `SIMULATOR_UDID` set as above.

```bash
python3 scripts/build_xcode.py
checker="$PWD/dist/shardproof-xcode.pyz"
work=$(mktemp -d)
cp -R examples/ios/Tests examples/ios/project.yml "$work/"
cd "$work"
xcodegen generate

run_checkout() {
  xcodebuild -project Checkout.xcodeproj -scheme Checkout \
    -destination "id=$SIMULATOR_UDID" -derivedDataPath "$work/DerivedData" \
    -parallel-testing-enabled NO "$@"
}

run_checkout build-for-testing
run_checkout test-without-building -enumerate-tests \
  -test-enumeration-style flat -test-enumeration-format json \
  -test-enumeration-output-path "$work/plan.json"
run_checkout test-without-building -only-testing:CheckoutTests/CartTests \
  -resultBundlePath "$work/cart.xcresult"
run_checkout test-without-building -only-testing:CheckoutTests/ShippingTests \
  -resultBundlePath "$work/shipping.xcresult"
python3 "$checker" --plan plan.json --shards 2 \
  --results cart.xcresult shipping.xcresult --strict
```

Expect `PASSED`. In the same shell, replace the threshold test in the second job with a cart test that already ran.

```bash
run_checkout test-without-building \
  '-only-testing:CheckoutTests/CartTests/testTwoItems()' \
  '-only-testing:CheckoutTests/ShippingTests/paidShipping(cents:)' \
  -resultBundlePath "$work/drift.xcresult"
python3 "$checker" --plan plan.json --shards 2 \
  --results cart.xcresult drift.xcresult --strict
```

Expect `MISMATCH` and exit code 1. The generated project, build products and bundles are in the temporary directory printed by `pwd`.
