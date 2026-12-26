use fancy_regex::{Regex, RegexBuilder, Captures};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{collections::{HashMap, HashSet}, sync::LazyLock};
use unicode_normalization::UnicodeNormalization;

static RULES: LazyLock<Value> = LazyLock::new(|| serde_json::from_str(include_str!("../rules.json")).expect("valid shared rules"));
const WB: &str = r"(?:(?<=[0-9A-Za-z_])(?![0-9A-Za-z_])|(?<![0-9A-Za-z_])(?=[0-9A-Za-z_]))";
fn ascii_pattern(p: &str) -> String {
    let mut out = String::new();
    let mut chars = p.chars();
    let mut in_class = false;
    while let Some(ch) = chars.next() {
        match ch {
            '\\' => match chars.next() {
                Some('b') if !in_class => out.push_str(WB),
                Some('B') if !in_class => { out.push_str("(?!"); out.push_str(WB); out.push(')'); }
                Some('w') => out.push_str(if in_class { "0-9A-Za-z_" } else { "[0-9A-Za-z_]" }),
                Some('d') => out.push_str(if in_class { "0-9" } else { "[0-9]" }),
                Some('W') if !in_class => out.push_str("[^0-9A-Za-z_]"),
                Some('D') if !in_class => out.push_str("[^0-9]"),
                Some(next) => { out.push('\\'); out.push(next); }
                None => out.push('\\'),
            },
            '[' => { in_class = true; out.push(ch); }
            ']' => { in_class = false; out.push(ch); }
            _ => out.push(ch),
        }
    }
    out
}
fn build_regex(p: &str) -> Result<Regex, fancy_regex::Error> {
    RegexBuilder::new(&ascii_pattern(p)).backtrack_limit(100_000_000).build()
}
fn rx(p: &str) -> Regex { build_regex(p).unwrap_or_else(|e| panic!("pattern {p}: {e}")) }
fn st(v: &Value) -> &str { v.as_str().expect("string rule field") }
fn arr(v: &Value) -> &[Value] { v.as_array().expect("array rule field") }
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Reason { pub level: String, pub found: String, pub rule: String, pub explanation: Value }
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct CheckResult { pub verdict: String, pub certified: bool, pub reasons: Vec<Reason> }
fn accents(s: &str) -> String {
    s.chars().map(|c| RULES["accents"].get(c.to_string().as_str()).and_then(Value::as_str).map(str::to_owned).unwrap_or_else(|| c.to_string())).collect()
}
pub fn normalize(s: &str) -> String {
    static ENTITIES: LazyLock<Regex> = LazyLock::new(|| rx(r"&(?:#([0-9]{1,7})|#[xX]([0-9a-fA-F]{1,6})|([a-zA-Z]+));"));
    let decoded = ENTITIES.replace_all(s, |c: &Captures| {
        if let Some(n) = c.get(3) {
            let name = n.as_str().to_lowercase();
            match name.as_str() {
                "shy" => "\u{ad}".into(), "nbsp" => " ".into(), "amp" => "&".into(), "quot" => "\"".into(), "apos" => "'".into(), "lt" => "<".into(), "gt" => ">".into(), "szlig" => "ss".into(), "aelig" => "ae".into(), "oelig" => "oe".into(),
                _ => if NAMED_ACCENT_RX.is_match(n.as_str()).unwrap() { n.as_str()[..1].into() } else { c[0].into() }
            }
        } else {
            let cp = if let Some(d) = c.get(1) { d.as_str().parse::<u32>().ok() } else { c.get(2).and_then(|h| u32::from_str_radix(h.as_str(),16).ok()) };
            cp.filter(|n| *n != 0).and_then(char::from_u32).map(|ch| ch.to_string()).unwrap_or_else(|| c[0].into())
        }
    });
    let pre: String = accents(&decoded).nfkc().collect();
    let out = accents(&pre.replace('İ',"i").to_lowercase()).replace('_'," ");
    let out = ARABIC_E_RX.replace_all(&out,"e").into_owned();
    MIXED_RX.replace_all(&out, |c: &Captures| {
        let w = &c[0]; let len = w.chars().count(); let lat = w.chars().filter(|c| c.is_ascii_lowercase()).count();
        if lat == 0 || lat == len { return w.to_owned(); }
        let (from,to) = if 2*lat >= len { ("аеорсухіјѕ","aeopcyxijs") } else { ("aeopcyxijs","аеорсухіјѕ") };
        w.chars().map(|ch| from.chars().position(|x| x==ch).and_then(|i| to.chars().nth(i)).unwrap_or(ch)).collect()
    }).into_owned()
}
struct Compiled { rules: Vec<Regex>, exceptions: Vec<Regex>, rewrites: Vec<Regex>, flavours: Vec<Regex> }
static COMPILED: LazyLock<Compiled> = LazyLock::new(|| {
    let compile = |key: &str| arr(&RULES[key]).iter().map(|v| rx(st(&v["pattern"]))).collect();
    Compiled { rules: compile("rules"), exceptions: compile("exceptions"), rewrites: compile("rewrites"), flavours: compile("flavourings") }
});
fn scan(text: &str, additives: &[&str]) -> Vec<Reason> {
    let mut text = text.to_owned();
    for ex in &COMPILED.exceptions { text = ex.replace_all(&text," ").into_owned(); }
    for (w,re) in arr(&RULES["rewrites"]).iter().zip(&COMPILED.rewrites) {
        text = re.replace_all(&text, |c: &Captures| {
            if let Some(k) = w["keep"].as_u64() { format!(" {} ", c.get(k as usize).map(|m| m.as_str()).unwrap_or("")) }
            else { st(&w["replace"]).replacen("{0}", (1..c.len()).filter_map(|i| c.get(i)).map(|m| m.as_str()).find(|s| !s.is_empty()).unwrap_or(""),1) }
        }).into_owned();
    }
    for (f,re) in arr(&RULES["flavourings"]).iter().zip(&COMPILED.flavours) {
        let groups: Vec<usize> = if let Some(n)=f["group"].as_u64() { vec![n as usize] } else { arr(&f["group"]).iter().map(|v| v.as_u64().unwrap() as usize).collect() };
        text = re.replace_all(&text, |c: &Captures| format!("arome_alcool_{}",groups.iter().filter_map(|i| c.get(*i)).map(|m| m.as_str()).find(|s| !s.is_empty()).unwrap_or(""))).into_owned();
    }
    let codes = additives.iter().map(|a| a.replacen("en:","",1).replacen("fr:","",1)).collect::<Vec<_>>().join(" ");
    let target = format!("{} {}",text,normalize(&codes));
    let mut matches = Vec::new();
    for (r,re) in arr(&RULES["rules"]).iter().zip(&COMPILED.rules) {
        for m in re.find_iter(&target) {
            let m = m.expect("rule matching failed");
            let mut found = m.as_str().trim().to_owned();
            for (pattern,replacement) in MARKER_RX.iter() { found=pattern.replace_all(&found,*replacement).into_owned(); }
            let level=st(&r["level"]).to_owned();
            matches.push((m.start(), m.end(), Reason { level,found,rule:st(&r["id"]).into(),explanation:r["explanation"].clone() }));
        }
    }
    // Resolve containment per reading, then deduplicate in original rule order.
    let mut ordered: Vec<_> = matches.iter().collect();
    ordered.sort_by_key(|(start, end, _)| (*start, std::cmp::Reverse(*end)));
    let mut furthest = HashMap::new();
    let mut keep = HashSet::new();
    for (start, end, reason) in ordered {
        let _ = start;
        if furthest.get(&reason.level).is_none_or(|previous| end > previous) {
            furthest.insert(reason.level.clone(), *end);
            keep.insert((reason.level.clone(), reason.found.clone()));
        }
    }
    matches.into_iter().filter_map(|(_, _, reason)| {
        keep.remove(&(reason.level.clone(), reason.found.clone())).then_some(reason)
    }).collect()
}
fn search(ingredients: &str, additives: &[&str]) -> Vec<Reason> {
    let text=normalize(ingredients);
    let joined=INVISIBLE_RX.replace_all(&LINE_HYPHEN_RX.replace_all(&text,""),"").into_owned();
    let mut reasons=scan(&joined,additives);
    if joined!=text {
        for r in scan(&INVISIBLE_RX.replace_all(&text,"|"),additives) {
            if !reasons.iter().any(|o| o.level==r.level && o.found==r.found) { reasons.push(r); }
        }
    }
    if reasons.iter().any(|r| r.level=="haram" && GELATIN_WORD_RX.is_match(&r.found).unwrap()) { reasons.retain(|r| !(r.level=="doubtful" && r.rule=="gelatin")); }
    if reasons.iter().any(|r| r.level == "haram" && r.rule == "pork-collagen-casing" && r.found.contains("collagen") && r.found.contains("casing")) {
        reasons.retain(|r| !(r.level == "doubtful" && r.rule == "collagen"));
    }
    reasons
}
fn tag_code(s: &str) -> String { s.split_once(':').map(|(_,v)|v).unwrap_or(s).trim().to_lowercase() }
pub fn check(ingredients: &str, labels: &[&str], additives: &[&str], tags: &[&str]) -> CheckResult {
    let normalized=normalize(ingredients);
    let mut named: HashSet<String>=NAMED_CODE_RX.captures_iter(&normalized).map(|m| format!("e{}",&m.unwrap()[1])).collect();
    if NAMED_E471_RX.is_match(&normalized).unwrap() { named.insert("e471".into()); }
    let additives: Vec<_>=additives.iter().copied().filter(|a| !named.contains(&tag_code(a))).collect();
    let tags: Vec<_>=tags.iter().copied().filter(|a| !named.contains(&tag_code(a))).collect();
    let mut reasons=search(ingredients,&additives);
    if !tags.is_empty() {
        let text=tags.iter().map(|t| t.split_once(':').map(|(_,v)|v).unwrap_or(t).replace('-'," ")).collect::<Vec<_>>().join(", ");
        for r in search(&text,&[]) { if !reasons.iter().any(|o| o.rule==r.rule) { reasons.push(r); } }
    }
    let certified=labels.iter().any(|l| arr(&RULES["halal_labels"]).iter().any(|v| st(v)==l.to_lowercase()));
    let empty=BLANK_RX.replace_all(ingredients,"").is_empty() && additives.is_empty() && tags.is_empty();
    let (mut haram,doubtful):(Vec<_>,Vec<_>)=reasons.into_iter().partition(|r| r.level=="haram");
    let (verdict,reasons)=if !haram.is_empty() { haram.extend(doubtful); ("haram",haram) } else if certified { ("halal_certified",doubtful) } else if empty { ("unknown",vec![]) } else if !doubtful.is_empty() { ("doubtful",doubtful) } else { ("no_forbidden",vec![]) };
    CheckResult { verdict:verdict.into(),certified,reasons }
}

const ARABIC_E: &str = r###"(?<![0-9a-zªµºÀ-ÖØ-öø-ɏͰ-ϿЀ-ԯؠ-ؿف-ي٠-٩ٮ-ۓەۮ-ۿݐ-ݿࡰ-ࣿ\u{00ad}\u{200b}-\u{200f}])[إأا][يىی][ .\-–]{0,2}(?=[0-9])(?![0-9]+(?:[.,][0-9]+)?[ \t]*(?:%|(?:كيلو|سعر|کیلو|کالری|میلی|لیتر|درصد|عدد)|(?:غ|غم|غرام|جم|جرام|مغ|ملغ|مل|ملل|كغ|كجم|لتر|ل|گرم|گ)(?![ء-يٮ-ۓەۺ-ۿݐ-ݿ])|(?:g|mg|ml|kg|kcal|cal|l)(?![a-z])))"###;
const MIXED: &str = r###"[a-zа-яёіјѕ]+"###;
const INVISIBLE: &str = r###"[\u{00ad}\u{180e}\u{200b}-\u{200f}\u{202a}-\u{202e}\u{2060}-\u{2064}\u{2066}-\u{2069}\u{feff}]"###;
const LINE_HYPHEN: &str = r###"(?<=[a-z\u{00df}-\u{024f}\u{0370}-\u{03ff}\u{0400}-\u{04ff}])[-\u{00ad}][ \t]*(?:\r?\n[ \t]*)+(?=[a-z\u{00df}-\u{024f}\u{0370}-\u{03ff}\u{0400}-\u{04ff}])"###;
const GELATIN_WORD: &str = r###"gelatin|j[ae]latii?n|جيلاتين|젤라틴|جیلاتین|জেলাটিন|जिलेट[िी]न"###;
const NAMED_CODE: &str = r###"(?<![a-z0-9])(?:e|ins(?: no\.?)?)[ .\-–]{0,2}(472[a-f]|47[1-8]|48[1-3]|49[1-5]|57[02])(?![0-9a-z])"###;
const NAMED_E471: &str = r###"(?<![a-z0-9_])mono[- ]*(?:(?:et|and|und|en|y|e|ve|ja|og|och|a|es|i|or|&)[- ]*)?di-?gl[iy][cs]eri[dt]"###;
const BLANK: &str = r###"[\s\x1c-\x1f\x85\u{00ad}\u{180e}\u{200b}-\u{200f}\u{202a}-\u{202e}\u{2060}-\u{2064}\u{2066}-\u{2069}\u{feff}]"###;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn marker_capture_keeps_prefix() {
        let result = check("Malzbier", &[], &[], &[]);
        assert!(result.reasons.iter().any(|reason| reason.found == "malzbier"));
        assert_eq!(rx(r"^(malz|ingwer|gember)_bier$").replace_all("malz_bier", "${1}bier"), "malzbier");
        assert_eq!(rx(r"^(malz|ingwer|gember)_bier$").replace_all("ingwer_bier", "${1}bier"), "ingwerbier");
        assert_eq!(rx(r"^(malz|ingwer|gember)_bier$").replace_all("gember_bier", "${1}bier"), "gemberbier");
    }

    #[test]
    fn adjacent_non_ascii_e_numbers() {
        for input in ["乳化剤E471、砂糖", "مستحلبE471، سكر", "乳化剤E120、砂糖", "着色料E120、水", "糖E120", "色素E120", "増粘剤E441", "ゲル化剤E441", "白糖E471乳化剂", "مستحلبE472e", "ملونE120، ماء"] {
            assert_eq!(check(input, &[], &[], &[]).verdict, "doubtful", "{input}");
        }
    }

    #[test]
    fn ascii_escape_conversion() {
        assert!(rx(r"\be471\b").is_match("乳化剤e471、").unwrap());
        assert!(!rx(r"\be471\b").is_match("xe471").unwrap());
        assert!(rx(r"\B471").is_match("e471").unwrap());
        assert!(!rx(r"\d").is_match("١").unwrap());
        assert!(!rx(r"[\w]").is_match("乳").unwrap());
        assert!(rx(r"\\b").is_match(r"\b").unwrap());
    }

    #[test]
    fn long_ordinary_input() {
        let input = "sugar, flour, water, salt, ".repeat(400);
        assert_eq!(check(&input, &[], &[], &[]).verdict, "no_forbidden");
    }

    #[test]
    fn every_shared_pattern_compiles() {
        let mut errors = Vec::new();
        for section in ["rules", "exceptions", "rewrites", "flavourings"] {
            for (index, rule) in arr(&RULES[section]).iter().enumerate() {
                if let Err(error) = build_regex(st(&rule["pattern"])) {
                    errors.push(format!("{section}[{index}] {}: {error}", rule["id"]));
                }
            }
        }
        assert!(errors.is_empty(), "{}", errors.join("\n"));
    }
}

static ARABIC_E_RX: LazyLock<Regex> = LazyLock::new(|| rx(ARABIC_E));

static MIXED_RX: LazyLock<Regex> = LazyLock::new(|| rx(MIXED));

static INVISIBLE_RX: LazyLock<Regex> = LazyLock::new(|| rx(INVISIBLE));

static LINE_HYPHEN_RX: LazyLock<Regex> = LazyLock::new(|| rx(LINE_HYPHEN));

static GELATIN_WORD_RX: LazyLock<Regex> = LazyLock::new(|| rx(GELATIN_WORD));

static NAMED_CODE_RX: LazyLock<Regex> = LazyLock::new(|| rx(NAMED_CODE));

static NAMED_E471_RX: LazyLock<Regex> = LazyLock::new(|| rx(NAMED_E471));

static BLANK_RX: LazyLock<Regex> = LazyLock::new(|| rx(BLANK));

static MARKER_RX: LazyLock<Vec<(Regex, &'static str)>> = LazyLock::new(|| [(r"^arome_(?:alcool|viande)_(\w+)$","$1 flavouring"),(r"^levure_biere$","brewer's yeast"),(r"^(root|birch|ginger)_beer$","$1 beer"),(r"^(malz|ingwer|gember)_bier$","${1}bier")].into_iter().map(|(p, replacement)| (rx(p), replacement)).collect());

static NAMED_ACCENT_RX: LazyLock<Regex> = LazyLock::new(|| rx(r"^[a-zA-Z](?:grave|acute|circ|uml|tilde|cedil|ring|slash|caron|breve|ogon|macr|dot|dblac)$"));
