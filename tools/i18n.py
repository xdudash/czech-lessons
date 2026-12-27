#!/usr/bin/env python3
"""Объяснения на русском, английском и вьетнамском поверх готового украинского урока.

  python3 tools/i18n.py extract ru <id>          строки для перевода (путь: украинский текст)
  python3 tools/i18n.py check   ru <юнит|id>     проверка переводов
  python3 tools/i18n.py blind   ru <юнит|id>     задания без ответов на этом языке
  python3 tools/i18n.py compare ru <юнит|id>     сверка с review/ru/
  python3 tools/i18n.py status                   что готово по языкам
  python3 tools/i18n.py export  ru [A0 ...]      сборка в dist/ru/
"""
import copy, hashlib, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import course as c

LANGS = ("ru", "en", "vi")
LATIN = re.compile(r"[^\W\d_]+", re.U)
KEEP = {"mail", "e", "sms", "pin"}  # можно писать иначе
UI = {
    "Почати урок →": ("Начать урок →", "Start the lesson →", "Bắt đầu bài học →"),
    "Далі →": ("Дальше →", "Next →", "Tiếp →"),
    "Нові слова й фрази": ("Новые слова и фразы", "New words and phrases", "Từ và cụm từ mới"),
    "Прочитай кожне слово з прикладом: далі вони будуть у вправах.": ("Прочитай каждое слово с примером: дальше они будут в упражнениях.", "Read each word with its example: you will need them in the exercises.", "Đọc từng từ cùng ví dụ: bạn sẽ gặp lại chúng trong bài tập."),
    "До вправ →": ("К упражнениям →", "To the exercises →", "Vào bài tập →"),
    "Урок завершено!": ("Урок завершён!", "Lesson complete!", "Hoàn thành bài học!"),
    "Повторити помилки": ("Повторить ошибки", "Review mistakes", "Ôn lại lỗi sai"),
    "Продовжити": ("Продолжить", "Continue", "Tiếp tục"),
    "Пройти ще раз": ("Пройти ещё раз", "Do it again", "Làm lại"),
}
SOLVED = ("Ситуация решена! ", "Situation solved! ", "Bạn đã xử lý tình huống! ")
COUNT = ("правильных", "correct answers", "số đáp án đúng")
FOREIGN = {"ru": r"(как|звук\w*|букв\w*)\s+(в\s+)?украинск", "en": r"(like|as) (the |in )?Ukrainian|Ukrainian (letter|sound)", "vi": r"(như|giống)[^.]{0,20}tiếng Ukrain"}


def walk(o, path=()):
    """Все строки, которые видит ученик и которые написаны на украинском."""
    if isinstance(o, str):
        if c.CYR.search(o): yield ".".join(path), o
    elif isinstance(o, dict):
        for i, (k, v) in enumerate(o.items()):
            if path and path[-1] == "groups" and c.CYR.search(k): yield ".".join(path + (f"@{i}",)), k
            yield from walk(v, path + (str(i) if path and path[-1] == "groups" else k,))
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from walk(v, path + (str(i),))


def put(o, path, val):
    *head, last = path
    for h in head: o = list(o.values())[int(h)] if isinstance(o, dict) and h.isdigit() else o[int(h)] if isinstance(o, list) else o[h]
    if last[0] == "@":
        items = list(o.items()); items[int(last[1:])] = (val, items[int(last[1:])][1]); o.clear(); o.update(items)
        if len(o) != len(items): raise ValueError("две группы получили одно название")
    elif isinstance(o, list): o[int(last)] = val
    else: o[last] = val


def digest(L): return hashlib.sha256(json.dumps({k: L[k] for k in L}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
def tfile(lang, lid): return c.ROOT / "i18n" / lang / f"{lid}.json"


def localize(L, lang):
    """Возвращает (урок на языке lang, ошибки)."""
    f = tfile(lang, L["id"])
    if not f.exists(): return None, ["нет перевода"]
    T, e = c.load(f)
    if e: return None, [e]
    errs = []; rep = T.get("replace", {}); tr = T.get("t", {}); out = copy.deepcopy(L)
    if T.get("source") != digest(L): errs.append("украинский урок изменился после перевода: сделай extract заново и обнови перевод")
    need = {p: s for p, s in walk(L) if not any(p == r or p.startswith(r + ".") for r in rep)}
    for p in need.keys() - tr.keys(): errs.append(f"не переведено: {p}")
    for p in tr.keys() - need.keys(): errs.append(f"лишний путь: {p}")
    for r in rep:
        if not re.fullmatch(r"tasks\.\d+|theory", r): errs.append(f"replace: можно заменить только tasks.N или theory, а не {r}")
    if errs: return None, errs
    try:
        for p, v in tr.items():
            if not isinstance(v, str) or not v.strip(): errs.append(f"{p}: пусто"); continue
            put(out, p.split("."), v)
            # чешские слова из объяснения не должны потеряться или измениться
            if not p.endswith(".say"):
                have = {w.lower() for w in LATIN.findall(v)}
                lost = [w for w in LATIN.findall(need[p]) if not c.CYR.search(w) and w.lower() not in have | KEEP]
                if lost: errs.append(f"{p}: пропало чешское: {', '.join(lost)}")
        for r, v in rep.items():
            if r == "theory": out["theory"] = v
            else: out["tasks"][int(r[6:])] = v
    except (KeyError, IndexError, ValueError, TypeError) as x: return None, [f"неверный путь или группа: {x}"]
    for p, s in walk(out) if lang != "ru" else []: errs.append(f"{p}: осталась кириллица: {s[:40]}")
    for p, s in c.strings(out):
        if lang == "ru" and re.search(r"[іїєґІЇЄҐ]", s): errs.append(f"{p}: украинские буквы: {s[:40]}")
        if re.search(FOREIGN[lang], s, re.I): errs.append(f"{p}: сравнение с украинским этому ученику не поможет, замени")
    return out, errs


def check_one(L, lang):
    if lang not in LANGS: sys.exit(f"Язык: {', '.join(LANGS)}")
    out, errs = localize(L, lang)
    if not out: return None, errs
    skip = ("на украинском", "на разных языках", "словацкое слово", "русская буква", "450 знаков", "слишком длинный", "на чешском")
    try: errs += [e for e in c.check(out, Path("x"), {}, full=False)[0] if not any(s in e for s in skip)]
    except (KeyError, TypeError, IndexError, AttributeError) as x: errs.append(f"неверная структура: {type(x).__name__} {x}")
    for i, t in enumerate(out["theory"], 1):
        if len(t["text"]) > 600: errs.append(f"theory {i}: длиннее 600 знаков")
    for i, t in enumerate(out["tasks"], 1):
        if not 10 <= len(t["why"]) <= 340: errs.append(f"ex{i:02d}: why 10-340 знаков")
    return out, errs


def needs_blind(L, lang):
    T, _ = c.load(tfile(lang, L["id"]))
    return L["id"][-2:] in ("03", "08") or bool((T or {}).get("replace"))


def problems(L, lang):
    out, errs = check_one(L, lang)
    if out and not errs and needs_blind(L, lang): errs = c.compare_lesson(out, c.ROOT / "review" / lang / f"{L['id']}.json")
    return out, errs


def finish(o, k):
    """Служебные надписи на языке объяснений."""
    if isinstance(o, dict): return {a: finish(b, k) for a, b in o.items()}
    if isinstance(o, list): return [finish(x, k) for x in o]
    if isinstance(o, str):
        if o in UI: return UI[o][k]
        o = o.replace("(правильних:", f"({COUNT[k]}:")
        if o.startswith("Ситуацію вирішено! "): return SOLVED[k] + o[len("Ситуацію вирішено! "):]
    return o


def lessons(args):
    for f in c.find(args):
        L, e = c.load(f)
        if e: sys.exit(f"{f}: {e}")
        yield L


def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("extract", "check", "blind", "compare", "status", "export"): sys.exit(__doc__)
    if a[0] == "status":
        n = len(c.plan()["units"]) * 10; base = {f.stem for f in c.find([])}
        for lang in LANGS:
            ok = [L["id"] for L in lessons([]) if not problems(L, lang)[1]]
            print(f"{lang}: готово {len(ok)}, украинских уроков {len(base)}, в плане {n}")
        return 0
    if len(a) < 2 or a[1] not in LANGS: sys.exit(f"Укажи язык: {', '.join(LANGS)}")
    cmd, lang, rest = a[0], a[1], a[2:]; k = LANGS.index(lang); bad = n = 0
    if cmd != "export" and not rest: sys.exit("Укажи юнит или id")
    if cmd == "extract":
        for L in lessons(rest): print(json.dumps({"id": L["id"], "source": digest(L), "t": dict(walk(L))}, ensure_ascii=False, indent=1))
        return 0
    if cmd == "blind":
        for L in lessons(rest):
            if not tfile(lang, L["id"]).exists() or not needs_blind(L, lang): continue
            out, errs = check_one(L, lang)
            if errs: sys.exit(f"{L['id']}: сначала check без ошибок")
            c.print_blind(out)
        return 0
    if cmd in ("check", "compare"):
        for L in lessons(rest):
            n += 1; errs = (check_one if cmd == "check" else problems)(L, lang)[1]
            if errs: bad += 1; print(f"\n✗ {lang} {L['id']}"); [print("   ", e) for e in errs]
        print(f"\n{lang}: проверено {n}, без ошибок {n - bad}")
        return 1 if bad else 0
    P = c.plan(); order = list(P["lessons"]); units = json.loads((c.ROOT / "i18n/units.json").read_text("utf-8"))
    dist = c.ROOT / "dist" / lang; dist.mkdir(parents=True, exist_ok=True)
    titles = {}
    for f in (c.ROOT / "i18n" / lang).glob("cs-*.json"): titles[f.stem] = (c.load(f)[0] or {}).get("t", {}).get("title")
    for lv in rest or c.LEVELS:
        ready, skipped = [], []
        for L in sorted(lessons([]), key=lambda L: order.index(L["id"]) if L["id"] in order else 10 ** 6):
            if L["level"] != lv: continue
            out, errs = problems(L, lang)
            src = c.find([L["id"]])[0]
            if errs or c.check(L, src, P["lessons"])[0] or c.compare_one(src): skipped.append(L["id"]); continue
            i = order.index(L["id"]); nx = order[i + 1] if i + 1 < len(order) else None
            B = finish(c.build(out, i + 1, units[P["lessons"][L["id"]]["unit"]][lang], {"id": nx, "title": titles[nx]} if titles.get(nx) else None), k)
            B["localization"] = {"uiLanguages": [lang], "targetLanguage": "cs", "fallbackUiLanguage": lang}
            ready.append(c.to_app(B))
        for old in dist.glob(f"{lv}_*.json"): old.unlink()
        for j in range(0, len(ready), 100): (dist / f"{lv}_{j // 100 + 1}.json").write_text(json.dumps(ready[j:j + 100], ensure_ascii=False, indent=1), "utf-8")
        print(f"{lang} {lv}: собрано {len(ready)}, не готово {len(skipped)}", *skipped[:20])
    return 0


if __name__ == "__main__": sys.exit(main())
