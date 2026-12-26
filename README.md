# OpenHalal

[![PyPI](https://img.shields.io/pypi/v/openhalal)](https://pypi.org/project/openhalal/) [![npm](https://img.shields.io/npm/v/openhalal)](https://www.npmjs.com/package/openhalal) [![tests](https://github.com/sTUNTOW/openhalal/actions/workflows/test.yml/badge.svg)](https://github.com/sTUNTOW/openhalal/actions/workflows/test.yml)

**Explainable halal screening of food ingredient lists, in 15+ languages.**

Give it an ingredient list or a barcode. It finds pork, alcohol and doubtful additives, and says *why*, word by word.
It never calls a product “halal” unless the product carries a halal certification.

[![OpenHalal demo: a French ingredient list with pork gelatin is flagged haram, and the rum flavouring doubtful, each with its reason](docs/demo.png)](https://stuntow.github.io/openhalal/)

**[Try the live demo](https://stuntow.github.io/openhalal/)**: no signup, paste any ingredient list or barcode.

```text
$ openhalal "Zucker, Glukosesirup, Schweinegelatine, Rum-Aroma"
HARAM
  - [haram] schweinegelatine: Pork gelatin.
  - [doubtful] rum flavouring: Alcohol flavouring: may contain alcohol.
```

**[Try it in your browser →](https://sTUNTOW.github.io/openhalal/)**

## Why

About two billion people check labels for pork, alcohol and animal additives. Most apps that do it are closed and give a verdict without a reason; their store reviews are full of users who found gelatin or wine in a product the app called halal.

OpenHalal is the opposite:

- **Open rules.** Every rule is one line of [`data/rules.json`](data/rules.json). Anyone can read it, question it, or improve it.
- **Explained.** Every verdict lists the exact words found and the reason.
- **Honest.** Five verdicts, never more confident than the label allows:

| Verdict | Meaning |
|---|---|
| `haram` | A forbidden ingredient is on the list (pork, pork gelatin, wine, beer…). Shown even when the pack has a halal logo. |
| `doubtful` | Something of unstated origin: gelatin, E471, rennet, carmine, meat without certification… |
| `no_forbidden` | Nothing forbidden or doubtful was found. **Not** the same as halal. |
| `halal_certified` | The product carries a halal certification label and nothing forbidden was found. |
| `unknown` | No ingredient list. |

- **Multilingual.** English, French, German, Dutch, Turkish, Spanish, Italian, Arabic, Somali and Bengali. Wine vinegar, alcohol-free, sugar alcohols, cocoa butter, fish gelatin and porcini mushrooms are handled as the false alarms they are.
- **Same answer everywhere.** Python, JavaScript, [Dart](dart/README.md), [Kotlin](kotlin/README.md), [Swift](swift/README.md) and [Rust](rust/README.md) read the same rules and pass the same [test cases](tests/cases.json).

## Install

```bash
pip install openhalal        # Python 3.10+
npm install openhalal        # Node 18+ and browsers
```

## Use

**Python**

```python
from openhalal import check

r = check("sucre, gélatine de porc, arôme naturel de rhum")
r.verdict                 # 'haram'
[x.found for x in r.reasons]   # ['gelatine de porc', 'rhum flavouring']
r.reasons[0].text("fr")   # 'Gélatine de porc.'
```

**JavaScript**

```js
const { check } = require('openhalal');

check('water, red wine vinegar, sugar').verdict;   // 'no_forbidden'
check('chicken breast, salt', { labels: ['en:halal'] }).verdict;   // 'halal_certified'
```

**Dart / Flutter**

```dart
import 'package:openhalal/openhalal.dart';

check('water, red wine vinegar, sugar').verdict;   // 'no_forbidden'
check('chicken breast, salt', labels: ['en:halal']).verdict;   // 'halal_certified'
```

Flutter apps load the shared `rules.json` as an asset (`OpenHalal.useRulesJson(...)`) so the engine does not need `dart:io`. See [`dart/README.md`](dart/README.md).

**Any other language, over HTTP**

```bash
docker build -f server/Dockerfile -t openhalal-server . && docker run --rm -p 127.0.0.1:8000:8000 openhalal-server
curl -s localhost:8000/check -d '{"ingredients": "sugar, pork gelatin"}'   # {"verdict": "haram", ...}
```

No Docker? `python server/openhalal_server.py` does the same. See [`server/README.md`](server/README.md).

**Check a real product by barcode**

Fetch a product from Open Food Facts and print the verdict and the words found. Barcode `9006403011408` contains Marillenbrand (apricot brandy), so it is a good demo.

Python (3.10+, standard library only):

```python
import json, urllib.request
from openhalal import check

url = ("https://world.openfoodfacts.org/api/v2/product/9006403011408.json"
       "?fields=ingredients_text,labels_tags")
req = urllib.request.Request(url, headers={
    "User-Agent": "openhalal-readme-example/1.0 (https://github.com/sTUNTOW/openhalal)"})
p = json.load(urllib.request.urlopen(req))["product"]

r = check(p["ingredients_text"], labels=p.get("labels_tags", []))
print(r.verdict)
print([x.found for x in r.reasons])
```

```text
haram
['marillenbrand']
```

JavaScript (Node 18+):

```js
const { check } = require('openhalal');

(async () => {
  const url = 'https://world.openfoodfacts.org/api/v2/product/9006403011408.json' +
    '?fields=ingredients_text,labels_tags';
  const res = await fetch(url, { headers: {
    'User-Agent': 'openhalal-readme-example/1.0 (https://github.com/sTUNTOW/openhalal)' } });
  const p = (await res.json()).product;

  const r = check(p.ingredients_text, { labels: p.labels_tags || [] });
  console.log(r.verdict);
  console.log(r.reasons.map(x => x.found));
})();
```

```text
haram
[ 'marillenbrand' ]
```

**With [Open Food Facts](https://world.openfoodfacts.org)** (3 million products, open data)

```bash
openhalal --barcode 3103220009208
```

```python
check(p["ingredients_text"], labels=p["labels_tags"], additives=p["additives_tags"], tags=p["ingredients_tags"])
```

Passing the Open Food Facts `ingredients_tags` lets OpenHalal understand lists written in languages it does not know yet.

**Check a CSV file (Python CLI, offline)**

```bash
openhalal --csv products.csv --column ingredients --output results.csv
```

The default ingredient column is `ingredients`. Use `--labels-column` or
`--additives-column` for optional columns with comma-separated tags such as
`en:halal` or `en:e471`. The result keeps the original columns and appends
`verdict`, `found` and `rules`. Omit `--output` to write to stdout instead.
Use a different file for the results; the input is not overwritten.
An existing results file is replaced. If a later row is malformed, output
already written is retained and the command exits with an error.

## How it works

1. The text is lower-cased and stripped of accents (`gélatine` → `gelatine`, `domuz yağı` → `domuz yagi`).
2. Known false alarms are removed (wine vinegar, alcohol-free, cocoa butter…).
3. Each rule of `rules.json` is matched. A haram mention overrides the same doubtful one (`pork gelatin` is reported once).
4. The verdict follows the table above.

That is all. No AI, no network call, no tracking: a few kilobytes of rules you can audit in ten minutes.

## Tested on real products

Version 0.2 was checked against about 220,000 Open Food Facts products from Europe, North America, Oceania, the Middle East and Asia. The false alarms it showed (spirit vinegar, turkey ham, "contains no pork" statements, coconut fat…) were fixed, each with a test case taken from the real product. On 40 randomly drawn products classified haram, all 40 were correct. Details in the [changelog](CHANGELOG.md). The religious basis of every rule, with references and the points where scholars disagree, is in [SOURCES.md](SOURCES.md).

What it cannot do: if the label only says "flavouring" or "E471", it says doubtful, never halal. Where scholars disagree (carmine, rennet, alcohol in flavourings) it says doubtful and explains why.

## Contribute

The project lives on its contributors: people who know a language, an additive, a certifier or a school of jurisprudence better than we do. Most contributions are **one line in `rules.json` plus one test case**, no code needed.

Read [CONTRIBUTING.md](CONTRIBUTING.md), then pick an issue labelled **good first issue**. New contributors are reviewed quickly and credited below.

**Do you speak one of these languages?** Adding it is mostly a list of words plus three real labels:
[Indonesian & Malay](https://github.com/sTUNTOW/openhalal/issues/1) ·
[Urdu & Persian](https://github.com/sTUNTOW/openhalal/issues/2) ·
[Portuguese](https://github.com/sTUNTOW/openhalal/issues/3) ·
[Polish, Russian & Bosnian](https://github.com/sTUNTOW/openhalal/issues/4) ·
[Thai](https://github.com/sTUNTOW/openhalal/issues/45) ·
[Swahili](https://github.com/sTUNTOW/openhalal/issues/15) ·
[Albanian](https://github.com/sTUNTOW/openhalal/issues/16) ·
[Hausa](https://github.com/sTUNTOW/openhalal/issues/17) ·
[Azerbaijani, Uzbek & Kazakh](https://github.com/sTUNTOW/openhalal/issues/18) ·
[Kurdish](https://github.com/sTUNTOW/openhalal/issues/29) ·
[Swedish, Danish & Norwegian](https://github.com/sTUNTOW/openhalal/issues/30) ·
[Tamil](https://github.com/sTUNTOW/openhalal/issues/67) ·
[Tagalog / Filipino](https://github.com/sTUNTOW/openhalal/issues/69) ·
[Yoruba](https://github.com/sTUNTOW/openhalal/issues/70) ·
[Romanian](https://github.com/sTUNTOW/openhalal/issues/73)

**Developer?** Bring the same rules and tests to another platform:
[Go](https://github.com/sTUNTOW/openhalal/issues/32) ·
[PHP / WooCommerce](https://github.com/sTUNTOW/openhalal/issues/33)

**Ready to use:** a [browser extension](extension/README.md) for Chrome and Firefox, a [Telegram bot](bots/telegram/README.md) and an [HTTP API](server/README.md).

**No code at all?** [Report a product it gets wrong](https://github.com/sTUNTOW/openhalal/issues/new?template=wrong-verdict.yml): every real false alarm becomes a test case.

## Contributors

Thank you to everyone who improved OpenHalal:

- [@trihatmojo](https://github.com/trihatmojo): halal certifier labels from the Open Food Facts taxonomy (#13)
- [@bugs0000](https://github.com/bugs0000): JSON schema and validator for the rules file, run in CI (#12); rule performance audit in Python and JavaScript (#43)
- [@flaviomartil](https://github.com/flaviomartil): Somali words, explanations and tests (#37); Japanese words (#38); Korean words (#39); Chinese words (#65); Pashto gelatin and explanations (#40); Amharic pork, alcohol and gelatin words (#146)
- [@Aziz0346](https://github.com/Aziz0346): Pashto pork terms and "contains no pork" exceptions, checked against [PushtoDictionary.com](https://pushtodictionary.com) (#41); Pashto alcohol terms (#42)
- [@allbelab](https://github.com/allbelab): root beer, birch beer and ginger beer (#62); German compound words and kein negation (#63)
- [@Furox-Art](https://github.com/Furox-Art): microbial and plant rennet exception (#59)
- [@elsayedelmandoh](https://github.com/elsayedelmandoh): Arabic "contains no pork" and "alcohol-free" statements (#64)
- [@hemanthexe](https://github.com/hemanthexe): plant-origin E471/E472 written without brackets (#76)
- [@danlerr](https://github.com/danlerr): E-numbers written with the Arabic letter E (إي 471) (#75)
- [@suirindo](https://github.com/suirindo): offline CSV catalogue screening in the Python CLI (#66)
- [@5UM-4N](https://github.com/5UM-4N): Finnish gelatin, rennet, carmine and mono-/diglycerides (#98)
- [@MentalOfCrow](https://github.com/MentalOfCrow): Arabic meat word boundary (#99); Arabic glucose, hazelnut, maltitol and sorbitol syrups (#100)
- [@Dani-Google](https://github.com/Dani-Google): English *beer yeast* is brewer's yeast, not beer (#106)
- [@wxkesh07](https://github.com/wxkesh07): Finnish *gini* and *punssi* (#110)
- [@mahammedyusuf-ai](https://github.com/mahammedyusuf-ai): Dutch beef and lamb bacon (*runderspek*, *lamsspek*) (#109)
- [@akshj17](https://github.com/akshj17): Persian brewed tea is not blood, French and Dutch game meats, US cheese enzymes (#111, #112, #113)
- [@hunkyukang](https://github.com/hunkyukang): shared cases check the exact words and rule IDs found; validator rejects `\b` next to non-ASCII letters (#114)
- [@sakcham-goyal](https://github.com/sakcham-goyal): plant-origin E471 written as palm, sunflower, soy or vegetable-oil origin (#118)
- [@lakshyajain-dev](https://github.com/lakshyajain-dev): Italian *ciccioli* (pork cracklings) (#120); biscuits *fourrés à la crème de cacao* are a cocoa cream, not the liqueur (#121)
- [@assemsabry](https://github.com/assemsabry): Arabic negation لا يوجد and stricter يحتوي … على (#108)
- [@saptarsijana8](https://github.com/saptarsijana8): Bengali pork, gelatin and alcohol words (#124)
- [@CoderSoham345](https://github.com/CoderSoham345): Spanish *ginebra*, *Oporto* and *grenetina* (#123)
- [@AdityaxDeore](https://github.com/AdityaxDeore): Hindi (Devanagari) rules for pork, gelatin, alcohol and fat (#133)
- [@garima72](https://github.com/garima72): German fruit brandies such as *Marillenbrand* (#134)
- [@suprio-dev](https://github.com/suprio-dev): Python and JavaScript Open Food Facts barcode examples in the README (#139)
- [@Harini-S-19](https://github.com/Harini-S-19): German *ganzen* (whole) is not Dutch geese (#141)
- [@agrheanna-cmd](https://github.com/agrheanna-cmd): Malayalam: pork, alcohol and gelatin (#140)
- [@Ashwandhika-R](https://github.com/Ashwandhika-R): collagen of unstated origin is doubtful, fish collagen stays clean (#143)
- [@Anushri488](https://github.com/Anushri488): Hindi: more pork and alcohol words, meat, blood, rennet and carmine, and *free of*, *without* and *contains no* negations (#145, #150, #160, #165)
- [@AnandPandey](https://github.com/AnandPandey): the HTTP API and Docker image, and E1517 is doubtful like E1518 (#151, #159)
- [@hemant2186](https://github.com/hemant2186): shareable links and one-click test cases in the web demo (#149)
- [@Susheyyy](https://github.com/Susheyyy): independent findings are no longer merged (#152)
- [@mdabydeen](https://github.com/mdabydeen): Czech *sóju* and *kvas* false alarms, and the names of E1518 (#153, #156)
- [@nikithabharath11-collab](https://github.com/nikithabharath11-collab): the Kotlin / Java and Dart / Flutter ports (#154, #155)
- [@anjalimishra-0007](https://github.com/anjalimishra-0007): the Swift package for iOS and macOS (#163)
- [@cxi09l](https://github.com/cxi09l): the web demo in French and Arabic (#157)
- [@SharanyaVermaRaj](https://github.com/SharanyaVermaRaj): microbial rennet in Czech, Polish and German (#158)

Your name goes here with your first merged pull request.

## Used by

- [Scanner Halal](https://play.google.com/store/apps/details?id=com.stwgaro.autoadmin), Android barcode scanner (the engine OpenHalal was extracted from).

Using it? Open a pull request to add your project here.

## Disclaimer

OpenHalal is a screening aid, not a fatwa. Rulings differ between scholars and certifiers, and ingredient lists can be incomplete. When in doubt, ask the manufacturer or a certification body.

## Licence

Code and rules: MIT. Product data fetched from Open Food Facts is under the ODbL.
