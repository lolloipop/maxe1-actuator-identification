# OFFLINE_SYNTHETIC — NOT ROBOT DATA

Files here were produced on 2026-12-02 by replaying
`tests/fixtures/SYNTHETIC_TEST_FIXTURE_maxe1log0_raw.jsonl` (a deterministic, fault-injected
byte stream following the *declared* MAXE1-LOG/0 protocol) through `scripts/gate1_receive.py`,
then checking it with `scripts/validate_gate1_capture.py --expect commanded`.

They demonstrate that the parser, error rows and validator behave as specified. They are
NOT evidence that the CM-550 emits this format, and must never be used as actuator data.
