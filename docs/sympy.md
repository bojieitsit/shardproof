# Two green jobs, one missing test

These commands reproduce a test distribution error using two files from [SymPy 1.14.0](https://pypi.org/project/sympy/1.14.0/). We deliberately changed the arguments to one local pytest job. The experiment makes no claim about SymPy's own CI.

## Set up the experiment

Use an empty directory and a POSIX shell. We tested on macOS with Python 3.14. The commands download and execute third-party test code. Use an isolated environment you trust.

For the XML check, [download and verify the standalone JUnit checker](junit.md#check-your-reports) in the empty directory. Use version 0.1.0b5 or later.

```bash
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install pytest==9.2.0 pytest-split==0.11.0 \
  hypothesis==6.174.1 mpmath==1.4.1
curl -fsSLo sympy-1.14.0.tar.gz https://files.pythonhosted.org/packages/source/s/sympy/sympy-1.14.0.tar.gz
echo 'd3d3fe8df1e5a0b42f0e7bdf50541697dbe7d23746e894990c030e2b05e72517  sympy-1.14.0.tar.gz' | shasum -a 256 -c - &&
  tar -xzf sympy-1.14.0.tar.gz
cd sympy-1.14.0
```

## Check the XML without a recording plugin

Start without a `.test_durations` file. Collect the two files once. Then run two independent jobs with the same file order. Save a third report by reversing the files in job 2.

```bash
power=sympy/core/tests/test_power.py
numbers=sympy/core/tests/test_numbers.py
python -m pytest --collect-only -q --color=no --disable-warnings \
  "$power" "$numbers" > collected.txt

run_xml_group() {
  python -m pytest -q --disable-warnings --splits 2 --group "$1" \
    --splitting-algorithm least_duration --junitxml "$2.xml" "$3" "$4"
}

run_xml_group 1 first "$power" "$numbers"
run_xml_group 2 second "$power" "$numbers"
run_xml_group 2 reversed "$numbers" "$power"

python -IS ../shardproof-junit.pyz --pytest-collection collected.txt \
  --shards 2 --reports first.xml second.xml --strict
python -IS ../shardproof-junit.pyz --pytest-collection collected.txt \
  --shards 2 --reports first.xml reversed.xml --strict
```

The first comparison exits with 0 for 155 unique IDs. The second exits with 1 for 154 unique IDs in 155 records. The missing ID is `sympy/core/tests/test_numbers.py::test_issue_3449`. Both reports include `test_issue_3449` from `test_power.py`. Pytest writes the expected failure as a skipped case in XML, so the XML summary shows two skips.

## Check the count without a collection

If you already know the two files should yield 155 distinct test IDs, the final job only needs the XML reports and `shardproof-junit.pyz` from beta 12 or later. You can skip the collection command above.

```bash
python -IS ../shardproof-junit.pyz --reports first.xml second.xml --shards 2 --expected-count 155 --strict
python -IS ../shardproof-junit.pyz --reports first.xml reversed.xml --shards 2 --expected-count 155 --strict
```

The first check passes. The second reports 155 records, 154 unique IDs and one cross-job duplicate. It exits with 1. The difference of −1 tells us the total is short. Only the independent plan above can name the omitted test.

## Optional replay with Shardproof recording and local workers

This is the original experiment. Use a fresh checkout of the same archive with no `.test_durations` file. Each job runs two local xdist workers.

```bash
python -m pip install "pytest-shardproof[parallel]==0.1.0b1" pytest-xdist==3.9.0
power=sympy/core/tests/test_power.py
numbers=sympy/core/tests/test_numbers.py
python -m pytest_shardproof collect --shards 2 --output plan.json -- "$power" "$numbers"

run_group() {
  python -m pytest -q --disable-warnings -n 2 --splits 2 --group "$1" \
    --splitting-algorithm least_duration --shardproof-manifest plan.json \
    --shardproof-output "$2.json" --junitxml "$2.xml" "$3" "$4"
}

run_group 1 first "$power" "$numbers"
run_group 2 second "$power" "$numbers"
python -m pytest_shardproof verify --manifest plan.json --reports first.json second.json --strict
```

Expect `PASSED` with 155 unique IDs across the two reports.

## Reverse the order in job 2

Keep the first job's report and the same plan. Save the new result separately.

```bash
run_group 2 reversed "$numbers" "$power"
python -m pytest_shardproof verify --manifest plan.json --reports first.json reversed.json --strict
```

The pytest job exits with code 0. Verification now exits with code 1 and reports `MISMATCH`. The two jobs still account for 153 passes, one skip and one expected failure. Only 154 of the 155 planned IDs appear.

## Why the totals match

[test_power.py](https://github.com/sympy/sympy/blob/sympy-1.14.0/sympy/core/tests/test_power.py#L55) and [test_numbers.py](https://github.com/sympy/sympy/blob/sympy-1.14.0/sympy/core/tests/test_numbers.py#L1493) each define a different `test_issue_3449`. In [pytest-split 0.11.0](https://github.com/jerry-git/pytest-split/blob/0.11.0/src/pytest_split/algorithms.py#L63-L70), `least_duration` uses stable sorts by the string representation of each test and by duration. These tests tie on both keys. Changing their collection order changes the assignment.

Search the JUnit XML files for `test_issue_3449` and compare the `classname` attributes. Both `first.xml` and `reversed.xml` contain the case from `test_power`. Only `second.xml` contains the case from `test_numbers`.

In CI, keep the same ordered file list, random seed and duration data across jobs. See [pytest-split #109](https://github.com/jerry-git/pytest-split/pull/109) for the upstream discussion.
