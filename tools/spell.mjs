// Орфография: node tools/spell.mjs [A0 | a0-u01 | id]. Нужен npm install.
// Неизвестное слово: исправь или, если оно точно верное (имя, название), добавь в tools/allow.txt.
import fs from "node:fs"; import path from "node:path"; import nspell from "nspell";
const root = path.resolve(import.meta.dirname, ".."), dict = (n) => { const d = path.join(root, "node_modules/dictionary-" + n + "/"); return nspell(fs.readFileSync(d + "index.aff"), fs.readFileSync(d + "index.dic")); };
const cs = dict("cs"), uk = dict("uk"), allow = new Set(fs.readFileSync(path.join(root, "tools/allow.txt"), "utf8").split(/\s+/).filter(Boolean).map((w) => w.toLowerCase()));
const only = process.argv[2]?.toLowerCase(), memo = new Map(), bad = new Map(); let n = 0;
const known = (w, d) => { const k = w + d; if (!memo.has(k)) { const s = d === "uk" ? uk : cs; memo.set(k, s.correct(w) || s.correct(w.toLowerCase())); } return memo.get(k); };
const skip = new Set(["id", "level", "type", "say", "allowSlovak", "mistakes", "wrong"]);  // в неверных вариантах ошибки бывают нарочно
function eat(o, id) {
  if (typeof o === "string") {
    const s = o.replace(/\[([^\[\]>]+)>([^\]]+)\]/g, "$2").replace(/\[([^\[\]|]+)\|[^\]]*\]/g, "$1");
    for (let w of s.match(/[\p{L}][\p{L}'’ʼ]*/gu) ?? []) {
      w = w.replace(/[’ʼ]/g, "'").replace(/'+$/, ""); if (w.length < 3 || allow.has(w.toLowerCase())) continue; n++;
      const d = /[а-яіїєґ]/i.test(w) ? "uk" : "cs";
      if (!known(w, d) && !(d === "uk" && known(w.replace(/'/g, "’"), d))) { if (!bad.has(w)) bad.set(w, new Set()); bad.get(w).add(id); }
    }
  } else if (Array.isArray(o)) o.forEach((x) => eat(x, id));
  else if (o && typeof o === "object") for (const [k, v] of Object.entries(o)) if (!skip.has(k)) { if (k === "sentence" && o.type === "correct_error") continue; eat(v, id); if (o.groups === v) Object.keys(v).forEach((x) => eat(x, id)); }
}
for (const f of fs.readdirSync(path.join(root, "lessons"), { recursive: true }).filter((f) => f.endsWith(".json"))) {
  const id = path.basename(f, ".json"); if (only && !(id === only || id.startsWith(only))) continue;
  eat(JSON.parse(fs.readFileSync(path.join(root, "lessons", f), "utf8")), id);
}
for (const [w, ids] of [...bad].sort()) console.log(w, "→", [...ids].slice(0, 4).join(", "));
console.log(`\nСлов проверено: ${n}, неизвестных: ${bad.size}`); process.exit(bad.size ? 1 : 0);
