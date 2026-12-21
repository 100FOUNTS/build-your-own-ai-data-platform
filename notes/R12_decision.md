# R12 release decision

Keep SFT for this pilot. This was the Qwen3-0.6B run on CPU with LoRA, four SFT steps and six DPO steps.
Training and scoring took 19.6 seconds after loading the cached model on the review host. The full
configuration is in `reports/r12/run.json`.

| Frozen measure | Base | SFT | DPO |
|---|---:|---:|---:|
| Technician preference | 10/12 | 10/12 | 10/12 |
| Arithmetic accuracy | 3/8 | 4/8 | 4/8 |
| Mean reward margin vs SFT | 0.00449 | 0 | 0.24576 |
| Mean pair KL vs SFT, nats | 0.0000022 | 0 | 0.000466 |

DPO gained zero percentage points with a paired interval of [0, 0], so its lower bound misses the
strictly positive gate. The arithmetic delta is zero and passes the −0.05 floor. Pair KL passes the
0.15 ceiling. The training margin rose on some batches and the frozen margin rose, while accuracy
stayed flat. That is movement in the score gap without evidence of more correct choices. With eight
arithmetic rows, one miss is already larger than the allowed regression.

The cleaned votes retained 19 pairs. Thirteen chosen answers were longer by words and 16 by tokens.
The preference labels may reward keeping observed details, but a model could also learn to prefer
verbosity. I would collect matched-length alternatives from another shift, keep those prompts out of
training, and add a larger regression set before revisiting the decision. Keep the exact base revision
and the SFT adapter ready for rollback. Reverting only the DPO adapter should restore the SFT reference.
