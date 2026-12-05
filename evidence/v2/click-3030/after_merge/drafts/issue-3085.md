<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

Thanks for the report. We re-ran the scenario from this issue against specific commits of pallets/click (each version below is an exact commit; the runs were isolated and offline).
- `i3085_s1`: 7.1.2: returned 'Default' (str); 8.0.1: returned 'Default' (str); 8.2.1: returned 'Default' (str); reported-9caedb92: returned 'Default' (str); 8.2.2: returned 'Default' (str); pre-fix: returned 'Default' (str); fix: returned 'Default' (str); reported-10b77f98: returned 'Default' (str); 8.3.0: returned 'Default' (str); 8.3.1: returned 'Default' (str)

The scenario above behaved the same on the version you called bad and the version you called good, so it may not match your case.

A related configuration from this report (`i3085_s1_given`) changed behaviour at #3030: pre-fix returned 'Flag' (str); fix exited 2 before receiving a value: Error: Option '--name' requires an argument. A maintainer should confirm whether that change is intended.
