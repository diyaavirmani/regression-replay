Workflow: Maintainers manually check whether a passing test would have caught the original bug.  
Input: A bug report or review comment, the repository and two commit IDs.  
Action: The current prototype discovers and ranks candidate tests. The planned runner will replay the same test on both revisions.  
Proof: The current output shows the candidate pool and ranking. Verification requires matching execution evidence from both revisions.

# Regression Replay

**Track 2 · Agentic Engineering | Work in progress, 4 December 2026**

The first milestone is test selection. The next milestone is to distinguish a test that catches the reported bug from one that already passed. This prototype does not run repository code or verify a fix. Every ranking explicitly returns `unverified` and zero tests executed.

## Run locally

Use Python 3.10 or newer. The starter uses the Python standard library. From the extracted project folder, run

```bash
python3 -m unittest discover -s tests -v
python3 rank.py "A null inside an Extended JSON wrapper should report the record and field"
python3 rank.py "A null next to a wrapper was silently dropped"
```

The two example reports come from different symptoms of [Kestra issue #216](https://github.com/kestra-io/plugin-mongodb/issues/216). Both use the same 36 method names in [LoadExtendedJsonTest.java](https://github.com/kestra-io/plugin-mongodb/blob/d7a43e9ca97d0b07470f140fc4a6a1abb3a985ff/src/test/java/io/kestra/plugin/mongodb/LoadExtendedJsonTest.java) at commit `d7a43e9`. The offline baseline uses BM25 on words from method names. It gives different first choices for the two reports. These are development checks on one PR. They do not count as independent demo cases.

## Discover tests in a reviewed Java class

```bash
python3 discover.py path/to/ExampleTest.java > candidates.json
python3 rank.py "Describe one observable symptom" --pool candidates.json
```

The scanner handles common zero-argument JUnit methods annotated with `@Test` in a single class with a package statement. It is a lightweight text scanner. Do not rely on it to resolve nested classes, generated tests, parameterized tests or every Java syntax form. Before a future runner launches a test, validate the selector against real collection output.

## Compare with SIE

The optional `--sie` flag calls [SIE Score](https://superlinked.com/docs/reference/api#post-v1scoremodel) with [Qwen3 Reranker 4B](https://superlinked.com/models/qwen-qwen3-reranker-4b) by default. The adapter has only been tested with a simulated response. No hosted model results are included.

If you choose the hosted run, configure `SIE_API_KEY` privately in your environment. Only use approved public inputs. This sends the symptom, fully qualified method IDs and their split names to SIE Serverless and may consume credits.

```bash
python3 rank.py "A null inside an Extended JSON wrapper should report the record and field" --sie
```

The command ranks the same set twice, identifies the model, and records ranking time. A missing key, duplicate ID, missing result or failed request ends the comparison. A keyword-only result is never presented as an SIE result.

## What remains

- Add assertion snippets and relevant fixture setup for comparable inputs across rankers. Keep expected labels separate.
- Start the isolated JUnit runner on Kestra #231. Require approval before copying test-only changes. Bind the same test file hash, selector, revision IDs and toolchain to fresh XML from each run.
- Verify only an expected behavioral failure followed by a pass. Two passes permit one alternative. Stop on skipped, stale, inconsistent or unrelated failures. Save an audit trail and demonstrate a refused shared write.
- Develop the pytest adapter with Humanize #354. Keep #479 held out until the approach is fixed.
- Complete the three main cases in [the case manifest](docs/cases.json), record real measurements in [the results sheet](docs/measurements.csv), and follow the [submission checklist](docs/submission.md).

## License and permission

Released under the [MIT License](LICENSE).

Superlinked has permission to republish this project as an example.
