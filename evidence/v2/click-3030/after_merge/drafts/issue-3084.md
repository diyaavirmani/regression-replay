<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

Thanks for the report. We re-ran the scenario from this issue against specific commits of pallets/click (each version below is an exact commit; the runs were isolated and offline).
- `i3084_s1`: not executed (no version where the problem occurs is among the investigated versions)
- `i3084_s2`: not executed (no version where the problem occurs is among the investigated versions)
- `i3084_s3`: not executed (no version where the problem occurs is among the investigated versions)
- `i3084_s4`: not executed (the configuration uses features the safe template cannot express: shares the destination 'livereload' with another option (the template runs one option))
- `i3084_s5`: not executed (the configuration uses features the safe template cannot express: shares the destination 'build_type' with another option (the template runs one option))
- `i3084_s6`: not executed (no version where the problem occurs is among the investigated versions)
- `i3084_s7`: not executed (the configuration uses features the safe template cannot express: type=click.Path(exists=True) (only str, int, float and bool are supported))

This configuration is outside what our safe templates can express, so it was not executed. A maintainer-written regression test would cover it.
