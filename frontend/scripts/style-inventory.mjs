// Counts styling declarations in the live sources: the sheets index.html links
// (tokens.css excluded) and the CSS inside live JS modules.
// Usage, from frontend/: node scripts/style-inventory.mjs
import fs from "node:fs";
import path from "node:path";
const root = process.cwd();
const { walkLiveSources } = await import(path.join(root, "src/styles/live-sources.js"));
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const sheets = [...html.matchAll(/<link rel="stylesheet" href="\.\/([^"]+)"/g)].map((m) => m[1]);
const js = [...walkLiveSources()].filter((f) => f.endsWith(".js"));
const strip = (s) => s.replace(/\/\*[\s\S]*?\*\//g, "");
const read = (f) => strip(fs.readFileSync(path.join(root, f), "utf8"));
const groups = { CSS: sheets.filter((f) => !f.endsWith("tokens.css")), "JS (injected/inline)": js };
const tokens = read("src/styles/tokens.css");
console.log("Linked sheets:", sheets.length, "| live JS modules:", js.length, "| tokens in tokens.css:", new Set([...tokens.matchAll(/^\s*(--[a-z0-9-]+)\s*:/gm)].map((m) => m[1])).size);

// font-family values contain quotes, so only that property may run through them.
const decl = (txt, prop) => {
  const stop = prop === "font-family" ? ";}`\\n" : ";}\"'`\\n";
  return [...txt.matchAll(new RegExp(`(?<![a-z-])${prop}\\s*:\\s*([^${stop}]+)`, "g"))].map((m) => m[1].trim().replace(/\s+/g, " "));
};
const tally = (arr) => { const m = {}; for (const a of arr) m[a] = (m[a] || 0) + 1; return Object.entries(m).sort((a, b) => b[1] - a[1]); };
const show = (label, t, n = 10) => console.log("   " + label.padEnd(12), t.slice(0, n).map(([k, v]) => `${v}× ${k.slice(0, 60)}`).join(" | ") + (t.length > n ? ` … (+${t.length - n})` : ""));

const props = [
  ["font-family", "font family"], ["font-size", "font size"], ["font-weight", "weight"], ["letter-spacing", "tracking"],
  ["line-height", "line height"], ["border-radius", "radius"], ["box-shadow", "shadow"],
];
const total = {};
for (const [prop, label] of props) {
  console.log(`\n## ${label} (${prop})`);
  for (const [g, files] of Object.entries(groups)) {
    const all = files.flatMap((f) => decl(read(f), prop)).filter((v) => !/^\$\{/.test(v));
    const lit = all.filter((v) => !/var\(|inherit|none|unset|initial/.test(v));
    const tok = all.filter((v) => /var\(/.test(v));
    const t = tally(lit);
    console.log(` ${g}: ${all.length} declarations, ${tok.length} via token, ${lit.length} literal, ${t.length} distinct literal values`);
    show("literal:", t, 12);
    total[label] ??= { all: 0, tok: 0, lit: 0, vals: new Set() };
    total[label].all += all.length; total[label].tok += tok.length; total[label].lit += lit.length; t.forEach(([k]) => total[label].vals.add(k));
  }
}

console.log("\n## Lines (border*, outline): width and colour");
for (const [g, files] of Object.entries(groups)) {
  const all = files.flatMap((f) => [...read(f).matchAll(/(?<![a-z-])(border(?:-(?:top|right|bottom|left))?|outline)\s*:\s*([^;}"'`\n]+)/g)].map((m) => m[2].trim()));
  const real = all.filter((v) => !/^(none|0|inherit)/.test(v));
  const widths = tally(real.map((v) => (v.match(/[\d.]+px/) || ["?"])[0]));
  const colors = tally(real.map((v) => (v.match(/var\(--[a-z0-9-]+\)|#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)+|transparent|currentColor/) || ["(no colour)"])[0]));
  console.log(` ${g}: ${real.length} line declarations`);
  show("width:", widths, 8); show("colour:", colors, 10);
}

console.log("\n## Colour literals outside the tokens (hex, rgb/rgba/hsl with fixed numbers)");
for (const [g, files] of Object.entries(groups)) {
  const per = [];
  let all = [];
  for (const f of files) {
    const txt = read(f);
    const hits = [...txt.matchAll(/(?<![&\w])#[0-9a-fA-F]{6}\b|(?<![&\w])#[0-9a-fA-F]{3}\b(?![0-9a-zA-Z])|rgba?\(\s*\d[^)]*\)|hsla?\(\s*\d[^)]*\)/g)].map((m) => m[0].toLowerCase().replace(/\s+/g, ""))
      .filter((v) => !/^#\d{3}$/.test(v) || /color|background|fill|stroke|border/.test(txt));
    if (hits.length) per.push([path.basename(f), hits.length]);
    all = all.concat(hits);
  }
  const t = tally(all);
  console.log(` ${g}: ${all.length} colour literals, ${t.length} distinct`);
  show("most used:", t, 12);
  show("per file:", per.sort((a, b) => b[1] - a[1]).map(([k, v]) => [k, v]), 12);
}
const vars = (txt) => [...txt.matchAll(/var\((--[a-z0-9-]+)/g)].map((m) => m[1]);
const used = tally(Object.values(groups).flat().flatMap((f) => vars(read(f))));
const defined = new Set([...tokens.matchAll(/^\s*(--[a-z0-9-]+)\s*:/gm)].map((m) => m[1]));
const usedSet = new Set(used.map(([k]) => k));
console.log("\n## Token use");
console.log(" defined but never read through var():", [...defined].filter((d) => !usedSet.has(d) && !tokens.includes(`var(${d}`)).join(", ") || "–");
console.log(" read but not defined in tokens.css:", used.filter(([k]) => !defined.has(k)).map(([k, v]) => `${k} (${v})`).join(", ") || "–");
console.log("\n## Total");
for (const [l, t] of Object.entries(total)) console.log(` ${l.padEnd(15)} ${String(t.all).padStart(4)} declarations | ${String(t.tok).padStart(3)} token | ${String(t.lit).padStart(3)} literal | ${t.vals.size} distinct literal values`);
