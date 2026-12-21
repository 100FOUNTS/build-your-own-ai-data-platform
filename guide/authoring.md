# Writing a module as real work

Modules 0 and 1 pilot three moments. Keep the existing contract and teach it through the work a teammate would receive, diagnose and hand off.

1. **The request.** Name the person asking, the business need, what is unclear, and the time, access or budget constraints. Give two or three questions worth asking and put the answers in a collapsible section. The answers should lead to the contract.
2. **When it breaks.** Give the learner a symptom they can reproduce in a separate sandbox. Test what the repaired system does and ask for a substantive incident note. A reset should rebuild only the sandbox.
3. **Deliver it.** Ask for a short pull request description covering the change, its reason, tests, risk and rollback. Ask for a decision note and give one concrete question a reviewer would ask. The learner writes the note.

Add a **Local versus real** table that maps the local tools to what teams use and explains how the work changes in practice.
Keep incidents optional for the module check and mastery. Record their result through the incident command.

When adding an exercise, register its check, code dependencies, services, area, speed and owned paths in `platform/tools/catalog.py`.
Give a challenge its parent module and include any earlier files it modifies. Update the area map and relevant role paths.

## Add an incident

Put the scenario in `platform/incidents/mNN.py`, where `NN` is the two-digit module number. The runner discovers it by filename. Start the module docstring with `Spoilers:`.

- `SYMPTOM` and `WHERE` are strings shown to the learner. Give the alert or user report, then say where to work and how to reproduce the symptom.
- `SERVICES` is a tuple of service names to display, or `()` when none are needed.
- `start(folder)` builds the incident in the provided empty sandbox directory and returns a JSON-serializable state dictionary. Clean up any partially created external resources if startup fails.
- `check(folder, state, note)` verifies the repair by behavior. The runner validates the note headings and passes their lowercase names and text as a dictionary. Raise `ValueError` with a message about what the learner can observe if verification fails.
- Supply `reset(state)` if the scenario owns resources outside the folder, such as a database. It should verify ownership before removing them. The runner rebuilds the folder and keeps the learner's incident note.

Add `platform/tools/tests/test_incident_mNN.py` for the broken and repaired states, with a spoiler warning if it contains the repair. Use pytest temporary folders and unique database names so tests can run alongside other processes. `make selftest` discovers the file.
