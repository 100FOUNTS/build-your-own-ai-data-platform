# Applications capstone — Put a cited answer in the shift handoff

**Estimate** 4–6 hours after setup.

## The brief

> Chat from Maya Costa, shift supervisor at PLT01. “The evening crew keeps asking which manual a recurring
> alarm comes from. They lose time searching during handoff. Give them one place to ask and open the source.
> Contractors attend the same handoff, but their login should show only the shared references. My slot for
> testing is one handoff, so start with alarm reference questions.”

## Scope and constraints

- In scope. One read-only question flow from a local page or CLI, through a server-side identity and
  permission check, to retrieval and a cited answer. Use one shared collection and one restricted
  collection for a supervisor and a contractor. A denial, a question without a source and a successful
  answer should be distinguishable in the interface. Keep access decisions with the server and apply them
  before restricted text can reach the answer generator or appear in citations.
- Start from your work in modules 6, 7 or 9. If you only have one of those pieces, use a small local
  endpoint, a CLI, a few documents from `platform/corpus/manuals/` and one synthetic restricted note.
  A deterministic extract with a real source link is enough to exercise the whole flow. Local test
  identities with roles set by the server are enough for the demo. Explain how a deployed identity
  provider would replace the test identities.
- Out of scope. Writing work orders, controlling equipment, a full dashboard, and training a new model.
  Use local or synthetic text. Keep restricted passages and tokens out of shared demo logs.

## Deliverables

- The working client and service, the small reference collection, and a permission table for both users.
  State which reference questions the feature can answer and what a user sees when it cannot.
- A rerunnable eval set and report. Include a sourced answer, a question without support, the same
  restricted question for both identities, and a direct API request from the contractor. Verify the
  citation against its source and check that restricted content and references stay out of denied results.
- A handoff with setup instructions and a demo script. Record one retrieval or permission decision and
  its consequences in `DECISION.md`. Index the eval report and the command that reproduces it.

## Demo it in 10 minutes

| Time | Show |
|---|---|
| 0–2 min | Show the handoff question and the two local identities. |
| 2–5 min | Ask an alarm-reference question and open its citation. Repeat a restricted question with both users. |
| 5–8 min | Ask an unsupported question and show the safe response. Run the small eval suite, including the direct API check. |
| 8–10 min | Explain where access is decided and how you would roll back a bad document update. |

## Interview questions

1. What keeps a contractor from getting restricted text by calling the endpoint directly?
2. How would you tell a retrieval miss from an answer that misread the right passage?
3. What would have to change if a user loses access after an answer has been cached?

## Scoring rubric

| Level | Evidence |
|---|---|
| 1 · End to end | A user can ask a supported question and open a citation that supports the answer. The handoff shows how to run the flow. |
| 2 · Permission aware | The two test identities get the intended results, including in a direct API check. The eval reports supported, unsupported and restricted cases. |
| 3 · Reviewable | Rerunning the eval checks source agreement and absence of restricted text and references. The demo explains an observed failure and shows the handoff or rollback step that addresses it. |

Use the highest level whose evidence you can show along with the previous levels.

## On your CV

> Built a read-only maintenance reference assistant in a local simulation. Added source citations,
> server-side role checks and repeatable evals for supported, unsupported and restricted questions.

Name the model or deterministic retrieval you actually used. Keep the scope local when you describe it.
