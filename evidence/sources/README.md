# Approved test sources (content-addressed)

Each file is the exact test source a recorded replay ran on both revisions, named by its SHA-256. `rr recheck` and `benchmarks/recheck.py` use a file only when its content hashes to its name and that hash equals the run's recorded `test_file_sha256`. They read the whole failing statement from it, so a re-check never depends on the first line saved in the record.

Copied unchanged from the upstream repositories at the candidate revision of each replay:

| File | Repository (licence) | Candidate revision | Path |
|---|---|---|---|
| `1b9cdf76249080e9....py` | python-humanize/humanize (MIT License) | `318888db38ac` | `tests/test_time.py` |
| `6c8355994ecc962e....java` | kestra-io/plugin-mongodb (Apache License 2.0) | `69195f1de8f9` | `src/test/java/io/kestra/plugin/mongodb/OutputsSizeWarningTest.java` |
| `a6a1f73a7481f06b....java` | kestra-io/plugin-mongodb (Apache License 2.0) | `d7a43e9ca97d` | `src/test/java/io/kestra/plugin/mongodb/LoadExtendedJsonTest.java` |
| `c0c824cd81c93edd....py` | python-humanize/humanize (MIT License) | `08cf2c3026cf` | `tests/test_number.py` |
