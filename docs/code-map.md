# Code map

The command-line tool `rr` has two entry points. `rr investigate` audits the reports around a merged PR (V2, the
[investigation guide](v2.md)). `rr plan` checks whether one existing regression test catches one bug report (V1, the
[test replay architecture](architecture.md)). The [README](../README.md#architecture) has the flow diagram.

| Part | Code | Responsibility |
| --- | --- | --- |
| GitHub reader | [GitHub client](../src/regression_replay/investigate/github.py) · [Discovery](../src/regression_replay/investigate/discovery.py) | Read approved GitHub paths and save snapshots for offline replay. |
| Model calls | [SIE client and budget](../src/regression_replay/investigate/sie.py) · [Ranking](../src/regression_replay/ranking.py) | Record model, latency, usage and how each result affected the plan. |
| Experiment builder | [Extraction](../src/regression_replay/investigate/extract.py) · [Templates](../src/regression_replay/investigate/templates.py) | Turn supported inputs into tests. Record why other cases could not run. |
| Approval and execution | [Policy](../src/regression_replay/policy.py) · [Sandbox](../src/regression_replay/sandbox.py) · [Runner](../src/regression_replay/investigate/execute.py) | Bind approval to the plan, isolate the run and validate its output. |
| Decisions | [Investigation outcomes](../src/regression_replay/investigate/outcomes.py) · [Test verifier](../src/regression_replay/verify.py) | Apply fixed rules to the observed behaviour and flag conflicting evidence. |

Where each SIE model is called is listed in the [README](../README.md#superlinked-sie-integration) and in
[sie-integration.md](sie-integration.md).
