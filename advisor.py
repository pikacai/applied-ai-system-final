"""AI Care Advisor for PawPal+ — the retrieval-augmented generation (RAG) layer.

This is the "advanced AI feature" of the applied system. It ties together:

1. **Retrieval** (``rag.py``): given a question about a pet, find the most
   relevant passages in the pet-care knowledge base.
2. **Generation** (Anthropic Claude): answer the question *using only those
   passages*, and propose concrete care tasks.
3. **Integration** (``pawpal_system.py``): the proposed tasks are returned in a
   shape that maps directly onto real ``Task`` objects, so the deterministic
   ``Scheduler`` can plan them. The AI doesn't just print advice alongside the
   app — it feeds the app's core scheduling logic.

Design decisions that make it trustworthy:

- **Grounding / guardrails.** The system prompt forbids using any fact not in
  the retrieved context and tells the model to say so when the knowledge base
  doesn't cover the question, rather than inventing an answer. Every response
  carries a ``grounded`` flag and the list of sources it used.
- **Structured output.** The model must return JSON matching a fixed schema
  (advice text + task list), so parsing never guesses.
- **Graceful degradation.** With no ``ANTHROPIC_API_KEY`` (or no ``anthropic``
  package installed), the advisor falls back to an offline, retrieval-only
  summary so the app still runs and demos reproducibly.
- **Logging.** Model calls, fallbacks, and refusals are logged under
  ``pawpal.advisor``.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import List, Optional

from rag import KnowledgeBase, RetrievalResult, format_context

logger = logging.getLogger("pawpal.advisor")

# Latest, most capable Claude model at the time of writing. See the project
# README for how to switch models.
MODEL = "claude-opus-5"

# JSON Schema the model must fill in. Kept in sync with SuggestedTask below.
_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {
            "type": "string",
            "description": "Grounded advice for the owner, 2-5 sentences.",
        },
        "grounded": {
            "type": "boolean",
            "description": (
                "True if the answer is fully supported by the provided context; "
                "false if the context did not cover the question."
            ),
        },
        "sources_used": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Filenames of the context passages actually used.",
        },
        "suggested_tasks": {
            "type": "array",
            "description": "Concrete care tasks derived from the advice.",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "duration_minutes": {"type": "integer"},
                    "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                    "frequency": {
                        "type": "string",
                        "enum": ["daily", "weekly", "once"],
                    },
                    "time": {
                        "type": "string",
                        "description": "Preferred 'HH:MM' time, or empty string.",
                    },
                },
                "required": [
                    "title",
                    "duration_minutes",
                    "priority",
                    "frequency",
                    "time",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["answer", "grounded", "sources_used", "suggested_tasks"],
    "additionalProperties": False,
}

_SYSTEM_PROMPT = """\
You are PawPal+, a careful, responsible pet-care planning assistant.

You will be given a CONTEXT block containing numbered passages from a trusted
pet-care knowledge base, followed by a question about a specific pet.

Strict rules:
- Base every factual claim ONLY on the provided CONTEXT passages. Do not use
  outside knowledge, and never invent facts, numbers, or medical advice.
- If the CONTEXT does not contain enough information to answer, set
  "grounded" to false and say plainly that the knowledge base doesn't cover it.
  Do not guess.
- For anything involving illness, injury, medication dosing, or emergencies,
  recommend consulting a veterinarian rather than giving specific medical
  instructions.
- Tailor the advice to the pet described (species, age/life-stage, energy).
- Propose 1-4 concrete, schedulable care tasks that follow from the advice.
  Pick realistic durations and priorities. Use "daily"/"weekly"/"once" for
  frequency. Only set a "time" if the passage implies one; otherwise use "".
- List in "sources_used" the filenames of the passages you actually relied on.

Respond with JSON only, matching the required schema.\
"""


@dataclass
class SuggestedTask:
    """A care task the advisor proposes, in a shape that maps onto ``Task``."""

    title: str
    duration_minutes: int
    priority: str = "medium"
    frequency: str = "daily"
    time: str = ""


@dataclass
class Advice:
    """The advisor's full response for one question."""

    answer: str
    grounded: bool
    sources_used: List[str] = field(default_factory=list)
    suggested_tasks: List[SuggestedTask] = field(default_factory=list)
    retrieved: List[RetrievalResult] = field(default_factory=list)
    # "claude" when the model answered, "offline" for the retrieval-only
    # fallback, "refusal" if the model declined the request.
    mode: str = "claude"


class CareAdvisor:
    """Answers pet-care questions with retrieval-grounded generation.

    Wraps a :class:`~rag.KnowledgeBase` and (when available) the Anthropic API.
    Construct once and call :meth:`advise` per question.
    """

    def __init__(
        self,
        knowledge_base: Optional[KnowledgeBase] = None,
        model: str = MODEL,
        k: int = 3,
    ):
        self.kb = knowledge_base or KnowledgeBase()
        self.model = model
        self.k = k
        self._client = self._make_client()

    @staticmethod
    def _make_client():
        """Return an Anthropic client, or None if unavailable (offline mode)."""
        if not os.environ.get("ANTHROPIC_API_KEY"):
            logger.warning("ANTHROPIC_API_KEY not set — advisor runs in offline mode.")
            return None
        try:
            import anthropic
        except ImportError:
            logger.warning("anthropic package not installed — advisor runs offline.")
            return None
        return anthropic.Anthropic()

    @property
    def online(self) -> bool:
        """True when a real Claude client is configured."""
        return self._client is not None

    def advise(self, question: str, pet_description: str = "") -> Advice:
        """Retrieve context, then generate grounded advice + suggested tasks.

        ``pet_description`` is free text like "Rex, a 9-year-old senior dog" that
        sharpens both retrieval and the answer. Never raises on API errors — a
        failure degrades to the offline retrieval-only summary.
        """
        # Retrieval query blends the pet description with the question so that
        # e.g. a senior dog's question surfaces senior-care passages.
        query = f"{pet_description} {question}".strip()
        retrieved = self.kb.retrieve(query, k=self.k)

        if not self.online:
            return self._offline_advice(question, retrieved)

        try:
            return self._claude_advice(question, pet_description, retrieved)
        except Exception as exc:  # network, rate limit, parse — degrade, don't crash
            logger.error("Claude call failed (%s); falling back to offline.", exc)
            advice = self._offline_advice(question, retrieved)
            advice.answer = (
                "⚠️ The AI service was unavailable, so here is a summary drawn "
                "straight from the knowledge base:\n\n" + advice.answer
            )
            return advice

    # -- Online path -------------------------------------------------------
    def _claude_advice(
        self,
        question: str,
        pet_description: str,
        retrieved: List[RetrievalResult],
    ) -> Advice:
        context = format_context(retrieved)
        user_message = (
            f"CONTEXT:\n{context}\n\n"
            f"PET: {pet_description or '(not specified)'}\n"
            f"QUESTION: {question}"
        )

        logger.info(
            "Calling %s with %d retrieved passages for question=%r",
            self.model,
            len(retrieved),
            question,
        )
        response = self._client.messages.create(
            model=self.model,
            max_tokens=3000,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_message}],
            output_config={"format": {"type": "json_schema", "schema": _RESPONSE_SCHEMA}},
        )

        # Guardrail: the model may decline for safety reasons.
        if response.stop_reason == "refusal":
            logger.warning("Model refused the request (question=%r).", question)
            return Advice(
                answer=(
                    "The assistant declined to answer this request. For health "
                    "or safety concerns, please consult a veterinarian."
                ),
                grounded=False,
                retrieved=retrieved,
                mode="refusal",
            )

        text = next((b.text for b in response.content if b.type == "text"), "")
        data = json.loads(text)  # output_config guarantees valid JSON

        tasks = [
            SuggestedTask(
                title=t["title"],
                duration_minutes=int(t["duration_minutes"]),
                priority=t.get("priority", "medium"),
                frequency=t.get("frequency", "daily"),
                time=t.get("time", "") or "",
            )
            for t in data.get("suggested_tasks", [])
        ]
        return Advice(
            answer=data["answer"],
            grounded=bool(data.get("grounded", False)),
            sources_used=data.get("sources_used", []),
            suggested_tasks=tasks,
            retrieved=retrieved,
            mode="claude",
        )

    # -- Offline path ------------------------------------------------------
    @staticmethod
    def _offline_advice(
        question: str, retrieved: List[RetrievalResult]
    ) -> Advice:
        """Deterministic, retrieval-only answer used when the API is absent.

        Honest by construction: it only echoes the retrieved passages and never
        fabricates tasks, so the offline demo can't present ungrounded claims.
        """
        if not retrieved:
            return Advice(
                answer=(
                    "The knowledge base doesn't contain information relevant to "
                    "that question, so no grounded advice is available."
                ),
                grounded=False,
                retrieved=[],
                mode="offline",
            )

        summary = " ".join(r.chunk.text for r in retrieved[:2])
        sources = sorted({r.chunk.source for r in retrieved})
        answer = (
            "AI generation is offline (no API key), so here are the most "
            "relevant knowledge-base passages for your question:\n\n" + summary
        )
        return Advice(
            answer=answer,
            grounded=True,
            sources_used=sources,
            suggested_tasks=[],  # never invent tasks without the model
            retrieved=retrieved,
            mode="offline",
        )
