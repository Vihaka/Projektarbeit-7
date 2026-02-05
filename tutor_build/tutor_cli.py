import json
import random
import re
import sys
import requests
from collections import defaultdict
from pathlib import Path

# =========================================================
# 🎨 UI FARBEN
# =========================================================
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'

# =========================================================
# ⚙️ KI KONFIGURATION
# =========================================================
OLLAMA_URL = "http://localhost:11434/api/chat"
MODEL_NAME = "mytutor" # Fine-tuned Modellname

def query_ollama(messages, temperature=0.6):
    """Sendet Anfrage an Ollama."""
    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature, "num_predict": 256}
    }
    try:
        response = requests.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
        return response.json()["message"]["content"]
    except Exception as e:
        print(f"\n{Colors.FAIL}⚠️  AI Error: {e}{Colors.ENDC}")
        return None

def generate_ai_task(level, difficulty, skill):
    """Generiert eine Aufgabe via KI."""
    print(f"{Colors.CYAN}🤖 AI is crafting a {skill} task (Level {level}, Diff {difficulty})...{Colors.ENDC}")
    
    prompt = f"Skill: {skill} | Difficulty: {difficulty}"
    messages = [
        {"role": "system", "content": f"You are a helpful Spanish tutor. Level: {level}"},
        {"role": "user", "content": prompt}
    ]
    
    response = query_ollama(messages, temperature=0.7)
    if response:
        # Entferne den Prompt, falls die KI ihn wiederholt
        return response.replace(prompt, "").strip()
    return None

def evaluate_ai_answer(task_text, user_answer):
    """
    Ultra-strikte Bewertung durch expliziten Lösungsvergleich.
    """
    print(f"{Colors.BLUE}🤔 AI is evaluating...{Colors.ENDC}")
    
    # SYSTEM: Die KI ist jetzt ein "Compiler" für Sprache.
    system_prompt = """You are an automated Exam Validator.
    Your ONLY job is to compare the STUDENT ANSWER against the OFFICIAL SOLUTION.
    
    STRICT RULES:
    1. GRAMMAR: "Soy" is NOT "Está". "Es" is NOT "Está". (Person/Verb mismatch = FAIL).
    2. ORDER: "Tomás Barcelona en vive" is FAULTY grammar. (Subject-Verb-Object required).
    3. NUMBERS: 95 is NOT 96.
    
    If there is ANY grammatical error, return FALSE."""

    # USER PROMPT: Zwinge die KI, die Lösung erst hinzuschreiben.
    user_prompt = f"""
    TASK: {task_text}
    STUDENT ANSWER: {user_answer}

    Step 1: Write the PERFECT solution for the task.
    Step 2: Compare STUDENT ANSWER with PERFECT SOLUTION.
    Step 3: Is the Student Answer grammatically valid and correct?

    Response Format:
    Solution: [The correct answer]
    Analysis: [What is wrong?]
    Answer: [True or False]
    """

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt}
    ]
    
    # Temperatur auf 0.0, zwingend!
    response = query_ollama(messages, temperature=0.0)
    
    if not response:
        return False, "Error: AI not reachable."

    lower_resp = response.lower()
    
    # Parsing
    if "answer: true" in lower_resp:
        return True, response
    elif "answer: false" in lower_resp:
        return False, response
    
    # Fallback
    return ("true" in lower_resp), response

# =========================================================
# Paths
# =========================================================
def resource_path(rel: str) -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / rel
    return Path(rel)

BADGES_PATH = resource_path("badges.json") 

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

skill_stats_by_level = {
    "A1": make_skill_stats(),
    "A2": make_skill_stats(),
    "B1": make_skill_stats(),
}

points_by_level = {"A1": 0, "A2": 0, "B1": 0}
streak_by_level = {"A1": 0, "A2": 0, "B1": 0}
last_answer_correct_by_level = {"A1": None, "A2": None, "B1": None}

skill_bias = {
    "Grammar": 1.0,
    "Reading": 1.0,
    "Vocab": 1.0,
}

unlocked_badges = set()

# =========================================================
# Pretty Print
# =========================================================
LINE = "─" * 60

def ui_title(text: str):
    print("\n" + "═" * 60)
    print(f"{Colors.BOLD}{text.center(60)}{Colors.ENDC}")
    print("═" * 60)

def ui_section(title: str):
    print("\n" + LINE)
    print(f"{Colors.BOLD}{title}{Colors.ENDC}")
    print(LINE)

def ui_hint(text: str):
    print(f"💡 {text}")

def ui_kv(label: str, value: str):
    print(f"{label:<22} {value}")

def ui_badge(badge: dict):
    print(f"{Colors.WARNING}🏅 Badge unlocked: {badge['name']}{Colors.ENDC}")
    print(f"   {badge['description']}\n")

# =========================================================
# Utils
# =========================================================
def load_badges(path: Path):
    if not path.exists():
        return {} 
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)

def normalize_answer(s: str) -> str:
    s = s.strip().lower()
    s = s.strip("\"'“”‘’`´")
    s = re.sub(r"\s+", " ", s)
    return s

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
            required_total = {"A1": 100, "A2": 200, "B1": 300}.get(level, 9999)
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

    if not BADGES_PATH.exists():
        ui_title("⚠️  Warning")
        print(f"Datei nicht gefunden: {BADGES_PATH}")
        print("Badges werden nicht funktionieren, aber du kannst spielen.")
        badges_by_level = {}
    else:
        badges_by_level = load_badges(BADGES_PATH)

    ui_title("🇪🇸 Hola, este es tu tutor personal de español-IA! 🤖")
    ui_hint("Type ‘exit’ to quit.\n")

    print("Connecting to Neural Network...")
    try:
        query_ollama([{"role":"user", "content":"hi"}], 0.1)
        print(f"{Colors.GREEN}✅ AI Connected.{Colors.ENDC}")
    except:
        print(f"{Colors.FAIL}❌ Could not connect to Ollama.{Colors.ENDC}")
        return

    while True:
        # ---------------------------------
        # Level & Difficulty
        # ---------------------------------
        level, target_difficulty = level_and_difficulty_from_points(points_total)
        skill_stats_level = skill_stats_by_level[level]

        # ---------------------------------
        # Bias Decay
        # ---------------------------------
        DECAY = 0.92
        for k in skill_bias:
            skill_bias[k] = 1.0 + (skill_bias[k] - 1.0) * DECAY

        # ---------------------------------
        # Skill wählen
        # ---------------------------------
        available_skills = ["Grammar", "Reading", "Vocab"]
        MIN_W = 0.25
        weights = [max(MIN_W, skill_bias.get(s, 1.0)) for s in available_skills]
        picked_skill = random.choices(available_skills, weights=weights, k=1)[0]

        # ---------------------------------
        # Aufgabe GENERIEREN (KI)
        # ---------------------------------
        task_prompt = generate_ai_task(level, target_difficulty, picked_skill)
        
        if not task_prompt:
            print("Fehler bei der Generierung. Versuche es erneut...")
            continue

        # ---------------------------------
        # UI: Aufgabe anzeigen
        # ---------------------------------
        display_text = task_prompt.replace(f"Skill: {picked_skill} | Difficulty: {target_difficulty}", "").strip()
        print("\n" + display_text)
        
        user = input(f"\n{Colors.CYAN}> {Colors.ENDC}").strip()
        if user.lower() in {"exit", "quit"}:
            ui_section("👋 ¡Hasta luego!")
            print("Session beendet. ¡Buen trabajo!")
            break

        # ---------------------------------
        # KI Bewertung (STRIKT & COLD)
        # ---------------------------------
        is_correct, evaluation_text = evaluate_ai_answer(task_prompt, user)

        # ---------------------------------
        # Logik Updates
        # ---------------------------------
        prev = last_answer_correct_by_level[level]
        is_comeback = (is_correct and prev is False)
        last_answer_correct_by_level[level] = is_correct

        comeback_by_level = {"A1": False, "A2": False, "B1": False}
        comeback_by_level[level] = is_comeback

        if is_correct:
            streak_by_level[level] += 1
        else:
            streak_by_level[level] = 0

        skill_stats_level[picked_skill]["asked"] += 1
        if is_correct:
            skill_stats_level[picked_skill]["correct"] += 1
        else:
            skill_stats_level[picked_skill]["wrong"] += 1

        BOOST_WRONG = 0.35
        PULL_OTHERS = 0.18
        REWARD = 0.10

        if not is_correct:
            skill_bias[picked_skill] *= (1.0 + BOOST_WRONG)
            for other in skill_bias:
                if other != picked_skill:
                    skill_bias[other] *= (1.0 - PULL_OTHERS)
        else:
            for k in skill_bias:
                skill_bias[k] = 1.0 + (skill_bias[k] - 1.0) * (1.0 - REWARD)

        for k in skill_bias:
            skill_bias[k] = min(3.0, max(0.25, skill_bias[k]))

        total_bias = sum(skill_bias.values()) or 1.0
        for k in skill_bias:
            skill_bias[k] = skill_bias[k] / total_bias * 3.0

        # Punkte
        delta = target_difficulty if is_correct else -target_difficulty
        new_total = max(0, points_total + delta)
        actual_change = new_total - points_total
        points_total = new_total

        if is_correct:
            points_by_level[level] += target_difficulty

        # Badges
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

        # Evaluation anzeigen
        print("\n" + LINE)
        if is_correct:
            print(f"{Colors.GREEN}{Colors.BOLD}✅ CORRECT{Colors.ENDC}")
        else:
            print(f"{Colors.FAIL}{Colors.BOLD}❌ INCORRECT{Colors.ENDC}")
        print(LINE)
        
        # Zeige den KI-Text (Solution, Answer, Feedback)
        print(f"\n{evaluation_text}\n")

        # Status
        ui_section("📊 STATUS")
        ui_kv("Points change:", f"{actual_change:+}")
        ui_kv("Total points:", f"{points_total}")
        ui_kv("Current level:", f"{level}")
        ui_kv("Current difficulty:", f"{target_difficulty}")
        ui_kv(f"Points earned in {level}:", f"{points_by_level[level]}" + "\n")

if __name__ == "__main__":
    main()