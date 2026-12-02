import Foundation

// Presentation logic for the report, kept UI-framework-free so it is unit-tested on Linux.

// MARK: - Recommendations

public struct RecommendationFilter: Equatable, Sendable {
    public var budget: PreferenceLevel = .any
    public var maintenance: PreferenceLevel = .any
    public var categories: Set<String> = []          // empty = all
    public var tiers: Set<PriorityTier> = []          // empty = all
    /// Keep items whose cost/maintenance cannot be determined (shown with an "unknown" badge).
    public var includeUnknownLevels = true

    public init() {}

    public func accepts(_ r: Recommendation) -> Bool {
        if !categories.isEmpty {
            guard let c = r.category?.rawValue ?? r.domain, categories.contains(c) else { return false }
        }
        if !tiers.isEmpty, !tiers.contains(r.priorityTier) { return false }
        if let ceiling = budget.ceiling {
            if let level = r.costLevel { if level > ceiling { return false } } else if !includeUnknownLevels { return false }
        }
        if let ceiling = maintenance.ceiling {
            if let level = r.maintenanceLevel { if level > ceiling { return false } } else if !includeUnknownLevels { return false }
        }
        return true
    }

    /// Filtered recommendations grouped by priority tier (high → optional → low confidence → other).
    public func grouped(_ items: [Recommendation]) -> [(tier: PriorityTier, items: [Recommendation])] {
        let kept = items.filter(accepts)
        var groups: [PriorityTier: [Recommendation]] = [:]
        for r in kept { groups[r.priorityTier, default: []].append(r) }
        return groups.keys.sorted().map { (tier: $0, items: groups[$0]!) }
    }

    public static func tierTitle(_ t: PriorityTier) -> String {
        switch t {
        case .high: return "Highest value"
        case .optional: return "Optional"
        case .lowConfidence: return "Low confidence — consider with caution"
        default: return t.label
        }
    }
}

// MARK: - Measurements table

public struct MeasurementQuery: Equatable, Sendable {
    public enum SortKey: String, CaseIterable, Sendable {
        case name, region, value, reliability, uncertainty, status
    }
    public var search: String = ""
    public var region: String? = nil
    public var roles: Set<MeasurementRole> = []
    public var includeNotMeasurable = true
    public var minimumReliability: Reliability? = nil
    public var onlyManualOverrides = false
    public var sortKey: SortKey = .region
    public var ascending = true

    public init() {}

    public func apply(_ items: [FaceMeasurement]) -> [FaceMeasurement] {
        let q = search.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let filtered = items.filter { m in
            if !q.isEmpty {
                let hay = (m.name + " " + m.id + " " + m.region + " " + (m.definition ?? "")).lowercased()
                if !hay.contains(q) { return false }
            }
            if let region, m.region != region { return false }
            if !roles.isEmpty, !roles.contains(m.role) { return false }
            if !includeNotMeasurable, !m.isMeasurable { return false }
            if let minR = minimumReliability, m.reliability.rank < minR.rank { return false }
            if onlyManualOverrides, !m.manualOverride { return false }
            return true
        }
        return filtered.sorted { a, b in
            let r = compare(a, b)
            return ascending ? r : compare(b, a)
        }
    }

    private func compare(_ a: FaceMeasurement, _ b: FaceMeasurement) -> Bool {
        switch sortKey {
        case .name: return a.name.localizedCaseInsensitiveCompare(b.name) == .orderedAscending
        case .region: return (a.region, a.name) < (b.region, b.name)
        case .value: return (a.value ?? -.infinity) < (b.value ?? -.infinity)
        case .reliability: return (a.reliability.rank, a.name) < (b.reliability.rank, b.name)
        case .uncertainty: return (a.relativeUncertainty ?? .infinity) < (b.relativeUncertainty ?? .infinity)
        case .status: return (a.status.rawValue, a.name) < (b.status.rawValue, b.name)
        }
    }
}

// MARK: - Quality issues ↔ guidance

public enum ReportLinks {
    /// Retake instructions that address a given quality issue.
    public static func guidance(for issue: QualityIssue, in result: AnalysisResult) -> [GuidanceItem] {
        result.guidance.filter { $0.issueIDs.contains(issue.id) || $0.issueIDs.contains(issue.type) }
            .sorted { $0.priority < $1.priority }
    }

    /// Measurements (by id) affected by an issue; tags that are not ids are matched by region.
    public static func affectedMeasurements(for issue: QualityIssue, in result: AnalysisResult) -> [FaceMeasurement] {
        let ids = Set(issue.affectedMeasurements)
        let regions = Set(issue.affectedRegions)
        return result.measurements.filter { ids.contains($0.id) || $0.tags.contains(where: ids.contains) || regions.contains($0.region) }
    }

    public static func sortedGuidance(_ items: [GuidanceItem]) -> [GuidanceItem] {
        items.sorted { ($0.priority, $0.title) < ($1.priority, $1.title) }
    }

    /// FaceMeasurement names for a list of ids (falls back to the id).
    public static func names(for ids: [String], in result: AnalysisResult) -> [String] {
        ids.map { id in result.measurement(id)?.name ?? id }
    }
}

// MARK: - Library comparison

public struct MeasurementDelta: Identifiable, Equatable, Sendable {
    public var id: String
    public var name: String
    public var unit: String?
    public var a: Double?
    public var b: Double?
    public var sdA: Double?
    public var sdB: Double?
    public var difference: Double? { (a != nil && b != nil) ? b! - a! : nil }
    /// |Δ| / combined SD. Below ~2 the difference is within measurement uncertainty.
    public var zScore: Double? {
        guard let d = difference else { return nil }
        let s = ((sdA ?? 0) * (sdA ?? 0) + (sdB ?? 0) * (sdB ?? 0)).squareRoot()
        guard s > 0 else { return nil }
        return abs(d) / s
    }
    public var exceedsUncertainty: Bool? { zScore.map { $0 > 1.96 } }
}

public struct ResultComparison: Sendable {
    public var deltas: [MeasurementDelta]
    /// Reasons the two analyses are not photographically comparable.
    public var photographicCaveats: [String]

    public static let generalCaveat = "Differences between analyses may be photographic rather than real: camera distance, lens, head pose, expression, lighting and image processing all change measured values. Only differences larger than the combined measurement uncertainty are highlighted, and even those can be caused by capture conditions."

    public init(a: AnalysisResult, b: AnalysisResult) {
        var deltas: [MeasurementDelta] = []
        let bByID = Dictionary(b.measurements.map { ($0.id, $0) }, uniquingKeysWith: { x, _ in x })
        for ma in a.measurements {
            guard let mb = bByID[ma.id] else { continue }
            deltas.append(MeasurementDelta(id: ma.id, name: ma.name, unit: ma.unit ?? mb.unit,
                                           a: ma.isMeasurable ? ma.value : nil, b: mb.isMeasurable ? mb.value : nil,
                                           sdA: ma.sd, sdB: mb.sd))
        }
        self.deltas = deltas.sorted { ($0.zScore ?? -1) > ($1.zScore ?? -1) }
        self.photographicCaveats = ResultComparison.caveats(a, b)
    }

    static func primaryInput(_ r: AnalysisResult) -> InputSummary? {
        r.inputs.first { $0.selected == true } ?? r.inputs.first { $0.faceDetected == true } ?? r.inputs.first
    }

    static func caveats(_ a: AnalysisResult, _ b: AnalysisResult) -> [String] {
        var out: [String] = []
        guard let ia = primaryInput(a), let ib = primaryInput(b) else { return out }
        if let ya = ia.pose?.yaw, let yb = ib.pose?.yaw, abs(ya - yb) > 5 {
            out.append(String(format: "Head yaw differs by %.0f°.", abs(ya - yb)))
        }
        if let pa = ia.pose?.pitch, let pb = ib.pose?.pitch, abs(pa - pb) > 5 {
            out.append(String(format: "Head pitch differs by %.0f°.", abs(pa - pb)))
        }
        if let da = ia.camera?.distance?.estimate, let db = ib.camera?.distance?.estimate, da > 0, db > 0,
           max(da, db) / min(da, db) > 1.25 {
            out.append(String(format: "Estimated camera distance differs (%.2f m vs %.2f m).", da, db))
        }
        if let fa = ia.camera?.f35, let fb = ib.camera?.f35, fa > 0, fb > 0, max(fa, fb) / min(fa, fb) > 1.2 {
            out.append(String(format: "Focal length differs (%.0f mm vs %.0f mm, 35 mm equivalent).", fa, fb))
        }
        if let ea = ia.expression?.state, let eb = ib.expression?.state, ea != eb {
            out.append("Expression differs (\(ea) vs \(eb)).")
        }
        if let qa = ia.quality?.overallLabel, let qb = ib.quality?.overallLabel, qa != qb {
            out.append("Photo quality differs (\(qa) vs \(qb)).")
        }
        let ma = ia.exif["model"]?.stringValue, mb = ib.exif["model"]?.stringValue
        if let ma, let mb, ma != mb { out.append("Different cameras (\(ma) vs \(mb)).") }
        if a.methodologyVersion != b.methodologyVersion, a.methodologyVersion != nil, b.methodologyVersion != nil {
            out.append("Different methodology versions (\(a.methodologyVersion!) vs \(b.methodologyVersion!)); scores may not be comparable.")
        }
        return out
    }
}

// MARK: - Geometry for overlays

public enum OverlayGeometry {
    /// Angle (degrees) at `vertex` between rays to `a` and `b`.
    public static func angle(a: LandmarkPoint, vertex: LandmarkPoint, b: LandmarkPoint) -> Double? {
        let v1 = (a.x - vertex.x, a.y - vertex.y), v2 = (b.x - vertex.x, b.y - vertex.y)
        let n1 = (v1.0 * v1.0 + v1.1 * v1.1).squareRoot(), n2 = (v2.0 * v2.0 + v2.1 * v2.1).squareRoot()
        guard n1 > 0, n2 > 0 else { return nil }
        let c = max(-1, min(1, (v1.0 * v2.0 + v1.1 * v2.1) / (n1 * n2)))
        return acos(c) * 180 / .pi
    }

    public static func distance(_ a: LandmarkPoint, _ b: LandmarkPoint) -> Double {
        ((a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y)).squareRoot()
    }

    /// Index of the landmark nearest to (x, y) within `radius` (image px), if any.
    public static func nearestLandmark(to x: Double, _ y: Double, in landmarks: [LandmarkPoint], radius: Double,
                                       allowed: Set<Int>? = nil) -> Int? {
        var best: (Int, Double)?
        for (i, p) in landmarks.enumerated() {
            if let allowed, !allowed.contains(i) { continue }
            let d = ((p.x - x) * (p.x - x) + (p.y - y) * (p.y - y)).squareRoot()
            if d <= radius, d < (best?.1 ?? .infinity) { best = (i, d) }
        }
        return best?.0
    }

    /// Landmarks with overrides applied.
    public static func applying(_ overrides: LandmarkOverrides, to landmarks: [LandmarkPoint], inputID: String) -> [LandmarkPoint] {
        var out = landmarks
        for i in overrides.indices(for: inputID) where out.indices.contains(i) {
            if let p = overrides.point(inputID: inputID, index: i) { out[i].x = p.x; out[i].y = p.y }
        }
        return out
    }

    /// Point-id → displacement between the stored and the corrected landmarks, for the live preview of the
    /// engine's exact geometry while corrections are pending: `mp:<index>` ids use the landmark itself, named
    /// anatomical ids (`n`, `zy_r`, ...) use `namedPoint` (the methodology registry's construction).
    public static func displacementResolver(original: [LandmarkPoint], corrected: [LandmarkPoint],
                                            namedPoint: ((String, [LandmarkPoint]) -> LandmarkPoint?)? = nil)
        -> (String) -> GeometryPoint? {
        return { id in
            if id.hasPrefix("mp:"), let i = Int(id.dropFirst(3)) {
                guard original.indices.contains(i), corrected.indices.contains(i) else { return nil }
                return GeometryPoint(x: corrected[i].x - original[i].x, y: corrected[i].y - original[i].y)
            }
            guard let namedPoint, let a = namedPoint(id, original), let b = namedPoint(id, corrected) else { return nil }
            return GeometryPoint(x: b.x - a.x, y: b.y - a.y)
        }
    }

    /// Ids of measurements changed by manual correction: the engine's `manual_overrides.changed_measurements`
    /// and `manual_override` flags when present; otherwise measurements whose value changed (beyond `tolerance`).
    public static func modifiedMeasurementIDs(original: AnalysisResult, corrected: AnalysisResult, tolerance: Double = 1e-9) -> Set<String> {
        if let mo = corrected.manualOverrides {
            var out = Set(mo.changedMeasurements)
            out.formUnion(corrected.measurements.filter { $0.manualOverride || $0.original != nil }.map { $0.id })
            return out
        }
        var out = Set<String>()
        let orig = Dictionary(original.measurements.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        for m in corrected.measurements {
            if m.manualOverride { out.insert(m.id); continue }
            guard let o = orig[m.id] else { out.insert(m.id); continue }
            switch (o.value, m.value) {
            case let (a?, b?): if abs(a - b) > tolerance { out.insert(m.id) }
            case (nil, nil): break
            default: out.insert(m.id)
            }
        }
        return out
    }
}
