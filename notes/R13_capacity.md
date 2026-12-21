# R13 capacity and recovery decision

Use one four-slot replica with continuous batching and prefix reuse for a small pilot if the real
prompt mix matches this test. Keep a second box available for a cold or changing workload. The run used
llama.cpp b12061, Qwen3-0.6B Q8_0, 4 CPU threads, 4096 context tokens, a 128 MiB prompt cache budget
and 24 output tokens on the review Mac. The capacity rule uses six requests/s peak, p95 at most 2,000 ms,
zero errors and 30% headroom.

Each table cell is successful requests/s and request p95 in ms. Each setting completed 96 measured requests.

| Slots, batching, cache | 1 client | 2 clients | 4 clients | 8 clients | First saturation | Safe rate and replicas |
|---|---:|---:|---:|---:|---:|---|
| 1, on, off | 3.58 / 286 | 3.95 / 546 | 4.03 / 996 | 4.02 / 1,993 | 4 | 2.82 req/s, 3 |
| 4, on, off | 3.98 / 256 | 4.36 / 461 | 4.94 / 817 | 4.95 / 1,622 | 2 | 3.47 req/s, 2 |
| 4, off, off | 3.99 / 254 | 4.39 / 460 | 4.93 / 813 | 4.94 / 1,634 | 2 | 3.46 req/s, 2 |
| 4, on, on | 7.45 / 137 | 9.05 / 228 | 14.09 / 301 | 13.59 / 598 | 8 | 9.86 req/s, 1 |

The first-small-gain rule can flag level 2 even if a later level improves. The full curve matters.
The cache-enabled run recorded 15,056 reused tokens, and the three no-cache runs recorded zero.
Continuous batching alone made little difference on these near-identical request lengths. I would rerun
with variable response lengths and scheduled arrivals and compare queue time. The CPU test cannot
predict GPU kernel time, memory limits or cross-device communication in vLLM or SGLang.

Rank 2 was killed after one committed epoch of a three-rank job. The launcher exited 1, the published
checkpoint stayed byte-identical, and epoch 1 resumed with model and optimizer state. All nine traces
matched the uninterrupted job, with 24 unique samples per epoch. The saved evidence shows each rank's
local loss. The check also exercises two and four ranks. The fallback on repeated failure is to stop
the group and retain the last verified checkpoint.

In DDP each of four ranks holds the three regression parameters and their gradients and momentum.
An equal-size conceptual FSDP shard of a large divisible layer gives each rank about a quarter of that
persistent state. The forward pass gathers parameters by layer. Backward gathers again if the layer
was resharded, then reduces and scatters the gradient so each optimizer shard can update. Gather
buffers and activations still count toward peak memory. A complete checkpoint can gather a full copy
or have the ranks publish their own shards against one committed manifest. On GPU hardware, compare
peak memory and step throughput under DDP and FSDP with an equal global batch, and rehearse restore
from the sharded checkpoint before changing the training job.
