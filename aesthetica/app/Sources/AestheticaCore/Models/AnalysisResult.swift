import Foundation

// Typed view of the analysis result JSON (docs/ARCHITECTURE.md §4, schema_version "1.0").
// Every type decodes tolerantly: missing keys → nil/empty, unknown keys ignored, loose types
// coerced (numbers-as-strings etc.), invalid array elements skipped. The raw JSON on disk
// (`result.json`) stays the source of truth; these types are read-only views of it.

public struct AnalysisResult: Decodable, Equatable, Sendable {
    public var schemaVersion: String?
    public var engineVersion: String?
    public var methodologyVersion: String?
    public var createdAt: String?
    public var analysisID: String?
    public var options: OptionsEcho?
    public var status: AnalysisStatus
    public var inputs: [InputSummary]
    public var measurements: [FaceMeasurement]
    public var regions: [RegionReport]
    public var assessment: Assessment?
    public var guidance: [GuidanceItem]
    public var recommendations: [Recommendation]
    public var reconstruction: Reconstruction?
    public var artifacts: Artifacts
    public var limitations: [String]
    public var provenance: Provenance?
    public var fusion: FusionReport?
    public var videos: [VideoReport]

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        schemaVersion = c.string("schema_version")
        engineVersion = c.string("engine_version")
        methodologyVersion = c.string("methodology_version")
        createdAt = c.string("created_at")
        analysisID = c.string("analysis_id")
        options = c.object(OptionsEcho.self, "options")
        status = c.value(AnalysisStatus.self, "status") ?? AnalysisStatus(rawValue: "unknown")
        inputs = c.array(InputSummary.self, "inputs")
        measurements = c.array(FaceMeasurement.self, "measurements")
        regions = c.array(RegionReport.self, "regions")
        assessment = c.object(Assessment.self, "assessment")
        guidance = c.array(GuidanceItem.self, "guidance")
        recommendations = c.array(Recommendation.self, "recommendations")
        reconstruction = c.object(Reconstruction.self, "reconstruction")
        artifacts = c.object(Artifacts.self, "artifacts") ?? Artifacts()
        limitations = c.strings("limitations")
        provenance = c.object(Provenance.self, "provenance")
        fusion = c.object(FusionReport.self, "fusion").flatMap { $0.isEmpty ? nil : $0 }
        videos = c.array(VideoReport.self, "videos")
    }

    /// The capture plan attached to the guidance (`guidance[].capture_plan`), if any.
    public var capturePlan: CapturePlan? { guidance.lazy.compactMap { $0.capturePlan }.first }

    /// Decodes from raw engine bytes (tolerates Python's bare NaN/Infinity literals).
    public static func decode(from data: Data) throws -> AnalysisResult {
        try ContractDecoder.decode(AnalysisResult.self, from: data)
    }

    public var createdDate: Date? { createdAt.flatMap(ISO8601.parse) }

    /// Major schema version the app was written against. Newer minor versions are accepted.
    public static let supportedSchemaMajor = 1

    public var isSchemaSupported: Bool {
        guard let v = schemaVersion, let major = Int(v.split(separator: ".").first ?? "") else { return true }
        return major == Self.supportedSchemaMajor
    }

    public func measurement(_ id: String) -> FaceMeasurement? { measurements.first { $0.id == id } }
    public func input(_ id: String) -> InputSummary? { inputs.first { $0.inputID == id } }

    /// All quality issues across inputs, de-duplicated by id, most severe first.
    public var allQualityIssues: [(input: InputSummary, issue: QualityIssue)] {
        var out: [(input: InputSummary, issue: QualityIssue)] = []
        for i in inputs { for q in i.quality?.issues ?? [] { out.append((input: i, issue: q)) } }
        return out.sorted { $0.issue.severity > $1.issue.severity }
    }
}

public struct OptionsEcho: Decodable, Equatable, Sendable {
    public var sexPresentation: SexPresentation
    public var frameworks: [String]
    public var budget: String?
    public var maintenance: String?

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        sexPresentation = c.value(SexPresentation.self, "sex_presentation") ?? .unspecified
        frameworks = c.strings("frameworks")
        let prefs = c.json("user_prefs")
        budget = prefs?["budget"]?.stringValue
        maintenance = prefs?["maintenance"]?.stringValue
    }
}

// MARK: - Inputs

public struct LandmarkPoint: Hashable, Sendable {
    public var x: Double
    public var y: Double
    public var z: Double
    public init(x: Double, y: Double, z: Double = 0) { self.x = x; self.y = y; self.z = z }
}

public struct InputSummary: Decodable, Equatable, Sendable, Identifiable {
    public var inputID: String
    public var kind: String
    public var sourceName: String?
    /// Absolute or analysis-relative path of the decoded image/frame, if the engine provides it.
    public var sourcePath: String?
    public var width: Double?
    public var height: Double?
    public var exif: [String: JSONValue]
    public var faceDetected: Bool?
    public var nFaces: Int?
    public var bbox: [Double]
    public var landmarks: [LandmarkPoint]
    public var landmarkSD: [[Double]]
    public var visibility: [Double]
    public var pose: Pose?
    public var camera: CameraInfo?
    public var expression: ExpressionInfo?
    public var quality: QualityReport?
    public var regionReliability: [String: RegionReliability]
    public var usedFor: [String]
    public var selected: Bool?
    public var selectionReason: String?
    /// Why the input was (partly) unusable, and the decode/detection error if any.
    public var reasons: [String]
    public var errorText: String?
    public var frameIndex: Int?
    public var timestamp: Double?
    /// Lateral (profile) analysis of this input, when the profile module ran or explains why not.
    public var profile: ProfileAnalysis?
    /// Video provenance for frame inputs.
    public var video: VideoFrameInfo?

    public var id: String { inputID }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        inputID = c.string("input_id") ?? "input"
        kind = c.string("kind") ?? "image"
        sourceName = c.string("source_name")
        sourcePath = c.string(["source_path", "path", "frame_path"])
        width = c.double("width")
        height = c.double("height")
        exif = c.json("exif")?.objectValue ?? [:]
        faceDetected = c.bool("face_detected")
        nFaces = c.int("n_faces")
        bbox = c.doubles("bbox")
        landmarks = (c.json("landmarks")?.arrayValue ?? []).compactMap { p -> LandmarkPoint? in
            guard let a = p.arrayValue, a.count >= 2, let x = a[0].doubleValue, let y = a[1].doubleValue,
                  x.isFinite, y.isFinite else { return nil }
            let z = a.count > 2 ? (a[2].doubleValue ?? 0) : 0
            return LandmarkPoint(x: x, y: y, z: z.isFinite ? z : 0)
        }
        landmarkSD = (c.json("landmark_sd")?.arrayValue ?? []).map { ($0.arrayValue ?? []).compactMap { $0.doubleValue } }
        visibility = (c.json("visibility")?.arrayValue ?? []).map { $0.doubleValue ?? 0 }
        pose = c.object(Pose.self, "pose")
        camera = c.object(CameraInfo.self, "camera")
        expression = c.object(ExpressionInfo.self, "expression")
        quality = c.object(QualityReport.self, "quality")
        regionReliability = c.dictionary(RegionReliability.self, "region_reliability")
        usedFor = c.strings("used_for")
        selected = c.bool("selected")
        selectionReason = c.string("selection_reason")
        reasons = c.strings("reasons")
        frameIndex = c.int("frame_index")
        timestamp = c.double("timestamp_s")
        profile = c.object(ProfileAnalysis.self, "profile")
        video = c.object(VideoFrameInfo.self, "video")
        if let e = c.json("error") {
            errorText = e.stringValue ?? [e["code"]?.stringValue, e["message"]?.stringValue].compactMap { $0 }.joined(separator: ": ")
        } else {
            errorText = nil
        }
    }

    public var displayName: String { sourceName ?? inputID }
    public var isVideoFrame: Bool { kind.contains("video") }

    /// Localisation SD (px) of landmark `i` as a single radius, if available.
    public func landmarkRadiusSD(_ i: Int) -> Double? {
        guard landmarkSD.indices.contains(i) else { return nil }
        let s = landmarkSD[i]
        guard !s.isEmpty else { return nil }
        let r = (s.map { $0 * $0 }.reduce(0, +) / Double(s.count)).squareRoot()
        return r.isFinite ? r : nil
    }
}

public struct Pose: Decodable, Equatable, Sendable {
    public var yaw: Double?
    public var pitch: Double?
    public var roll: Double?
    public var sd: [Double]
    public var viewClass: ViewClass?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        yaw = c.double("yaw"); pitch = c.double("pitch"); roll = c.double("roll")
        sd = c.doubles("sd")
        viewClass = c.value(ViewClass.self, "view_class")
    }
}

public struct RangeEstimate: Decodable, Equatable, Sendable {
    public var estimate: Double?
    public var lo: Double?
    public var hi: Double?
    public var method: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        estimate = c.double("est") ?? c.double("estimate") ?? c.double("value") ?? c.double("depth_to_distance")
        lo = c.double("lo"); hi = c.double("hi"); method = c.string("method")
    }
}

public struct CameraInfo: Decodable, Equatable, Sendable {
    public var f35: Double?
    public var f35Source: String?
    public var distance: RangeEstimate?
    public var perspectiveStrength: RangeEstimate?
    public var noseMagnificationPct: Double?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        f35 = c.double("f35"); f35Source = c.string("f35_source")
        distance = c.object(RangeEstimate.self, "distance_m")
        perspectiveStrength = c.object(RangeEstimate.self, "perspective_strength")
        noseMagnificationPct = c.json("perspective_strength")?["nose_magnification_pct"]?.doubleValue
    }
}

public struct ExpressionInfo: Decodable, Equatable, Sendable {
    public var state: String?
    public var blendshapesTop: [String: Double]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        state = c.string("state")
        var b: [String: Double] = [:]
        for (k, v) in c.json("blendshapes_top")?.objectValue ?? [:] { if let d = v.doubleValue { b[k] = d } }
        blendshapesTop = b
    }
}

public struct QualityReport: Decodable, Equatable, Sendable {
    public var issues: [QualityIssue]
    public var metrics: [String: JSONValue]
    public var overallLabel: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        issues = c.array(QualityIssue.self, "issues")
        metrics = c.json("metrics")?.objectValue ?? [:]
        overallLabel = c.string("overall_label")
    }
}

public struct QualityIssue: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    public var type: String
    public var severity: Severity
    public var detection: DetectionKind
    public var evidence: [String: JSONValue]
    public var affectedRegions: [String]
    public var affectedMeasurements: [String]
    public var correction: Correction?
    public var impact: String?
    /// Optional fields some engine versions may add (shown when present).
    public var instruction: String?
    public var remainingUncertainty: String?

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        type = c.string("type") ?? "unknown"
        id = c.string("id") ?? type
        severity = c.value(Severity.self, "severity") ?? .minor
        detection = c.value(DetectionKind.self, "detection") ?? .suspected
        evidence = c.json("evidence")?.objectValue ?? [:]
        affectedRegions = c.strings("affected_regions")
        affectedMeasurements = c.strings("affected_measurements")
        correction = c.object(Correction.self, "correction")
        impact = c.string("impact")
        instruction = c.string(["instruction", "fix"])
        remainingUncertainty = c.string(["remaining_uncertainty", "residual_uncertainty"])
    }

    /// Human title from the dotted type id: `light.harsh_side` → `Light: harsh side`.
    public var title: String {
        let parts = type.split(separator: ".", maxSplits: 1).map(String.init)
        func tidy(_ s: String) -> String { s.replacingOccurrences(of: "_", with: " ") }
        guard parts.count == 2 else { return tidy(type).capitalizedFirst }
        return tidy(parts[0]).capitalizedFirst + ": " + tidy(parts[1])
    }
}

public struct Correction: Decodable, Equatable, Sendable {
    public var performed: Bool
    public var method: String?
    public var validated: Bool
    public var residualNote: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        performed = c.bool("performed") ?? false
        method = c.string("method")
        validated = c.bool("validated") ?? false
        residualNote = c.string("residual_note")
    }
}

public struct RegionReliability: Decodable, Equatable, Sendable {
    public var score: Double?
    public var label: Reliability
    public var reasons: [String]
    public init(from decoder: Decoder) throws {
        // Accept {score,label,reasons}, a bare label string, or a bare 0..1 number.
        if let c = try? decoder.container(keyedBy: AnyKey.self) {
            score = c.double("score")
            label = c.value(Reliability.self, "label") ?? score.map(Reliability.fromScore) ?? Reliability(rawValue: "unknown")
            reasons = c.strings("reasons")
            return
        }
        let v = try JSONValue(from: decoder)
        if let d = v.doubleValue, case .double = v { score = d; label = .fromScore(d) }
        else if let d = v.intValue, case .int = v { score = Double(d); label = .fromScore(Double(d)) }
        else { score = nil; label = Reliability(rawValue: OpenEnumNormalizer.normalize(v.stringValue ?? "unknown")) }
        reasons = []
    }
}

// MARK: - Measurements

public struct FaceMeasurement: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var region: String
    public var value: Double?
    public var unit: String?
    public var sd: Double?
    public var ci95: ClosedInterval?
    public var status: MeasurementStatus
    public var reliability: Reliability
    public var reasons: [String]
    public var perInput: [PerInputValue]
    public var role: MeasurementRole
    public var reference: MeasurementReference?
    public var percentileClaim: JSONValue?
    public var interpretation: Interpretation?
    public var manualOverride: Bool
    // Optional extensions (proposed to the coordinator; shown when present):
    public var definition: String?
    public var formula: String?
    public var category: String?
    public var tags: [String]
    public var geometry: MeasurementGeometry?
    public var inclusionNote: String?

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        id = c.string("id") ?? UUID().uuidString
        name = c.string("name") ?? id
        region = c.string("region") ?? "overall"
        value = c.double("value")
        unit = c.string("unit")
        sd = c.double("sd")
        ci95 = c.interval("ci95")
        status = c.value(MeasurementStatus.self, "status") ?? (value == nil ? .notMeasurable : .measured)
        reliability = c.value(Reliability.self, "reliability") ?? .unavailable
        reasons = c.strings("reasons")
        perInput = c.array(PerInputValue.self, "per_input")
        role = c.value(MeasurementRole.self, "role") ?? .descriptive
        reference = c.object(MeasurementReference.self, "reference")
        percentileClaim = c.json("percentile_claim")
        interpretation = c.object(Interpretation.self, "interpretation")
        manualOverride = c.bool("manual_override") ?? false
        definition = c.string(["definition", "description"])
        formula = c.string("formula")
        category = c.string("category")
        tags = c.strings("tags")
        geometry = c.object(MeasurementGeometry.self, "geometry")
        inclusionNote = c.string(["inclusion_note", "why_included", "excluded_reason"])
    }

    /// A measurement with no usable value is shown as "not measurable" — never imputed.
    public var isMeasurable: Bool { status.hasValue && value != nil }

    /// Category used by the explorer's category toggles (explicit category, first tag, or region).
    public var displayCategory: String { category ?? tags.first ?? region }

    public var formattedValue: String {
        guard isMeasurable, let v = value else { return "Not measurable" }
        return ValueFormatter.format(v, unit: unit)
    }

    public var formattedUncertainty: String? {
        guard isMeasurable else { return nil }
        if let ci = ci95 {
            return "95% CI \(ValueFormatter.format(ci.lo, unit: nil))–\(ValueFormatter.format(ci.hi, unit: unit))"
        }
        if let sd { return "± \(ValueFormatter.format(sd, unit: unit)) (SD)" }
        return nil
    }

    /// Relative uncertainty (SD / |value|) for charts; nil when undefined.
    public var relativeUncertainty: Double? {
        guard let v = value, abs(v) > 1e-9 else { return nil }
        if let sd { return abs(sd / v) }
        if let ci = ci95 { return abs(ci.width / 3.92 / v) }
        return nil
    }

    public var evidenceClass: EvidenceClass? { interpretation?.evidenceClass }
}

public struct PerInputValue: Decodable, Equatable, Sendable {
    public var inputID: String
    public var value: Double?
    public var sd: Double?
    public var method: String?
    public var weight: Double?
    public var excludedReason: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        inputID = c.string("input_id") ?? "?"
        value = c.double("value"); sd = c.double("sd")
        method = c.string("method"); weight = c.double("weight")
        excludedReason = c.string("excluded_reason")
    }
}

public struct MeasurementReference: Decodable, Equatable, Sendable {
    public var description: String?
    public var range: ClosedInterval?
    public var rangeText: String?
    public var sourceIDs: [String]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        description = c.string("description")
        range = c.interval("range")
        rangeText = range == nil ? c.json("range")?.displayString : nil
        sourceIDs = c.strings("source_ids")
    }
}

public struct Interpretation: Decodable, Equatable, Sendable {
    public var text: String?
    public var evidenceClass: EvidenceClass?
    public var framework: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        text = c.string("text")
        evidenceClass = EvidenceClass(json: c.json("evidence_class"))
        framework = c.string("framework")
    }
}

/// Optional geometry hint for drawing a measurement over landmarks (proposed contract extension):
/// `{"points":[i,...], "segments":[[i,j],...], "angles":[[a,vertex,b],...], "polylines":[[i,j,k,...]]}`.
public struct MeasurementGeometry: Decodable, Equatable, Sendable {
    public var points: [Int]
    public var segments: [[Int]]
    public var angles: [[Int]]
    public var polylines: [[Int]]
    public init(points: [Int] = [], segments: [[Int]] = [], angles: [[Int]] = [], polylines: [[Int]] = []) {
        self.points = points; self.segments = segments; self.angles = angles; self.polylines = polylines
    }
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        func ints(_ v: JSONValue?) -> [Int] { (v?.arrayValue ?? []).compactMap { $0.intValue } }
        func intLists(_ key: String) -> [[Int]] { (c.json(key)?.arrayValue ?? []).map { ints($0) }.filter { !$0.isEmpty } }
        points = ints(c.json("points") ?? c.json("landmarks"))
        segments = intLists("segments").filter { $0.count == 2 }
        angles = intLists("angles").filter { $0.count == 3 }
        polylines = intLists("polylines").filter { $0.count >= 2 }
    }
    public var isEmpty: Bool { points.isEmpty && segments.isEmpty && angles.isEmpty && polylines.isEmpty }
    /// Every landmark index referenced by this geometry.
    public var allIndices: Set<Int> {
        Set(points + segments.flatMap { $0 } + angles.flatMap { $0 } + polylines.flatMap { $0 })
    }
}

// MARK: - Regions

public struct RegionReport: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var reliability: RegionReliability?
    public var observations: [RegionObservation]
    public var summary: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        id = c.string("id") ?? "region"
        name = c.string("name") ?? id.replacingOccurrences(of: "_", with: " ").capitalizedFirst
        reliability = c.object(RegionReliability.self, "reliability")
        observations = c.array(RegionObservation.self, "observations")
        summary = c.string("summary")
    }
}

public struct RegionObservation: Decodable, Equatable, Sendable {
    public var text: String
    public var basisMeasurements: [String]
    public var evidenceClass: EvidenceClass?
    public var certainty: String?
    public init(from decoder: Decoder) throws {
        if let s = try? decoder.singleValueContainer().decode(String.self) {
            text = s; basisMeasurements = []; evidenceClass = nil; certainty = nil; return
        }
        let c = try decoder.container(keyedBy: AnyKey.self)
        text = c.string("text") ?? ""
        basisMeasurements = c.strings("basis_measurements")
        evidenceClass = EvidenceClass(json: c.json("evidence_class"))
        certainty = c.string("certainty")
    }
}

// MARK: - Assessment

public struct Assessment: Decodable, Equatable, Sendable {
    public var status: String?
    public var overall: OverallScore?
    public var components: [ScoreComponent]
    public var frameworks: [FrameworkResult]
    public var strengths: [Strength]
    public var weakerPoints: [WeakerPoint]
    public var interactions: [FeatureInteraction]
    public var explanationTrace: [JSONValue]
    public var sensitivity: JSONValue?
    public var limitations: [String]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        status = c.string("status")
        overall = c.object(OverallScore.self, "overall")
        components = c.array(ScoreComponent.self, "components")
        frameworks = c.array(FrameworkResult.self, "frameworks")
        strengths = c.array(Strength.self, "strengths")
        weakerPoints = c.array(WeakerPoint.self, "weaker_points")
        interactions = c.array(FeatureInteraction.self, "interactions")
        explanationTrace = c.json("explanation_trace")?.arrayValue ?? []
        sensitivity = c.json("sensitivity")
        limitations = c.strings("limitations")
    }
}

public struct TierProbability: Equatable, Sendable, Identifiable {
    public var tier: String
    public var probability: Double
    public var id: String { tier }
    public init(tier: String, probability: Double) { self.tier = tier; self.probability = probability }

    /// Accepts `{tier: p}` objects or `[{"tier":..,"p"|"probability":..}]` arrays; sorted by probability.
    static func parse(_ v: JSONValue?) -> [TierProbability] {
        var out: [TierProbability] = []
        if let o = v?.objectValue {
            for (k, x) in o { if let p = x.doubleValue, p.isFinite { out.append(TierProbability(tier: k, probability: p)) } }
        } else if let a = v?.arrayValue {
            for e in a {
                if let t = (e["tier"] ?? e["id"] ?? e["name"])?.stringValue, let p = (e["p"] ?? e["probability"])?.doubleValue {
                    out.append(TierProbability(tier: t, probability: p))
                }
            }
        }
        return out.sorted { $0.probability > $1.probability }
    }
}

public struct OverallScore: Decodable, Equatable, Sendable {
    public var score: Double?
    public var interval: ClosedInterval?
    public var scaleID: String?
    public var confidenceLabel: String?
    public var basis: String?
    public var withheldReason: String?
    // D-011 framing (optional fields; shown when present).
    /// Name of the rater panel the score is relative to (`reference_panel`/`rater_panel`/`panel`).
    public var referencePanel: String?
    /// Capped display text, e.g. "8.5+ (above the reference panel's measurable range, top ~2%)".
    public var displayText: String?
    public var percentile: Double?
    public var percentileBeyond: String?
    public var tier: String?
    public var tierProbabilities: [TierProbability]
    public var referencePercentiles: [ReferencePercentile]
    public var beyondReferenceRange: Bool?
    /// Coverage of `interval` (e.g. 0.8 for an 80 % range).
    public var intervalLevel: Double?
    public var uncertainty: UncertaintyBreakdown?
    public var individualRaterRange: RaterRange?
    public var modelMode: String?
    public var photoConditionNotes: [String]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        score = c.double("score")
        interval = c.interval("interval")
        scaleID = c.string("scale_id")
        confidenceLabel = c.string("confidence_label")
        if let b = c.json("basis") { basis = b.stringValue ?? b.displayString } else { basis = nil }
        withheldReason = c.string("withheld_reason")
        var panel: String? = nil
        for key in ["reference_panel", "rater_panel", "panel"] {
            guard let v = c.json(key) else { continue }
            panel = v.stringValue ?? (v["name"] ?? v["label"] ?? v["id"])?.stringValue
            if panel != nil { break }
        }
        let display = c.json("display")
        displayText = c.string("display_text") ?? display?["text"]?.stringValue
            ?? (display.flatMap { $0.objectValue == nil ? $0.stringValue : nil })
        referencePercentiles = ReferencePercentile.parse(c.json("reference_percentiles"))
        // Panel name: explicit field, else the panels of the reference percentiles (D-011).
        if panel == nil, !referencePercentiles.isEmpty {
            panel = referencePercentiles.map { $0.panelName }.joined(separator: " and ") + " rater panels"
        }
        referencePanel = panel
        beyondReferenceRange = c.bool("beyond_reference_range")
        intervalLevel = c.double("interval_level")
        uncertainty = c.object(UncertaintyBreakdown.self, "uncertainty")
        individualRaterRange = c.object(RaterRange.self, "individual_rater_range")
        modelMode = c.string("model_mode")
        photoConditionNotes = c.strings("photo_condition_notes")
        let pct = c.json("percentile")
        percentile = pct?["value"]?.doubleValue ?? pct?.doubleValue
        percentileBeyond = pct?["beyond"]?.stringValue
        tier = c.string("tier")
        tierProbabilities = TierProbability.parse(c.json("tier_probabilities"))
    }

    public enum Display: Equatable, Sendable {
        case score(value: Double, interval: ClosedInterval?, confidence: String?, scale: String?)
        case withheld(reason: String)
    }

    /// Contract rule: never show a number when `withheld_reason` is set (or no score is present).
    public var display: Display {
        if let r = withheldReason?.trimmingCharacters(in: .whitespacesAndNewlines), !r.isEmpty {
            return .withheld(reason: r)
        }
        guard let s = score else { return .withheld(reason: "The engine did not produce an overall score for this analysis.") }
        return .score(value: s, interval: interval, confidence: confidenceLabel, scale: scaleID)
    }
}

public struct ScoreComponent: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var score: Double?
    public var weight: Double?
    public var interval: ClosedInterval?
    public var contributingMeasurements: [String]
    /// "score" (feeds the score) or an explanatory role.
    public var role: String?
    public var evidenceClass: EvidenceClass?
    public var unit: String?
    public var measurable: Bool?
    public var intervalNote: String?
    public var positionNote: String?
    public var missingMeasurements: [String]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        id = c.string("id") ?? UUID().uuidString
        name = c.string("name") ?? id
        score = c.double("score"); weight = c.double("weight")
        interval = c.interval("interval")
        contributingMeasurements = c.strings("contributing_measurements")
        role = c.string("role")
        evidenceClass = EvidenceClass(json: c.json("evidence_class"))
        unit = c.string("unit")
        measurable = c.bool("measurable")
        intervalNote = c.string("interval_note")
        positionNote = c.string("position_note")
        missingMeasurements = c.strings("missing_measurements")
    }

    /// True when the component feeds the score (vs. explanatory only).
    public var isScored: Bool { role.map { $0 == "score" || $0 == "scored" } ?? true }
}

public struct FrameworkResult: Decodable, Equatable, Sendable, Identifiable {
    public var frameworkID: String
    public var name: String
    public var score: Double?
    public var interval: ClosedInterval?
    public var tier: String?
    public var tierProbabilities: [(tier: String, probability: Double)]
    public var notes: [String]
    public var evidenceClass: EvidenceClass?
    public var tierID: String?
    public var mostLikelyTier: String?
    public var mostLikelyProbability: Double?
    public var plausibleRangeLabels: [String]
    public var tierLabels: [String: TierLabel]
    public var communityLabel: String?
    public var id: String { frameworkID }

    /// Neutral display label for a tier id (with the community label alongside when present).
    public func label(forTier t: String) -> String {
        guard let l = tierLabels[t] else { return t.replacingOccurrences(of: "_", with: " ").capitalizedFirst }
        if let c = l.community, !c.isEmpty { return "\(l.neutral) (\(c))" }
        return l.neutral
    }

    /// "Most likely X (34 %); plausible range A to B" — engine text, or built from the fields.
    public var tierSummary: String? {
        if let t = tier, t.count > 12 { return t }
        guard let ml = mostLikelyTier else { return tier }
        var s = "Most likely \(label(forTier: ml))"
        if let p = mostLikelyProbability { s += " (\(Int((p * 100).rounded())) %)" }
        if let first = plausibleRangeLabels.first, let last = plausibleRangeLabels.last, plausibleRangeLabels.count > 1 {
            s += "; plausible range \(first) to \(last)"
        }
        return s
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        frameworkID = c.string(["framework_id", "id"]) ?? "framework"
        name = c.string("name") ?? frameworkID
        score = c.double("score")
        interval = c.interval("interval")
        tier = c.string("tier")
        var probs: [(tier: String, probability: Double)] = []
        if let o = c.json("tier_probabilities")?.objectValue {
            for (k, v) in o { if let p = v.doubleValue, p.isFinite { probs.append((tier: k, probability: p)) } }
        } else if let a = c.json("tier_probabilities")?.arrayValue {
            // Also accept [{"tier":..,"p":..}] (ordered).
            for e in a {
                if let t = e["tier"]?.stringValue, let p = (e["p"] ?? e["probability"])?.doubleValue {
                    probs.append((tier: t, probability: p))
                }
            }
        }
        tierProbabilities = probs.sorted { $0.probability > $1.probability }
        notes = c.strings("notes")
        evidenceClass = EvidenceClass(json: c.json("evidence_class"))
        tierID = c.string("tier_id")
        mostLikelyTier = c.string("most_likely_tier") ?? tierID
        mostLikelyProbability = c.double("most_likely_probability")
        plausibleRangeLabels = c.strings("plausible_range_labels")
        var labels: [String: TierLabel] = [:]
        for (k, v) in c.json("tier_labels")?.objectValue ?? [:] {
            if let n = v["neutral"]?.stringValue ?? v.stringValue {
                labels[k] = TierLabel(neutral: n, community: v["community"]?.stringValue)
            }
        }
        tierLabels = labels
        communityLabel = c.string("community_label")
    }

    public static func == (a: FrameworkResult, b: FrameworkResult) -> Bool {
        a.frameworkID == b.frameworkID && a.name == b.name && a.score == b.score && a.interval == b.interval
            && a.tier == b.tier && a.notes == b.notes
            && a.tierProbabilities.map { $0.tier } == b.tierProbabilities.map { $0.tier }
            && a.tierProbabilities.map { $0.probability } == b.tierProbabilities.map { $0.probability }
    }
}

public struct Strength: Decodable, Equatable, Sendable {
    public var title: String
    public var explanation: String?
    public var basis: [String]
    public var confidence: String?
    public var evidenceClass: EvidenceClass?
    public var rank: Int?
    /// "Relatively strongest …" items (below the median, but the least so).
    public var relativeStrength: Bool
    public var contributionPoints: Double?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        title = c.string("title") ?? "Strength"
        explanation = c.string("explanation")
        basis = c.strings("basis")
        confidence = c.json("confidence").flatMap { $0["label"]?.stringValue ?? $0.stringValue }
        evidenceClass = EvidenceClass(json: c.json("evidence_class"))
        rank = c.int("rank")
        relativeStrength = c.bool("relative_strength") ?? false
        contributionPoints = c.double("contribution_points")
    }
}

public struct WeakerPoint: Decodable, Equatable, Sendable {
    public var title: String
    public var explanation: String?
    public var category: ImprovementCategory?
    public var basis: [String]
    public var confidence: String?
    public var evidenceClass: EvidenceClass?
    public var contributionPoints: Double?
    public var issueIDs: [String]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        title = c.string("title") ?? "Improvement opportunity"
        explanation = c.string("explanation")
        category = c.value(ImprovementCategory.self, "category")
        basis = c.strings("basis")
        confidence = c.json("confidence").flatMap { $0["label"]?.stringValue ?? $0.stringValue }
        evidenceClass = EvidenceClass(json: c.json("evidence_class"))
        contributionPoints = c.double("contribution_points")
        issueIDs = c.strings("issue_ids")
    }
}

public struct FeatureInteraction: Decodable, Equatable, Sendable {
    public var title: String
    public var explanation: String?
    public var regions: [String]
    public var basis: [String]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        title = c.string("title") ?? "Interaction"
        explanation = c.string("explanation")
        regions = c.strings("regions")
        basis = c.strings("basis")
    }
}

// MARK: - Guidance & recommendations

public struct GuidanceItem: Decodable, Equatable, Sendable {
    public var priority: Int
    public var title: String
    public var instruction: String?
    public var rationale: String?
    public var issueIDs: [String]
    public var kind: GuidanceKind?
    public var expectedBenefit: String?
    public var affectedMeasurements: [String]
    public var id: String?
    public var priorityClass: String?
    /// What was measured in the user's photos (for `measured_adjustment` items).
    public var measured: String?
    public var target: String?
    public var confidence: String?
    public var blocking: Bool
    public var informational: Bool
    /// Whether this item belongs in the "retake" list (vs. general setup advice).
    public var showInRetake: Bool?
    public var inputIDs: [String]
    public var capturePlan: CapturePlan?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        priority = c.int("priority") ?? 99
        id = c.string("id")
        priorityClass = c.string("priority_class")
        measured = c.string("measured")
        target = c.string("target")
        confidence = c.json("confidence").flatMap { $0["label"]?.stringValue ?? $0.stringValue }
        blocking = c.bool("blocking") ?? false
        informational = c.bool("informational") ?? false
        showInRetake = c.bool("show_in_retake")
        inputIDs = c.strings("input_ids")
        capturePlan = c.object(CapturePlan.self, "capture_plan")
        title = c.string("title") ?? "Retake suggestion"
        instruction = c.string("instruction")
        rationale = c.string("rationale")
        issueIDs = c.strings("issue_ids")
        kind = c.value(GuidanceKind.self, "kind")
        expectedBenefit = c.string("expected_benefit")
        affectedMeasurements = c.strings("affected_measurements")
    }
}

public struct Recommendation: Decodable, Equatable, Sendable, Identifiable {
    public var ruleID: String
    public var title: String
    public var domain: String?
    public var category: ImprovementCategory?
    public var priorityTier: PriorityTier
    public var observationBasis: [String]
    public var proposedChange: String?
    public var rationale: String?
    public var evidence: JSONValue?
    public var limitations: [String]
    public var cost: JSONValue?
    public var effort: JSONValue?
    public var maintenance: JSONValue?
    public var reversibility: JSONValue?
    public var risks: [String]
    public var confidence: String?
    public var steps: [String]
    /// "suggested" | "more" | "safety" | "learn_more" (educational-only cards).
    public var section: String?
    public var visible: Bool?
    public var rank: Int?
    public var riskLevel: String?
    public var relatedArticles: [String]
    public var caveats: [String]
    public var stylistScript: String?
    public var preferenceNotes: [String]
    public var personalised: Bool?
    /// Plain-language observation keys behind the recommendation.
    public var observationLabels: [String]
    public var id: String { ruleID + "|" + title }

    public var isEducationalOnly: Bool {
        section == "learn_more" || category?.rawValue == "educational_only"
    }
    public var isGeneralTip: Bool { title.lowercased().hasPrefix("general tip") }
    public var isSafetyCard: Bool { section == "safety" }
    /// Cost text, e.g. "Free", "$20–60", "$150/yr".
    public var costText: String? {
        guard let cost else { return nil }
        if let o = cost.objectValue {
            if let r = o["range_usd"]?.arrayValue, r.count >= 2, let lo = r[0].doubleValue, let hi = r[1].doubleValue {
                if hi <= 0 { return "Free" }
                let range = lo == hi ? "$\(Int(lo))" : "$\(Int(lo))–\(Int(hi))"
                return range + (o["recurring"]?.boolValue == true ? " (recurring)" : "")
            }
            return (o["label"] ?? o["notes"])?.stringValue
        }
        return cost.stringValue
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        ruleID = c.string(["rule_id", "id"]) ?? "rule"
        title = c.string("title") ?? ruleID
        domain = c.string("domain")
        category = c.value(ImprovementCategory.self, "category")
        priorityTier = c.value(PriorityTier.self, "priority_tier") ?? .optional
        observationBasis = (c.json("observation_basis")?.arrayValue ?? []).compactMap { $0.stringValue ?? $0["key"]?.stringValue }
        proposedChange = c.string("proposed_change")
        rationale = c.string("rationale")
        evidence = c.json("evidence")
        limitations = c.strings("limitations")
        cost = c.json("cost"); effort = c.json("effort"); maintenance = c.json("maintenance")
        reversibility = c.json("reversibility")
        risks = c.strings("risks")
        confidence = c.json("confidence").flatMap { $0["label"]?.stringValue ?? $0.stringValue }
        steps = c.strings("steps")
        section = c.string("section")
        visible = c.bool("visible")
        rank = c.int("rank")
        riskLevel = c.string("risk_level")
        relatedArticles = c.strings("related_articles")
        caveats = c.strings("caveats")
        stylistScript = c.string("stylist_script")
        preferenceNotes = c.strings("preference_notes")
        personalised = c.bool("personalised")
        observationLabels = (c.json("observation_basis")?.arrayValue ?? []).compactMap { o in
            o.stringValue ?? (o["label"] ?? o["key"])?.stringValue
        }
    }

    public var costLevel: OrdinalLevel? {
        if let r = cost?["range_usd"]?.arrayValue, r.count >= 2, let hi = r[1].doubleValue {
            switch hi {
            case ..<0.5: return .negligible
            case ..<60: return .low
            case ..<300: return .medium
            default: return .high
            }
        }
        return OrdinalLevel.parse(cost)
    }
    public var effortLevel: OrdinalLevel? { OrdinalLevel.parse(effort) }
    public var maintenanceLevel: OrdinalLevel? { OrdinalLevel.parse(maintenance) }
    public var evidenceClass: EvidenceClass? { EvidenceClass(json: evidence) }
    public var evidenceText: String? {
        guard let e = evidence else { return nil }
        if let o = e.objectValue {
            return (o["summary"] ?? o["text"] ?? o["description"])?.stringValue ?? e.displayString
        }
        if EvidenceClass(json: e)?.level != nil, e.intValue != nil { return nil }
        return e.stringValue ?? e.displayString
    }
}

// MARK: - Reconstruction, artifacts, provenance

public struct Reconstruction: Decodable, Equatable, Sendable {
    public var available: Bool
    public var meshPath: String?
    public var objPath: String?
    public var units: String?
    /// True when the mesh frame is y-up (engine `frame.y == "up"`), i.e. no vertical flip is needed.
    public var yUp: Bool?
    public var flagLegend: [String: String]
    public var flagCounts: [String: Int]
    public var medianVertexSD: Double?
    public var nViews: Int?
    public var scaleSource: String?
    public var medicalGrade: Bool?
    /// Either inline `[bool|0/1]` per vertex or a path to a JSON file containing such an array.
    public var observedVertexMask: JSONValue?
    public var method: String?
    public var caveats: [String]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        available = c.bool("available") ?? false
        meshPath = c.string("mesh_path")
        objPath = c.string("obj_path")
        units = c.string("units")
        yUp = c.json("frame")?["y"]?.stringValue.map { $0.lowercased().hasPrefix("up") }
        var legend: [String: String] = [:]
        for (k, v) in c.json("flag_legend")?.objectValue ?? [:] { if let s = v.stringValue { legend[k] = s } }
        flagLegend = legend
        var counts: [String: Int] = [:]
        for (k, v) in c.json("vertex_flag_counts")?.objectValue ?? [:] { if let n = v.intValue { counts[k] = n } }
        flagCounts = counts
        medianVertexSD = c.double("median_vertex_sd_mm")
        nViews = c.int("n_views")
        scaleSource = c.string("scale_source")
        medicalGrade = c.bool("medical_grade")
        observedVertexMask = c.json("observed_vertex_mask")
        method = c.string("method")
        caveats = c.strings("caveats")
    }
}

public struct ArtifactRef: Decodable, Equatable, Sendable {
    public var inputID: String?
    public var path: String
    public var kind: String?
    public init(from decoder: Decoder) throws {
        if let s = try? decoder.singleValueContainer().decode(String.self) {
            inputID = nil; path = s; kind = nil; return
        }
        let c = try decoder.container(keyedBy: AnyKey.self)
        guard let p = c.string("path") else {
            throw DecodingError.keyNotFound(AnyKey("path"), .init(codingPath: decoder.codingPath, debugDescription: "artifact without path"))
        }
        path = p
        inputID = c.string("input_id")
        kind = c.string("kind")
    }
}

public struct Artifacts: Decodable, Equatable, Sendable {
    public var annotated: [ArtifactRef] = []
    public var normalized: [ArtifactRef] = []
    public init() {}
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        annotated = c.array(ArtifactRef.self, "annotated")
        normalized = c.array(ArtifactRef.self, "normalized")
    }
}

public struct ModelProvenance: Decodable, Equatable, Sendable {
    public var id: String
    public var version: String?
    public var sha256: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        id = c.string(["id", "name"]) ?? "model"
        version = c.string("version")
        sha256 = c.string("sha256")
    }
}

public struct Provenance: Decodable, Equatable, Sendable {
    public var models: [ModelProvenance]
    public var registryVersions: [String: JSONValue]
    public var other: [String: JSONValue]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        models = c.array(ModelProvenance.self, "models")
        registryVersions = c.json("registry_versions")?.objectValue ?? [:]
        var rest = (try? JSONValue(from: decoder))?.objectValue ?? [:]
        rest["models"] = nil; rest["registry_versions"] = nil
        other = rest
    }
}

// MARK: - Helpers

public enum ValueFormatter {
    public static func format(_ v: Double, unit: String?) -> String {
        let number: String
        let mag = abs(v)
        if mag >= 1000 { number = String(format: "%.0f", v) }
        else if mag >= 100 { number = String(format: "%.1f", v) }
        else if mag >= 1 { number = String(format: "%.2f", v) }
        else { number = String(format: "%.3f", v) }
        guard let unit, !unit.isEmpty, unit != "ratio", unit != "unitless", unit != "1" else { return number }
        switch unit.lowercased() {
        case "deg", "degree", "degrees", "°": return number + "°"
        case "pct", "percent", "%": return number + "%"
        default: return number + " " + unit
        }
    }
}

public enum ISO8601 {
    public static func parse(_ raw: String) -> Date? {
        // Python emits microseconds (".123456"); some ISO8601DateFormatter versions accept only
        // milliseconds, so truncate the fraction to 3 digits first.
        var s = raw.trimmingCharacters(in: .whitespaces)
        if let dot = s.firstIndex(of: "."), s[..<dot].contains("T") {
            let fracStart = s.index(after: dot)
            let fracEnd = s[fracStart...].firstIndex { !$0.isNumber } ?? s.endIndex
            let digits = String(s[fracStart..<fracEnd])
            if digits.count > 3 {
                let head = String(s[..<fracStart])
                let tail = String(s[fracEnd...])
                let kept = String(digits.prefix(3))
                s = head + kept + tail
            }
        }
        let f1 = ISO8601DateFormatter()
        f1.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let d = f1.date(from: s) { return d }
        let f2 = ISO8601DateFormatter()
        f2.formatOptions = [.withInternetDateTime]
        if let d = f2.date(from: s) { return d }
        // Python's datetime.isoformat() without timezone: assume UTC.
        let f3 = DateFormatter()
        f3.locale = Locale(identifier: "en_US_POSIX")
        f3.timeZone = TimeZone(identifier: "UTC")
        for fmt in ["yyyy-MM-dd'T'HH:mm:ss.SSSXXXXX", "yyyy-MM-dd'T'HH:mm:ssXXXXX",
                    "yyyy-MM-dd'T'HH:mm:ss.SSS", "yyyy-MM-dd'T'HH:mm:ss"] {
            f3.dateFormat = fmt
            if let d = f3.date(from: s) { return d }
        }
        return nil
    }

    public static func string(_ d: Date) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f.string(from: d)
    }
}

public extension String {
    var capitalizedFirst: String {
        guard let f = first else { return self }
        return f.uppercased() + dropFirst()
    }
}
