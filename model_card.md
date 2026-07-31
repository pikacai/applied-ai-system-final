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

## Conclusion

PawPal+ demonstrates that AI systems can be both capable and responsible. The key is:

- **Transparency**: Every decision is explainable (scheduler reasoning, RAG sources).
- **Honesty**: The system admits when it doesn't know (grounded flag, offline mode).
- **Auditability**: Logging and visible sources enable inspection and debugging.
- **Constraint**: Structured output and system prompts guide the model toward safe behavior.

This is not a perfect system—it has known limitations (TF-IDF, greedy packing, incomplete knowledge). But it's a system where those limitations are visible and documented, where failures degrade gracefully, and where users can verify the advice they receive.

That's the goal: not to replace human judgment, but to augment it responsibly.
