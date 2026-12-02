import Foundation

/// Display policy for informal community tier terms ("LTN / LTB", "Chadlite / Stacylite", ...).
///
/// * The neutral label is always the primary label; a community term is only ever shown next to it, smaller,
///   and marked "community term" (UI).
/// * Community terms can be switched off in Settings ("Show community tier terms", default on).
/// * Terms the terminology registry (`registry/terminology.yaml`) marks `offensive: true`, `do_not_use` or
///   `internal_only` are NEVER shown, regardless of the setting — also not if they appear inside a label.
///   The list is read from the exported `registry/json/terminology.json` when available; an embedded copy of
///   the tier-relevant entries is always applied as well.
public struct CommunityTermPolicy: Equatable, Sendable {
    public var showCommunityTerms: Bool
    /// Normalized (lower-case, folded) blocked phrases.
    public private(set) var blockedPhrases: Set<String>
    /// The "-cel" suffix entry: any word ending in "cel" (except ordinary words) is blocked.
    public private(set) var blocksCelSuffix: Bool

    public static let communityTermCaption = "community term"
    public static let hiddenTermPlaceholder = "(term not shown)"

    /// Tier-relevant do-not-use / internal-only / offensive terms (registry/terminology.yaml, Dec 2026) plus their
    /// direct counterparts used in the same tier tables (True Eve / Evelite, Sub 3).
    public static let embeddedBlockedPhrases: [String] = [
        "subhuman", "sub5", "sub 5", "sub3", "sub 3", "truecel", "incel", "adamlite", "true adam", "evelite", "true eve",
        "psl god", "brad", "tanner", "melvin", "gertrude", "foid", "femoid", "mog", "mogging", "mogger", "smv",
        "blackpill", "redpill", "bluepill", "it's over", "it never began", "cope", "looksmatch", "horseface",
        "ethnic tax", "pheno", "descension",
    ]
    private static let ordinaryCelWords: Set<String> = ["cancel", "parcel", "excel", "marcel", "carcel", "voxcel"]

    public init(showCommunityTerms: Bool = true, terminology: JSONValue? = nil) {
        self.showCommunityTerms = showCommunityTerms
        var phrases = Set(Self.embeddedBlockedPhrases.map(Self.normalize))
        var cel = true
        if let terminology {
            let extracted = Self.blockedPhrases(fromTerminology: terminology)
            phrases.formUnion(extracted.phrases)
            cel = cel || extracted.celSuffix
        }
        blockedPhrases = phrases
        blocksCelSuffix = cel
    }

    /// Loads `<registry>/json/terminology.json` (or `<registry>/terminology.json`).
    public static func loadTerminology(registryDirectory dir: URL) -> JSONValue? {
        for url in [dir.appendingPathComponent("json/terminology.json"), dir.appendingPathComponent("terminology.json")] {
            if let d = try? Data(contentsOf: url), let v = try? ContractDecoder.decode(JSONValue.self, from: d) { return v }
        }
        return nil
    }

    /// Phrases of every entry with `offensive: true` or `app_usage` ∈ {do_not_use, internal_only}. A term such as
    /// `"Adamlite / True Adam"` or `subhuman (tier label)` yields its variants without the qualifier.
    public static func blockedPhrases(fromTerminology t: JSONValue) -> (phrases: Set<String>, celSuffix: Bool) {
        let list = t["terms"]?.arrayValue ?? t.arrayValue ?? []
        var out = Set<String>()
        var cel = false
        for e in list {
            guard let term = e["term"]?.stringValue else { continue }
            let usage = e["app_usage"]?.stringValue ?? "display"
            let offensive = e["offensive"]?.boolValue ?? false
            guard offensive || usage == "do_not_use" || usage == "internal_only" else { continue }
            for v in variants(of: term) {
                if v == "-cel" { cel = true; continue }
                out.insert(v)
            }
        }
        return (out, cel)
    }

    static func variants(of term: String) -> [String] {
        // Pull quoted alternatives out first ("horseface", "ethnic tax"), then drop parenthetical qualifiers.
        var pieces: [String] = []
        var text = term.replacingOccurrences(of: "“", with: "\"").replacingOccurrences(of: "”", with: "\"")
        let quoteParts = text.components(separatedBy: "\"")
        if quoteParts.count >= 3 {
            for (i, p) in quoteParts.enumerated() where i % 2 == 1 { pieces.append(p) }
            text = quoteParts.enumerated().filter { $0.offset % 2 == 0 }.map { $0.element }.joined(separator: " ")
        }
        while let open = text.firstIndex(of: "("), let close = text[open...].firstIndex(of: ")") {
            text.removeSubrange(open...close)
        }
        for sep in [" / ", "/", " vs ", ","] { text = text.replacingOccurrences(of: sep, with: "|") }
        pieces += text.split(separator: "|").map(String.init)
        return pieces.map(normalize).filter { !$0.isEmpty && $0.count >= 2 }
    }

    static func normalize(_ s: String) -> String {
        let folded = s.folding(options: [.caseInsensitive, .diacriticInsensitive, .widthInsensitive], locale: Locale(identifier: "en_US_POSIX"))
            .replacingOccurrences(of: "’", with: "'").replacingOccurrences(of: "‘", with: "'")
            .replacingOccurrences(of: "\"", with: " ")
        return folded.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ").lowercased()
    }

    private static func isWordChar(_ c: Character) -> Bool { c.isLetter || c.isNumber }

    /// True when `text` contains a blocked phrase as a whole word / phrase (case- and accent-insensitive).
    public func containsBlockedTerm(_ text: String) -> Bool {
        let n = Self.normalize(text)
        guard !n.isEmpty else { return false }
        for phrase in blockedPhrases {
            var searchStart = n.startIndex
            while let r = n.range(of: phrase, range: searchStart..<n.endIndex) {
                let beforeOK = r.lowerBound == n.startIndex || !Self.isWordChar(n[n.index(before: r.lowerBound)])
                let afterOK = r.upperBound == n.endIndex || !Self.isWordChar(n[r.upperBound])
                if beforeOK && afterOK { return true }
                searchStart = n.index(after: r.lowerBound)
            }
        }
        if blocksCelSuffix {
            let words = n.split(whereSeparator: { !Self.isWordChar($0) }).map(String.init)
            if words.contains(where: { $0.count >= 4 && $0.hasSuffix("cel") && !Self.ordinaryCelWords.contains($0) }) { return true }
        }
        return false
    }

    /// The community term to show next to a neutral label, or nil (setting off, empty, or blocked).
    public func displayableCommunityTerm(_ term: String?) -> String? {
        guard showCommunityTerms, let t = term?.trimmingCharacters(in: .whitespacesAndNewlines), !t.isEmpty else { return nil }
        return containsBlockedTerm(t) ? nil : t
    }

    /// A primary (neutral) label: shown as is unless it carries a blocked term (defensive; neutral labels never should).
    public func sanitizedLabel(_ label: String) -> String {
        containsBlockedTerm(label) ? Self.hiddenTermPlaceholder : label
    }
}

public extension FrameworkResult {
    /// Neutral label for a tier id (never includes the community term).
    func neutralLabel(forTier t: String, policy: CommunityTermPolicy = CommunityTermPolicy()) -> String {
        policy.sanitizedLabel(label(forTier: t))
    }

    /// Community term for a tier id when it may be shown (secondary label, marked "community term").
    func communityTerm(forTier t: String, policy: CommunityTermPolicy) -> String? {
        policy.displayableCommunityTerm(tierLabels[t]?.community)
    }

    /// Community term for the most likely tier, when it may be shown.
    func displayedCommunityLabel(policy: CommunityTermPolicy) -> String? {
        if let id = mostLikelyTier ?? tierID, let c = communityTerm(forTier: id, policy: policy) { return c }
        return policy.displayableCommunityTerm(communityLabel)
    }

    /// Tier summary sentence with every label sanitized (neutral labels only).
    func displayedTierSummary(policy: CommunityTermPolicy) -> String? {
        tierSummary.map { policy.sanitizedLabel($0) }
    }
}
