<!-- DRAFT for a maintainer to edit. Not posted anywhere by Regression Replay. -->

Thanks for the report. We re-ran the scenario from this issue against specific commits of pallets/click (each version below is an exact commit; the runs were isolated and offline).
- `i3054_s2`: 7.1.2: returned None (NoneType); 8.0.1: returned None (NoneType); 8.2.1: returned None (NoneType); reported-9caedb92: returned 'False' (str); 8.2.2: returned 'False' (str); pre-fix: returned 'False' (str); fix: returned 'False' (str); reported-10b77f98: returned 'False' (str); 8.3.0: returned 'False' (str); 8.3.1: returned 'False' (str)
- `i3054_s1`: not executed (the configuration uses features the safe template cannot express: callback= is not supported by the click_option template; is_eager= is not supported by the cli)

The measurements show what each version does, but the expected behaviour for this configuration is disputed in the discussion. Could a maintainer confirm the intended behaviour (or the supported usage)?
