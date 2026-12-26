import Foundation

/// Thread-safe OpenHalal screening engine mirroring `js/engine.js` and `python/openhalal/`.
public final class OpenHalalChecker: @unchecked Sendable {
    private struct CompiledRule {
        let id: String
        let level: String
        let regex: NSRegularExpression
        let explanation: [String: String]
    }

    private struct CompiledRewrite {
        let regex: NSRegularExpression
        let keep: Int?
        let replace: String?
    }

    private struct CompiledFlavouring {
        let regex: NSRegularExpression
        let groups: [Int]
    }

    private static let gelatinWord = try! NSRegularExpression(
        pattern: #"gelatin|j[ae]latii?n|جيلاتين|젤라틴|جیلاتین|জেলাটিন|जिलेट[िी]न"#
    )
    private static let blankPattern = try! NSRegularExpression(
        pattern: #"[\s\x0b\x1c-\x1f\x85\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]"#
    )
    private static let entityPattern = try! NSRegularExpression(
        pattern: #"&(?:#(\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([a-zA-Z]+));"#
    )
    private static let namedEntities: [String: String] = [
        "shy": "\u{00ad}",
        "nbsp": " ",
        "amp": "&",
        "quot": "\"",
        "apos": "'",
        "lt": "<",
        "gt": ">",
        "szlig": "ss",
        "aelig": "ae",
        "oelig": "oe",
    ]
    private static let namedAccentPattern = try! NSRegularExpression(
        pattern: #"^([a-zA-Z])(?:grave|acute|circ|uml|tilde|cedil|ring|slash|caron|breve|ogon|macr|dot|dblac)$"#
    )
    private static let arabicEPattern = try! NSRegularExpression(
        pattern: #"(?<![0-9a-zªµºÀ-ÖØ-öø-ɏͰ-ϿЀ-ԯؠ-ؿف-ي٠-٩ٮ-ۓەۮ-ۿݐ-ݿࡰ-ࣿ\u00ad\u200b-\u200f])[إأا][يىی][ .\-–]{0,2}(?=[0-9])(?![0-9]+(?:[.,][0-9]+)?[ \t]*(?:%|(?:كيلو|سعر|کیلو|کالری|میلی|لیتر|درصد|عدد)|(?:غ|غم|غرام|جم|جرام|مغ|ملغ|مل|ملل|كغ|كجم|لتر|ل|گرم|گ)(?![ء-يٮ-ۓەۺ-ۿݐ-ݿ])|(?:g|mg|ml|kg|kcal|cal|l)(?![a-z])))"#
    )
    private static let mixedPattern = try! NSRegularExpression(
        pattern: #"[a-zа-яёіјѕ]+"#
    )
    private static let cyrLookalikes: [Character] = Array("аеорсухіјѕ")
    private static let latLookalikes: [Character] = Array("aeopcyxijs")
    private static let invisiblePattern = try! NSRegularExpression(
        pattern: #"[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]"#
    )
    private static let lineHyphenPattern = try! NSRegularExpression(
        pattern: #"(?<=[a-z\u00df-\u024f\u0370-\u03ff\u0400-\u04ff])[-\u00ad][ \t]*(?:\r?\n[ \t]*)+(?=[a-z\u00df-\u024f\u0370-\u03ff\u0400-\u04ff])"#
    )
    private static let namedCodePattern = try! NSRegularExpression(
        pattern: #"(?<![a-z0-9])(?:e|ins(?: no\.?)?)[ .\-–]{0,2}(472[a-f]|47[1-8]|48[1-3]|49[1-5]|57[02])(?![0-9a-z])"#
    )
    private static let namedE471Pattern = try! NSRegularExpression(
        pattern: #"(?<![a-z0-9_])mono[- ]*(?:(?:et|and|und|en|y|e|ve|ja|og|och|a|es|i|or|&)[- ]*)?di-?gl[iy][cs]eri[dt]"#
    )
    private static let markers: [(NSRegularExpression, String)] = [
        (try! NSRegularExpression(pattern: #"^arome_(?:alcool|viande)_(\w+)$"#), "$1 flavouring"),
        (try! NSRegularExpression(pattern: #"^levure_biere$"#), "brewer's yeast"),
        (try! NSRegularExpression(pattern: #"^(root|birch|ginger)_beer$"#), "$1 beer"),
        (try! NSRegularExpression(pattern: #"^(malz|ingwer|gember)_bier$"#), "$1bier"),
    ]

    public let rulesData: RulesData
    private let accents: [Unicode.Scalar: String]
    private let rules: [CompiledRule]
    private let exceptions: [NSRegularExpression]
    private let rewrites: [CompiledRewrite]
    private let flavourings: [CompiledFlavouring]
    private let halalLabels: Set<String>

    public init(rulesData: RulesData) throws {
        self.rulesData = rulesData

        var scalarAccents: [Unicode.Scalar: String] = [:]
        for (key, value) in rulesData.accents where key.unicodeScalars.count == 1 {
            scalarAccents[key.unicodeScalars.first!] = value
        }
        self.accents = scalarAccents

        self.rules = try rulesData.rules.map { entry in
            CompiledRule(
                id: entry.id,
                level: entry.level,
                regex: try Self.compile(entry.pattern),
                explanation: entry.explanation
            )
        }
        self.exceptions = try rulesData.exceptions.map { try Self.compile($0.pattern) }
        self.rewrites = try (rulesData.rewrites ?? []).map { entry in
            CompiledRewrite(
                regex: try Self.compile(entry.pattern),
                keep: entry.keep,
                replace: entry.replace
            )
        }
        self.flavourings = try rulesData.flavourings.map { entry in
            CompiledFlavouring(
                regex: try Self.compile(entry.pattern),
                groups: entry.groups
            )
        }
        self.halalLabels = Set(rulesData.halalLabels.map { $0.lowercased() })
    }

    public convenience init(rulesJSON: Data) throws {
        let decoded = try JSONDecoder().decode(RulesData.self, from: rulesJSON)
        try self.init(rulesData: decoded)
    }

    public convenience init(rulesURL: URL) throws {
        let data = try Data(contentsOf: rulesURL)
        try self.init(rulesJSON: data)
    }

    private static let asciiBoundary = "(?:(?<![0-9A-Za-z_])(?=[0-9A-Za-z_])|(?<=[0-9A-Za-z_])(?![0-9A-Za-z_]))"

    /// Rewrites `\b` outside character classes to ASCII word-boundary semantics,
    /// matching JavaScript RegExp and Python `re.ASCII` (ICU `\b` is Unicode-aware).
    private static func asciiWordBoundaries(_ pattern: String) -> String {
        var out = ""
        out.reserveCapacity(pattern.count)
        let chars = Array(pattern)
        var i = 0
        var inClass = false
        var classStart = false
        while i < chars.count {
            let c = chars[i]
            if c == "\\" && i + 1 < chars.count {
                let next = chars[i + 1]
                if !inClass && next == "b" {
                    out.append(asciiBoundary)
                } else {
                    out.append(c)
                    out.append(next)
                }
                i += 2
                classStart = false
                continue
            }
            if !inClass && c == "[" {
                inClass = true
                classStart = true
                out.append(c)
                i += 1
                continue
            }
            if inClass && c == "^" && classStart {
                out.append(c)
                i += 1
                continue
            }
            if inClass && c == "]" && !classStart {
                inClass = false
            }
            classStart = false
            out.append(c)
            i += 1
        }
        return out
    }

    private static func compile(_ pattern: String) throws -> NSRegularExpression {
        do {
            // No .caseInsensitive: input is already lower-cased, matching js/engine.js.
            return try NSRegularExpression(pattern: asciiWordBoundaries(pattern), options: [])
        } catch {
            throw OpenHalalError.invalidPattern(pattern, error.localizedDescription)
        }
    }

    /// Normalizes entities, accents, NFKC, underscores, Arabic "E", and mixed Latin/Cyrillic lookalikes.
    public func normalize(_ text: String) -> String {
        let decoded = Self.replaceMatches(in: text, with: Self.entityPattern) { ns, match in
            if let dec = Self.group(ns, match, 1), let cp = UInt32(dec, radix: 10),
               cp > 0, cp <= 0x10ffff, !(cp >= 0xd800 && cp <= 0xdfff),
               let scalar = Unicode.Scalar(cp) {
                return String(scalar)
            }
            if let hex = Self.group(ns, match, 2), let cp = UInt32(hex, radix: 16),
               cp > 0, cp <= 0x10ffff, !(cp >= 0xd800 && cp <= 0xdfff),
               let scalar = Unicode.Scalar(cp) {
                return String(scalar)
            }
            if let name = Self.group(ns, match, 3) {
                let lower = name.lowercased()
                if let mapped = Self.namedEntities[lower] {
                    return mapped
                }
                let nameNS = name as NSString
                let fullRange = NSRange(location: 0, length: nameNS.length)
                if let accentMatch = Self.namedAccentPattern.firstMatch(in: name, range: fullRange),
                   let letter = Self.group(nameNS, accentMatch, 1) {
                    return letter
                }
            }
            return ns.substring(with: match.range)
        }

        var pre = ""
        pre.reserveCapacity(decoded.count)
        for scalar in decoded.unicodeScalars {
            if let mapped = accents[scalar] {
                pre.append(mapped)
            } else {
                pre.unicodeScalars.append(scalar)
            }
        }

        // Apple's precomposedStringWithCompatibilityMapping can leave voiced katakana
        // decomposed (e.g. ヘ + U+3099); NFKD followed by NFC matches Unicode NFKC.
        let nfkcLower = pre
            .decomposedStringWithCompatibilityMapping
            .precomposedStringWithCanonicalMapping
            .replacingOccurrences(of: "İ", with: "i")
            .lowercased()

        var out = ""
        out.reserveCapacity(nfkcLower.count)
        for scalar in nfkcLower.unicodeScalars {
            if let mapped = accents[scalar] {
                out.append(mapped)
            } else {
                out.unicodeScalars.append(scalar)
            }
        }

        let noUnderscore = out.replacingOccurrences(of: "_", with: " ")
        let withArabicE = Self.replaceMatches(in: noUnderscore, with: Self.arabicEPattern) { _, _ in "e" }
        return Self.replaceMatches(in: withArabicE, with: Self.mixedPattern) { ns, match in
            Self.unmix(ns.substring(with: match.range))
        }
    }

    /// Screens an ingredient list (plus optional labels, additives, and Open Food Facts tags).
    public func check(
        _ ingredients: String = "",
        labels: [String] = [],
        additives: [String] = [],
        tags: [String] = []
    ) -> CheckResult {
        let named = namedCodes(ingredients)
        let filteredAdditives = named.isEmpty ? additives : additives.filter { !named.contains(Self.tagCode($0)) }
        let filteredTags = named.isEmpty ? tags : tags.filter { !named.contains(Self.tagCode($0)) }

        var reasons = search(ingredients, additives: filteredAdditives)
        if !filteredTags.isEmpty {
            let joinedTags = filteredTags
                .map { tag -> String in
                    let stripped = tag.firstIndex(of: ":").map { String(tag[tag.index(after: $0)...]) } ?? tag
                    return stripped.replacingOccurrences(of: "-", with: " ")
                }
                .joined(separator: ", ")
            for reason in search(joinedTags, additives: []) {
                if !reasons.contains(where: { $0.rule == reason.rule }) {
                    reasons.append(reason)
                }
            }
        }

        let certified = labels.contains { halalLabels.contains($0.lowercased()) }
        let strippedIngredients = Self.replaceMatches(in: ingredients, with: Self.blankPattern) { _, _ in "" }
        let isEmpty = strippedIngredients.isEmpty && filteredAdditives.isEmpty && filteredTags.isEmpty
        let haram = reasons.filter { $0.level == "haram" }
        let doubtful = reasons.filter { $0.level == "doubtful" }

        if !haram.isEmpty {
            return CheckResult(verdict: Verdict.haram.rawValue, certified: certified, reasons: haram + doubtful)
        }
        if certified {
            return CheckResult(verdict: Verdict.halalCertified.rawValue, certified: certified, reasons: doubtful)
        }
        if isEmpty {
            return CheckResult(verdict: Verdict.unknown.rawValue, certified: certified, reasons: [])
        }
        if !doubtful.isEmpty {
            return CheckResult(verdict: Verdict.doubtful.rawValue, certified: certified, reasons: doubtful)
        }
        return CheckResult(verdict: Verdict.noForbidden.rawValue, certified: certified, reasons: [])
    }

    private func search(_ ingredients: String, additives: [String]) -> [Reason] {
        let text = normalize(ingredients)
        let dehyphen = Self.replaceMatches(in: text, with: Self.lineHyphenPattern) { _, _ in "" }
        let joined = Self.replaceMatches(in: dehyphen, with: Self.invisiblePattern) { _, _ in "" }
        if joined == text {
            return Self.tidy(scan(text, additives: additives))
        }
        var reasons = scan(joined, additives: additives)
        let separated = Self.replaceMatches(in: text, with: Self.invisiblePattern) { _, _ in "|" }
        for reason in scan(separated, additives: additives) {
            if !reasons.contains(where: { $0.level == reason.level && $0.found == reason.found }) {
                reasons.append(reason)
            }
        }
        return Self.tidy(reasons)
    }

    private func scan(_ initialText: String, additives: [String]) -> [Reason] {
        var text = initialText
        for ex in exceptions {
            text = Self.replaceMatches(in: text, with: ex) { _, _ in " " }
        }
        for rewrite in rewrites {
            text = Self.replaceMatches(in: text, with: rewrite.regex) { ns, match in
                if let keep = rewrite.keep {
                    return " \(Self.group(ns, match, keep) ?? "") "
                }
                let template = rewrite.replace ?? ""
                var firstNonEmpty = ""
                for idx in 1..<match.numberOfRanges {
                    if let g = Self.group(ns, match, idx), !g.isEmpty {
                        firstNonEmpty = g
                        break
                    }
                }
                return Self.replaceFirst(in: template, target: "{0}", with: firstNonEmpty)
            }
        }
        for flavour in flavourings {
            text = Self.replaceMatches(in: text, with: flavour.regex) { ns, match in
                var captured = ""
                for idx in flavour.groups {
                    if let g = Self.group(ns, match, idx), !g.isEmpty {
                        captured = g
                        break
                    }
                }
                return "arome_alcool_\(captured)"
            }
        }

        let codes = additives
            .map { raw -> String in
                let step1 = Self.replaceFirst(in: raw, target: "en:", with: "")
                return Self.replaceFirst(in: step1, target: "fr:", with: "")
            }
            .joined(separator: " ")
        let target = "\(text) \(normalize(codes))"
        let targetNS = target as NSString
        let fullRange = NSRange(location: 0, length: targetNS.length)

        var matches: [(start: Int, end: Int, reason: Reason)] = []
        for rule in rules {
            for match in rule.regex.matches(in: target, range: fullRange) {
                var found = targetNS.substring(with: match.range).trimmingCharacters(in: .whitespacesAndNewlines)
                for (mkRegex, template) in Self.markers {
                    let fNS = found as NSString
                    let fRange = NSRange(location: 0, length: fNS.length)
                    if mkRegex.firstMatch(in: found, range: fRange) != nil {
                        found = mkRegex.stringByReplacingMatches(in: found, range: fRange, withTemplate: template)
                        break
                    }
                }
                let reason = Reason(level: rule.level, found: found, rule: rule.id, explanation: rule.explanation)
                matches.append((start: match.range.location, end: match.range.location + match.range.length, reason: reason))
            }
        }

        var furthest: [String: Int] = [:]
        var keep = Set<String>()
        let sorted = matches.sorted { lhs, rhs in
            if lhs.start != rhs.start { return lhs.start < rhs.start }
            return lhs.end > rhs.end
        }
        for item in sorted {
            let level = item.reason.level
            if item.end > (furthest[level] ?? -1) {
                furthest[level] = item.end
                keep.insert("\(level):\(item.reason.found)")
            }
        }

        var reasons: [Reason] = []
        for item in matches {
            let key = "\(item.reason.level):\(item.reason.found)"
            if keep.remove(key) != nil {
                reasons.append(item.reason)
            }
        }
        return reasons
    }

    private static func tidy(_ initialReasons: [Reason]) -> [Reason] {
        var reasons = initialReasons
        let hasHaramGelatin = reasons.contains { reason in
            guard reason.level == "haram" else { return false }
            let foundNS = reason.found as NSString
            return gelatinWord.firstMatch(in: reason.found, range: NSRange(location: 0, length: foundNS.length)) != nil
        }
        if hasHaramGelatin {
            reasons.removeAll { $0.level == "doubtful" && $0.rule == "gelatin" }
        }
        let hasPorkCollagenCasing = reasons.contains {
            $0.level == "haram"
                && $0.rule == "pork-collagen-casing"
                && $0.found.contains("collagen")
                && $0.found.contains("casing")
        }
        if hasPorkCollagenCasing {
            reasons.removeAll { $0.level == "doubtful" && $0.rule == "collagen" }
        }
        return reasons
    }

    private func namedCodes(_ ingredients: String) -> Set<String> {
        let text = normalize(ingredients)
        let ns = text as NSString
        let fullRange = NSRange(location: 0, length: ns.length)
        var named = Set<String>()
        for match in Self.namedCodePattern.matches(in: text, range: fullRange) {
            if let code = Self.group(ns, match, 1) {
                named.insert("e\(code)")
            }
        }
        if Self.namedE471Pattern.firstMatch(in: text, range: fullRange) != nil {
            named.insert("e471")
        }
        return named
    }

    private static func tagCode(_ tag: String) -> String {
        let afterColon = tag.firstIndex(of: ":").map { String(tag[tag.index(after: $0)...]) } ?? tag
        return afterColon.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    }

    private static func unmix(_ word: String) -> String {
        let chars = Array(word)
        var latCount = 0
        for ch in chars where ch >= "a" && ch <= "z" {
            latCount += 1
        }
        if latCount == 0 || latCount == chars.count {
            return word
        }
        let from = (2 * latCount >= chars.count) ? cyrLookalikes : latLookalikes
        let to = (2 * latCount >= chars.count) ? latLookalikes : cyrLookalikes
        var out = ""
        out.reserveCapacity(chars.count)
        for ch in chars {
            if let idx = from.firstIndex(of: ch) {
                out.append(to[idx])
            } else {
                out.append(ch)
            }
        }
        return out
    }

    private static func group(_ ns: NSString, _ match: NSTextCheckingResult, _ index: Int) -> String? {
        guard index < match.numberOfRanges else { return nil }
        let range = match.range(at: index)
        guard range.location != NSNotFound else { return nil }
        return ns.substring(with: range)
    }

    private static func replaceFirst(in string: String, target: String, with replacement: String) -> String {
        guard let range = string.range(of: target) else { return string }
        var copy = string
        copy.replaceSubrange(range, with: replacement)
        return copy
    }

    private static func replaceMatches(
        in string: String,
        with regex: NSRegularExpression,
        transform: (NSString, NSTextCheckingResult) -> String
    ) -> String {
        let ns = string as NSString
        let fullRange = NSRange(location: 0, length: ns.length)
        let matches = regex.matches(in: string, range: fullRange)
        if matches.isEmpty { return string }

        var result = ""
        var cursor = 0
        for match in matches {
            let range = match.range
            if range.location < cursor { continue }
            if range.location > cursor {
                result.append(ns.substring(with: NSRange(location: cursor, length: range.location - cursor)))
            }
            result.append(transform(ns, match))
            cursor = range.location + range.length
        }
        if cursor < ns.length {
            result.append(ns.substring(with: NSRange(location: cursor, length: ns.length - cursor)))
        }
        return result
    }
}

/// Default entry point backed by the bundled `rules.json` resource.
public enum OpenHalal {
    public static let verdicts: [String] = Verdict.allCases.map(\.rawValue)

    public static let shared: OpenHalalChecker = {
        guard let url = Bundle.module.url(forResource: "rules", withExtension: "json") else {
            preconditionFailure(OpenHalalError.bundledRulesNotFound.localizedDescription)
        }
        do {
            return try OpenHalalChecker(rulesURL: url)
        } catch {
            preconditionFailure("Failed to load bundled OpenHalal rules.json: \(error)")
        }
    }()

    public static func normalize(_ text: String) -> String {
        shared.normalize(text)
    }

    public static func check(
        _ ingredients: String = "",
        labels: [String] = [],
        additives: [String] = [],
        tags: [String] = []
    ) -> CheckResult {
        shared.check(ingredients, labels: labels, additives: additives, tags: tags)
    }
}
