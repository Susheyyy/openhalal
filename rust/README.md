## Rust crate

Run `python scripts/sync.py` from the repository root, then `cd rust && cargo test`.

Use `openhalal::check("pork", &[], &[], &[])`. The crate embeds the shared rules and uses fancy-regex for lookarounds. fancy-regex defaults to Unicode-aware boundaries; the crate translates ASCII word boundaries and character escapes to match the JavaScript engine and Python's re.ASCII rules. The backtracking budget is raised to 100 million steps; exceeding it still fails explicitly rather than silently skipping a rule. Patterns run against normalized lowercase text, following the current JS reference. No crates.io publication is included.

Reference: [fancy-regex](https://docs.rs/fancy-regex), [JS engine](../js/engine.js).
