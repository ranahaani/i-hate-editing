# Agent cost and latency

| fixture | runs | wall p50 (s) | wall p95 (s) | transcribe p50 (s) | render p50 (s) | verify p50 (s) | cost / run | turns (mean) | output tokens (mean) | cache read (mean) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| F01_clean_single_take | 1 | 98.6 | 98.6 | 3.6 | 1.5 | 3.4 | $0.4326 | 14.0 | 7,453 | 307,422 |
| F02_retake_at_file_boundary | 1 | 121.8 | 121.8 | 7.2 | 1.6 | 3.3 | $0.5546 | 20.0 | 9,474 | 395,492 |
| F03_false_start_inside_take | 1 | 152.1 | 152.1 | 3.2 | 2.1 | 6.3 | $0.5387 | 19.0 | 7,508 | 377,190 |
| F04_fillers_and_dead_air | 1 | 87.9 | 87.9 | 6.3 | 1.5 | 2.9 | $0.4683 | 12.0 | 6,854 | 272,567 |
| F05_repeated_word_at_join | 1 | 110.9 | 110.9 | 4.7 | 7.9 | 7.4 | $0.5032 | 17.0 | 8,046 | 410,234 |
| F06_stitch_head_and_tail | 1 | 125.7 | 125.7 | 3.9 | 1.6 | 6.4 | $0.4798 | 17.0 | 7,603 | 362,100 |
| F07_short_mid_clause_pause | 1 | 135.7 | 135.7 | 2.7 | 1.6 | 4.7 | $0.4579 | 14.0 | 7,465 | 295,523 |
| F08_negation_trap | 1 | 118.7 | 118.7 | 2.6 | 1.4 | 2.6 | $0.5111 | 18.0 | 8,495 | 381,463 |
| F09_rotated_phone_footage | 1 | 125.9 | 125.9 | 3.3 | 1.2 | 0.2 | $0.5559 | 22.0 | 9,780 | 485,329 |
| **overall** | 9 | 121.8 | 152.1 | 3.6 | 1.6 | 3.4 | $0.5002 | 17.0 | 8,075 | 365,258 |

- Agent cost per full eval (one run of each of 9 fixtures): **$4.5021**; all recorded runs: $4.5021
- Judge cost: none (no judge cost recorded in evals/judge_cache)
- Captions cost: none (not recorded: evals/task_prompt.md tells the agent not to run captions)
- Percentiles are nearest-rank; with one run per fixture, p50 = p95 = that run.
- Stage seconds are the agent's Bash calls for that stage; transcribe and pack often ran in one call, so transcribe includes pack there.
