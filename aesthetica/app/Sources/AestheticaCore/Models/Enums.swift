import Foundation

// Open enums for the result contract (docs/ARCHITECTURE.md §4). Unknown values are preserved.

public struct AnalysisStatus: OpenEnum {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let complete = AnalysisStatus(rawValue: "complete")
    public static let partial = AnalysisStatus(rawValue: "partial")
    public static let qualitativeOnly = AnalysisStatus(rawValue: "qualitative_only")
    public static let insufficient = AnalysisStatus(rawValue: "insufficient")
    public static let failed = AnalysisStatus(rawValue: "failed")

    /// Whether quantitative content (scores, measurements) can be shown at all.
    public var allowsQuantitativeContent: Bool { self == .complete || self == .partial }
    public var isProblem: Bool { self == .insufficient || self == .failed }
}

public struct MeasurementStatus: OpenEnum {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let measured = MeasurementStatus(rawValue: "measured")
    public static let corrected = MeasurementStatus(rawValue: "corrected")
    public static let estimated = MeasurementStatus(rawValue: "estimated")
    public static let notMeasurable = MeasurementStatus(rawValue: "not_measurable")
    public var hasValue: Bool { self != .notMeasurable }
}

public struct Reliability: OpenEnum, Comparable {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let high = Reliability(rawValue: "high")
    public static let moderate = Reliability(rawValue: "moderate")
    public static let low = Reliability(rawValue: "low")
    public static let unavailable = Reliability(rawValue: "unavailable")
    public static let unusable = Reliability(rawValue: "unusable")

    /// 3 = high … 0 = unavailable/unusable; unknown values rank as -1.
    public var rank: Int {
        switch self {
        case .high: return 3
        case .moderate: return 2
        case .low: return 1
        case .unavailable, .unusable: return 0
        default: return -1
        }
    }
    public static func < (a: Reliability, b: Reliability) -> Bool { a.rank < b.rank }

    /// Maps a 0…1 score to a label using the same bands the UI legend shows.
    public static func fromScore(_ s: Double) -> Reliability {
        switch s {
        case 0.75...: return .high
        case 0.5..<0.75: return .moderate
        case 0.2..<0.5: return .low
        default: return .unusable
        }
    }
}

public struct MeasurementRole: OpenEnum {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let scored = MeasurementRole(rawValue: "scored")
    public static let descriptive = MeasurementRole(rawValue: "descriptive")
    public static let community = MeasurementRole(rawValue: "community")
}

public struct ImprovementCategory: OpenEnum, CaseIterable {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let anatomy = ImprovementCategory(rawValue: "anatomy")
    public static let grooming = ImprovementCategory(rawValue: "grooming")
    public static let expression = ImprovementCategory(rawValue: "expression")
    public static let styling = ImprovementCategory(rawValue: "styling")
    public static let photography = ImprovementCategory(rawValue: "photography")
    public static var allCases: [ImprovementCategory] { [.anatomy, .grooming, .expression, .styling, .photography] }
}

public struct Severity: OpenEnum, Comparable {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let info = Severity(rawValue: "info")
    public static let minor = Severity(rawValue: "minor")
    public static let moderate = Severity(rawValue: "moderate")
    public static let major = Severity(rawValue: "major")
    public static let critical = Severity(rawValue: "critical")
    public var rank: Int {
        switch self {
        case .info: return 0
        case .minor: return 1
        case .moderate: return 2
        case .major: return 3
        case .critical: return 4
        default: return 1
        }
    }
    public static func < (a: Severity, b: Severity) -> Bool { a.rank < b.rank }
}

public struct DetectionKind: OpenEnum {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let measured = DetectionKind(rawValue: "measured")
    public static let reliableDetection = DetectionKind(rawValue: "reliable_detection")
    /// Indicator only — the UI must phrase these as "possible", never as fact.
    public static let suspected = DetectionKind(rawValue: "suspected")
}

public struct PriorityTier: OpenEnum, Comparable {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let high = PriorityTier(rawValue: "high")
    public static let optional = PriorityTier(rawValue: "optional")
    public static let lowConfidence = PriorityTier(rawValue: "low_confidence")
    public var rank: Int {
        switch self {
        case .high: return 0
        case .optional: return 1
        case .lowConfidence: return 2
        default: return 3
        }
    }
    public static func < (a: PriorityTier, b: PriorityTier) -> Bool { a.rank < b.rank }
}

public struct ViewClass: OpenEnum {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let frontal = ViewClass(rawValue: "frontal")
    public static let nearFrontal = ViewClass(rawValue: "near_frontal")
    public static let oblique = ViewClass(rawValue: "oblique")
    public static let profile = ViewClass(rawValue: "profile")
}

public struct GuidanceKind: OpenEnum {
    public let rawValue: String
    public init(rawValue: String) { self.rawValue = rawValue }
    public static let measuredAdjustment = GuidanceKind(rawValue: "measured_adjustment")
    public static let targetSetup = GuidanceKind(rawValue: "target_setup")
}

/// User-selected presentation for reference norms. Chosen by the user; the app never infers it.
public enum SexPresentation: String, Codable, CaseIterable, Sendable, Identifiable {
    case unspecified
    case female
    case male
    public var id: String { rawValue }
    public var label: String {
        switch self {
        case .unspecified: return "Unspecified"
        case .female: return "Female"
        case .male: return "Male"
        }
    }
    public init(from decoder: Decoder) throws {
        let s = (try? decoder.singleValueContainer().decode(String.self)) ?? ""
        self = SexPresentation(rawValue: OpenEnumNormalizer.normalize(s)) ?? .unspecified
    }
}

/// Evidence class 1–5 (§4): 1 directly measurable · 2 statistically supported association ·
/// 3 subjective/variable preference · 4 community-specific convention · 5 speculative/unsupported.
public struct EvidenceClass: Hashable, Sendable, Codable, Comparable {
    public let level: Int?          // 1...5 when recognised
    public let raw: String

    public init(level: Int) { self.level = (1...5).contains(level) ? level : nil; self.raw = String(level) }

    public init(raw: String) {
        self.raw = raw
        // Accept "2", "class 2", "C2", "E2", "evidence_class_2", "2: statistically supported"
        let digits = raw.compactMap { $0.wholeNumberValue }
        if let d = digits.first, (1...5).contains(d) { level = d } else { level = nil }
    }

    public init?(json: JSONValue?) {
        guard let json else { return nil }
        if let o = json.objectValue {
            guard let inner = o["class"] ?? o["evidence_class"] ?? o["level"] else { return nil }
            self.init(json: inner)
            return
        }
        if let i = json.intValue, (1...5).contains(i) { self.init(level: i); return }
        if let s = json.stringValue, !s.isEmpty { self.init(raw: s); return }
        return nil
    }

    public init(from decoder: Decoder) throws {
        let v = try JSONValue(from: decoder)
        guard let e = EvidenceClass(json: v) else {
            throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "Not an evidence class"))
        }
        self = e
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        if let level { try c.encode(level) } else { try c.encode(raw) }
    }

    public var shortLabel: String { level.map { "E\($0)" } ?? raw }

    public var title: String {
        switch level {
        case 1: return "Directly measurable"
        case 2: return "Statistically supported association"
        case 3: return "Subjective / variable preference"
        case 4: return "Community convention"
        case 5: return "Speculative / unsupported"
        default: return "Unclassified evidence (\(raw))"
        }
    }

    public static func < (a: EvidenceClass, b: EvidenceClass) -> Bool { (a.level ?? 9) < (b.level ?? 9) }
}

/// Ordinal level parsed from free-form cost / effort / maintenance / risk descriptors
/// ("low", "medium", "$$", "high", "none", 2, ...). `nil` when it cannot be determined.
public enum OrdinalLevel: Int, Comparable, Sendable, CaseIterable, Codable {
    case negligible = 0, low = 1, medium = 2, high = 3

    public static func < (a: OrdinalLevel, b: OrdinalLevel) -> Bool { a.rawValue < b.rawValue }

    public static func parse(_ value: JSONValue?) -> OrdinalLevel? {
        guard let value else { return nil }
        if let o = value.objectValue {
            return parse(o["level"] ?? o["tier"] ?? o["value"] ?? o["band"])
        }
        if case .string(let s) = value { return parse(string: s) }
        if let d = value.doubleValue {
            switch d {
            case ..<0.5: return .negligible
            case ..<1.5: return .low
            case ..<2.5: return .medium
            default: return .high
            }
        }
        return nil
    }

    public static func parse(string raw: String) -> OrdinalLevel? {
        let s = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if s.isEmpty { return nil }
        let dollars = s.filter { $0 == "$" }.count
        if dollars > 0 && s.allSatisfy({ $0 == "$" || $0 == " " }) { return OrdinalLevel(rawValue: min(dollars, 3)) }
        let table: [(String, OrdinalLevel)] = [
            ("none", .negligible), ("free", .negligible), ("zero", .negligible), ("negligible", .negligible),
            ("very low", .low), ("minimal", .low), ("low", .low), ("cheap", .low), ("easy", .low),
            ("moderate", .medium), ("medium", .medium), ("mid", .medium),
            ("very high", .high), ("high", .high), ("expensive", .high), ("hard", .high), ("significant", .high),
        ]
        for (k, v) in table where s == k || s.hasPrefix(k + " ") || s.hasPrefix(k + "-") || s.hasPrefix(k + ",") || s.hasPrefix(k + "_") {
            return v
        }
        if let d = Double(s) { return parse(.double(d)) }
        return nil
    }

    public var label: String {
        switch self {
        case .negligible: return "None"
        case .low: return "Low"
        case .medium: return "Medium"
        case .high: return "High"
        }
    }
}
