/* Modular Builder v2 — page logic (no DOM). Works as a browser <script> (window.BuilderCore)
 * and under Node via require() for the unit tests in tests_js/. */
(function (root) {
  "use strict";

  const ALWAYS_SHOWN = ["generic", "base"];
  const FREE = "_free";

  function tagsPass(pack, filter) {
    const tags = pack.tags || [];
    const include = filter.includeTags || [];
    const exclude = filter.excludeTags || [];
    if (exclude.some((t) => tags.includes(t))) return false;
    if (include.length && !include.some((t) => tags.includes(t))) return false;
    return true;
  }

  /** Packs of `slot` that pass the theme/tag filter. Themes in ALWAYS_SHOWN ignore the theme filter. */
  function visiblePacks(packs, slot, filter) {
    const themes = (filter && filter.themes) || [];
    return packs.filter((p) =>
      p.slot === slot &&
      tagsPass(p, filter || {}) &&
      (themes.length === 0 || themes.includes(p.theme) || ALWAYS_SHOWN.includes(p.theme)));
  }

  /** choice "*" pools every visible pack; otherwise the one pack with that path (filter ignored), or []. */
  function poolFor(packs, slot, choice, filter) {
    if (choice === "*" || choice == null) return visiblePacks(packs, slot, filter);
    const found = packs.find((p) => p.path === choice);
    return found ? [found] : [];
  }

  function mulberry32(seed) {
    let a = seed >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      let t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /** Picks a pack uniformly, then a piece from it without replacement (per pack), refilling when empty. */
  function createDrawer(rng) {
    rng = rng || Math.random;
    let bags = new Map();

    function shuffled(items) {
      const a = items.slice();
      for (let i = a.length - 1; i > 0; i--) {
        const j = Math.floor(rng() * (i + 1));
        [a[i], a[j]] = [a[j], a[i]];
      }
      return a;
    }

    function draw(pool) {
      const usable = (pool || []).filter((p) => p.pieces && p.pieces.length);
      if (!usable.length) return "";
      const pack = usable[Math.floor(rng() * usable.length)];
      let bag = bags.get(pack.path);
      if (!bag || !bag.length) {
        bag = shuffled(pack.pieces);
        bags.set(pack.path, bag);
      }
      return bag.pop();
    }

    return { draw, reset: () => { bags = new Map(); } };
  }

  function slotValue(slot, values) {
    return slot.slot === FREE ? slot.text : values[slot.id];
  }

  /** Recipe slots in order, enabled only, trimmed, empties dropped, joined with ", ". */
  function composePrompt(recipe, values) {
    return (recipe.slots || [])
      .filter((s) => s.enabled !== false)
      .map((s) => (slotValue(s, values || {}) || "").trim())
      .filter(Boolean)
      .join(", ");
  }

  /** `count` prompts; locked slots keep current[id], unlocked ones draw from their pool. */
  function makeBatch(recipe, packs, count, rng, current) {
    const drawer = createDrawer(rng);
    const out = [];
    for (let i = 0; i < count; i++) {
      const values = {};
      for (const s of recipe.slots || []) {
        if (s.enabled === false || s.slot === FREE) continue;
        values[s.id] = s.locked
          ? (current || {})[s.id] || ""
          : drawer.draw(poolFor(packs, s.slot, s.pack, recipe.filter));
      }
      out.push(composePrompt(recipe, values));
    }
    return out;
  }

  /** A recipe's saved piece, unless it was pinned to a pack that no longer exists. */
  function restorePiece(packs, s) {
    if (!s || !s.piece) return "";
    if (s.pack === "*" || s.pack == null) return s.piece;
    return packs.some((p) => p.path === s.pack) ? s.piece : "";
  }

  /** Ids of unlocked, enabled ★ rows whose current piece is no longer in their filtered pool. */
  function staleSlots(packs, recipe, current) {
    const out = [];
    for (const s of recipe.slots || []) {
      if (s.slot === FREE || s.locked || s.enabled === false) continue;
      if (!(s.pack === "*" || s.pack == null)) continue;
      const piece = (current || {})[s.id];
      if (!piece) continue;
      const pool = visiblePacks(packs, s.slot, recipe.filter);
      if (!pool.some((p) => (p.pieces || []).includes(piece))) out.push(s.id);
    }
    return out;
  }

  const api = { ALWAYS_SHOWN, FREE, visiblePacks, poolFor, mulberry32, createDrawer, composePrompt, makeBatch,
    restorePiece, staleSlots };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.BuilderCore = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
