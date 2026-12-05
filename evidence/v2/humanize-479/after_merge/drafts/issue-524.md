<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

Thanks for the report. We re-ran the scenario from this issue against specific commits of python-humanize/humanize (each version below is an exact commit; the runs were isolated and offline).
- `i524_s3`: 4.15.0: raised OverflowError: cannot convert float infinity to integer; 4.16.0: raised OverflowError: cannot convert float infinity to integer; pre-fix: raised OverflowError: cannot convert float infinity to integer; fix: raised OverflowError: cannot convert float infinity to integer; 4.17.0: raised OverflowError: cannot convert float infinity to integer
- `i524_s5`: 4.15.0: raised OverflowError: cannot convert float infinity to integer; 4.16.0: raised OverflowError: cannot convert float infinity to integer; pre-fix: raised OverflowError: cannot convert float infinity to integer; fix: raised OverflowError: cannot convert float infinity to integer; 4.17.0: raised OverflowError: cannot convert float infinity to integer

The measurements show what each version does, but the expected behaviour for this configuration is disputed in the discussion. Could a maintainer confirm the intended behaviour (or the supported usage)?
