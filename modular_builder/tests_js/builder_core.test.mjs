import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const Core = require("../builder_core.js");

const pack = (slot, theme, variant, pieces, tags = []) => ({
  slot, theme, variant, tags, pieces, count: pieces.length,
  path: `packs/${slot}/${theme}${variant ? "." + variant : ""}.csv`,
});
const noFilter = { themes: [], includeTags: [], excludeTags: [] };

const PACKS = [
  pack("outfit", "nova", "", ["coat", "suit"]),
  pack("outfit", "nova", "og", ["poncho"]),
  pack("outfit", "generic", "", ["jeans"]),
  pack("outfit", "miami", "", ["bikini"], ["nsfw"]),
  pack("pose", "miami", "", ["hands on hips"], ["nsfw"]),
  pack("quality", "base", "", ["masterpiece"]),
];

test("generic/base always shown under a theme filter", () => {
  const f = { ...noFilter, themes: ["nova"] };
  const names = Core.visiblePacks(PACKS, "outfit", f).map((p) => p.path);
  assert.deepEqual(names, ["packs/outfit/nova.csv", "packs/outfit/nova.og.csv", "packs/outfit/generic.csv"]);
  assert.deepEqual(Core.visiblePacks(PACKS, "pose", f), []);
  assert.equal(Core.visiblePacks(PACKS, "quality", f).length, 1);
});

test("excludeTags hides nsfw; includeTags requires one", () => {
  const ex = Core.visiblePacks(PACKS, "outfit", { ...noFilter, excludeTags: ["nsfw"] });
  assert.ok(!ex.some((p) => p.theme === "miami"));
  const inc = Core.visiblePacks(PACKS, "outfit", { ...noFilter, includeTags: ["nsfw"] });
  assert.deepEqual(inc.map((p) => p.theme), ["miami"]);
});

test("excludeTags also applies to always-shown themes", () => {
  const packs = [pack("quality", "base", "", ["x"], ["nsfw"])];
  assert.deepEqual(Core.visiblePacks(packs, "quality", { ...noFilter, excludeTags: ["nsfw"] }), []);
});

test("poolFor: star pools visible packs, a path ignores the filter", () => {
  const f = { ...noFilter, themes: ["nova"] };
  assert.equal(Core.poolFor(PACKS, "outfit", "*", f).length, 3);
  assert.deepEqual(Core.poolFor(PACKS, "outfit", "packs/outfit/miami.csv", f).map((p) => p.theme), ["miami"]);
});

test("poolFor returns [] for a missing pack", () => {
  assert.deepEqual(Core.poolFor(PACKS, "outfit", "packs/outfit/gone.csv", noFilter), []);
});

test("mulberry32 is deterministic and in [0,1)", () => {
  const a = Core.mulberry32(7), b = Core.mulberry32(7);
  for (let i = 0; i < 20; i++) {
    const x = a();
    assert.equal(x, b());
    assert.ok(x >= 0 && x < 1);
  }
});

test("star pool picks pack first, so small packs appear", () => {
  const big = pack("outfit", "xcards", "big", Array.from({ length: 300 }, (_, i) => `big${i}`));
  const small = pack("outfit", "nova", "", ["s1", "s2"]);
  const d = Core.createDrawer(Core.mulberry32(1));
  let fromSmall = 0;
  for (let i = 0; i < 400; i++) if (d.draw([big, small]).startsWith("s")) fromSmall++;
  assert.ok(fromSmall >= 150 && fromSmall <= 250, `small pack drawn ${fromSmall} times`);
});

test("no repeats within a pack until exhausted", () => {
  const p = pack("pose", "generic", "", ["a", "b", "c", "d", "e"]);
  const d = Core.createDrawer(Core.mulberry32(3));
  const first = Array.from({ length: 5 }, () => d.draw([p]));
  assert.equal(new Set(first).size, 5);
  assert.ok(["a", "b", "c", "d", "e"].includes(d.draw([p])));
});

test("reset starts every bag over", () => {
  const p = pack("pose", "generic", "", ["a", "b"]);
  const d = Core.createDrawer(Core.mulberry32(5));
  d.draw([p]);
  d.reset();
  const two = [d.draw([p]), d.draw([p])];
  assert.equal(new Set(two).size, 2);
});

test("draw from empty pool returns empty string", () => {
  const d = Core.createDrawer(Core.mulberry32(1));
  assert.equal(d.draw([]), "");
  assert.equal(d.draw([pack("pose", "generic", "", [])]), "");
});

test("composePrompt follows recipe order, skips disabled/empty, uses free text", () => {
  const recipe = {
    slots: [
      { id: "q", slot: "quality", enabled: true },
      { id: "f", slot: "_free", text: " 1girl, solo ", enabled: true },
      { id: "o", slot: "outfit", enabled: false },
      { id: "p", slot: "pose", enabled: true },
      { id: "s", slot: "setting", enabled: true },
    ],
  };
  const values = { q: "masterpiece", o: "coat", p: " hands on hips ", s: "" };
  assert.equal(Core.composePrompt(recipe, values), "masterpiece, 1girl, solo, hands on hips");
});

test("makeBatch keeps locked slots and returns count lines", () => {
  const recipe = {
    filter: noFilter,
    slots: [
      { id: "q", slot: "quality", pack: "*", enabled: true, locked: true },
      { id: "o", slot: "outfit", pack: "packs/outfit/nova.csv", enabled: true, locked: false },
      { id: "x", slot: "setting", pack: "*", enabled: true, locked: false },
      { id: "f", slot: "_free", text: "1girl", enabled: true },
    ],
  };
  const lines = Core.makeBatch(recipe, PACKS, 10, Core.mulberry32(9), { q: "LOCKED" });
  assert.equal(lines.length, 10);
  for (const line of lines) assert.match(line, /^LOCKED, (coat|suit), 1girl$/);
  assert.ok(lines.includes("LOCKED, coat, 1girl") && lines.includes("LOCKED, suit, 1girl"));
});

test("makeBatch with a missing pack still returns count lines", () => {
  const recipe = {
    filter: noFilter,
    slots: [{ id: "o", slot: "outfit", pack: "packs/outfit/gone.csv", enabled: true, locked: false }],
  };
  assert.deepEqual(Core.makeBatch(recipe, PACKS, 3, Core.mulberry32(1), {}), ["", "", ""]);
});

// --- final review fixes ---
test("restorePiece drops a saved piece whose pack is gone", () => {
  assert.equal(Core.restorePiece(PACKS, { pack: "packs/outfit/deleted.csv", piece: "old" }), "");
  assert.equal(Core.restorePiece(PACKS, { pack: "packs/outfit/nova.csv", piece: "coat" }), "coat");
  assert.equal(Core.restorePiece(PACKS, { pack: "*", piece: "coat" }), "coat");
  assert.equal(Core.restorePiece(PACKS, { pack: "*" }), "");
});

test("staleSlots finds unlocked star rows whose piece the filter now hides", () => {
  const recipe = { filter: { themes: [], includeTags: [], excludeTags: ["nsfw"] }, slots: [
    { id: "a", slot: "outfit", pack: "*", enabled: true },
    { id: "b", slot: "outfit", pack: "*", enabled: true, locked: true },
    { id: "c", slot: "outfit", pack: "packs/outfit/miami.csv", enabled: true },
    { id: "d", slot: "outfit", pack: "*", enabled: true },
    { id: "e", slot: Core.FREE, text: "x" },
  ] };
  const current = { a: "bikini", b: "bikini", c: "bikini", d: "coat" };
  assert.deepEqual(Core.staleSlots(PACKS, recipe, current), ["a"]);
});
