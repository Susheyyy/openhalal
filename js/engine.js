// openhalal engine, shared by Node (index.js) and the browser demo (web/).
// It takes the parsed rules.json and returns { check, normalize }.
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.OpenHalal = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const VERDICTS = ['halal_certified', 'no_forbidden', 'doubtful', 'haram', 'unknown'];
  const GELATIN_WORD = /gelatin|j[ae]latii?n|جيلاتين|젤라틴|جیلاتین|জেলাটিন|जिलेट[िी]न/;
  // An empty list is one made only of these characters: whitespace for Python str.strip() and for JavaScript
  // trim() alike, plus the invisible characters below. The Python engine uses the same class.
  const BLANK = /[\s\x1c-\x1f\x85\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]/g;

  function createChecker(RULES) {
    const ACCENTS = RULES.accents;
    // No "i" flag: the text is already lower-case, and case folding would let characters such as U+1C80
    // (a variant of the Cyrillic в) into [а-яё] in JavaScript but not in Python.
    const rules = RULES.rules.map((r) => ({ id: r.id, level: r.level, rx: new RegExp(r.pattern, 'g'), explanation: r.explanation }));
    const exceptions = RULES.exceptions.map((e) => new RegExp(e.pattern, 'g'));
    const rewrites = (RULES.rewrites || []).map((w) => ({ rx: new RegExp(w.pattern, 'g'), keep: w.keep, replace: w.replace }));
    const MARKERS = [[/^arome_(?:alcool|viande)_(\w+)$/, '$1 flavouring'], [/^levure_biere$/, "brewer's yeast"], [/^(root|birch|ginger)_beer$/, '$1 beer'], [/^(malz|ingwer|gember)_bier$/, '$1bier']];
    const flavours = RULES.flavourings.map((f) => ({ rx: new RegExp(f.pattern, 'g'), groups: [].concat(f.group) }));
    const labels = new Set(RULES.halal_labels);

    function normalize(text) {
      // HTML entities, then the accent map (footnote superscripts go before NFKC turns them into digits),
      // then NFKC (half-width kana, NFD kana/Hangul, Arabic presentation forms, fullwidth punctuation).
      let pre = '';
      for (const c of String(text).replace(ENTITY, entity)) pre += ACCENTS[c] ?? c;
      let out = '';
      for (const c of pre.normalize('NFKC').replace(/İ/g, 'i').toLowerCase()) out += ACCENTS[c] ?? c;
      // Open Food Facts marks allergens as _word_ ("_vin_ rouge", "_Schweinefleisch_"): an underscore is a space here,
      // and the markers the engine makes later (arome_alcool_0, root_beer) cannot be forged from the input.
      return out.replace(/_/g, ' ').replace(ARABIC_E, 'e').replace(MIXED, unmix);
    }

    // The letter E spelled in Arabic before an E-number ("إي 471", "اي ١٢٠", "إى 120", Persian "ای") is written as a
    // Latin e. The letters that make it part of a longer word are listed explicitly, and the Python engine uses the
    // same list: \p{L} (JavaScript) and \w (Python) follow different Unicode versions. A number followed by a unit is a
    // quantity, not an E-number: "(أي 120 غرام)" means "that is 120 grams".
    const ARABIC_E = /(?<![0-9a-zªµºÀ-ÖØ-öø-ɏͰ-ϿЀ-ԯؠ-ؿف-ي٠-٩ٮ-ۓەۮ-ۿݐ-ݿࡰ-ࣿ\u00ad\u200b-\u200f])[إأا][يىی][ .\-–]{0,2}(?=[0-9])(?![0-9]+(?:[.,][0-9]+)?[ \t]*(?:%|(?:كيلو|سعر|کیلو|کالری|میلی|لیتر|درصد|عدد)|(?:غ|غم|غرام|جم|جرام|مغ|ملغ|مل|ملل|كغ|كجم|لتر|ل|گرم|گ)(?![ء-يٮ-ۓەۺ-ۿݐ-ݿ])|(?:g|mg|ml|kg|kcal|cal|l)(?![a-z])))/gu;
    
    // A word that mixes Latin and Cyrillic look-alikes ("pоrk" with a Cyrillic о) is written in the script of
    // most of its letters. Words in one script are left alone.
    const MIXED = /[a-zа-яёіјѕ]+/g;
    const CYR = 'аеорсухіјѕ', LAT = 'aeopcyxijs';
    function unmix(w) {
      let lat = 0;
      for (const c of w) if (c >= 'a' && c <= 'z') lat++;
      if (lat === 0 || lat === w.length) return w;
      const [from, to] = 2 * lat >= w.length ? [CYR, LAT] : [LAT, CYR];
      let out = '';
      for (const c of w) { const i = from.indexOf(c); out += i < 0 ? c : to[i]; }
      return out;
    }

    const ENTITY = /&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([a-zA-Z]+));/g;
    const NAMED = { shy: '\u00ad', nbsp: ' ', amp: '&', quot: '"', apos: "'", lt: '<', gt: '>', szlig: 'ss', aelig: 'ae', oelig: 'oe' };
    const NAMED_ACCENT = /^([a-zA-Z])(?:grave|acute|circ|uml|tilde|cedil|ring|slash|caron|breve|ogon|macr|dot|dblac)$/;
    function entity(m, dec, hex, name) {
      if (name) {
        if (Object.prototype.hasOwnProperty.call(NAMED, name.toLowerCase())) return NAMED[name.toLowerCase()];
        const a = NAMED_ACCENT.exec(name);
        return a ? a[1] : m;
      }
      const cp = dec ? parseInt(dec, 10) : parseInt(hex, 16);
      return cp > 0 && cp <= 0x10ffff && !(cp >= 0xd800 && cp <= 0xdfff) ? String.fromCodePoint(cp) : m;
    }

    // Invisible characters (soft hyphen, zero-width space/joiners, direction marks, word joiner, invisible
    // operators, BOM) can sit inside a word ("r\u200bum") or between two words ("no\ufeffpork"), and a word
    // can be split by a hyphen or a soft hyphen at a line break ("Kochschin-\nken", even across blank lines).
    // Such a list is read twice, once with the word joined and once as printed, and every reason found in
    // either reading is kept.
    const INVISIBLE = /[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]/g;
    const LINE_HYPHEN = /(?<=[a-z\u00df-\u024f\u0370-\u03ff\u0400-\u04ff])[-\u00ad][ \t]*(?:\r?\n[ \t]*)+(?=[a-z\u00df-\u024f\u0370-\u03ff\u0400-\u04ff])/g;

    function search(ingredients, additives) {
      const text = normalize(ingredients);
      const joined = text.replace(LINE_HYPHEN, '').replace(INVISIBLE, '');
      if (joined === text) return tidy(scan(text, additives));
      const reasons = scan(joined, additives);
      for (const r of scan(text.replace(INVISIBLE, '|'), additives)) {
        if (!reasons.some((o) => o.level === r.level && o.found === r.found)) reasons.push(r);
      }
      return tidy(reasons);
    }

    function scan(text, additives) {
      for (const ex of exceptions) text = text.replace(ex, ' ');
      for (const w of rewrites) {
        text = text.replace(w.rx, (...m) => {
          const groups = m.slice(1, -2);
          if (w.keep) return ' ' + (groups[w.keep - 1] ?? '') + ' ';
          return w.replace.replace('{0}', groups.find(Boolean) || '');
        });
      }
      for (const f of flavours) {
        text = text.replace(f.rx, (...m) => 'arome_alcool_' + (f.groups.map((g) => m[g]).find(Boolean) || ''));
      }
      const codes = additives.map((a) => a.replace('en:', '').replace('fr:', '')).join(' ');
      const target = `${text} ${normalize(codes)}`;

      const matches = [];
      for (const r of rules) {
        for (const m of target.matchAll(r.rx)) {
          let found = m[0].trim();
          for (const [mk, shown] of MARKERS) found = found.replace(mk, shown);
          const reason = { level: r.level, found, rule: r.id, explanation: r.explanation };
          matches.push({ start: m.index, end: m.index + m[0].length, reason });
        }
      }

      // Resolve containment within this reading before merging repeated words in rule order.
      const furthest = new Map();
      const keep = new Set();
      for (const { start, end, reason } of [...matches].sort((a, b) => a.start - b.start || b.end - a.end)) {
        if (end > (furthest.get(reason.level) ?? -1)) {
          furthest.set(reason.level, end);
          keep.add(reason.level + ':' + reason.found);
        }
      }

      const reasons = [];
      for (const { reason } of matches) {
        if (keep.delete(reason.level + ':' + reason.found)) reasons.push(reason);
      }
      return reasons;
    }

    function tidy(reasons) {
      // "pork gelatin" found as haram: drop the plain "gelatin" doubt.
      if (reasons.some((r) => r.level === 'haram' && GELATIN_WORD.test(r.found))) {
        reasons = reasons.filter((r) => !(r.level === 'doubtful' && r.rule === 'gelatin'));
      }
      // A pork collagen casing is one precise haram finding, not a second collagen doubt.
      if (reasons.some((r) => r.level === 'haram' && r.rule === 'pork-collagen-casing' && r.found.includes('collagen') && r.found.includes('casing'))) {
        reasons = reasons.filter((r) => !(r.level === 'doubtful' && r.rule === 'collagen'));
      }
      return reasons;
    }

    // An emulsifier the ingredient list itself names (E471, E 472e, INS 471, or "mono- and diglycerides" for E471)
    // is judged from the list, where the label may say it is of plant origin. The Open Food Facts additive and
    // ingredient tags with the same code would otherwise flag it again, so they are not added. The Python
    // engine uses the same two patterns. Both only match what the animal-origin-additive rule itself flags in the
    // text, so a tag is never dropped for a wording the text rule would miss ("mono og diglycerider").
    const NAMED_CODE = /(?<![a-z0-9])(?:e|ins(?: no\.?)?)[ .\-–]{0,2}(472[a-f]|47[1-7]|48[1-3]|49[1-5]|57[02])(?![0-9a-z])/g;
    const NAMED_E471 = /(?<![a-z0-9_])mono[- ]*(?:(?:et|and|und|en|y|e|ve|ja|og|och|a|es|i|or|&)[- ]*)?di-?gl[iy][cs]eri[dt]/;
    function namedCodes(ingredients) {
      const text = normalize(ingredients);
      const named = new Set([...text.matchAll(NAMED_CODE)].map((m) => 'e' + m[1]));
      if (NAMED_E471.test(text)) named.add('e471');
      return named;
    }
    const tagCode = (tag) => { const s = String(tag); return s.slice(s.indexOf(':') + 1).trim().toLowerCase(); };

    function check(ingredients = '', { labels: lbl = [], additives = [], tags = [] } = {}) {
      const named = namedCodes(ingredients || '');
      if (named.size) {
        additives = additives.filter((a) => !named.has(tagCode(a)));
        tags = tags.filter((t) => !named.has(tagCode(t)));
      }
      const reasons = search(ingredients || '', additives);
      if (tags.length) {
        const t = tags.map((x) => (x.includes(':') ? x.slice(x.indexOf(':') + 1) : x).replace(/-/g, ' ')).join(', ');
        for (const r of search(t, [])) {
          if (!reasons.some((y) => y.rule === r.rule)) reasons.push(r);
        }
      }
      const certified = lbl.some((l) => labels.has(String(l).toLowerCase()));
      const empty = !(ingredients || '').replace(BLANK, '') && !additives.length && !tags.length;
      const haram = reasons.filter((r) => r.level === 'haram');
      const doubtful = reasons.filter((r) => r.level === 'doubtful');
      if (haram.length) return { verdict: 'haram', certified, reasons: [...haram, ...doubtful] };
      if (certified) return { verdict: 'halal_certified', certified, reasons: doubtful };
      if (empty) return { verdict: 'unknown', certified, reasons: [] };
      if (doubtful.length) return { verdict: 'doubtful', certified, reasons: doubtful };
      return { verdict: 'no_forbidden', certified, reasons: [] };
    }

    return { check, normalize, VERDICTS, RULES };
  }

  return { createChecker, VERDICTS };
});
