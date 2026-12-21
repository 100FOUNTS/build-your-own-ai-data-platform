# Area capstones

Pick the area closest to the job you want. Each capstone is a short piece of work from the same fictional
company as the modules. Aim for a handoff a teammate can run and a ten-minute demo you can give in an
interview. Each brief estimates 4–6 hours once your local tools are set up.

| Area | What you hand over |
|---|---|
| [Data](data.md) | A work-order dataset with a contract, a delivery SLA and evidence from replay. |
| [Models](models.md) | A recommendation on whether to replace the current model, backed by a fair comparison. |
| [Applications](applications.md) | A read-only assistant feature with citations, permission checks and repeatable evals. |
| [Platform](platform.md) | An inherited service with a safer release, an alert and a practised rollback. |
| [Industrial](industrial.md) | An offline inference package with CPU measurements and a failure plan. |

## Get started

From the repository root, run the following. Replace `data` with your area slug as needed.

```sh
make capstone                          # list the areas
make capstone AREA=data                # create the empty templates
make capstone-check AREA=data          # check form and evidence
make capstone-check AREA=data RUN=1    # also run the evidence commands
```

`start` creates a folder such as `capstones/data/` with four empty Markdown templates. Run it again if a
template is missing. It preserves existing files. Reuse your own module work or `make borrow N=...` if
you have a saved local snapshot. Each brief gives a starting point you can use with just that area's work.
Keep new work and small demo artifacts in your capstone folder. Use synthetic or repository-provided
data and leave out secrets, model weights and machine-specific paths from the handoff.

## Hand it over

| File | What goes in it |
|---|---|
| `README.md` | Scope, steps to reproduce, your result and its limits. Include any setup a reviewer needs. |
| `DECISION.md` | The context, options, your decision and what you give up. The Models capstone uses this as its decision memo. |
| `DEMO.md` | Setup, a timed walkthrough and a failure and recovery step. Explain what the reviewer should see. |
| `EVIDENCE.md` | One file or command per bullet under `## Evidence`. Link the artifacts that support your claims. |

Write a short explanation under every heading in the first three files. In `EVIDENCE.md`, use these two forms.
The paths and command below illustrate the format. Use the files and checks from your own work.

```markdown
- file: capstones/data/replay-report.csv
- command: uv run python capstones/data/verify_replay.py
```

File paths are relative to the repository root. The checker looks for regular files inside the checkout.
Commands run from the repository root when you pass `--run`. Use one executable and its arguments on each
line. Quotes work for arguments with spaces. Put pipelines or other shell logic in a script and list the
script command. Each command has 60 seconds and must exit with code 0. Start any local services before
running the check. Only run evidence commands you have read and trust.

The check looks for filled sections, placeholder text such as `TODO` or `TBD`, and evidence entries. It
records the result in `learning.json`. It checks form and evidence. Use the brief's rubric to assess the
quality of the work. When you show the project, name what you built, the local conditions you measured
and the parts you still would need to prove at a real site.
