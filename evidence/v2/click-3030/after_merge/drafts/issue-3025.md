<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

Thanks for the report. We re-ran the scenario from this issue against specific commits of pallets/click (each version below is an exact commit; the runs were isolated and offline).
- `i3025_s1`: 7.1.2: returned None (NoneType); 8.0.1: returned None (NoneType); 8.2.1: returned None (NoneType); reported-9caedb92: returned False (bool); 8.2.2: returned False (bool); pre-fix: returned False (bool); fix: returned None (NoneType); reported-10b77f98: returned None (NoneType); 8.3.0: returned None (NoneType); 8.3.1: returned None (NoneType)

With #3030 the scenario above behaves as expected on every tested version that contains the change. If your case differs from this scenario, please share a minimal example.

Related: i3024_s1 / i3025_s1, i3024_s5 / i3025_s1 use the same configuration.
