package org.openhalal

import java.text.Normalizer
import java.util.Locale
import java.util.regex.Matcher
import java.util.regex.Pattern

/**
 * Port of js/engine.js: normalize → exceptions → rewrites → flavourings → rules → dedupe → verdict.
 */
internal class Engine(private val rules: Rules) {
    private val accents = rules.accents

    fun normalize(text: String): String {
        var pre = StringBuilder()
        for (c in codePoints(decodeEntities(text))) {
            pre.append(accents[c] ?: c)
        }
        val folded = Normalizer.normalize(pre.toString(), Normalizer.Form.NFKC)
            .replace("İ", "i")
            .lowercase(Locale.ROOT)
        val out = StringBuilder()
        for (c in codePoints(folded)) {
            out.append(accents[c] ?: c)
        }
        val underscored = out.toString().replace("_", " ")
        val withE = replaceAll(underscored, ARABIC_E) { "e" }
        return replaceAll(withE, MIXED) { unmix(it.group()) }
    }

    fun check(
        ingredients: String,
        labels: List<String>,
        additives: List<String>,
        tags: List<String>,
    ): Result {
        var additiveList = additives
        var tagList = tags
        val named = namedCodes(ingredients)
        if (named.isNotEmpty()) {
            additiveList = additiveList.filter { tagCode(it) !in named }
            tagList = tagList.filter { tagCode(it) !in named }
        }
        val reasons = search(ingredients, additiveList).toMutableList()
        if (tagList.isNotEmpty()) {
            val joined = tagList.joinToString(", ") { tag ->
                val raw = if (':' in tag) tag.substring(tag.indexOf(':') + 1) else tag
                raw.replace("-", " ")
            }
            for (reason in search(joined, emptyList())) {
                if (reasons.none { it.rule == reason.rule }) reasons += reason
            }
        }
        val certified = labels.any { it.lowercase(Locale.ROOT) in rules.halalLabels }
        val empty = BLANK.matcher(ingredients).replaceAll("").isEmpty() &&
            additiveList.isEmpty() && tagList.isEmpty()
        val haram = reasons.filter { it.level == "haram" }
        val doubtful = reasons.filter { it.level == "doubtful" }
        return when {
            haram.isNotEmpty() -> Result("haram", haram + doubtful, certified)
            certified -> Result("halal_certified", doubtful, true)
            empty -> Result("unknown", emptyList(), false)
            doubtful.isNotEmpty() -> Result("doubtful", doubtful, false)
            else -> Result("no_forbidden", emptyList(), false)
        }
    }

    private fun search(ingredients: String, additives: List<String>): List<Reason> {
        val text = normalize(ingredients)
        val joined = INVISIBLE.matcher(LINE_HYPHEN.matcher(text).replaceAll("")).replaceAll("")
        if (joined == text) return tidy(scan(text, additives))
        val reasons = scan(joined, additives).toMutableList()
        for (reason in scan(INVISIBLE.matcher(text).replaceAll("|"), additives)) {
            if (reasons.none { it.level == reason.level && it.found == reason.found }) {
                reasons += reason
            }
        }
        return tidy(reasons)
    }

    private fun scan(input: String, additives: List<String>): List<Reason> {
        var text = input
        for (exception in rules.exceptions) {
            text = exception.matcher(text).replaceAll(" ")
        }
        for (rewrite in rules.rewrites) {
            text = replaceAll(text, rewrite.pattern) { match ->
                if (rewrite.keep != null) {
                    " " + (match.group(rewrite.keep) ?: "") + " "
                } else {
                    val captured = firstGroup(match)
                    (rewrite.replace ?: "").replace("{0}", captured)
                }
            }
        }
        for (flavour in rules.flavourings) {
            text = replaceAll(text, flavour.pattern) { match ->
                val word = flavour.groups.map { match.group(it) }.firstOrNull { !it.isNullOrEmpty() } ?: ""
                "arome_alcool_$word"
            }
        }
        val codes = additives.joinToString(" ") { it.replaceFirst("en:", "").replaceFirst("fr:", "") }
        val target = "$text ${normalize(codes)}"

        data class Hit(val start: Int, val end: Int, val reason: Reason)

        val matches = mutableListOf<Hit>()
        for (rule in rules.rules) {
            val matcher = rule.pattern.matcher(target)
            while (matcher.find()) {
                var found = jsTrim(matcher.group())
                for ((marker, shown) in MARKERS) {
                    found = marker.matcher(found).replaceAll(shown)
                }
                matches += Hit(
                    matcher.start(),
                    matcher.end(),
                    Reason(rule.level, found, rule.id, rule.explanation),
                )
            }
        }

        val furthest = mutableMapOf<String, Int>()
        val keep = mutableSetOf<String>()
        for (hit in matches.sortedWith(compareBy<Hit> { it.start }.thenByDescending { it.end })) {
            if (hit.end > (furthest[hit.reason.level] ?: -1)) {
                furthest[hit.reason.level] = hit.end
                keep += hit.reason.level + ":" + hit.reason.found
            }
        }

        val reasons = mutableListOf<Reason>()
        for (hit in matches) {
            val key = hit.reason.level + ":" + hit.reason.found
            if (keep.remove(key)) reasons += hit.reason
        }
        return reasons
    }

    private fun tidy(reasons: List<Reason>): List<Reason> {
        var out = reasons
        if (out.any { it.level == "haram" && GELATIN_WORD.matcher(it.found).find() }) {
            out = out.filterNot { it.level == "doubtful" && it.rule == "gelatin" }
        }
        if (out.any {
                it.level == "haram" && it.rule == "pork-collagen-casing" &&
                    "collagen" in it.found && "casing" in it.found
            }
        ) {
            out = out.filterNot { it.level == "doubtful" && it.rule == "collagen" }
        }
        return out
    }

    private fun namedCodes(ingredients: String): Set<String> {
        val text = normalize(ingredients)
        val named = mutableSetOf<String>()
        val matcher = NAMED_CODE.matcher(text)
        while (matcher.find()) named += "e" + matcher.group(1)
        if (NAMED_E471.matcher(text).find()) named += "e471"
        return named
    }

    private fun tagCode(tag: String): String {
        val colon = tag.indexOf(':')
        return jsTrim(tag.substring(colon + 1)).lowercase(Locale.ROOT)
    }

    private fun decodeEntities(text: String): String = replaceAll(text, ENTITY) { match ->
        val name = match.group(3)
        if (name != null) {
            NAMED[name.lowercase(Locale.ROOT)]?.let { return@replaceAll it }
            val accent = NAMED_ACCENT.matcher(name)
            if (accent.matches()) accent.group(1) else match.group()
        } else {
            val cp = match.group(1)?.toInt(10) ?: match.group(2)!!.toInt(16)
            if (cp in 1..0x10ffff && cp !in 0xd800..0xdfff) String(Character.toChars(cp)) else match.group()
        }
    }

    private fun unmix(word: String): String {
        var lat = 0
        for (c in word) if (c in 'a'..'z') lat++
        if (lat == 0 || lat == word.length) return word
        val from: String
        val to: String
        if (2 * lat >= word.length) {
            from = CYR
            to = LAT
        } else {
            from = LAT
            to = CYR
        }
        val out = StringBuilder(word.length)
        for (c in word) {
            val i = from.indexOf(c)
            out.append(if (i < 0) c else to[i])
        }
        return out.toString()
    }

    companion object {
        val VERDICTS = listOf("halal_certified", "no_forbidden", "doubtful", "haram", "unknown")

        private val GELATIN_WORD = Pattern.compile("gelatin|j[ae]latii?n|جيلاتين|젤라틴|جیلاتین|জেলাটিন|जिलेट[िी]न")

        // Empty lists are those made only of JS/Python whitespace plus the invisible characters below.
        // Java \s is ASCII-only, so the JavaScript \s set is written out in full.
        private val BLANK = Pattern.compile(
            "[\\t\\n\\u000b\\f\\r \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff" +
                "\\u001c-\\u001f\\u0085\\u00ad\\u180e\\u200b-\\u200f\\u202a-\\u202e\\u2060-\\u2064\\u2066-\\u2069]",
        )

        private val INVISIBLE = Pattern.compile("[\\u00ad\\u180e\\u200b-\\u200f\\u202a-\\u202e\\u2060-\\u2064\\u2066-\\u2069\\ufeff]")
        private val LINE_HYPHEN = Pattern.compile(
            "(?<=[a-z\\u00df-\\u024f\\u0370-\\u03ff\\u0400-\\u04ff])[-\\u00ad][ \\t]*(?:\\r?\\n[ \\t]*)+(?=[a-z\\u00df-\\u024f\\u0370-\\u03ff\\u0400-\\u04ff])",
        )
        private val ARABIC_E = Pattern.compile(
            "(?<![0-9a-zªµºÀ-ÖØ-öø-ɏͰ-ϿЀ-ԯ" +
                "ؠ-ؿف-ي٠-٩ٮ-ۓەۮ-ۿݐ-ݿࡰ-ࣿ\\u00ad\\u200b-\\u200f])" +
                "[إأا][يىی][ .\\-–]{0,2}(?=[0-9])" +
                "(?![0-9]+(?:[.,][0-9]+)?[ \\t]*(?:%|(?:كيلو|سعر|کیلو|کالری|میلی|لیتر|درصد|عدد)|(?:غ|غم|غرام|جم|جرام|مغ|ملغ|مل|ملل|كغ|كجم|لتر|ل|گرم|گ)" +
                "(?![ء-يٮ-ۓەۺ-ۿݐ-ݿ])|(?:g|mg|ml|kg|kcal|cal|l)(?![a-z])))",
        )
        private val MIXED = Pattern.compile("[a-zа-яёіјѕ]+")
        private const val CYR = "аеорсухіјѕ"
        private const val LAT = "aeopcyxijs"
        private val ENTITY = Pattern.compile("&(?:#(\\d{1,7})|#[xX]([0-9a-fA-F]{1,6})|([a-zA-Z]+));")
        private val NAMED = mapOf(
            "shy" to "\u00ad", "nbsp" to " ", "amp" to "&", "quot" to "\"", "apos" to "'",
            "lt" to "<", "gt" to ">", "szlig" to "ss", "aelig" to "ae", "oelig" to "oe",
        )
        private val NAMED_ACCENT = Pattern.compile(
            "^([a-zA-Z])(?:grave|acute|circ|uml|tilde|cedil|ring|slash|caron|breve|ogon|macr|dot|dblac)$",
        )
        private val MARKERS = listOf(
            Pattern.compile("^arome_(?:alcool|viande)_(\\w+)$") to "$1 flavouring",
            Pattern.compile("^levure_biere$") to "brewer's yeast",
            Pattern.compile("^(root|birch|ginger)_beer$") to "$1 beer",
            Pattern.compile("^(malz|ingwer|gember)_bier$") to "$1bier",
        )
        private val NAMED_CODE = Pattern.compile(
            "(?<![a-z0-9])(?:e|ins(?: no\\.?)?)[ .\\-–]{0,2}(472[a-f]|47[1-8]|48[1-3]|49[1-5]|57[02])(?![0-9a-z])",
        )
        private val NAMED_E471 = Pattern.compile(
            "(?<![a-z0-9_])mono[- ]*(?:(?:et|and|und|en|y|e|ve|ja|og|och|a|es|i|or|&)[- ]*)?di-?gl[iy][cs]eri[dt]",
        )

        private fun firstGroup(match: Matcher): String {
            for (g in 1..match.groupCount()) {
                val value = match.group(g)
                if (!value.isNullOrEmpty()) return value
            }
            return ""
        }

        private fun replaceAll(text: String, pattern: Pattern, replacer: (Matcher) -> String): String {
            val matcher = pattern.matcher(text)
            val out = StringBuffer()
            while (matcher.find()) {
                matcher.appendReplacement(out, Matcher.quoteReplacement(replacer(matcher)))
            }
            matcher.appendTail(out)
            return out.toString()
        }

        private fun codePoints(text: String): Sequence<String> = sequence {
            var i = 0
            while (i < text.length) {
                val cp = text.codePointAt(i)
                yield(String(Character.toChars(cp)))
                i += Character.charCount(cp)
            }
        }

        /** JavaScript String.prototype.trim: WhiteSpace + LineTerminator, including NBSP and BOM. */
        internal fun jsTrim(text: String): String {
            var start = 0
            var end = text.length
            while (start < end && isJsTrimChar(text[start])) start++
            while (end > start && isJsTrimChar(text[end - 1])) end--
            return text.substring(start, end)
        }

        private fun isJsTrimChar(c: Char): Boolean {
            if (c == '\u00a0' || c == '\ufeff' || c == '\u2028' || c == '\u2029') return true
            return c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\u000b' || c == '\u000c' ||
                Character.getType(c) == Character.SPACE_SEPARATOR.toInt()
        }
    }
}
