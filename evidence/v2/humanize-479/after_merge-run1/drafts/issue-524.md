<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

Thanks for the report. We re-ran the scenario from this issue against specific commits of python-humanize/humanize (each version below is an exact commit; the runs were isolated and offline).
- `i524_s3`: 4.15.0: INCONCLUSIVE; 4.16.0: INCONCLUSIVE; pre-fix: INCONCLUSIVE; fix: INCONCLUSIVE; 4.17.0: INCONCLUSIVE
- `i524_s5`: 4.15.0: INCONCLUSIVE; 4.16.0: INCONCLUSIVE; pre-fix: INCONCLUSIVE; fix: INCONCLUSIVE; 4.17.0: INCONCLUSIVE

The reported behaviour was still measured on versions that contain #479, so this does not look resolved by that change.
