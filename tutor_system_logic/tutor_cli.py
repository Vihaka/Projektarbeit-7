import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

# =========================================================
# Paths
# =========================================================
def resource_path(rel: str) -> Path:
    # Wenn in PyInstaller-Bundle
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / rel
    # Normaler Run im Projektordner
    return Path(rel)

DATA_PATH = resource_path("data/spanish_tutor_merged.jsonl")
BADGES_PATH = resource_path("data/badges.json")


# =========================================================
# Level / Difficulty
# =========================================================
def level_and_difficulty_from_points(points: int):
    step = points // 10
    if step < 10:
        return "A1", step + 1
    elif step < 20:
        return "A2", (step - 10) + 1
    else:
        return "B1", min(10, (step - 20) + 1)

# =========================================================
# Global State
# =========================================================
points_total = 0

def make_skill_stats():
    return {
        "Grammar": {"asked": 0, "wrong": 0, "correct": 0},
        "Reading": {"asked": 0, "wrong": 0, "correct": 0},
        "Vocab": {"asked": 0, "wrong": 0, "correct": 0},
    }

# Stats pro Level
skill_stats_by_level = {
    "A1": make_skill_stats(),
    "A2": make_skill_stats(),
    "B1": make_skill_stats(),
}

# Punkte pro Level = "verdiente Punkte" (nur bei richtigen Antworten)
points_by_level = {"A1": 0, "A2": 0, "B1": 0}

# Streak pro Level
streak_by_level = {"A1": 0, "A2": 0, "B1": 0}

# Letzte Antwort pro Level (für comeback)
last_answer_correct_by_level = {"A1": None, "A2": None, "B1": None}

# Skill-Bias (dynamische Wahrscheinlichkeiten)
skill_bias = {
    "Grammar": 1.0,
    "Reading": 1.0,
    "Vocab": 1.0,
}

unlocked_badges = set()

# =========================================================
# Pretty Print (AUSGABE-ONLY)
# =========================================================
LINE = "─" * 60

def ui_title(text: str):
    print("\n" + "═" * 60)
    print(text.center(60))
    print("═" * 60)

def ui_section(title: str):
    print("\n" + LINE)
    print(f"{title}")
    print(LINE)

def ui_hint(text: str):
    print(f"💡 {text}")

def ui_kv(label: str, value: str):
    # Align labels nicely
    print(f"{label:<22} {value}")

def ui_badge(badge: dict):
    # badge has: name, description, id, condition ...
    print(f"🏅 Badge unlocked: {badge['name']}")
    print(f"   {badge['description']}\n")

# =========================================================
# Utils
# =========================================================
def load_jsonl(path: Path):
    items = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    return items

def load_badges(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)

def normalize_answer(s: str) -> str:
    s = s.strip().lower()
    s = s.strip("\"'“”‘’`´")
    s = re.sub(r"\s+", " ", s)
    return s

# =========================================================
# Task Index
# =========================================================
def build_task_index(records):
    tasks = {}
    eval_true = defaultdict(list)
    eval_false = defaultdict(list)

    for ex in records:
        conv = ex.get("conversations", [])
        if not conv or conv[0].get("from") != "gpt":
            continue

        prompt = conv[0].get("value", "").strip()
        if not prompt:
            continue

        accepted = ex.get("accepted_answers", []) or []
        skill = ex.get("skill")
        level = ex.get("level")

        m_diff = re.search(r"Difficulty:\s*(\d+)", prompt)
        difficulty = int(m_diff.group(1)) if m_diff else None

        gpt_msgs = [m.get("value", "") for m in conv if m.get("from") == "gpt"]
        for m in gpt_msgs[1:]:
            if m.strip().startswith("--- Evaluation ---"):
                if "Answer: True" in m:
                    eval_true[prompt].append(m.strip())
                elif "Answer: False" in m:
                    eval_false[prompt].append(m.strip())
                break

        if prompt not in tasks:
            tasks[prompt] = {
                "prompt": prompt,
                "accepted_answers": accepted,
                "skill": skill,
                "level": level,
                "difficulty": difficulty,
            }
        else:
            tasks[prompt]["accepted_answers"] = list(
                set(tasks[prompt]["accepted_answers"]) | set(accepted)
            )

    return tasks, eval_true, eval_false

def fallback_eval(correct: bool, correction: str | None = None):
    if correct:
        return "--- Evaluation ---\nAnswer: True\nFeedback: Excelent! Good job."
    else:
        corr = f"Correction: {correction}" if correction else "Correction: (see correct answer)"
        return f"--- Evaluation ---\nAnswer: False\n{corr}\nFeedback: Good try. But sadly that's not the correct answer."

# =========================================================
# BADGES
# =========================================================
def check_and_unlock_badges_for_level(
    badges_by_level: dict,
    level: str,
    points_total: int,
    points_in_level: int,
    skill_stats_level: dict,
    current_streak: int,
    is_comeback: bool,
    unlocked_badges: set
):
    newly_unlocked = []

    for badge in badges_by_level.get(level, []):
        badge_id = badge["id"]
        condition = badge["condition"]

        if badge_id in unlocked_badges:
            continue

        if condition == "first_correct":
            total_correct = (
                skill_stats_level["Grammar"]["correct"]
                + skill_stats_level["Reading"]["correct"]
                + skill_stats_level["Vocab"]["correct"]
            )
            if total_correct >= 1:
                newly_unlocked.append(badge)

        elif condition.startswith("points_"):
            required = int(condition.split("_")[1])
            if points_in_level >= required:
                newly_unlocked.append(badge)

        elif condition.startswith("streak_"):
            required = int(condition.split("_")[1])
            if current_streak >= required:
                newly_unlocked.append(badge)

        elif condition.startswith("grammar_"):
            required = int(condition.split("_")[1])
            if skill_stats_level["Grammar"]["correct"] >= required:
                newly_unlocked.append(badge)

        elif condition.startswith("reading_"):
            required = int(condition.split("_")[1])
            if skill_stats_level["Reading"]["correct"] >= required:
                newly_unlocked.append(badge)

        elif condition.startswith("vocab_"):
            required = int(condition.split("_")[1])
            if skill_stats_level["Vocab"]["correct"] >= required:
                newly_unlocked.append(badge)

        elif condition == "comeback":
            if is_comeback:
                newly_unlocked.append(badge)

        elif condition == "level_complete":
            required_total = {"A1": 100, "A2": 200, "B1": 300}[level]
            if points_total >= required_total:
                newly_unlocked.append(badge)

    for badge in newly_unlocked:
        unlocked_badges.add(badge["id"])

    return newly_unlocked

def check_and_unlock_badges_all_levels(
    badges_by_level: dict,
    points_total: int,
    points_by_level: dict,
    skill_stats_by_level: dict,
    streak_by_level: dict,
    comeback_by_level: dict,
    unlocked_badges: set
):
    all_new = []
    for lvl in ["A1", "A2", "B1"]:
        all_new.extend(
            check_and_unlock_badges_for_level(
                badges_by_level=badges_by_level,
                level=lvl,
                points_total=points_total,
                points_in_level=points_by_level[lvl],
                skill_stats_level=skill_stats_by_level[lvl],
                current_streak=streak_by_level[lvl],
                is_comeback=comeback_by_level[lvl],
                unlocked_badges=unlocked_badges,
            )
        )
    return all_new

# =========================================================
# MAIN
# =========================================================
def main():
    global points_total, skill_bias, points_by_level, streak_by_level, last_answer_correct_by_level

    if not DATA_PATH.exists():
        ui_title("❌ Spanish Tutor CLI")
        print(f"Datei nicht gefunden: {DATA_PATH}")
        ui_hint("Lege deine JSONL hier ab: data/spanish_tutor_merged.jsonl")
        return

    if not BADGES_PATH.exists():
        ui_title("❌ Spanish Tutor CLI")
        print(f"Datei nicht gefunden: {BADGES_PATH}")
        ui_hint("Lege badges.json ins Projekt-Root (neben tutor_cli.py).")
        return

    records = load_jsonl(DATA_PATH)
    tasks, eval_true, eval_false = build_task_index(records)
    task_list = list(tasks.values())

    if not task_list:
        ui_title("❌ Spanish Tutor CLI")
        print("Keine Tasks gefunden. Prüfe die JSONL-Struktur.")
        return

    badges_by_level = load_badges(BADGES_PATH)

    ui_title("🇪🇸 Hola, este es tu tutor personal de español-IA! 🤖")
    ui_hint("Type ‘exit’ to quit.\n")

    while True:
        # ---------------------------------
        # Level & Difficulty
        # ---------------------------------
        level, target_difficulty = level_and_difficulty_from_points(points_total)
        skill_stats_level = skill_stats_by_level[level]

        eligible_tasks = [
            t for t in task_list
            if t.get("level") == level and t.get("difficulty") == target_difficulty
        ]
        if not eligible_tasks:
            eligible_tasks = [t for t in task_list if t.get("level") == level]
        if not eligible_tasks:
            eligible_tasks = task_list

        # ---------------------------------
        # Bias Decay → Richtung Gleichgewicht
        # ---------------------------------
        DECAY = 0.92
        for k in skill_bias:
            skill_bias[k] = 1.0 + (skill_bias[k] - 1.0) * DECAY

        # ---------------------------------
        # Skill wählen (gewichtet)
        # ---------------------------------
        available_skills = sorted({t.get("skill") for t in eligible_tasks if t.get("skill")})
        if not available_skills:
            available_skills = ["Grammar", "Reading", "Vocab"]

        MIN_W = 0.25
        weights = [max(MIN_W, skill_bias.get(s, 1.0)) for s in available_skills]
        picked_skill = random.choices(available_skills, weights=weights, k=1)[0]

        skill_tasks = [t for t in eligible_tasks if (t.get("skill") or "Reading") == picked_skill]
        if not skill_tasks:
            skill_tasks = eligible_tasks

        task = random.choice(skill_tasks)

        # ---------------------------------
        # Aufgabe
        # ---------------------------------
        print(task["prompt"])
        user = input("\n> ").strip()
        if user.lower() in {"exit", "quit"}:
            ui_section("👋 ¡Hasta luego!")
            print("Session beendet. ¡Buen trabajo!")
            break

        accepted = {normalize_answer(a) for a in (task.get("accepted_answers") or [])}
        is_correct = normalize_answer(user) in accepted
        difficulty = task.get("difficulty") or 1
        skill = task.get("skill") or "Reading"

        # ---------------------------------
        # Comeback (LEVEL-spezifisch)
        # ---------------------------------
        prev = last_answer_correct_by_level[level]
        is_comeback = (is_correct and prev is False)
        last_answer_correct_by_level[level] = is_correct

        comeback_by_level = {"A1": False, "A2": False, "B1": False}
        comeback_by_level[level] = is_comeback

        # ---------------------------------
        # Streak Update (LEVEL-spezifisch)
        # ---------------------------------
        if is_correct:
            streak_by_level[level] += 1
        else:
            streak_by_level[level] = 0

        # ---------------------------------
        # Skill Stats (LEVEL-spezifisch)
        # ---------------------------------
        skill_stats_level[skill]["asked"] += 1
        if is_correct:
            skill_stats_level[skill]["correct"] += 1
        else:
            skill_stats_level[skill]["wrong"] += 1

        # ---------------------------------
        # Bias Update (DYNAMIK)
        # ---------------------------------
        BOOST_WRONG = 0.35
        PULL_OTHERS = 0.18
        REWARD = 0.10

        if not is_correct:
            skill_bias[skill] *= (1.0 + BOOST_WRONG)
            for other in skill_bias:
                if other != skill:
                    skill_bias[other] *= (1.0 - PULL_OTHERS)
        else:
            for k in skill_bias:
                skill_bias[k] = 1.0 + (skill_bias[k] - 1.0) * (1.0 - REWARD)

        for k in skill_bias:
            skill_bias[k] = min(3.0, max(0.25, skill_bias[k]))

        total_bias = sum(skill_bias.values()) or 1.0
        for k in skill_bias:
            skill_bias[k] = skill_bias[k] / total_bias * 3.0

        # ---------------------------------
        # Punkte (global + pro Level)
        # ---------------------------------
        delta = difficulty if is_correct else -difficulty
        new_total = max(0, points_total + delta)
        actual = new_total - points_total
        points_total = new_total

        # Level-Punkte zählen nur "verdiente Punkte" (nur korrekt)
        if is_correct:
            points_by_level[level] += difficulty

        # ---------------------------------
        # Badges (prüft ALLE Level)
        # ---------------------------------
        new_badges = check_and_unlock_badges_all_levels(
            badges_by_level=badges_by_level,
            points_total=points_total,
            points_by_level=points_by_level,
            skill_stats_by_level=skill_stats_by_level,
            streak_by_level=streak_by_level,
            comeback_by_level=comeback_by_level,
            unlocked_badges=unlocked_badges
        )

        if new_badges:
            ui_section("🏅 NEW BADGES")
            for b in new_badges:
                ui_badge(b)

        # ---------------------------------
        # Evaluation
        # ---------------------------------
        if is_correct:
            msg = random.choice(eval_true[task["prompt"]]) if eval_true[task["prompt"]] else fallback_eval(True)
            print("\n" + msg + "\n")
        else:
            corr = (task.get("accepted_answers") or [None])[0]
            msg = random.choice(eval_false[task["prompt"]]) if eval_false[task["prompt"]] else fallback_eval(False, corr)
            print("\n" + msg + "\n")

        # ---------------------------------
        # Status (schöner formatiert)
        # ---------------------------------
        ui_section("📊 STATUS")
        ui_kv("Points change:", f"{actual:+}")
        ui_kv("Total points:", f"{points_total}")
        ui_kv("Current level:", f"{level}")
        ui_kv("Current difficulty:", f"{target_difficulty}")
        ui_kv(f"Points earned in {level}:", f"{points_by_level[level]}" + "\n")

        # ---------------------------------
        # DEBUG (auskommentiert)
        # ---------------------------------
        # print("\n[DEBUG] Skill bias:")
        # for s in skill_bias:
        #     st = skill_stats_by_level[level][s]
        #     print(f"  {s}: {skill_bias[s]:.2f} | asked={st['asked']} wrong={st['wrong']} correct={st['correct']}")
        # print(f"\nDEBUG: Streak in {level}: {streak_by_level[level]}\n")

if __name__ == "__main__":
    main()
