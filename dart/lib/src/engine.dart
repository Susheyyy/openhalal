import 'dart:convert';

import 'package:unorm_dart/unorm_dart.dart' as unorm;

import 'load_rules.dart';
import 'models.dart';

/// Verdicts returned by [OpenHalal.check], most to least reassuring.
const List<String> verdicts = [
  'halal_certified',
  'no_forbidden',
  'doubtful',
  'haram',
  'unknown',
];

final RegExp _gelatinWord = RegExp(
  'gelatin|j[ae]latii?n|جيلاتين|젤라틴|جیلاتین|জেলাটিন|जिलेट[िी]न',
  unicode: true,
);

/// Empty lists are made only of these characters: JavaScript `trim()` whitespace
/// plus the invisible characters the engine already treats as blank.
final RegExp _blank = RegExp(
  r'[\s\x1c-\x1f\x85\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]',
  unicode: true,
);

/// JavaScript `String.prototype.trim` whitespace (U+0085 is not trimmed in JS).
final RegExp _jsTrim = RegExp(
  r'^[\u0009-\u000D\u0020\u00A0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000\uFEFF]+|'
  r'[\u0009-\u000D\u0020\u00A0\u1680\u2000-\u200A\u2028\u2029\u202F\u205F\u3000\uFEFF]+$',
  unicode: true,
);

final RegExp _arabicE = RegExp(
  r'(?<![0-9a-zªµºÀ-ÖØ-öø-ɏͰ-ϿЀ-ԯؠ-ؿف-ي٠-٩ٮ-ۓەۮ-ۿݐ-ݿࡰ-ࣿ\u00ad\u200b-\u200f])[إأا][يىی][ .\-–]{0,2}(?=[0-9])(?![0-9]+(?:[.,][0-9]+)?[ \t]*(?:%|(?:كيلو|سعر|کیلو|کالری|میلی|لیتر|درصد|عدد)|(?:غ|غم|غرام|جم|جرام|مغ|ملغ|مل|ملل|كغ|كجم|لتر|ل|گرم|گ)(?![ء-يٮ-ۓەۺ-ۿݐ-ݿ])|(?:g|mg|ml|kg|kcal|cal|l)(?![a-z])))',
  unicode: true,
);

final RegExp _mixed = RegExp('[a-zа-яёіјѕ]+', unicode: true);
const String _cyr = 'аеорсухіјѕ';
const String _lat = 'aeopcyxijs';

final RegExp _entity = RegExp(
  r'&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([a-zA-Z]+));',
  unicode: true,
);
const Map<String, String> _named = {
  'shy': '\u00ad',
  'nbsp': ' ',
  'amp': '&',
  'quot': '"',
  'apos': "'",
  'lt': '<',
  'gt': '>',
  'szlig': 'ss',
  'aelig': 'ae',
  'oelig': 'oe',
};
final RegExp _namedAccent = RegExp(
  r'^([a-zA-Z])(?:grave|acute|circ|uml|tilde|cedil|ring|slash|caron|breve|ogon|macr|dot|dblac)$',
  unicode: true,
);

final RegExp _invisible = RegExp(
  r'[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]',
  unicode: true,
);
final RegExp _lineHyphen = RegExp(
  r'(?<=[a-z\u00df-\u024f\u0370-\u03ff\u0400-\u04ff])[-\u00ad][ \t]*(?:\r?\n[ \t]*)+(?=[a-z\u00df-\u024f\u0370-\u03ff\u0400-\u04ff])',
  unicode: true,
);

final RegExp _namedCode = RegExp(
  r'(?<![a-z0-9])(?:e|ins(?: no\.?)?)[ .\-–]{0,2}(472[a-f]|47[1-8]|48[1-3]|49[1-5]|57[02])(?![0-9a-z])',
  unicode: true,
);
final RegExp _namedE471 = RegExp(
  r'(?<![a-z0-9_])mono[- ]*(?:(?:et|and|und|en|y|e|ve|ja|og|och|a|es|i|or|&)[- ]*)?di-?gl[iy][cs]eri[dt]',
  unicode: true,
);

final List<_Marker> _markers = [
  _Marker(RegExp(r'^arome_(?:alcool|viande)_(\w+)$', unicode: true),
      (m) => '${m.group(1)} flavouring'),
  _Marker(RegExp(r'^levure_biere$', unicode: true), (_) => "brewer's yeast"),
  _Marker(RegExp(r'^(root|birch|ginger)_beer$', unicode: true),
      (m) => '${m.group(1)} beer'),
  _Marker(RegExp(r'^(malz|ingwer|gember)_bier$', unicode: true),
      (m) => '${m.group(1)}bier'),
];

/// Compiled OpenHalal rules. Create one with [OpenHalal.fromJson] or
/// [OpenHalal.fromMap]; Flutter apps should load `rules.json` as an asset.
class OpenHalal {
  OpenHalal._(this.rules)
      : _accents = _stringMap(rules['accents']),
        _rules = [
          for (final raw in _objectList(rules['rules']))
            _Rule(
              id: raw['id']! as String,
              level: raw['level']! as String,
              rx: _compile(raw['pattern']! as String),
              explanation: _stringMap(raw['explanation']),
            ),
        ],
        _exceptions = [
          for (final raw in _objectList(rules['exceptions']))
            _compile(raw['pattern']! as String),
        ],
        _rewrites = [
          for (final raw in _objectList(rules['rewrites'] ?? const []))
            _Rewrite(
              rx: _compile(raw['pattern']! as String),
              keep: raw['keep'] as int?,
              replace: raw['replace'] as String?,
            ),
        ],
        _flavours = [
          for (final raw in _objectList(rules['flavourings']))
            _Flavour(
              rx: _compile(raw['pattern']! as String),
              groups: _intList(raw['group']),
            ),
        ],
        _labels = {
          for (final label
              in (rules['halal_labels'] as List<dynamic>? ?? const []))
            label.toString(),
        };

  /// Parsed `rules.json`.
  final Map<String, dynamic> rules;

  final Map<String, String> _accents;
  final List<_Rule> _rules;
  final List<RegExp> _exceptions;
  final List<_Rewrite> _rewrites;
  final List<_Flavour> _flavours;
  final Set<String> _labels;

  static OpenHalal? _default;

  /// Shared instance used by the top-level [check] and [normalize] functions.
  static OpenHalal get instance =>
      _default ??= OpenHalal.fromMap(loadDefaultRulesMap());

  /// Replaces the shared instance. Flutter apps call this after loading the asset.
  static void use(OpenHalal checker) {
    _default = checker;
  }

  /// Loads rules from a JSON string and makes them the shared instance.
  static OpenHalal useRulesJson(String source) {
    final checker = OpenHalal.fromJson(source);
    use(checker);
    return checker;
  }

  /// Loads rules from a decoded JSON map and makes them the shared instance.
  static OpenHalal useRulesMap(Map<String, dynamic> map) {
    final checker = OpenHalal.fromMap(map);
    use(checker);
    return checker;
  }

  /// Parses a `rules.json` string. Does not use `dart:io`.
  factory OpenHalal.fromJson(String source) {
    final decoded = jsonDecode(source);
    if (decoded is! Map<String, dynamic>) {
      throw const FormatException('rules.json must be a JSON object');
    }
    return OpenHalal.fromMap(decoded);
  }

  /// Builds a checker from a decoded `rules.json` map. Does not use `dart:io`.
  factory OpenHalal.fromMap(Map<String, dynamic> rules) => OpenHalal._(rules);

  /// Lower-cases and strips accents (French, German, Turkish, Spanish…).
  String normalize(String text) {
    final decoded = text.replaceAllMapped(_entity, _entityReplace);
    final pre = StringBuffer();
    for (final rune in decoded.runes) {
      final c = String.fromCharCode(rune);
      pre.write(_accents[c] ?? c);
    }
    final folded =
        unorm.nfkc(pre.toString()).replaceAll('İ', 'i').toLowerCase();
    final out = StringBuffer();
    for (final rune in folded.runes) {
      final c = String.fromCharCode(rune);
      out.write(_accents[c] ?? c);
    }
    // Open Food Facts marks allergens as _word_. Underscores become spaces so
    // the markers the engine inserts later cannot be forged from the input.
    return out
        .toString()
        .replaceAll('_', ' ')
        .replaceAll(_arabicE, 'e')
        .replaceAllMapped(_mixed, (m) => _unmix(m.group(0)!));
  }

  /// Screen one product.
  ///
  /// [labels] are Open Food Facts label tags, e.g. `["en:halal"]`.
  /// [additives] are additive tags, e.g. `["en:e471"]`.
  /// [tags] are Open Food Facts ingredient tags, e.g. `["en:pork-gelatin"]`.
  Result check(
    String ingredients, {
    List<String> labels = const [],
    List<String> additives = const [],
    List<String> tags = const [],
  }) {
    var additiveList = List<String>.from(additives);
    var tagList = List<String>.from(tags);
    final named = _namedCodes(ingredients);
    if (named.isNotEmpty) {
      additiveList = [
        for (final a in additiveList)
          if (!named.contains(_tagCode(a))) a,
      ];
      tagList = [
        for (final t in tagList)
          if (!named.contains(_tagCode(t))) t,
      ];
    }
    final reasons = _search(ingredients, additiveList);
    if (tagList.isNotEmpty) {
      final joined = tagList
          .map((x) => (x.contains(':') ? x.substring(x.indexOf(':') + 1) : x)
              .replaceAll('-', ' '))
          .join(', ');
      for (final r in _search(joined, const [])) {
        if (!reasons.any((y) => y.rule == r.rule)) reasons.add(r);
      }
    }
    final certified = labels.any((l) => _labels.contains(l.toLowerCase()));
    final empty = ingredients.replaceAll(_blank, '').isEmpty &&
        additiveList.isEmpty &&
        tagList.isEmpty;
    final haram = [
      for (final r in reasons)
        if (r.level == 'haram') r
    ];
    final doubtful = [
      for (final r in reasons)
        if (r.level == 'doubtful') r
    ];
    if (haram.isNotEmpty) {
      return Result(
        verdict: 'haram',
        certified: certified,
        reasons: [...haram, ...doubtful],
      );
    }
    if (certified) {
      return Result(
        verdict: 'halal_certified',
        certified: true,
        reasons: doubtful,
      );
    }
    if (empty) {
      return const Result(verdict: 'unknown', certified: false, reasons: []);
    }
    if (doubtful.isNotEmpty) {
      return Result(verdict: 'doubtful', certified: false, reasons: doubtful);
    }
    return const Result(
      verdict: 'no_forbidden',
      certified: false,
      reasons: [],
    );
  }

  List<Reason> _search(String ingredients, List<String> additives) {
    final text = normalize(ingredients);
    final joined = text.replaceAll(_lineHyphen, '').replaceAll(_invisible, '');
    if (joined == text) return _tidy(_scan(text, additives));
    final reasons = _scan(joined, additives);
    for (final r in _scan(text.replaceAll(_invisible, '|'), additives)) {
      if (!reasons.any((o) => o.level == r.level && o.found == r.found)) {
        reasons.add(r);
      }
    }
    return _tidy(reasons);
  }

  List<Reason> _scan(String text, List<String> additives) {
    var current = text;
    for (final ex in _exceptions) {
      current = current.replaceAll(ex, ' ');
    }
    for (final w in _rewrites) {
      current = current.replaceAllMapped(w.rx, (m) {
        if (w.keep != null) {
          return ' ${m.group(w.keep!) ?? ''} ';
        }
        var kept = '';
        for (var i = 1; i <= m.groupCount; i++) {
          final g = m.group(i);
          if (g != null && g.isNotEmpty) {
            kept = g;
            break;
          }
        }
        return (w.replace ?? '').replaceFirst('{0}', kept);
      });
    }
    for (final f in _flavours) {
      current = current.replaceAllMapped(f.rx, (m) {
        var word = '';
        for (final g in f.groups) {
          final value = m.group(g);
          if (value != null && value.isNotEmpty) {
            word = value;
            break;
          }
        }
        return 'arome_alcool_$word';
      });
    }
    final codes = additives
        .map((a) =>
            _replaceFirstLiteral(_replaceFirstLiteral(a, 'en:', ''), 'fr:', ''))
        .join(' ');
    final target = '$current ${normalize(codes)}';

    final matches = <_Match>[];
    for (final r in _rules) {
      for (final m in r.rx.allMatches(target)) {
        var found = _jsTrimString(m.group(0)!);
        for (final marker in _markers) {
          found = found.replaceFirstMapped(
            marker.rx,
            (mm) => marker.show(mm),
          );
        }
        matches.add(
          _Match(
            start: m.start,
            end: m.end,
            reason: Reason(
              level: r.level,
              found: found,
              rule: r.id,
              explanation: r.explanation,
            ),
          ),
        );
      }
    }

    // Resolve containment within this reading before merging repeated words.
    final furthest = <String, int>{};
    final keep = <String>{};
    final ordered = [...matches]..sort((a, b) {
        final byStart = a.start.compareTo(b.start);
        if (byStart != 0) return byStart;
        return b.end.compareTo(a.end);
      });
    for (final match in ordered) {
      final end = furthest[match.reason.level] ?? -1;
      if (match.end > end) {
        furthest[match.reason.level] = match.end;
        keep.add('${match.reason.level}:${match.reason.found}');
      }
    }

    final reasons = <Reason>[];
    for (final match in matches) {
      final key = '${match.reason.level}:${match.reason.found}';
      if (keep.remove(key)) reasons.add(match.reason);
    }
    return reasons;
  }

  List<Reason> _tidy(List<Reason> reasons) {
    var out = reasons;
    if (out.any((r) => r.level == 'haram' && _gelatinWord.hasMatch(r.found))) {
      out = [
        for (final r in out)
          if (!(r.level == 'doubtful' && r.rule == 'gelatin')) r,
      ];
    }
    if (out.any((r) =>
        r.level == 'haram' &&
        r.rule == 'pork-collagen-casing' &&
        r.found.contains('collagen') &&
        r.found.contains('casing'))) {
      out = [
        for (final r in out)
          if (!(r.level == 'doubtful' && r.rule == 'collagen')) r,
      ];
    }
    return out;
  }

  Set<String> _namedCodes(String ingredients) {
    final text = normalize(ingredients);
    final named = {
      for (final m in _namedCode.allMatches(text)) 'e${m.group(1)}',
    };
    if (_namedE471.hasMatch(text)) named.add('e471');
    return named;
  }
}

String _unmix(String w) {
  var lat = 0;
  for (var i = 0; i < w.length; i++) {
    final c = w.codeUnitAt(i);
    if (c >= 0x61 && c <= 0x7a) lat++;
  }
  if (lat == 0 || lat == w.length) return w;
  final toLat = 2 * lat >= w.length;
  final from = toLat ? _cyr : _lat;
  final to = toLat ? _lat : _cyr;
  final out = StringBuffer();
  for (var i = 0; i < w.length; i++) {
    final c = w[i];
    final at = from.indexOf(c);
    out.write(at < 0 ? c : to[at]);
  }
  return out.toString();
}

String _entityReplace(Match m) {
  final name = m.group(3);
  if (name != null) {
    final named = _named[name.toLowerCase()];
    if (named != null) return named;
    final accent = _namedAccent.firstMatch(name);
    return accent != null ? accent.group(1)! : m.group(0)!;
  }
  final dec = m.group(1);
  final cp = dec != null
      ? int.parse(dec, radix: 10)
      : int.parse(m.group(2)!, radix: 16);
  if (cp > 0 && cp <= 0x10ffff && !(cp >= 0xd800 && cp <= 0xdfff)) {
    return String.fromCharCode(cp);
  }
  return m.group(0)!;
}

String _jsTrimString(String s) => s.replaceAll(_jsTrim, '');

String _tagCode(String tag) {
  final i = tag.indexOf(':');
  return tag.substring(i + 1).trim().toLowerCase();
}

String _replaceFirstLiteral(String source, String from, String to) {
  final i = source.indexOf(from);
  if (i < 0) return source;
  return source.replaceRange(i, i + from.length, to);
}

RegExp _compile(String pattern) => RegExp(pattern, unicode: true);

List<Map<String, dynamic>> _objectList(Object? value) {
  if (value == null) return const [];
  return [
    for (final item in value as List<dynamic>)
      Map<String, dynamic>.from(item as Map),
  ];
}

Map<String, String> _stringMap(Object? value) {
  if (value == null) return const {};
  return {
    for (final e in (value as Map).entries)
      e.key.toString(): e.value.toString(),
  };
}

List<int> _intList(Object? value) {
  if (value is List) {
    return [for (final item in value) item as int];
  }
  return [value! as int];
}

class _Rule {
  _Rule({
    required this.id,
    required this.level,
    required this.rx,
    required this.explanation,
  });
  final String id;
  final String level;
  final RegExp rx;
  final Map<String, String> explanation;
}

class _Rewrite {
  _Rewrite({required this.rx, required this.keep, required this.replace});
  final RegExp rx;
  final int? keep;
  final String? replace;
}

class _Flavour {
  _Flavour({required this.rx, required this.groups});
  final RegExp rx;
  final List<int> groups;
}

class _Marker {
  _Marker(this.rx, this.show);
  final RegExp rx;
  final String Function(Match match) show;
}

class _Match {
  _Match({required this.start, required this.end, required this.reason});
  final int start;
  final int end;
  final Reason reason;
}
