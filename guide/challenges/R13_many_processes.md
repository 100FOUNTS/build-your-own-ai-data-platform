# Challenge R13 — Serve many, train across processes

⏱ 6–8 h · Extends **module 17** · Services: local llama-server for your measurements, none for the check · Check: `make challenge-13`
**Tools:** llama.cpp, HTTP, PyTorch, torchrun, Gloo.
**Mode:** solo, guided or walkthrough — see [modes](../modes.md) · set it with `/mode R13 <mode>`

## The request

> Voice note from Marta, who schedules the receiving desks. When two shifts overlap, everyone opens
> the handoff assistant at once. The first answer comes back quickly and the last desk sits waiting.
> I can borrow another box for the overlap, if we know it helps. Also tell me what we'd lose if the
> training job's least reliable worker disappeared again.

1. What counts as a slow answer and how many requests arrive together?
2. What part of the prompt repeats? Do the desks use one shared model?
3. How much training can we afford to replay after a worker dies?

<details><summary>Marta's follow-up</summary>

Use a peak of six requests per second and an end-to-end p95 target of 2,000 ms. A usable load point has
zero failed requests. Leave 30% of measured capacity spare per replica. Everyone uses the same instructions
and adds a short entry from their own desk. We can replay work since the previous epoch checkpoint.
Bring back the measured limits before we schedule another box.

</details>

## What you will build

- A load generator for the native llama-server completion API, raw request measurements and a capacity
  plan. Measure how many concurrent requests one replica can handle at different slot, batching and cache settings.
- A small CPU training job with 2–4 processes. Kill a worker, restart the group from its last committed
  epoch, and compare its losses and model with an uninterrupted run.

## Why this challenge exists

A server can answer one request quickly and still fall over at shift change. Batching can do more work
per second while some requests wait longer. A cache saves only the work it can reuse. In training, more
processes can mean repeated samples or a restart that quietly starts the optimizer over. Both jobs need
evidence from the whole run.

## Concepts

- **Slots and continuous batching.** A slot keeps state for one active request. Continuous batching
  lets requests join or leave the scheduled work as generation advances. More slots also reserve or
  compete for more KV-cache space. Extra clients can queue.
- **Prefix reuse.** Matching prompt tokens can reuse their key/value state, saving prefill work. The
  changing suffix and subsequent generated tokens still cost work. Compare with identical prompts,
  output limits and hardware.
- **Other serving engines.** vLLM schedules active requests with KV storage in blocks and can share
  blocks for matching prefixes. SGLang uses a radix tree to find and reuse token prefixes across
  requests. Both tackle the scheduling and reuse problems you can see with llama-server.
- **Saturation and headroom.** Look for the first missed SLO or small throughput gain at higher
  concurrency. That marks a measured limit for this workload. Leave spare capacity for bursts and
  longer requests.
- **DDP and Gloo.** DistributedDataParallel keeps a full model on each rank and synchronizes gradients.
  Gloo provides local CPU collectives. The ranks each need their own data shard and the same number of
  steps. With equally sized batches, the mean rank gradient equals the gradient on the combined batch.
- **FSDP.** Fully Sharded Data Parallel can shard parameters, gradients and optimizer state. Ranks
  gather parameters for computation and reduce-scatter gradients. Wrapping and prefetch choices trade
  peak memory against communication. The executable exercise uses CPU DDP. Work through the FSDP
  memory and communication comparison on paper.
- **Checkpoint boundary.** The model, momentum and next epoch describe one committed state. A crash
  can take down the worker group. Publish a complete checkpoint with one writer and restart the group
  from the same boundary.

## The contract

### Serving and capacity

Expose these two functions in `services/edge/capacity.py`:

- `measure(url, prompts, concurrency, cache_prompt, n_predict, timeout_s) -> dict`. Given a server
  origin, a nonempty list of prompt strings and positive request limits, send one request per item
  including repeated strings. Run up to `concurrency` requests in flight. Use `POST /completion`
  with `prompt`, `stream: false`, the supplied `cache_prompt` and `n_predict` values, and
  `temperature: 0`. Use `timeout_s` as the HTTP timeout in seconds. Make no retries.
- Return `{"concurrency": concurrency, "requests": [...]}`. Each request row has `index` (zero based
  in the input), `start_s` and `end_s` (monotonic seconds from one origin per run, from dispatch to
  completion), `status` and token counts `generated_tokens`, `prompt_tokens`, `cached_tokens`.
  For HTTP 200, read the nonnegative integer counts from `timings.predicted_n`, `timings.prompt_n`,
  `timings.cache_n` respectively. The second count is freshly processed prompt tokens. Keep
  non-200 HTTP statuses as received. Use status 0 for a transport failure, timeout or malformed 200
  response. Set all three counts to zero for any failure.
- `capacity_plan(runs, slo_ms, peak_rps) -> dict`. A run is one result from `measure`. Each level has a
  different positive concurrency and nonzero elapsed time. Sort the curve by concurrency. Return a
  `curve` row with `concurrency`, `p95_ms`, `requests_per_s`, `generated_tokens_per_s`, `error_rate`
  and `passes` for every level. Use successful requests (status 200) for nearest-rank p95
  (rank ceil(0.95 × successes), one-based), or null if all failed. The duration for rates is the
  latest end minus earliest start across **all** requests. `error_rate` is the failed fraction.
  `passes` requires zero failures and p95 no higher than `slo_ms`.
- The plan also has `saturation_concurrency`: the first level that fails the SLO or has a
  successful request rate less than 110% of the previous level's rate. Use null if neither happened.
  Independently select the SLO-passing level with the highest successful requests/s for
  `recommended_concurrency`, breaking ties toward lower concurrency. Multiply its rate by 0.7
  for `safe_rps_per_replica`, then round `peak_rps / safe_rps_per_replica` up for `replicas`.
  If no level passes, return null for the recommendation and replica count, and zero safe rate.

Give your load generator a CLI, `python -m services.edge.capacity`, that takes
`--url`, `--prompts` (JSON array of strings), `--levels` (space-separated concurrency levels),
`--n-predict`, `--timeout`, `--slo-ms`, `--peak-rps`, `--cache` or `--no-cache`, and `--out`.
Before timing each level, send a warm-up batch and keep it outside the measured rows. Save JSON
with `runs`, `plan`, `url`, `cache_prompt`, `n_predict`, `timeout_s`, `slo_ms` and `peak_rps`.
Record the server settings next to the resulting files.

### Distributed training

Run `experiments.distributed.train` as a module under `torchrun` using **CPU DDP with Gloo**.
Accept `--data PATH --out DIR --epochs N --seed N`, plus `--resume` and `--pause-after N`.
The data is a JSON array of `{"id": string, "x": [number, number], "y": number}` with unique IDs.
The sample count is a positive multiple of twice the world size. Repeat the run with two, three and
four ranks using the same interface.

- Train one two-input linear regression with a bias, CPU float64, initial weight `[0.25, -0.125]`
  and bias `0.0`. Each rank uses batches of two, mean squared error, SGD with learning rate
  `0.1` and momentum `0.7`. Use a deterministic epoch-dependent shuffle based on `--seed`.
  Across all ranks, each epoch must visit every sample exactly once.
- For every rank and zero-based epoch write `rank-RANK-epoch-EPOCH.json` under `--out`. Include
  `batches` (ordered lists of sample IDs in step order), `loss` (mean local batch loss **before**
  updates), and final rank `weight` (two numbers) and `bias` (one number) for that epoch.
- At the end of each epoch publish `checkpoints/latest.pt` under `--out`. Rank 0 is the sole
  checkpoint writer. Write to a temporary file in the same directory and atomically rename it onto
  the final path once complete. The checkpoint must be loadable with `torch.load(..., weights_only=True)`
  and include `next_epoch` (the number of committed epochs), `model` (the unwrapped linear layer's
  state dictionary), and enough optimizer state to continue momentum.
- `--pause-after N` pauses all ranks after N completed epochs, once the checkpoint and traces are
  visible. Each rank writes `ready-rank-RANK.json`, containing its real process ID under `pid`, then
  waits until stopped. Write a newline at the end of the marker. The check kills a nonzero rank.
- Relaunch with the same data, seed and world size and `--resume`. Continue at `next_epoch` up to
  the total `--epochs`, preserving earlier traces. Every per-rank sample order and loss, and final
  parameters, must match the uninterrupted run to within `1e-9` for numbers. Mid-epoch work can be
  replayed after failure. Have a new output directory for each fresh run.

## Your task

1. **Set up.** Use `uv sync --locked` for the host tools. On an Intel Mac or a Linux/WSL2 install
   without the needed PyTorch wheel, run `make local-ml-build` and use the CPU container for training
   and checks. Open a shell with
   `docker compose --profile local-ml run --rm --user "$(id -u):$(id -g)" local-ml bash`
   and use `python` for commands below prefixed with `uv run python`. Keep the real llama-server and
   its load generator on your host so loopback points to the same machine. If only the CPU container
   has PyTorch, install just httpx for the host client with
   `uv run --no-project --with httpx==0.28.1 python -m services.edge.capacity …`.
2. **Start with a single request.** Run `make edge-setup` for module 17's pinned llama.cpp. Use your
   exported GGUF or the [pinned Qwen3-0.6B Q8 GGUF](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/blob/23749fefcc72300e3a2ad315e1317431b06b590a/Qwen3-0.6B-Q8_0.gguf)
   (Apache-2.0). Start a separate native server for this experiment. The completion endpoint sees
   the plain fixture prompts and has no output grammar. Use a free loopback port for `PORT`
   (8092 is an example) and the path to your GGUF for `GGUF`.

   ```sh
   PORT=8092
   GGUF=models/plt02/notes-Q4_K_M.gguf
   .tools/llama.cpp/bin/llama-server -m "$GGUF" --host 127.0.0.1 --port "$PORT" \
     -c 4096 -np 1 -t 4 --device none --fit off --cont-batching --cache-ram 128 --slots
   ```

   From another terminal, check `curl http://127.0.0.1:8092/health` and inspect `/props` and
   `/slots`. Record actual slots and model settings. Implement `measure`, check one completion's
   timing fields and then look at `/slots` while requests overlap.
3. **Sweep concurrency.** Use the same workload once per setting with `--levels 1 2 4 8`:

   ```sh
   uv run python -m services.edge.capacity --url http://127.0.0.1:8092 \
     --prompts platform/challenges/r13/prompts.json --levels 1 2 4 8 \
     --n-predict 24 --timeout 15 --slo-ms 2000 --peak-rps 6 \
     --no-cache --out reports/r13/one-slot.json
   ```

   Restart the server for each setting. Compare one slot above with four slots and continuous
   batching on, then four slots with `--no-cont-batching`. Use `--no-cache` for those three
   runs. Repeat the four-slot continuous case with `--cache`. Keep the same model, context, CPU
   threads, cache memory cap and workload. Record actual generated and reused tokens, because a
   model can finish early and cache placement can differ between slots. Repeat points if the tail
   is noisy. Save each run under a separate filename. Draw or tabulate successful requests/s
   versus p95 and show output tokens/s and errors alongside. Mark saturation and the recommended
   point. This is a closed-loop test with bounded concurrency. Explain what queueing, inter-arrival
   bursts or load-balancer overhead it misses.
4. **Compare serving engines.** Look at [vLLM's prefix cache](https://docs.vllm.ai/en/stable/features/automatic_prefix_caching/)
   and [SGLang's RadixAttention](https://docs.sglang.io/). Relate their schedulers and KV reuse to what
   you measured. Bottlenecks on your CPU cannot settle GPU memory limits, tensor parallel scaling,
   kernel efficiency or accelerator throughput. Name the workload you would replay on a GPU and
   the measurements you would take there.
5. **Train and restart.** Build the worker. Start with two ranks, then try three and four. From the
   repo root, set the loopback interface (`lo0` for native macOS, `lo` for Linux, WSL2 and the CPU image).
   Use fresh output directories on each attempt. Keep the rendezvous job local.

   ```sh
   export GLOO_SOCKET_IFNAME=lo
   uv run python -m torch.distributed.run --standalone --nproc-per-node=2 --max-restarts=0 \
     -m experiments.distributed.train --data platform/challenges/r13/samples.json \
     --epochs 3 --seed 77 --out reports/r13/ddp-full
   uv run python -m torch.distributed.run --standalone --nproc-per-node=2 --max-restarts=0 \
     -m experiments.distributed.train --data platform/challenges/r13/samples.json \
     --epochs 3 --seed 77 --out reports/r13/ddp-restart --pause-after 1
   ```

   Once both markers exist, read the PID in `reports/r13/ddp-restart/ready-rank-1.json`. In another
   terminal on the same host, send `kill -KILL PID` to **that** worker. If training inside the CPU
   container, do the pause run as a background job in its interactive shell and send the signal
   inside that shell's PID namespace. Wait for the group to exit nonzero. Rerun the same launch
   command with `--resume` in place of `--pause-after 1`. Compare losses, model state and sample
   coverage to the uninterrupted job. Keep generated checkpoints out of the pull request.
6. **Draw the FSDP version.** For four ranks, draw where the model parameters, gradients and momentum
   live with DDP and where they could live with [FSDP](https://docs.pytorch.org/docs/stable/distributed.fsdp.fully_shard.html).
   Walk one forward/backward step, mark the all-gather and reduce-scatter, and explain how a
   checkpoint would collect or retain shards. Keep activations and temporary gathered parameters
   in your peak-memory estimate. Which test would convince you FSDP is worth the extra communication?

## How you will know you are done

`make challenge-13` drives the client against a scripted local HTTP server, recomputes a capacity plan
from new raw observations, and launches real two-, three- and four-rank jobs. It checks sample coverage,
gradient synchronization against a single optimizer on combined batches, rank-zero atomic checkpointing,
and equivalence after a killed worker and a fresh launch. On the fallback CPU image use
`make challenge-13-cpu`. Show the real llama-server measurements and your FSDP comparison in the review.

## Deliver it

Use the [pull request template](../../.github/pull_request_template.md) for tests, risk and rollback.
In `notes/R13_capacity.md`, give Marta a recommendation with the curve, slot and cache evidence,
saturation, replica count (or evidence that none fits), and what would invalidate your estimate.
Record the killed rank, the last committed epoch and the resumed versus uninterrupted evidence.
Include the FSDP comparison. A reviewer may ask what happens if half the prompts have a new prefix.

## Local versus real

| Here | At work | What changes |
|---|---|---|
| One local llama-server and repeated prompts | A serving pool with mixed request lengths | Replay the arrival rate and cache mix, include queue time and measure tail latency across replicas. |
| Gloo on one CPU host | Accelerator collectives across devices and hosts | Network topology, all-reduce bandwidth and per-rank memory can dominate. |
| Epoch commits to a local file | Shared durable checkpoint storage | Coordinate versions, test recovery from partial uploads, and measure restart time. |

## Your turn (walkthrough mode)

On your own, vary the prompt prefix for half the requests while leaving the request count, server
settings and output cap fixed. Predict the effect on fresh prompt work before running it. Bring the
new token counts and p95, and explain whether Marta's plan still applies.

## Comprehension questions

1. How can four slots improve total throughput and still raise p95?
2. When could prefix reuse leave the SLO unchanged even with a high hit rate?
3. Why can loading the right weights and a fresh optimizer still change the next epoch?
4. What does each FSDP rank need to gather before the forward pass, and why does sharding still leave a memory peak?

## Hints

<details><summary>Follow the timing fields</summary>

Add two prompts with the same opening and a different last sentence. Record freshly evaluated
and reused tokens for each response. Compare both counts with and without cache reuse.

</details>

<details><summary>Reconcile one epoch</summary>

Write the IDs each rank uses in step order. Count across ranks before comparing any losses. Then
consider what optimizer step one process would make if it saw those same batches together.

</details>

<details><summary>Choose the recovery boundary</summary>

Imagine the worker dies just before the checkpoint becomes visible. Ask what the next run can trust
on disk, and what goes wrong if the epoch counter moves before all of that state is durable.

</details>

## Common traps

- Timing only successful responses when computing elapsed run time, or dropping errors before applying the SLO.
- Changing slot count and cache policy together, then attributing the whole difference to one.
- Extrapolating a closed-loop single-replica run straight to an arrival-rate guarantee.
- Letting a sampler pad duplicates silently. Check the union of rank traces.
- Saving only weights, racing multiple checkpoint writers, or restarting one rank while others are in a collective.

## On a real job

Keep the workload and server flags with each curve so someone can size the next release. Rehearse a
worker loss with the same storage system you plan to use. Track the age of the last usable checkpoint
and how long the whole job takes to restart.

→ Back to the [challenges index](README.md)
