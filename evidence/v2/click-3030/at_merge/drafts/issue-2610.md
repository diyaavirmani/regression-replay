<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

Thanks for the report. We re-ran the scenario from this issue against specific commits of pallets/click (each version below is an exact commit; the runs were isolated and offline).
- `i2610_s1`: not executed (the configuration uses features the safe template cannot express: type=frozenset (only str, int, float and bool are supported); flag_value=frozenset() is not a )

This configuration is outside what our safe templates can express, so it was not executed. A maintainer-written regression test would cover it.
