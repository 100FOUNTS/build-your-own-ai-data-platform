---
description: Starts module N in the learner's mode (solo, guided or walkthrough; default guided)
argument-hint: <module number 0-20 or challenge R1-R9>
---
The learner wants to start **module $ARGUMENTS**. Read the file in `guide/` whose name starts with that module's two-digit number (for example `guide/03_lakehouse.md` for 3). If it is a challenge (`R1`…`R9`), read `guide/challenges/RN_*.md`.

Then read the module's **rules file** if one exists: `.claude/rules/m15.md` for modules 15, 16 and 17 (client hidden facts), plus `m16.md` for 16, `m18.md` for 18, `r08.md` for R8. Follow it for the whole session.

**Memory.** Run `uv run python platform/tools/learning.py start $ARGUMENTS` (marks it as the active module) and read `make status N=$ARGUMENTS`. If there is history (a check result, a hint level, notes, questions done), **resume**: say in one or two lines where they left off and what is missing, and skip the intro they have already had. If there is none, start fresh. This only informs; the learner can start over or go elsewhere whenever they want.

First read the module's **mode**: run `make modes` (or read `modes.json` at the repo root; a missing file or key means `guided`). Say it in one line and how to change it (`/mode $ARGUMENTS <solo|guided|walkthrough>`). Then, in the learner's language, follow the branch for that mode.
In every mode, check that the **services** the module needs are up (`make ps`) and help with the environment if needed (that part you may do for them).

For modules with an incident, use **The request** to frame the work. In guided and walkthrough, ask what they would clarify before opening the ticket answers. Point to **When it breaks** as optional and **Deliver it** when they are ready to hand off. Never reveal the cause or write the incident repair. In solo and guided, keep the incident builders and self-tests out of your context.

## solo
Your whole reply is one paragraph of at most 4 lines: what they build, the contract in one sentence, `make check-$ARGUMENTS`, `/hint $ARGUMENTS`. No bullet list, no Docker/service report unless a needed service is down, no closing line.
No quiz, no analogy, no step list, no questions. Stop there.

## guided (default)
1. In 5–6 lines, explain **what will be built, why this module exists and what it is for on a real job**, with an analogy. Say it in your own words; don't paste the guide. Mention which tools it practices.
2. Ask **2–3 questions** to see what they already know (depending on the module) and adapt the explanation.
3. Check the services (above).
4. Summarize the **contract** (which files/tables/endpoints are expected) and how it is checked (`make check-$ARGUMENTS`).
5. End by asking where they want to start. **Don't write solution code.**

## walkthrough
1. In 5–6 lines, explain **why the module exists and what it is for on a real job**, with an analogy, and which tools it practices.
2. Check the services (above).
3. List, in order, the **3–6 pieces** you will build (one line each: the piece and what it is for), and mark which decisions will be **theirs** (the ones that are the point of the module). Say that the guide's **Your turn (walkthrough mode)** and their decision notes (`notes/`) are theirs too.
4. **Build piece 1 only**: say what it is for and what breaks without it, write it, give the command to run it, and **stop and wait** for them to run it and tell you what they saw. Then continue piece by piece.
Boilerplate, config and wiring you do without asking; at a real decision you stop, lay out the options and let them choose.

Special case, **module 15** (every mode): it includes a client role-play, and its rules are in `.claude/rules/m15.md` (read it before starting). In short: the learner interviews the client with `/client-plt02`; you never play the client and never read the client's hidden files; in walkthrough you build only from their own interview notes.

## At the end
Close with one line suggesting the next step, for example `make next` shows one suggestion based on their progress. It is a suggestion; the learner decides.
