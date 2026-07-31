"""Demo script for PawPal+ — integrating deterministic scheduling with AI-grounded advice.

Demonstrates:
1. Setting up pets and tasks
2. Using the AI Advisor to retrieve care recommendations
3. Sorting, filtering, and conflict detection
4. Generating an explainable daily plan

Run with:  python main.py

Note: Works with or without ANTHROPIC_API_KEY.
  - With key: AI advisor generates grounded care suggestions via Claude
  - Without key: Advisor falls back to retrieval-only summary (honest degradation)
"""

import logging

from pawpal_system import Owner, Pet, Scheduler, Task
from advisor import CareAdvisor

# Set up logging to show what the RAG and advisor are doing.
logging.basicConfig(
    level=logging.INFO,
    format="[%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


def main() -> None:
    logger.info("Starting PawPal+ demo with RAG + AI Advisor")

    # An owner with a preferred start time for the day.
    owner = Owner(name="Sam", preferences={"day_start": "07:30"})

    # Two pets with care tasks. Tasks are added intentionally OUT OF ORDER (by
    # time) and one pair shares a time slot, so the sorting and conflict-
    # detection algorithms have something real to do.
    rex = Pet(name="Rex", species="dog")
    rex.add_task(Task("Long afternoon hike", 90, priority="low", time="16:00"))
    rex.add_task(Task("Morning walk", 30, priority="high", time="07:30"))
    rex.add_task(Task("Feed breakfast", 10, priority="high", time="08:00"))

    milo = Pet(name="Milo", species="cat")
    milo.add_task(Task("Clean litter box", 10, priority="medium", time="09:00"))
    # Same time as Rex's breakfast → an intentional scheduling conflict.
    milo.add_task(Task("Play session", 20, priority="low", time="08:00"))

    owner.add_pet(rex)
    owner.add_pet(milo)

    scheduler = Scheduler(available_minutes=75)
    tasks = owner.get_all_tasks()

    # --- Sorting by time --------------------------------------------------
    print("=" * 56)
    print("Tasks sorted by time (Scheduler.sort_by_time)")
    print("=" * 56)
    for task in scheduler.sort_by_time(tasks):
        print(f"  {task.time or '  ?  '}  {task.title} ({task.pet_name})")

    # --- Filtering --------------------------------------------------------
    print("\n" + "=" * 56)
    print("Filtering (Scheduler.filter_by_pet / filter_by_status)")
    print("=" * 56)
    print("Rex's tasks:")
    for task in scheduler.filter_by_pet(tasks, "Rex"):
        print(f"  - {task.title}")
    print("Still to do (not completed):")
    for task in scheduler.filter_by_status(tasks, completed=False):
        print(f"  - {task.title} ({task.pet_name})")

    # --- Conflict detection ----------------------------------------------
    print("\n" + "=" * 56)
    print("Conflict detection (Scheduler.detect_conflicts)")
    print("=" * 56)
    conflicts = scheduler.detect_conflicts(tasks)
    if conflicts:
        for warning in conflicts:
            print(f"  ⚠️  {warning}")
    else:
        print("  No conflicts found.")

    # --- Recurring tasks --------------------------------------------------
    print("\n" + "=" * 56)
    print("Recurring tasks (Scheduler.mark_task_complete)")
    print("=" * 56)
    walk = rex.get_tasks()[1]  # "Morning walk", frequency defaults to "daily"
    print(f"  Completing: {walk.title} (due {walk.due_date}, {walk.frequency})")
    follow_up = scheduler.mark_task_complete(walk, tasks)
    if follow_up:
        print(f"  Auto-created next occurrence due {follow_up.due_date}")

    # --- Priority-based daily plan ---------------------------------------
    print("\n" + "=" * 56)
    print(f"Today's Schedule for {owner.name}")
    print("=" * 56)
    plan = scheduler.generate_plan(tasks, owner.get_preferences())
    print(plan.explain())

    # --- AI Advisor: Retrieval-Augmented Grounded Advice -------------------
    print("\n" + "=" * 56)
    print("AI Care Advisor (RAG + Claude)")
    print("=" * 56)
    advisor = CareAdvisor()
    logger.info(f"Advisor online: {advisor.online}")

    # Ask the advisor about senior dog care.
    question = "What should I do to keep my senior dog comfortable and active?"
    pet_desc = "Rex, a senior dog"
    logger.info(f"Asking advisor: {question}")
    advice = advisor.advise(question, pet_description=pet_desc)

    print(f"\n📋 Question: {question}")
    print(f"🐕 Pet: {pet_desc}")
    print(f"\n💬 Advice (mode: {advice.mode}):")
    print(f"   {advice.answer}")
    print(f"\n✓ Grounded: {advice.grounded}")
    print(f"📚 Sources used: {', '.join(advice.sources_used) if advice.sources_used else '(none)'}")

    if advice.suggested_tasks:
        print(f"\n💡 Suggested tasks from advisor:")
        for task_spec in advice.suggested_tasks:
            print(
                f"  - {task_spec.title} ({task_spec.duration_minutes}min, "
                f"{task_spec.priority}, {task_spec.frequency})"
            )
            # Convert advisor's suggestion into a real Task and add to Rex.
            suggested = Task(
                title=task_spec.title,
                duration_minutes=task_spec.duration_minutes,
                priority=task_spec.priority,
                frequency=task_spec.frequency,
                time=task_spec.time or "",
                pet_name=rex.name,
            )
            rex.add_task(suggested)

        # Re-run the plan with the new advisor-suggested tasks.
        print(f"\n" + "=" * 56)
        print(f"Updated Schedule for {owner.name} (with advisor suggestions)")
        print("=" * 56)
        updated_tasks = owner.get_all_tasks()
        updated_plan = scheduler.generate_plan(updated_tasks, owner.get_preferences())
        print(updated_plan.explain())


if __name__ == "__main__":
    main()
