# R14 reference handoff to Inés

The package contains a CPU ONNX model and the validation threshold with their own digests. I used the two-thread training loop in the reference and one ONNX Runtime intra-op and inter-op thread for inference. I measured batch size one after 20 warm-up calls and kept 120 measured calls. The size is the ONNX file's byte length.

| Check environment | FP32 bytes | INT8 bytes | FP32 p50 / p95 (ms) | INT8 p50 / p95 (ms) |
|---|---:|---:|---:|---:|
| Apple Silicon, native | 45,804 | 23,661 | 0.193 / 0.201 | 0.127 / 0.131 |
| Linux ARM64 container | 45,804 | 23,661 | 0.167 / 0.172 | 0.112 / 0.116 |
| Linux amd64 container under emulation | 45,804 | 23,661 | 0.455 / 0.473 | 0.530 / 0.542 |

Both models scored 100% on the validation archive at 0.5. The INT8 model also scored 100% across the separate nominal, lighting and camera fixtures on these runs. The acceptance runs sent at least 95% of blurred and unknown frames to review and issued a decision on at least 90% of nominal frames. This tells us about the simulator. We would still need actual seals, technician labels and a measured service target before a bench trial.

Use `report.json`'s threshold for the INT8 build. It minimizes the validation cost at 20 units for a miss and 1 for a false stop. The bench can try a lower or higher cost to see the trade-off on its own validation frames, before looking at a final comparison set. Use INT8 for the small package in a shadow trial if the line PC meets its latency target. Keep FP32 for comparison, because the timing ran the other way under amd64 emulation.

For a rehearsal use the Python functions from `ml.seal_vision` after `train`. Give the installer the output `int8.onnx` and the threshold, keep the printed digest separately from the package, and pass that trusted digest into `activate`. For a second version use a new ID and retain the first. Apply `load(store)(frame)` to a known sound, cracked and unusable frame. On failed checks call `rollback(store)` and repeat those three observations. A mismatched manifest, edited threshold or corrupt model leaves the last working release in service. The automated check includes an actual model swap and also tests a corrupt rollback target.
