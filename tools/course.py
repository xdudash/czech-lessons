#!/usr/bin/env python3
"""Инструмент курса. Только стандартный Python 3.9+.

  python3 tools/course.py check  [путь|id|юнит]   проверка исходников
  python3 tools/course.py blind  <юнит|id>        задания без ответов (для слепого решения)
  python3 tools/course.py compare <юнит|id>       сверка слепых ответов из review/ с ключами
  python3 tools/course.py status                  что готово по плану
  python3 tools/course.py plan                    проверка плана, сборка plan/PLAN.md
  python3 tools/course.py export [A0 A1 ...]      сборка файлов для импорта в dist/
"""
import collections, hashlib, json, random, re, sys, unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEVELS = ["A0", "A1", "A2", "B1", "B2", "C1", "C2"]
MIN_LEVEL = {  # с какого уровня разрешён тип
    "single_choice": "A0", "multiple_select": "A0", "true_false": "A0", "matching": "A0",
    "drag_to_category": "A0", "dropdown_blank": "A0", "fill_blank": "A0", "sentence_builder": "A0",
    "dialogue_choose_reply": "A0", "natural_phrase": "A0", "dialogue_order": "A0", "word_bank": "A0",
    "real_document": "A0", "real_message": "A0", "real_schedule": "A0", "real_menu": "A0",
    "true_false_list": "A1", "find_error": "A1", "transformation": "A1", "reading_comprehension": "A1",
    "cloze_text": "A1", "branching_dialogue": "A1", "meaning_in_context": "A1",
    "correct_error": "A2", "hidden_meaning": "A2",
}
CHOICE = {"single_choice", "multiple_select", "dialogue_choose_reply", "natural_phrase", "meaning_in_context",
          "hidden_meaning", "real_document", "real_message", "real_schedule"}
UK_OPTIONS = {"meaning_in_context", "hidden_meaning"}
TYPED = {"fill_blank", "cloze_text", "correct_error", "transformation"}
MAX_TYPED = {"A0": 2, "A1": 3, "A2": 4, "B1": 5, "B2": 5, "C1": 5, "C2": 5}
SKILL = {"single_choice": ["vocabulary"], "multiple_select": ["vocabulary"], "true_false": ["reading"],
         "true_false_list": ["reading"], "matching": ["vocabulary"], "drag_to_category": ["vocabulary"],
         "dropdown_blank": ["grammar"], "fill_blank": ["grammar", "writing"], "cloze_text": ["grammar", "writing"],
         "word_bank": ["vocabulary", "grammar"], "sentence_builder": ["grammar", "writing"],
         "dialogue_order": ["dialogue"], "dialogue_choose_reply": ["dialogue"], "branching_dialogue": ["dialogue", "real_life"],
         "find_error": ["grammar"], "correct_error": ["grammar", "writing"], "transformation": ["grammar", "writing"],
         "reading_comprehension": ["reading"], "meaning_in_context": ["vocabulary", "nuance"],
         "natural_phrase": ["natural_language"], "hidden_meaning": ["pragmatics"], "real_document": ["reading", "real_life"],
         "real_message": ["reading", "real_life"], "real_schedule": ["reading", "real_life"], "real_menu": ["reading", "real_life"]}
FIELDS = {
    "single_choice": "right wrong ?prompt", "multiple_select": "right wrong ?prompt", "true_false": "statement answer ?text",
    "true_false_list": "text true false", "fill_blank": "sentence answers ?hint", "dropdown_blank": "sentence",
    "cloze_text": "text", "word_bank": "sentences extra", "drag_to_category": "groups", "matching": "pairs",
    "sentence_builder": "sentence context", "dialogue_order": "lines", "dialogue_choose_reply": "dialogue right wrong",
    "branching_dialogue": "steps success", "find_error": "sentence", "correct_error": "sentence answers",
    "transformation": "source answers", "reading_comprehension": "text questions", "meaning_in_context": "context target right wrong",
    "natural_phrase": "situation right wrong", "hidden_meaning": "context right wrong",
    "real_document": "title fields question right wrong", "real_message": "sender body question right wrong",
    "real_schedule": "title rows question right wrong", "real_menu": "items questions"}
# Словацкие слова, которых в чешском нет: главный риск, потому что образец курса словацкий.
SLOVAK = set("sa som nie čo áno ďakujem dovidenia viem chcem robiť pracujem môžem môže veľmi tiež alebo lebo iba keď pretože teraz "
             "zajtra sú bol bola boli prečo koľko niečo nič všetko dieťa izba raňajky mlieko chlieb kuchyňa cez byť mať ísť "
             "hovorím volám sme nech páči zľava lekáreň električka stanica-sk otázka-sk ktorý ktorá ktoré aký-sk veľa málo-sk "
             "potrebujem rozumiem-sk ulica-sk námestie zdravie ráno-sk mesiac týždeň štvrtok pondelok piatok sobota-sk nedeľa "
             "december január február apríl máj jún júl".split())
SLOVAK = {w for w in SLOVAK if not w.endswith("-sk")} - {"volám"}
CYR = re.compile(r"[а-яіїєґА-ЯІЇЄҐ]")
WORD = re.compile(r"[^\W\d_]+", re.U)


def norm(s): return re.sub(r"[.!?]", "", s.strip().lower())
def fold(s): return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))
def rng(key): return random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:12], 16))
def shuffled(items, key, avoid_same=False):
    out = list(items); r = rng(key)
    for _ in range(20):
        r.shuffle(out)
        if not avoid_same or out != list(items) or len(set(map(str, items))) < 2: break
    return out


def as_list(v): return v if isinstance(v, list) else [v]
def braces(s): return re.findall(r"\{([^{}]+)\}", s)
def brackets(s): return re.findall(r"\[([^\[\]]+)\]", s)


def plan():
    """plan.json и уроки новых юнитов из plan/units/<юнит>.json: список из 10 [название, язык, ситуация]."""
    P = json.loads((ROOT / "plan/plan.json").read_text("utf-8")); out = {}
    for u in P["units"]:
        own = {k: v for k, v in P["lessons"].items() if v["unit"] == u["id"]}; f = ROOT / "plan/units" / f"{u['id']}.json"
        if not own and f.exists():
            for i, (t, l, s) in enumerate(json.loads(f.read_text("utf-8")), 1):
                own[f"{u['id']}-l{i:02d}"] = {"unit": u["id"], "level": u["level"], "title": t, "language": l, "situation": s}
        out.update(own)
    P["lessons"] = out
    return P


def cmd_plan(args):
    """Проверка плана и сборка plan/PLAN.md."""
    try: P = plan()
    except ValueError as e: print("Битый файл в plan/units:", e); return 1
    bad, seen, langs, empty = [], {}, {}, []
    md = ["# План чешского курса", "", "Собран командой `python3 tools/course.py plan`. Руками не править.", ""]
    for u in P["units"]:
        ls = {k: v for k, v in P["lessons"].items() if v["unit"] == u["id"]}
        md += [f"## {u['id']}: {u['title']}", ""] + ([f"Содержание: {u['focus']}", ""] if u.get("focus") else [])
        if not ls: empty.append(u["id"]); md += ["Уроки ещё не расписаны.", ""]; continue
        if len(ls) != 10: bad.append(f"{u['id']}: уроков {len(ls)}, нужно 10")
        md += ["| ID | Урок | Язык | Ситуация |", "|---|---|---|---|"]
        for i, (k, v) in enumerate(ls.items(), 1):
            t, l = v["title"], v["language"]
            if not all(isinstance(v[x], str) and v[x].strip() for x in ("title", "language", "situation")): bad.append(f"{k}: пустое поле"); continue
            if len(t) > 50: bad.append(f"{k}: название длиннее 50 знаков")
            if norm(t) in seen: bad.append(f"{k}: название уже есть в {seen[norm(t)]}")
            if norm(l) in langs and not t.startswith("Повторення"): bad.append(f"{k}: тот же языковой материал, что в {langs[norm(l)]}")
            if i == 10 and not t.startswith("Повторення"): bad.append(f"{k}: десятый урок начинается со слова «Повторення»")
            seen[norm(t)] = k; langs[norm(l)] = k
            md.append(f"| `{k}` | {t} | {l} | {v['situation']} |")
        md.append("")
    (ROOT / "plan/PLAN.md").write_text("\n".join(md) + "\n", "utf-8")
    [print("✗", b) for b in bad]
    print(f"Юнитов {len(P['units'])}, расписано {len(P['units']) - len(empty)}, ошибок {len(bad)}. Первый нерасписанный: {empty[0] if empty else 'нет'}")
    return 1 if bad else 0


def find(targets):
    files = sorted((ROOT / "lessons").glob("*/u*/*.json"))
    if not targets: return files
    out = []
    for t in targets:
        p = Path(t)
        if p.is_file(): out.append(p.resolve())
        else:
            hit = [f for f in files if f.stem == t or f.stem.startswith(t + "-") or f.parts[-3].lower() == t.lower()]
            if not hit: sys.exit(f"Ничего не найдено: {t}")
            out += hit
    return out


# ---------- сборка в формат приложения ----------
def options(task, key, uk):
    lab = "text" if uk else "cs"
    opts = [(o, True) for o in as_list(task["right"])] + [(o, False) for o in task["wrong"]]
    return [{"id": "abcdefgh"[i], lab: o, "correct": c} for i, (o, c) in enumerate(shuffled(opts, key))]


def questions(qs, key):
    return [{"question": q["q"], "options": options(q, f"{key}q{i}", bool(q.get("uk")) or bool(CYR.search(as_list(q["right"])[0])))}
            for i, q in enumerate(qs)]


def tokens(sentence):
    """Знаки препинания остаются приклеены к слову: отдельных кнопок для точки нет."""
    return sentence.split()


def build_task(t, lid, n, words):
    ty, eid = t["type"], f"{lid}-ex{n:02d}"
    ex = {"id": eid, "lessonId": lid, "type": ty, "order": n, "instruction": t["instruction"], "skill": SKILL[ty],
          "explanation": t["why"]}
    ids = [w["id"] for w in words if w["cs"] in t.get("words", [])]
    if ids: ex["wordIds"] = ids
    if ty in CHOICE:
        uk = ty in UK_OPTIONS or bool(CYR.search(as_list(t["right"])[0]))
        ex["options"] = options(t, eid, uk)
    if ty == "single_choice" and t.get("prompt"): ex["prompt"] = t["prompt"]
    if ty == "multiple_select":
        if t.get("prompt"): ex["prompt"] = t["prompt"]
        ex["instruction"] = f'{t["instruction"].rstrip()} (правильних: {len(t["right"])})'
    if ty == "true_false":
        ex.update(statement=t["statement"], correctAnswer=t["answer"])
        if t.get("text"): ex["text"] = t["text"]
    if ty == "true_false_list":
        st = [(s, True) for s in t["true"]] + [(s, False) for s in t["false"]]
        ex.update(text=t["text"], statements=[{"cs": s, "correct": c} for s, c in shuffled(st, eid)])
    if ty == "fill_blank":
        ex.update(sentence=t["sentence"].replace("___", "______"), acceptedAnswers=t["answers"])
        if t.get("hint"): ex["hint"] = t["hint"]
    if ty in ("dropdown_blank", "cloze_text"):
        parts, b = [], 0
        pat = r"(\[[^\[\]]+\])" if ty == "dropdown_blank" else r"(\{[^{}]+\})"
        for p in re.split(pat, t["sentence"] if ty == "dropdown_blank" else t["text"]):
            if not p: continue
            if p[0] in "[{" and p[-1] in "]}":
                b += 1; v = [x.strip() for x in p[1:-1].split("|")]
                parts.append({"blankId": f"b{b}", "options": shuffled(v, f"{eid}b{b}"), "correct": v[0]} if ty == "dropdown_blank"
                             else {"blankId": f"b{b}", "acceptedAnswers": v})
            else: parts.append({"text": p})
        ex["sentenceParts" if ty == "dropdown_blank" else "textParts"] = parts
    if ty == "word_bank":
        items = [{"sentence": re.sub(r"\{[^{}]+\}", "______", s), "correct": braces(s)[0]} for s in t["sentences"]]
        ex.update(items=items, wordBank=shuffled([i["correct"] for i in items] + t["extra"], eid), extraWords=[])
    if ty == "drag_to_category":
        ex["categories"] = [{"id": k, "title": k} for k in t["groups"]]
        ex["items"] = shuffled([{"cs": i, "category": k} for k, v in t["groups"].items() for i in v], eid)
    if ty == "matching": ex["pairs"] = [{"left": a, "right": b} for a, b in t["pairs"]]
    if ty == "sentence_builder":
        ex.update(tokens=shuffled(tokens(t["sentence"]), eid, True), correctSentence=t["sentence"], context=t["context"])
    if ty == "dialogue_order":
        ls = [{"id": f"l{i+1}", "cs": s} for i, s in enumerate(t["lines"])]
        ex.update(lines=shuffled(ls, eid, True), correctOrder=[x["id"] for x in ls])
    if ty == "dialogue_choose_reply": ex["dialogue"] = [{"speaker": a, "cs": b} for a, b in t["dialogue"]]
    if ty == "branching_dialogue":
        nodes = {}
        for i, s in enumerate(t["steps"], 1):
            ch = [(s["right"], True)] + [(w, False) for w in s["wrong"]]
            nxt = f"n{i+1}" if i < len(t["steps"]) else "success"
            nodes[f"n{i}"] = {"speaker": s["speaker"], "cs": s["cs"], "choices": [
                {"id": f"n{i}c{j}", "cs": o, "next": nxt if c else "fail", "quality": "best" if c else "wrong"}
                for j, (o, c) in enumerate(shuffled(ch, f"{eid}n{i}"), 1)]}
        ex.update(nodes=nodes, startNode="n1", successMessage=t["success"])
    if ty == "find_error":
        bad, good = [x.strip() for x in brackets(t["sentence"])[0].split(">")]
        ex.update(sentence=re.sub(r"\[[^\]]+\]", bad, t["sentence"]), errorToken=bad, correctToken=good)
    if ty == "correct_error": ex.update(sentence=t["sentence"], acceptedAnswers=t["answers"])
    if ty == "transformation": ex.update(source=t["source"], acceptedAnswers=t["answers"])
    if ty == "reading_comprehension": ex.update(text=t["text"], questions=questions(t["questions"], eid))
    if ty == "meaning_in_context": ex.update(context=t["context"], target=t["target"])
    if ty == "natural_phrase": ex["situation"] = t["situation"]
    if ty == "hidden_meaning": ex["context"] = t["context"]
    if ty in ("real_document", "real_message", "real_schedule"): ex["question"] = t["question"]
    if ty == "real_document": ex["document"] = {"title": t["title"], "fields": [{"label": a, "value": b} for a, b in t["fields"]]}
    if ty == "real_message": ex["message"] = {"sender": t["sender"], "body": t["body"]}
    if ty == "real_schedule": ex["schedule"] = {"title": t["title"], "rows": [{"day": a, "hours": b} for a, b in t["rows"]]}
    if ty == "real_menu":
        ex.update(menuData=[{"category": a, "item": b, "price": c} for a, b, c in t["items"]], questions=questions(t["questions"], eid))
    return ex


def minutes(L):
    s = 15 * len(L["theory"]) + 5 * len(L["words"]) + 90
    s += sum(35 if t["type"] in TYPED | {"reading_comprehension", "branching_dialogue", "true_false_list", "word_bank", "real_menu"} else 20 for t in L["tasks"])
    return max(4, round(s / 60))


def build(L, order=0, topic="", nxt=None):
    lid = L["id"]
    words = [{"id": f"{lid}-w{i:02d}", **w} for i, w in enumerate(L["words"], 1)]
    W = [{"id": w["id"], "cs": w["cs"], "uk": w["uk"], "exampleCs": w["exCs"], "exampleUk": w["exUk"], "pronunciationUk": w["say"],
          "level": L["level"], "topic": topic, "lessonId": lid, "tags": [lid[:9], L["level"].lower()]} for w in words]
    ex = [build_task(t, lid, i, words) for i, t in enumerate(L["tasks"], 1)]
    f, m = L["final"], minutes(L)
    steps = [{"id": f"f{i}", "prompt": s["prompt"], "options": [{k: v for k, v in o.items() if k != "id"} for o in
              options(s, f"{lid}f{i}", bool(CYR.search(s["right"])))]} for i, s in enumerate(f["steps"], 1)]
    return {
        "id": lid, "sectionId": lid[:9], "level": L["level"], "title": L["title"], "description": L["description"], "topic": topic,
        "order": order, "xpReward": 15, "estimatedMinutes": m, "isPublished": False, "isLocked": False, "intro": L["goal"],
        "completionMessage": L["done"], "updatedAt": "2026-12-27T00:00:00+01:00", "words": W,
        "startScreen": {"screenType": "lesson_start", "eyebrow": f'{L["level"]} · {topic}', "title": L["title"], "shortDescription": L["goal"],
                        "outcomes": L["outcomes"], "newWords": [w["cs"] for w in words], "exercisesCount": len(ex), "reward": "+15 XP",
                        "estimatedMinutes": m, "button": "Почати урок →"},
        "theoryScreens": [{"id": f"theory-{i}", "screenType": "theory", "order": i, "title": t["title"], "text": t["text"],
                           "examples": t["examples"], "shortRule": t["rule"], "button": "Далі →",
                           **({"commonMistakes": [{"mistake": a, "correct": b} for a, b in t["mistakes"]]} if t.get("mistakes") else {})}
                          for i, t in enumerate(L["theory"], 1)],
        # без wordId: иначе приложение теряет подсказку произношения
        "wordsScreen": {"screenType": "lesson_words", "title": "Нові слова й фрази", "subtitle": "Прочитай кожне слово з прикладом: далі вони будуть у вправах.",
                        "items": [{"cs": w["cs"], "uk": w["uk"], "pronunciationUk": w["say"], "exampleCs": w["exCs"], "exampleUk": w["exUk"]} for w in words],
                        "button": "До вправ →"},
        "exercises": ex,
        "finalSituation": {"id": "final-situation", "type": "interactive_scenario", "title": f["title"], "description": f["description"],
                           "steps": steps, "passRequirement": f"{max(1, len(steps) - 1)}/{len(steps)}", "successMessage": "Ситуацію вирішено! " + L["done"]},
        "resultScreen": {"screenType": "lesson_result", "title": "Урок завершено!", "text": L["done"], "nowYouKnow": L["outcomes"],
                         "newWordsCount": len(words), "exercisesCompleted": len(ex), "xpReward": 15, "mistakesMessage": "Повторити помилки",
                         "buttons": ["Продовжити", "Пройти ще раз", "Повторити помилки"], **({"nextLesson": nxt} if nxt else {})},
        "localization": {"uiLanguages": ["uk"], "targetLanguage": "cs", "fallbackUiLanguage": "uk"}}


# ---------- проверки ----------
def strings(o, path=""):
    if isinstance(o, str): yield path, o
    elif isinstance(o, dict):
        for k, v in o.items():
            yield from strings(k, path + ".key") if path.endswith("groups") else ()
            yield from strings(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from strings(v, f"{path}[{i}]")


def mentions(word, text):
    """Слово встречается в любой форме: сравнение по основе без диакритики."""
    hay = [fold(w) for w in WORD.findall(text)]
    parts = [fold(w) for w in WORD.findall(word)]
    big = [p for p in parts if len(p) > 3] or parts
    return any(any(h.startswith(p[:max(3, len(p) - 2)]) if len(p) > 3 else h == p for h in hay) for p in big)


def check_choice(t, where, E, W, uk_ok=True):
    r, w = as_list(t["right"]), t["wrong"]
    al = r + w
    if t.get("type") == "multiple_select":
        if not 2 <= len(r) <= 4 or len(w) < 2: E(where, "multiple_select: 2-4 верных и минимум 2 неверных")
    elif len(r) != 1 or not 2 <= len(w) <= 3: E(where, "нужен ровно 1 верный и 2-3 неверных варианта")
    if len({norm(str(x)) for x in al}) != len(al): E(where, "варианты повторяются")
    if len({bool(CYR.search(x)) for x in al}) > 1: E(where, "варианты на разных языках: язык выдаёт ответ")
    if any(re.search(r"усі (варіанти|відповіді)|жоден з", x.lower()) for x in al): E(where, "запрещены «усі варіанти» и «жоден з»")


def check(L, file, P, full=True):
    errs, warns = [], []
    E = lambda w, m: errs.append(f"{w}: {m}")
    W = lambda w, m: warns.append(f"{w}: {m}")
    need = "id level title description goal outcomes done theory words tasks final".split()
    miss = [k for k in need if k not in L]
    if miss: return [f"нет полей: {', '.join(miss)}"], []
    lid, lv = L["id"], L["level"]
    if lv not in LEVELS: return [f"неизвестный уровень {lv}"], []
    p = P.get(lid)
    if full:
        if file.stem != lid: E("id", "не совпадает с именем файла")
        if not p: E("id", "нет в plan/plan.json")
        elif p["level"] != lv: E("level", f"в плане {p['level']}")
    if not 3 <= len(L["outcomes"]) <= 5: E("outcomes", "нужно 3-5 результатов")
    lim = 2 if lv == "A0" else 4
    if not 1 <= len(L["theory"]) <= lim: E("theory", f"нужно 1-{lim} экранов")
    for i, t in enumerate(L["theory"], 1):
        for k in ("title", "text", "examples", "rule"):
            if not t.get(k): E(f"theory {i}", f"нет {k}")
        if len(t.get("text", "")) > 450: E(f"theory {i}", "текст длиннее 450 знаков, на телефоне это стена")
        if len(t.get("examples", [])) < 2: E(f"theory {i}", "нужно минимум 2 примера")
    if not 5 <= len(L["words"]) <= 8: E("words", "нужно 5-8 слов")
    T = L["tasks"]
    lo, hi = (10, 12) if lv == "A0" else (12, 15)
    if not lo <= len(T) <= hi: E("tasks", f"для {lv} нужно {lo}-{hi} заданий, сейчас {len(T)}")
    blob = [json.dumps(t, ensure_ascii=False) for t in T]
    known = {w.get("cs") for w in L["words"]}
    for w in L["words"]:
        c = w.get("cs", "?")
        for k in ("cs", "uk", "say", "exCs", "exUk"):
            if not w.get(k): E(f"слово {c}", f"нет {k}")
        if re.search(r"[,;/()]", w.get("uk", "")): E(f"слово {c}", "uk: только один перевод, без запятых и скобок (иначе в практике его невозможно ввести)")
        if not mentions(c, w.get("exCs", "")): E(f"слово {c}", "примера с этим словом нет")
        n = sum(mentions(c, b) for b in blob)
        if n < 2: E(f"слово {c}", f"встречается в {n} заданиях, нужно минимум 2")
    typed, seq, longest, choice_n, tf = 0, [], 0, 0, []
    for i, t in enumerate(T, 1):
        ty = t.get("type"); at = f"ex{i:02d} {ty}"
        if ty not in MIN_LEVEL: E(at, "неизвестный тип"); continue
        seq.append(ty)
        if LEVELS.index(lv) < LEVELS.index(MIN_LEVEL[ty]): E(at, f"разрешён только с {MIN_LEVEL[ty]}")
        spec = FIELDS[ty].split(); req = [f for f in spec if f[0] != "?"] + ["instruction", "why"]
        ok = {f.lstrip("?") for f in spec} | {"type", "instruction", "why", "words"}
        bad = [f for f in req if f not in t or t[f] in ("", [], {}, None)]
        if bad: E(at, f"нет полей: {', '.join(bad)}"); continue
        if set(t) - ok: E(at, f"лишние поля: {', '.join(set(t) - ok)}")
        if not CYR.search(t["instruction"]): E(at, "инструкция должна быть на украинском")
        if not 15 <= len(t["why"]) <= 260 or not CYR.search(t["why"]): E(at, "why: 15-260 знаков, на украинском, с причиной")
        for w in t.get("words", []):
            if w not in known: E(at, f"words: «{w}» нет среди слов урока")
        typed += ty in TYPED
        if ty in CHOICE:
            check_choice(t, at, E, W)
            if ty != "multiple_select":
                choice_n += 1; longest += len(as_list(t["right"])[0]) > max(map(len, t["wrong"]))
        if ty in UK_OPTIONS and not CYR.search(as_list(t["right"])[0]): E(at, "варианты должны быть на украинском")
        if ty == "natural_phrase" and CYR.search(as_list(t["right"])[0]): E(at, "варианты должны быть на чешском")
        if ty == "true_false":
            if not isinstance(t["answer"], bool): E(at, "answer: true или false")
            tf.append(t["answer"])
        if ty == "true_false_list" and not 3 <= len(t["true"]) + len(t["false"]) <= 5: E(at, "нужно 3-5 утверждений")
        if ty == "fill_blank":
            if t["sentence"].count("___") != 1 or "____" in t["sentence"]: E(at, "в предложении ровно один пропуск ___")
        if ty in ("fill_blank", "correct_error", "transformation"):
            a = t["answers"]
            if len(a) > 3: E(at, "больше 3 ответов: задание слишком открытое, сузь его")
            if len({norm(x) for x in a}) != len(a): E(at, "ответы отличаются только регистром или . ! ? (приложение это не различает)")
            if any(CYR.search(x) for x in a): E(at, "ответ должен быть на чешском")
            if lv == "A0" and not all(x.isascii() for x in a): E(at, "A0: набирать только слова без ř, ě, í, ů: чешской клавиатуры у новичка ещё нет. Знаки тренируй выбором")
            if any("," in x for x in a) and not re.search(r"ком[аиоу]", t["instruction"]): E(at, "запятая в набираемом ответе: приложение требует её точно, перефразируй")
            if ty == "fill_blank" and any(len(x.split()) > 3 for x in a): E(at, "в пропуск не больше 3 слов")
            if ty != "fill_blank" and any(len(x.split()) > 9 for x in a): E(at, "набирать не больше 9 слов")
            src = t.get("source") or (t["sentence"] if ty == "correct_error" else None)
            if src and norm(src) in {norm(x) for x in a}: E(at, "исходная фраза совпадает с ответом: задание нерешаемо")
        if ty == "dropdown_blank":
            bl = brackets(t["sentence"])
            if not 1 <= len(bl) <= 3: E(at, "нужно 1-3 пропуска [верно|неверно|неверно]")
            for b in bl:
                v = [x.strip() for x in b.split("|")]
                if not 2 <= len(v) <= 4 or len(set(v)) != len(v) or "=" in b: E(at, f"плохой пропуск [{b}]")
        if ty == "cloze_text":
            if not 2 <= len(braces(t["text"])) <= 4: E(at, "нужно 2-4 пропуска {ответ}")
        if ty == "word_bank":
            if not 3 <= len(t["sentences"]) <= 5 or any(len(braces(s)) != 1 for s in t["sentences"]): E(at, "3-5 предложений, в каждом один {ответ}")
            b = [braces(s)[0] for s in t["sentences"] if braces(s)] + t["extra"]
            if len(set(b)) != len(b): E(at, "слова в банке повторяются")
            if not 1 <= len(t["extra"]) <= 3: E(at, "нужно 1-3 лишних слова")
        if ty == "drag_to_category":
            g = t["groups"]; al = [x for v in g.values() for x in v]
            if not 2 <= len(g) <= 3 or not 5 <= len(al) <= 9: E(at, "2-3 группы, всего 5-9 карточек")
            if len(set(al)) != len(al): E(at, "карточка попала в две группы")
            if any(":" in k or re.fullmatch(r"[a-zA-Z]?\d+", k) for k in g): E(at, "название группы: понятный текст без двоеточия, его видит ученик")
        if ty == "matching":
            a, b = [x[0] for x in t["pairs"]], [x[1] for x in t["pairs"]]
            if not 4 <= len(a) <= 6: E(at, "нужно 4-6 пар")
            if len(set(a)) != len(a) or len({norm(x) for x in b}) != len(b): E(at, "одинаковые карточки: два верных решения")
        if ty == "sentence_builder":
            n = len(tokens(t["sentence"])); first = tokens(t["sentence"])[0].strip(",.!?")
            if not 3 <= n <= 9: E(at, "нужно 3-9 слов")
            if first not in t["context"] + t["instruction"]: E(at, f"порядок слов в чешском свободный: назови в context первое слово «{first}»")
        if ty == "dialogue_order" and not 3 <= len(t["lines"]) <= 5: E(at, "нужно 3-5 реплик")
        if ty == "branching_dialogue":
            if not 3 <= len(t["steps"]) <= 5: E(at, "нужно 3-5 шагов")
            for s in t["steps"]:
                if not all(s.get(k) for k in ("speaker", "cs", "right", "wrong")): E(at, "в шаге нужны speaker, cs, right, wrong"); continue
                check_choice(s, at, E, W)
        if ty == "find_error":
            b = brackets(t["sentence"])
            if len(b) != 1 or b[0].count(">") != 1: E(at, "ровно одна отметка [ошибка>верно]")
            else:
                x, y = [q.strip() for q in b[0].split(">")]
                plain = re.sub(r"\[[^\]]+\]", x, t["sentence"])
                if " " in x or " " in y: E(at, "ошибка и исправление: по одному слову")
                if norm(x) == norm(y): E(at, "ошибка совпадает с исправлением")
                if [norm(q) for q in plain.split()].count(norm(x)) != 1: E(at, "слово с ошибкой должно стоять один раз и не перед запятой")
        if ty in ("reading_comprehension", "real_menu"):
            if not 2 <= len(t["questions"]) <= 4: E(at, "нужно 2-4 вопроса")
            for q in t["questions"]:
                if not all(q.get(k) for k in ("q", "right", "wrong")): E(at, "в вопросе нужны q, right, wrong"); continue
                check_choice(q, at, E, W)
        if ty == "meaning_in_context" and t["target"] not in t["context"]: E(at, "target должен дословно стоять в context")
        body = t.get("text") if ty in ("reading_comprehension", "true_false_list") else None
        if body and len(body) > {"A0": 160, "A1": 350, "A2": 600, "B1": 900, "B2": 1200, "C1": 1500, "C2": 1800}[lv]: E(at, "текст слишком длинный для уровня")
    if typed > MAX_TYPED[lv]: E("tasks", f"набирать руками {typed} раз, для {lv} максимум {MAX_TYPED[lv]}")
    if typed < 1: E("tasks", "нужно хотя бы одно задание с вводом")
    c = collections.Counter(seq)
    for k, n in c.items():
        if n > 2: E("tasks", f"{k} повторяется {n} раза, максимум 2")
    if len(c) < 8: E("tasks", f"разных типов {len(c)}, нужно минимум 8")
    for a, b in zip(seq, seq[1:]):
        if a == b: E("tasks", f"два {a} подряд")
    if seq and seq[0] in TYPED: E("tasks", "урок не начинается с ввода: сначала узнавание")
    if choice_n >= 4 and longest / choice_n > 0.6: E("tasks", f"верный вариант самый длинный в {longest} из {choice_n}: ответ угадывается по длине")
    if len(tf) >= 2 and len(set(tf)) == 1: E("tasks", "все true_false с одинаковым ответом")
    F = L["final"]
    if not all(F.get(k) for k in ("title", "description", "steps")): E("final", "нужны title, description, steps")
    else:
        if not 3 <= len(F["steps"]) <= 4: E("final", "нужно 3-4 шага")
        for s in F["steps"]:
            if not all(s.get(k) for k in ("prompt", "right", "wrong")): E("final", "в шаге нужны prompt, right, wrong")
            else: check_choice(s, "final", E, W)
    allow = {w.lower() for w in L.get("allowSlovak", [])}
    for path, s in strings({k: v for k, v in L.items() if k not in ("id", "level", "allowSlovak")}):
        if path.endswith(".type"): continue
        for w in WORD.findall(s):
            lw = w.lower()
            if CYR.search(w):
                if re.search(r"[ыэъёЫЭЪЁ]", w): E(path, f"русская буква в слове «{w}»")
                if re.search(r"[a-zA-Z]", w): E(path, f"латиница внутри кириллицы: «{w}»")
            elif lw not in allow and (lw in SLOVAK or re.search(r"[ľĺŕôä]", lw)): E(path, f"словацкое слово «{w}»")
        if s != s.strip() or "  " in s: E(path, "лишние пробелы")
    return errs, warns


def load(f):
    try: return json.loads(Path(f).read_text("utf-8")), None
    except Exception as e: return None, f"битый JSON: {e}"


def cmd_check(args):
    P = plan()["lessons"]; files = find(args); bad = 0
    want = {str(f.resolve()) for f in files}
    seqs, owners, sigs = {}, {}, {}
    out = collections.defaultdict(list)
    for f in sorted({*(ROOT / "lessons").glob("*/u*/*.json"), *map(Path, files)}, key=lambda x: x.stem):
        L, e = load(f); k = str(Path(f).resolve())
        if e: out[k].append(e); continue
        if "tasks" not in L or "words" not in L: out[k].append("нет tasks или words"); continue
        try: errs, _ = check(L, Path(f), P, full="lessons" in Path(f).parts)
        except (KeyError, TypeError, IndexError, AttributeError) as x: errs = [f"неверная структура: {type(x).__name__} {x}"]
        out[k] += errs
        q = tuple(t.get("type") for t in L["tasks"])
        if q in seqs: out[k].append(f"порядок типов точь-в-точь как в {seqs[q]}")
        seqs.setdefault(q, L["id"])
        for w in L["words"]:
            c = norm(w.get("cs", ""))
            if c in owners: out[k].append(f"слово «{c}» уже введено в {owners[c]}")
            owners.setdefault(c, L["id"])
        for i, t in enumerate(L["tasks"], 1):
            s = norm(json.dumps({a: b for a, b in t.items() if a not in ("instruction", "why", "words")}, ensure_ascii=False, sort_keys=True))
            if s in sigs: out[k].append(f"ex{i:02d}: такое же задание уже есть в {sigs[s]}")
            sigs.setdefault(s, f"{L['id']} ex{i:02d}")
    for k in sorted(want):
        if out[k]:
            bad += 1; print(f"\n✗ {Path(k).stem}"); [print("   ", m) for m in out[k]]
    print(f"\nПроверено: {len(want)}, без ошибок: {len(want) - bad}, с ошибками: {bad}")
    return 1 if bad else 0


def public_task(e):
    """Задание так, как его видит ученик, без ключей."""
    drop = {"id", "lessonId", "order", "skill", "explanation", "wordIds", "correctAnswer", "acceptedAnswers", "correctSentence",
            "correctOrder", "errorToken", "correctToken", "successMessage", "extraWords"}
    d = json.loads(json.dumps({k: v for k, v in e.items() if k not in drop}, ensure_ascii=False))
    def strip(o):
        if isinstance(o, dict):
            for k in ("correct", "quality", "next", "category", "acceptedAnswers"):
                if e["type"] == "real_menu" and k == "category": continue
                o.pop(k, None)
            for v in o.values(): strip(v)
        elif isinstance(o, list): [strip(v) for v in o]
    strip(d)
    if e["type"] == "matching":
        d["left"] = [p["left"] for p in e["pairs"]]; d["right"] = shuffled([p["right"] for p in e["pairs"]], e["id"]); d.pop("pairs")
    return d


def key_of(e):
    ty = e["type"]; label = lambda o: o.get("cs", o.get("text"))
    if ty == "multiple_select": return sorted(label(o) for o in e["options"] if o["correct"])
    if ty in CHOICE: return next(label(o) for o in e["options"] if o["correct"])
    if ty == "true_false": return e["correctAnswer"]
    if ty == "true_false_list": return [s["correct"] for s in e["statements"]]
    if ty in ("fill_blank", "correct_error", "transformation"): return {"any": e["acceptedAnswers"]}
    if ty == "dropdown_blank": return [p["correct"] for p in e["sentenceParts"] if "blankId" in p]
    if ty == "cloze_text": return [{"any": p["acceptedAnswers"]} for p in e["textParts"] if "blankId" in p]
    if ty == "word_bank": return [i["correct"] for i in e["items"]]
    if ty == "drag_to_category": return {i["cs"]: i["category"] for i in e["items"]}
    if ty == "matching": return {p["left"]: p["right"] for p in e["pairs"]}
    if ty == "sentence_builder": return e["correctSentence"]
    if ty == "dialogue_order": return e["correctOrder"]
    if ty == "branching_dialogue": return [next(c["cs"] for c in n["choices"] if c["quality"] == "best") for n in e["nodes"].values()]
    if ty == "find_error": return e["errorToken"]
    return [next(label(o) for o in q["options"] if o["correct"]) for q in e["questions"]]


def same(k, a):
    if isinstance(k, dict) and set(k) == {"any"}: return isinstance(a, str) and norm(a) in map(norm, k["any"])
    if isinstance(k, dict): return isinstance(a, dict) and set(k) == set(a) and all(same(k[x], a[x]) for x in k)
    if isinstance(k, list): return isinstance(a, list) and len(k) == len(a) and all(map(same, k, a))
    if isinstance(k, bool): return a is k
    return isinstance(a, str) and norm(k) == norm(a)


def digest(L): return hashlib.sha256(json.dumps([L["tasks"], L["final"]], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def cmd_blind(args):
    if not args: sys.exit("Укажи юнит или id")
    for f in find(args):
        L, e = load(f)
        if e: sys.exit(f"{f}: {e}")
        print_blind(L)
    return 0


def print_blind(L):
    B = build(L); T = {f"ex{x['order']:02d}": public_task(x) for x in B["exercises"]}
    for i, s in enumerate(B["finalSituation"]["steps"], 1):
        T[f"f{i}"] = {"type": "final", "prompt": s["prompt"], "situation": L["final"]["description"], "options": [o.get("cs", o.get("text")) for o in s["options"]]}
    print(json.dumps({"id": L["id"], "digest": digest(L), "tasks": T}, ensure_ascii=False, indent=1))


def compare_one(f):
    L, e = load(f)
    return [e] if e else compare_lesson(L, ROOT / "review" / f"{L['id']}.json")


def compare_lesson(L, r):
    if not r.exists(): return ["нет слепого решения в review/"]
    R, e = load(r)
    if e: return [e]
    if R.get("digest") != digest(L): return ["урок изменён после слепого решения: реши заново"]
    B = build(L); keys = {f"ex{x['order']:02d}": key_of(x) for x in B["exercises"]}
    for i, s in enumerate(L["final"]["steps"], 1): keys[f"f{i}"] = s["right"] if isinstance(s["right"], str) else s["right"][0]
    out, A, D = [], R.get("answers", {}), R.get("doubts", {})
    kinds = {f"ex{x['order']:02d}": x["type"] for x in B["exercises"]}
    for k, v in keys.items():
        a = A.get(k)
        if kinds.get(k) == "multiple_select" and isinstance(a, list): a = sorted(a)
        if a is None: out.append(f"{k}: нет ответа")
        elif not same(v, a): out.append(f"{k}: ключ {json.dumps(v, ensure_ascii=False)}, решение {json.dumps(a, ensure_ascii=False)}")
        if D.get(k): out.append(f"{k}: сомнение: {D[k]}")
    return out


def cmd_compare(args):
    bad = 0; files = find(args)
    for f in files:
        o = compare_one(f)
        if o: bad += 1; print(f"\n✗ {Path(f).stem}"); [print("   ", m) for m in o]
    print(f"\nСверено: {len(files)}, совпало полностью: {len(files) - bad}")
    return 1 if bad else 0


def cmd_status(args):
    P = plan(); have = {f.stem: f for f in find([])}; tot = collections.Counter()
    for u in P["units"]:
        ids = [i for i, l in P["lessons"].items() if l["unit"] == u["id"]]
        w = [i for i in ids if i in have]; r = [i for i in w if not compare_one(have[i])]
        ids = ids or [""] * 10
        tot["all"] += len(ids); tot["w"] += len(w); tot["r"] += len(r)
        print(f'{u["id"]}  написано {len(w):2}/{len(ids)}  решено вслепую {len(r):2}/{len(ids)}  {u["title"]}')
    print(f'\nВсего: написано {tot["w"]}/{tot["all"]}, решено вслепую {tot["r"]}/{tot["all"]}')
    return 0


def to_app(o):
    """Приложение хранит текст изучаемого языка в полях sk / exampleSk."""
    if isinstance(o, dict): return {{"cs": "sk", "exampleCs": "exampleSk"}.get(k, k): to_app(v) for k, v in o.items()}
    return [to_app(x) for x in o] if isinstance(o, list) else o


def cmd_export(args):
    P = plan(); dist = ROOT / "dist"; dist.mkdir(exist_ok=True); order = list(P["lessons"]); units = {u["id"]: u["title"] for u in P["units"]}
    for lv in args or LEVELS:
        fs = [f for f in find([]) if f.parts[-3] == lv]; ready = []; skipped = []
        for f in sorted(fs, key=lambda f: order.index(f.stem) if f.stem in order else 10**6):
            L, e = load(f)
            try: err = [e] if e else check(L, f, P["lessons"])[0] + compare_one(f)
            except (KeyError, TypeError, IndexError, AttributeError) as x: err = [str(x)]
            if err: skipped.append(f.stem); continue
            i = order.index(L["id"]); n = order[i + 1] if i + 1 < len(order) else None
            ready.append(to_app(build(L, i + 1, units[P["lessons"][L["id"]]["unit"]], {"id": n, "title": P["lessons"][n]["title"]} if n else None)))
        for old in dist.glob(f"{lv}_*.json"): old.unlink()
        for k in range(0, len(ready), 100):  # админка принимает до 100 уроков за раз
            (dist / f"{lv}_{k // 100 + 1}.json").write_text(json.dumps(ready[k:k + 100], ensure_ascii=False, indent=1), "utf-8")
        print(f"{lv}: собрано {len(ready)}, не готово {len(skipped)}", *(skipped[:20]))
    return 0


if __name__ == "__main__":
    cmds = {"check": cmd_check, "blind": cmd_blind, "compare": cmd_compare, "status": cmd_status, "export": cmd_export, "plan": cmd_plan}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds: sys.exit(__doc__)
    sys.exit(cmds[sys.argv[1]](sys.argv[2:]))
