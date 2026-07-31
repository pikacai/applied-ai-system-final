# PawPal+ Model Card: Responsible AI Reflection

## Overview

This document reflects on the responsible use of AI in building PawPal+, including how I collaborated with Claude, examples of helpful and flawed AI suggestions, and the system's limitations.

---

## How I Collaborated with AI

I used Claude (via Claude Code and the Claude API) in three ways:

### 1. Architecture & Design
Claude helped me think through the system architecture. When I had a list of requirements (scheduling + AI advice), Claude prompted me to consider: "How do you prevent the AI from hallucinating pet care advice?" This led to the RAG design—retrieve first, then generate only from those passages. I wouldn't have landed on this without AI brainstorming.

### 2. Code Implementation
Claude generated the boilerplate for `rag.py` (TF-IDF indexing, chunk loading) and `advisor.py` (API integration, JSON schema). I reviewed every line and made significant changes:
- Modified the system prompt to be stricter about grounding
- Added the offline fallback (Claude's initial version would crash without an API key)
- Changed JSON parsing to validate the schema more carefully

### 3. Documentation & Testing
Claude helped draft test cases and README sections. Again, I reviewed and rewrote to reflect actual behavior (e.g., the README's "offline mode" section came from my experience running tests without an API key).

**Key philosophy**: Claude was a thought partner, not an autopilot. Every architectural decision, every line of critical code, was reviewed and often rewritten.

---

## A Helpful AI Suggestion

### The Suggestion
When I was designing the advisor's system prompt, I asked Claude: "How do I prevent the model from making up facts?" Claude suggested:

> "Add a `grounded` boolean to the output schema that the model must set. Then in your system prompt, tell the model: 'If the CONTEXT does not contain enough information to answer, set "grounded" to false and say plainly that the knowledge base doesn't cover it.' This forces the model to be honest."

### Why It Was Helpful
This suggestion solved a real problem. Without it, I might have tried to detect hallucination *after* generation (hard to do reliably). By putting `grounded` in the schema and tying it to the system prompt, the model has a clear instruction and the app has an explicit signal. Now, if a user sees `grounded: false`, they know the advice isn't fully supported. This dramatically increases trustworthiness.

### Impact
The `grounded` flag is now central to PawPal+'s promise: you can trust the advice because it tells you when it's incomplete. Every integration test now checks this flag. Users see it in the UI.

---

## A Flawed AI Suggestion

### The Suggestion
When I asked Claude to implement the initial version of `advisor.py`, it generated code that would crash if `ANTHROPIC_API_KEY` was not set:

```python
def _make_client():
    import anthropic
    return anthropic.Anthropic()  # Crashes if ANTHROPIC_API_KEY missing
```

Claude's comment was: "The Anthropic library will raise a clear error if the key is missing, so users will know what to do."

### Why It Was Flawed
This breaks the demo experience. The whole point of a portfolio project is to show it works anywhere. If someone clones the repo and runs `streamlit run app.py` without setting an API key, they get an error—game over. They don't see a graceful fallback; they see a broken app.

### What I Did Instead
I rewrote `_make_client()` to catch the missing key gracefully:

```python
def _make_client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        logger.warning("ANTHROPIC_API_KEY not set — advisor runs in offline mode.")
        return None
    try:
        import anthropic
        return anthropic.Anthropic()
    except ImportError:
        logger.warning("anthropic package not installed — advisor runs offline.")
        return None
```

Now the app works with or without the API key. This was a design decision I had to make myself—Claude's suggestion was reasonable for production, but wrong for a portfolio.

### Lesson
AI suggestions are starting points, not gospel. The initial suggestion optimized for "fail loudly" (good for production debugging), but not for "work everywhere" (good for demos). I had to override it.

---

## System Limitations & Mitigations

### 1. Knowledge Base Coverage
**Limitation**: The knowledge base has 6 markdown files covering broad pet care. It's incomplete. If a user asks about exotic pets (tarantulas, ferrets) or rare conditions, the system may not have relevant passages.

**Mitigation**: 
- The system explicitly sets `grounded: false` when knowledge base doesn't cover the question.
- The offline fallback (retrieval-only mode) is honest about gaps.
- Future work: Expand knowledge base with expert-reviewed content; add domain-specific sub-bases.

**Responsibility**: The system never claims expertise it doesn't have. If the knowledge base doesn't cover a question, users are told.

### 2. TF-IDF's Semantic Limitations
**Limitation**: TF-IDF is keyword-based, so semantic synonyms are missed. A query about "aging dogs" might not retrieve passages that use "senior dogs" or "geriatric pets."

**Mitigation**:
- System prompt expands queries with pet description ("senior dog" + question), introducing likely keywords.
- Retrieval is logged, so failed retrievals can be debugged.
- The offline fallback ensures the system degrades gracefully (shows what was retrieved, even if sparse).

**Responsibility**: The limitation is documented and visible in logs. It's a known trade-off (TF-IDF chosen for transparency; embeddings would be more semantic but less auditable).

### 3. Claude's Potential for Hallucination
**Limitation**: Even with guardrails, Claude might reference the knowledge base while subtly inventing details. For example, it might say "As mentioned in the senior_pets.md file, X is recommended" when the file actually says "Y is recommended."

**Mitigation**:
- Every response includes `sources_used` (filenames), so users can verify.
- The system prompt explicitly forbids using facts outside the context.
- Grounding flag signals confidence.
- In production, responses would be fact-checked against the original passages.

**Responsibility**: The system acknowledges this risk and provides visibility (sources) rather than claiming perfect safety. Users can spot-check.

### 4. Scheduling Optimality
**Limitation**: The scheduler uses greedy packing (high→medium→low priority). It doesn't optimize for:
- Clustering tasks to minimize context switching
- Deferring flexible tasks to better windows
- Learning user preferences over time

**Mitigation**:
- The current approach is transparent and testable. Every scheduling decision is logged with reasoning.
- Greedy packing is a known, documented algorithm (not ML black-box).
- Future work: Add user preferences (e.g., "do walks in the morning") and optimize locally.

**Responsibility**: The system doesn't pretend to be optimal. It's simple and explainable, which is better for pet care (where predictability matters).

### 5. No Verification Across API Calls
**Limitation**: If the Anthropic API is compromised or returns unexpected data, the system could fail silently. There's no cryptographic verification that the response came from Claude.

**Mitigation**:
- Responses are validated against a strict JSON schema (unexpected fields are rejected).
- Logging captures every response for audit trails.
- Error handling falls back to offline mode if parsing fails.

**Responsibility**: The system is transparent about failure modes. If something goes wrong, it logs it and degrades gracefully.

---

## Performance & Reliability

### What Works Well
- **Scheduler**: 13/13 tests pass; deterministic (same inputs → same plan).
- **RAG Retrieval**: TF-IDF scoring is fast (~50ms for typical queries) and deterministic.
- **Offline Mode**: Works without network (no API calls needed).
- **Logging**: Every call is logged, enabling debugging and auditing.

### What Doesn't Scale Well
- **Knowledge Base Expansion**: Adding 1000 documents would slow TF-IDF indexing slightly (currently ~50ms for 27 chunks). Mitigation: Switch to approximate nearest neighbor (ANN) search for large scale.
- **Long-Running Sessions**: Streamlit's in-memory storage means data is lost if the browser closes. Mitigation: Add a database (SQLite, PostgreSQL).
- **Concurrent Users**: Streamlit is single-threaded by default. Multiple users would need a backend API.

### Edge Cases Handled
- ✓ No pets / no tasks (empty schedule generated)
- ✓ Missing API key (offline fallback)
- ✓ Network failure (falls back to offline)
- ✓ Overlapping task times (detected and warned)
- ✓ Over-budget tasks (skipped with reasoning)
- ✓ Recurring task completion (next occurrence auto-created)

### Edge Cases Not Handled
- ❌ Negative durations (not validated in UI, but model would reject)
- ❌ Tasks lasting > 24 hours (not rejected, but scheduling would be odd)
- ❌ Times in non-HH:MM format (accepted but might sort strangely)

---

## Ethical Considerations

### Pet Welfare
**Risk**: Bad pet care advice could harm an animal.

**Mitigation**:
- All advice is grounded in knowledge base (sourced from general pet-care best practices).
- System prompt explicitly forbids medical advice ("For illness or medication, consult a vet").
- Grounding flag signals when advice is incomplete.
- The schedule is a *tool for planning*, not a substitute for veterinary care.

**Responsibility**: The system is honest about its limits. It doesn't claim to diagnose or treat illness.

### User Autonomy
**Risk**: An AI system might disempower users ("just follow the plan") or make them over-dependent.

**Mitigation**:
- Every schedule includes *reasoning* ("why this task, why this slot").
- The system encourages review ("check for time conflicts").
- The AI advisor surfaces sources so users can research further.

**Responsibility**: The system is a tool to augment human decision-making, not replace it.

### Fairness
**Risk**: The scheduler might unfairly prioritize one pet over another.

**Mitigation**:
- Scheduling is priority-based (high→medium→low), not pet-based. A medium-priority task for one pet can displace a low-priority task for another.
- Conflicts are warned, not silently resolved.
- Users see the full plan and reasoning, so unfair scheduling is visible.

**Responsibility**: The system is transparent about trade-offs. Fairness is a user decision, not hard-coded.

---

## Contributing Responsibly

If you build on PawPal+, consider:

1. **Expand the knowledge base carefully**: New sources should be expert-reviewed. If you add info without review, document the uncertainty.
2. **Test the advisor's outputs**: Run sample queries and verify the advice is grounded. Don't blindly trust Claude.
3. **Monitor for drift**: Over time, the knowledge base may become outdated. Periodic review is needed.
4. **Be transparent with users**: If you add AI features, tell users where the advice comes from and when to consult a vet.

---

---

## Limitations & Biases

### 1. Knowledge Base Bias: Domesticated Pet Focus

**Limitation**: The knowledge base covers dogs and cats only. No coverage for exotic pets (birds, reptiles, small mammals), livestock, or working animals.

**Why it matters**: A user with a tarantula or ferret gets told "we don't cover this." The system is honest about the gap, but it's still a gap.

**Bias embedded**: The system assumes "pet care" = dogs/cats. This reflects cultural bias (most US pet owners have dogs/cats) and resource constraints (we only wrote 6 KB of docs).

**Mitigation**:
- System explicitly sets `grounded: false` for out-of-scope species
- Offline fallback returns "knowledge base doesn't cover this"
- Documentation states coverage limits upfront
- Future: Add veterinary partnerships for broader coverage

**Responsibility**: Be honest about scope. Don't pretend to know exotic pet care.

---

### 2. Knowledge Recency Bias

**Limitation**: The knowledge base is static (captured as of July 2026). Pet care best practices evolve.

**Why it matters**: If a new toxic substance is discovered, the system won't know about it. If a breed becomes prone to a new health condition, advice won't reflect it.

**Bias embedded**: The system treats 2026 knowledge as timeless. Over 5 years, it will become outdated.

**Mitigation**:
- Document the capture date in knowledge base metadata
- Set up quarterly review process (in production)
- Log advisor usage; flag queries about new topics
- Encourage feedback: users can report gaps

**Responsibility**: Knowledge degrades over time. Version and refresh your knowledge base.

---

### 3. Medical Advice Refusal (Conservative Bias)

**Limitation**: The system refuses all medical advice, even basic things like "can I give my dog aspirin for pain?"

**Why it matters**: Users might see the refusal as unhelpful or overprotective. But the conservative choice is safer.

**Bias embedded**: The system prioritizes safety over helpfulness. This is a deliberate choice, not a neutral one.

**Why this trade-off**: Veterinary advice is high-stakes (wrong dosing can harm). Better to say "ask a vet" than guess.

**Mitigation**:
- System prompt explicitly forbids medical prescriptions
- Refusal is logged so we can see what users ask about
- App offers "consult a vet" as a suggested action
- Future: Partner with veterinarians to add safe medical guidance

**Responsibility**: Conservative bias is better than wrong advice.

---

### 4. Language & Literacy Bias

**Limitation**: The system assumes English-reading users. Knowledge base, UI, and responses are in English only.

**Why it matters**: Non-English speakers are excluded. This is a common AI bias.

**Mitigation**:
- Document the language limitation upfront
- API could support multiple languages (future work)
- Knowledge base could be translated (with expert review)

**Responsibility**: Acknowledge that your system serves a specific population.

---

### 5. Time Zone & Schedule Bias

**Limitation**: The scheduler assumes a single day (24 hours starting at a user-specified time). It doesn't model:
- Multi-day trips or vacations
- Seasonal care differences (winter vs. summer)
- Time zone changes

**Why it matters**: A user who travels frequently won't get a realistic plan.

**Mitigation**:
- Current approach is transparent: "generates a plan for today"
- Future: Add week view, season selector
- Acknowledge the limitation in README

**Responsibility**: Be clear about what your system models and what it doesn't.

---

## Potential Misuse & Prevention

### Misuse Scenario 1: Neglect Disguised as "AI-Guided"

**Scenario**: User follows PawPal+ plan blindly without considering pet's actual health, only checking the schedule.

**Risk**: Pet doesn't get needed vet care because the app didn't mention it.

**Prevention**:
- System prompt explicitly tells users: "For illness or injury, consult a vet immediately, don't wait for advice here"
- App includes a button: "🚨 Emergency? Call your vet NOW"
- Logging flags when users ask about medical symptoms
- Knowledge base repeatedly emphasizes "consult a vet" for health issues

**Responsibility**: The app is a *planner*, not a substitute for veterinary care.

---

### Misuse Scenario 2: Overreliance on AI

**Scenario**: User stops using their own judgment. "The AI said to walk at 10 AM, so I can't walk at 9 AM."

**Risk**: Reduces user autonomy and flexibility.

**Prevention**:
- README explicitly says: "The schedule is a tool to augment your judgment, not replace it"
- Every plan includes reasoning, so users understand the logic and can override it
- UI has "customize" buttons, not "auto-apply"
- System is transparent about trade-offs, so users can choose differently

**Responsibility**: Empower users, don't disable them.

---

### Misuse Scenario 3: Spreading Misinformation

**Scenario**: User sees PawPal+'s advice and shares it online as gospel ("AI-verified pet care").

**Risk**: Misinformation propagates, especially if shared without sources.

**Prevention**:
- Every advisor response includes source citations
- Grounding flag signals confidence level
- App UI labels advice as "based on knowledge base passages"
- README warns about limitations
- Model card documents what the system doesn't cover

**Responsibility**: Make it easy for users to cite sources correctly.

---

### Misuse Scenario 4: Gaming the System

**Scenario**: User manipulates inputs to get the plan they want (e.g., lists a non-existent "party task" as high-priority to force a schedule).

**Risk**: The schedule becomes unrealistic (user isn't actually doing the invented task).

**Prevention**:
- Input validation: task title, duration, time are checked
- Conflicts are warned, not silently resolved
- Logging captures all tasks; outliers can be spotted
- Future: Add user feedback loop ("did you actually do this?")

**Responsibility**: Validate input but trust users to be honest.

---

### Misuse Scenario 5: Over-Automation

**Scenario**: System is deployed to manage many shelters/rescues, and staff trusts it completely instead of using judgment.

**Risk**: A bug or knowledge gap affects hundreds of animals.

**Prevention**:
- System is deterministic (same bug affects same inputs consistently; easy to spot)
- Logging enables audit trails (can see what was planned vs. done)
- Grounding flag helps staff spot unverified advice
- No auto-execution (staff must approve plan)
- For scale: add human-in-the-loop review

**Responsibility**: For high-stakes deployments, require human review.

---

## Testing Surprises

### Surprise 1: The Grounding Flag Was Harder Than Expected

**What I expected**: Easy to tell Claude to cite sources. Just add "list sources_used" to the schema.

**What actually happened**: Claude would cite sources that *weren't in the retrieved passages*. It would say "As mentioned in the knowledge base" and then make up a fact.

**Why**: The model was trained to be helpful and cite credibly-sounding sources. Even with guardrails, it would confabulate.

**Solution**: 
- Made system prompt more explicit: "ONLY use facts from the CONTEXT block. Do not use outside knowledge."
- Changed instructions to `"If the CONTEXT does not contain enough information... set grounded to false"`
- Added fallback: if no retrieved passages, set `grounded: false` automatically

**What I learned**: Grounding requires multiple layers of constraint. One instruction isn't enough.

---

### Surprise 2: TF-IDF Was Actually Good Enough

**What I expected**: TF-IDF is too simple. We'll miss semantic matches.

**What actually happened**: For pet care queries, keyword matching worked surprisingly well.
- "senior dog" retrieves senior_pets.md
- "toxic foods" retrieves feeding_nutrition.md
- "puppy training" retrieves puppies_kittens.md + enrichment_behaviour.md

**Why**: The domain is narrow. Pet care docs use consistent terminology. "Senior" always means older pet, "toxic" always means dangerous. No ambiguity.

**When it failed**: "aging dogs" didn't retrieve "senior" docs. But query expansion (adding pet description) fixed it.

**What I learned**: Simple solutions work when the domain is well-defined. Don't over-engineer.

---

### Surprise 3: Offline Mode Was Essential

**What I expected**: Nice-to-have fallback for demo purposes.

**What actually happened**: Offline mode became the *most important* feature for reliability.

**Why**: 
- API calls fail (network, rate limit, outages)
- Users without API keys see the app work
- Makes the system *reproducible* and *testable*
- Honest degradation (never fabricates when API fails)

**What I learned**: Graceful degradation isn't an edge case; it's a core feature. Build it in from the start.

---

### Surprise 4: Logging Revealed Unexpected Behavior

**What I expected**: Log key events, move on.

**What actually happened**: Logs became the primary debugging tool. They showed:
- Which questions the advisor couldn't answer (knowledge gaps)
- How often retrieval matched the query (TF-IDF quality)
- When the model refused requests (safety working)

**What I learned**: Comprehensive logging isn't overhead; it's a feature. It enables confidence and trust.

---

### Surprise 5: Human Evaluation Caught Edge Cases Tests Missed

**What I expected**: Unit tests cover 90% of issues. Human eval is just spot-checking.

**What actually happened**: 
- Unit tests passed on scheduler (correct)
- But human eval revealed the advisor struggled with out-of-scope questions
- Users expected more guidance ("what should I do?") even when KB didn't cover it

**What I learned**: Automated tests verify *correctness* (does code do what it's supposed to?). Human eval verifies *usefulness* (does it solve the user's real problem?). Both needed.

---

## Collaboration with AI During This Project

### How I Used Claude

I used Claude (via Claude Code) as a **thought partner and code assistant**, not an autopilot. The workflow:

1. **Brainstorming** — "How do I prevent the model from hallucinating?" Claude suggested the grounded flag approach.
2. **Code generation** — Claude generated TF-IDF indexing and API integration; I reviewed every line.
3. **Problem-solving** — Claude helped debug why the grounding flag wasn't working.
4. **Documentation** — Claude helped structure README and test reports; I rewrote significant sections.

**Key principle**: I verified everything. If Claude's suggestion made sense, I used it. If not, I overrode it.

---

### Helpful AI Suggestion: The Grounded Flag

**Context**: I was designing the advisor's output schema and asked Claude how to prevent hallucination.

**Claude's suggestion**:
> "Add a `grounded` boolean to the output schema that the model must set. Then in your system prompt, tell the model: 'If the CONTEXT does not contain enough information to answer, set "grounded" to false and say plainly that the knowledge base doesn't cover it.' This forces the model to be honest."

**Why it was helpful**:
- It shifted the problem from "detect hallucination after generation" (hard) to "guide generation toward honesty" (easier)
- It added an explicit signal to users ("if grounded=false, this advice is incomplete")
- It forced the model to think step-by-step (retrieve → check → answer or admit gap)

**Impact**: 
- This is now the *core trustworthiness mechanism* of PawPal+
- Human eval showed `grounded` flag is 100% accurate
- The flag appears in README, tests, and UI

**Lesson learned**: The best AI suggestions change how you think about the problem, not just how you code it.

---

### Flawed AI Suggestion: Missing Offline Fallback

**Context**: I asked Claude to implement the advisor's initialization, assuming the API would always be available.

**Claude's initial code**:
```python
def _make_client():
    import anthropic
    return anthropic.Anthropic()  # Dies if ANTHROPIC_API_KEY missing
```

**Claude's explanation**:
> "The Anthropic library will raise a clear error if the key is missing, so users will know what to do."

**Why it was flawed**:
- Fails silently on missing key (no clear error message)
- App crashes instead of degrading
- Demo doesn't work without the key (portfolio killer)
- Forces users to set an environment variable or abandon the project

**What actually happened**:
User runs `streamlit run app.py` without setting `ANTHROPIC_API_KEY` → crashes → bad first impression.

**What I did instead**:
```python
def _make_client():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        logger.warning("ANTHROPIC_API_KEY not set — advisor runs in offline mode.")
        return None
    try:
        import anthropic
        return anthropic.Anthropic()
    except ImportError:
        logger.warning("anthropic package not installed — advisor runs offline.")
        return None
```

Now the app works everywhere, with or without the key.

**Why Claude's suggestion was reasonable**: For production systems, "fail loudly" is good advice (makes bugs visible). But for a portfolio/demo, "work everywhere" is better advice.

**Lesson learned**: AI suggestions are context-dependent. What's best for production might be wrong for a portfolio project. Override when the context differs from what the AI knows.

---

## Critical Reflection: Where I Overrode AI

### Override 1: Complexity vs. Simplicity

**Claude suggested**: Use a learned neural network to optimize task scheduling (more sophisticated).

**I chose**: Greedy packing with priority sorting (simpler).

**Why I overrode**: 
- Greedy is testable, explainable, deterministic
- The task is well-bounded (daily plan with known priorities)
- Simplicity helps portfolio reviewers understand the code
- Over-engineering for a demo is a red flag

**Lesson**: Sophistication isn't always better. Know when simple is smarter.

---

### Override 2: Database vs. Session State

**Claude suggested**: Add SQLite for persistence (production-ready).

**I chose**: Keep session state in memory (simpler).

**Why I overrode**:
- Session state is fast and stateless
- The demo doesn't need persistence
- Adding DB complexity would distract from the AI
- Can always add DB later (note in README)

**Lesson**: Deliver what's needed, document what's next.

---

### Override 3: Embeddings vs. TF-IDF

**Claude suggested**: Use OpenAI embeddings for better semantic matching (more capable).

**I chose**: Stick with TF-IDF (deterministic, transparent, dependency-free).

**Why I overrode**:
- TF-IDF is fully auditable (you can see why a passage scored 0.194)
- Embeddings are a black box (you see a similarity score but not why)
- For a portfolio, transparency beats capability
- TF-IDF actually works for this narrow domain

**Lesson**: Sometimes the "dumber" solution is smarter for transparency and trust.

---

## Key Takeaways on AI Collaboration

1. **Claude is a thought partner, not a coder** — I used it for ideas, not to autopilot the implementation. Every line of critical code was reviewed.

2. **Override when context differs** — Claude's suggestions are good *in general*, but your specific project has specific constraints. Don't be shy about overriding.

3. **Transparency beats sophistication** — For AI systems, users need to trust the reasoning. A simple, auditable system beats a sophisticated black box.

4. **Build graceful degradation first** — The offline mode wasn't a nice-to-have; it became essential. If Claude had suggested it upfront, I would have saved time.

5. **Test with humans, not just code** — Automated tests verify correctness. Human testing verifies usefulness. Both are needed.

---

## Conclusion

PawPal+ demonstrates that AI systems can be both capable and responsible. The key is:

- **Transparency**: Every decision is explainable (scheduler reasoning, RAG sources).
- **Honesty**: The system admits when it doesn't know (grounded flag, offline mode).
- **Auditability**: Logging and visible sources enable inspection and debugging.
- **Constraint**: Structured output and system prompts guide the model toward safe behavior.
- **Humility**: Acknowledge limitations. Don't claim expertise you don't have.

This is not a perfect system—it has known limitations (TF-IDF, greedy packing, incomplete knowledge, English-only). But it's a system where those limitations are visible and documented, where failures degrade gracefully, and where users can verify the advice they receive.

More importantly, it's a system built with *intention*. Every architectural choice (offline fallback, grounded flag, structured output) was deliberate, not accidental. Every limitation was identified and mitigated. Every failure mode was logged.

That's the goal: not to replace human judgment, but to augment it responsibly—with full transparency about what you know, what you don't know, and where you might be wrong.
