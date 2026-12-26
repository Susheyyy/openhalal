use serde_json::Value;
use openhalal::check;
fn strings(v: &Value) -> Vec<&str> { v.as_array().into_iter().flatten().map(|x| x.as_str().unwrap()).collect() }
#[test]
fn shared_cases() {
 let cases: Vec<Value> = serde_json::from_str(include_str!("../../tests/cases.json")).unwrap();
 let mut failures=Vec::new();
 for c in &cases {
  let r=check(c["ingredients"].as_str().unwrap_or(""), &strings(&c["labels"]), &strings(&c["additives"]), &strings(&c["tags"]));
  let mut ok=Some(r.verdict.as_str())==c["expect"].as_str();
  if let Some(n)=c["reasons"].as_u64() { ok &= r.reasons.len()==n as usize; }
  for key in ["found","rules"] { if c.get(key).is_some() { let mut expected=strings(&c[key]); expected.sort(); let mut actual:Vec<_>=r.reasons.iter().map(|r| if key=="found" {r.found.as_str()} else {r.rule.as_str()}).collect(); actual.sort(); ok &= expected==actual; } }
  if !ok { failures.push(format!("{}: {:?}",c["name"],r)); }
 }
 assert!(failures.is_empty(), "{} / {} failed:\n{}", failures.len(),cases.len(),failures.join("\n"));
}
