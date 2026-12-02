import Foundation

// Typed wrappers for the engine's JSON-RPC methods (docs/ARCHITECTURE.md §5).

/// Budget / maintenance preference used to filter and prioritise recommendations.
public enum PreferenceLevel: String, Codable, CaseIterable, Sendable, Identifiable {
    case any, low, medium, high
    public var id: String { rawValue }
    public var label: String {
        switch self {
        case .any: return "No preference"
        case .low: return "Low"
        case .medium: return "Medium"
        case .high: return "High"
        }
    }
    /// Highest acceptable ordinal level (`nil` = no limit).
    public var ceiling: OrdinalLevel? {
        switch self {
        case .any: return nil
        case .low: return .low
        case .medium: return .medium
        case .high: return .high
        }
    }
    public init(from decoder: Decoder) throws {
        let s = (try? decoder.singleValueContainer().decode(String.self)) ?? ""
        self = PreferenceLevel(rawValue: OpenEnumNormalizer.normalize(s)) ?? .any
    }
}

/// Speed/accuracy trade-off: number of test-time-augmentation (TTA) passes for landmark uncertainty.
/// 8 passes is the validated setting and the default; 4 is offered as a faster option.
public enum PerformanceMode: String, Codable, CaseIterable, Sendable, Identifiable {
    case standard, faster
    public var id: String { rawValue }
    public var ttaPasses: Int {
        switch self {
        case .standard: return 8
        case .faster: return 4
        }
    }
    public var label: String {
        switch self {
        case .standard: return "Standard (8 passes, validated)"
        case .faster: return "Faster (4 passes)"
        }
    }
    public init(from decoder: Decoder) throws {
        let s = OpenEnumNormalizer.normalize((try? decoder.singleValueContainer().decode(String.self)) ?? "")
        switch s {
        case "faster", "fast": self = .faster
        // Legacy "balanced" (old 4-pass default) and "thorough" move to the validated default.
        default: self = .standard
        }
    }
}

/// `options` for `analyze`. Unknown keys are expected to be ignored by the engine.
public struct AnalyzeOptions: Equatable, Sendable {
    public var sexPresentation: SexPresentation = .unspecified
    public var budget: PreferenceLevel = .any
    public var maintenance: PreferenceLevel = .any
    /// Answers for the recommendation engine (sent in `user_prefs`).
    public var preferences = UserPreferences()
    public var outputDirectory: URL
    public var performance: PerformanceMode = .standard
    /// App-side library id (hint; the engine generates its own `analysis_id`).
    public var libraryID: String?
    /// Additional engine options (forward compatibility; merged last, never overriding the above).
    public var extra: [String: JSONValue] = [:]

    public init(outputDirectory: URL) { self.outputDirectory = outputDirectory }

    /// `user_prefs` as the engine reads them: budget/maintenance (only when chosen — "any" is not in the
    /// engine vocabulary) plus every answered preference under its alias name.
    public var userPrefs: [String: JSONValue] {
        var prefs = preferences.wireValues
        if budget != .any { prefs["budget"] = .string(budget.rawValue) }
        if maintenance != .any { prefs["maintenance"] = .string(maintenance.rawValue) }
        return prefs
    }

    public var json: JSONValue {
        var o: [String: JSONValue] = [
            "sex_presentation": .string(sexPresentation.rawValue),
            "user_prefs": .object(userPrefs),
            "output_dir": .string(outputDirectory.path),
            "tta": .int(performance.ttaPasses),
        ]
        if let libraryID { o["library_id"] = .string(libraryID) }
        for (k, v) in extra where o[k] == nil { o[k] = v }
        return .object(o)
    }
}

public struct PingInfo: Decodable, Equatable, Sendable {
    public var version: String?
    public var modelsOK: Bool?
    public var registryOK: Bool?
    public var methodologyVersion: String?
    public var schemaVersion: String?
    public var details: [String: JSONValue]
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        version = c.string(["version", "engine_version"])
        modelsOK = c.bool("models_ok")
        registryOK = c.bool("registry_ok")
        methodologyVersion = c.string("methodology_version")
        schemaVersion = c.string("schema_version")
        details = (try? JSONValue(from: decoder))?.objectValue ?? [:]
    }
    public var isHealthy: Bool { modelsOK != false && registryOK != false }
}

/// Landmark corrections: input_id → landmark index → image-pixel position.
public struct LandmarkOverrides: Codable, Equatable, Sendable {
    /// Stored exactly in the RPC wire shape: `{input_id: {"index": [x, y]}}`.
    public private(set) var byInput: [String: [String: [Double]]] = [:]

    public init() {}

    public var isEmpty: Bool { byInput.values.allSatisfy { $0.isEmpty } }
    public var count: Int { byInput.values.reduce(0) { $0 + $1.count } }

    public mutating func set(inputID: String, index: Int, x: Double, y: Double) {
        byInput[inputID, default: [:]][String(index)] = [x, y]
    }

    public mutating func remove(inputID: String, index: Int) {
        byInput[inputID]?[String(index)] = nil
        if byInput[inputID]?.isEmpty == true { byInput[inputID] = nil }
    }

    public mutating func removeAll() { byInput.removeAll() }

    public func point(inputID: String, index: Int) -> (x: Double, y: Double)? {
        guard let p = byInput[inputID]?[String(index)], p.count >= 2 else { return nil }
        return (p[0], p[1])
    }

    public func indices(for inputID: String) -> [Int] {
        (byInput[inputID] ?? [:]).keys.compactMap { Int($0) }.sorted()
    }

    public var json: JSONValue {
        .object(byInput.mapValues { m in .object(m.mapValues { .array($0.map { .double($0) }) }) })
    }

    /// The engine's `overrides.json` layout (written by `recompute`; the app writes the same layout).
    public func fileJSON(analysisID: String?) -> JSONValue {
        var o: [String: JSONValue] = [
            "schema_version": .string("1.0"),
            "created_at": .string(ISO8601DateFormatter().string(from: Date())),
            "coordinates": .string("original-image pixels"),
            "landmark_overrides": json,
        ]
        if let analysisID { o["analysis_id"] = .string(analysisID) }
        return .object(o)
    }

    /// Same points (within `tolerance` px) for the same landmarks.
    public func matches(_ other: LandmarkOverrides, tolerance: Double = 1e-6) -> Bool {
        guard Set(byInput.keys.filter { byInput[$0]?.isEmpty == false })
                == Set(other.byInput.keys.filter { other.byInput[$0]?.isEmpty == false }) else { return false }
        for (iid, pts) in byInput {
            let o = other.byInput[iid] ?? [:]
            guard Set(pts.keys) == Set(o.keys) else { return false }
            for (k, p) in pts {
                guard let q = o[k], p.count >= 2, q.count >= 2,
                      abs(p[0] - q[0]) <= tolerance, abs(p[1] - q[1]) <= tolerance else { return false }
            }
        }
        return true
    }

    public init(from decoder: Decoder) throws {
        // Accept the engine's overrides.json ({"landmark_overrides": {...}, ...}), the wrapped form
        // {"by_input": {...}} and the bare wire form {input_id: {index: [x, y]}}.
        let raw = try JSONValue(from: decoder)
        let o = raw["landmark_overrides"]?.objectValue ?? raw["by_input"]?.objectValue ?? raw.objectValue ?? [:]
        for (inputID, v) in o {
            for (idx, p) in v.objectValue ?? [:] {
                let a = (p.arrayValue ?? []).compactMap { $0.doubleValue }
                if a.count >= 2, Int(idx) != nil { byInput[inputID, default: [:]][idx] = [a[0], a[1]] }
            }
        }
    }

    public func encode(to encoder: Encoder) throws {
        try json.encode(to: encoder)
    }
}

/// Response of `recompute`: either a full result or a partial patch (measurements/assessment/regions).
public struct RecomputeResponse: Sendable {
    public var raw: Data
    public var fullResult: AnalysisResult?
    public var measurements: [FaceMeasurement]
    public var assessment: Assessment?
    public var regions: [RegionReport]
    public var changedMeasurementIDs: [String]

    public init(raw: Data) throws {
        self.raw = raw
        let patch = try ContractDecoder.decode(Patch.self, from: raw)
        if patch.looksLikeFullResult { fullResult = try? AnalysisResult.decode(from: raw) } else { fullResult = nil }
        measurements = patch.measurements
        assessment = patch.assessment
        regions = patch.regions
        changedMeasurementIDs = patch.changed
    }

    /// Applies the response on top of `original`, returning the corrected result.
    public func applied(to original: AnalysisResult) -> AnalysisResult {
        if let full = fullResult { return full }
        var r = original
        if !measurements.isEmpty {
            var byID: [String: FaceMeasurement] = [:]
            for m in measurements { byID[m.id] = m }
            r.measurements = original.measurements.map { byID[$0.id] ?? $0 }
            let known = Set(original.measurements.map { $0.id })
            r.measurements += measurements.filter { !known.contains($0.id) }
        }
        if let a = assessment { r.assessment = a }
        if !regions.isEmpty { r.regions = regions }
        return r
    }

    private struct Patch: Decodable {
        var measurements: [FaceMeasurement]
        var assessment: Assessment?
        var regions: [RegionReport]
        var changed: [String]
        var looksLikeFullResult: Bool
        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: AnyKey.self)
            measurements = c.array(FaceMeasurement.self, "measurements")
            assessment = c.object(Assessment.self, "assessment")
            regions = c.array(RegionReport.self, "regions")
            let top = c.strings("changed_measurements")
            changed = top.isEmpty ? (c.json("manual_overrides")?["changed_measurements"]?.arrayValue ?? []).compactMap { $0.stringValue } : top
            looksLikeFullResult = c.contains(AnyKey("schema_version")) && c.contains(AnyKey("inputs"))
        }
    }
}

public enum ExportFormat: String, CaseIterable, Sendable, Identifiable {
    case pdf, json, html
    public var id: String { rawValue }
    public var label: String { rawValue.uppercased() }
}

/// Export privacy switches, mapped 1:1 to the engine's `report/privacy.py` keys (it rejects unknown keys).
/// Every key is always sent explicitly, so the engine's own defaults (which include landmarks and file
/// names) never apply silently.
public struct ExportPrivacy: Equatable, Sendable, Codable {
    public var includePhotos: Bool
    public var includeEXIF: Bool
    public var includeLandmarks: Bool
    public var includeSourceNames: Bool
    public init(includePhotos: Bool = false, includeEXIF: Bool = false,
                includeLandmarks: Bool = false, includeSourceNames: Bool = false) {
        self.includePhotos = includePhotos; self.includeEXIF = includeEXIF
        self.includeLandmarks = includeLandmarks; self.includeSourceNames = includeSourceNames
    }
    public static let engineKeys = ["include_photos", "include_exif", "include_landmarks", "include_source_names"]
    public var json: JSONValue {
        ["include_photos": .bool(includePhotos), "include_exif": .bool(includeEXIF),
         "include_landmarks": .bool(includeLandmarks), "include_source_names": .bool(includeSourceNames)]
    }
}

/// Output of `simulate` — always a labelled simulation, never fed back into analysis.
public struct SimulationOutput: Sendable, Equatable {
    public var path: String
    public var label: String
    public var notes: [String]
    public var comparePath: String? = nil
    public var educational: Bool = false
    public var warnings: [String] = []
}

/// Result of `quick_check` (capture-assistant fallback). Shape is tolerant.
public struct QuickCheckResult: Decodable, Sendable, Equatable {
    public var ok: Bool?
    public var overallLabel: String?
    public var issues: [QualityIssue]
    public var pose: Pose?
    public var faceDetected: Bool?
    public var raw: JSONValue
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        ok = c.bool("ok")
        let q = c.json("quality")
        overallLabel = c.string("overall_label") ?? q?["overall_label"]?.stringValue
        var issues = c.array(QualityIssue.self, "issues")
        if issues.isEmpty, let qi = q?["issues"], let decoded = try? qi.decode(LossyArray<QualityIssue>.self) {
            issues = decoded.elements
        }
        self.issues = issues
        pose = c.object(Pose.self, "pose")
        faceDetected = c.bool("face_detected")
        raw = (try? JSONValue(from: decoder)) ?? .null
    }
}

public struct AnalyzeResponse: Sendable {
    public var result: AnalysisResult
    /// The exact `result` JSON bytes as returned by the engine (written to `result.json`).
    public var rawResult: Data
}

public extension EngineClient {
    func ping(timeout: TimeInterval? = nil) async throws -> PingInfo {
        try await call("ping", params: nil, as: PingInfo.self, timeout: timeout ?? configuration.startupTimeout)
    }

    /// Runs an analysis. Progress notifications are delivered to `onProgress` (on an arbitrary
    /// thread). Cancelling the calling Task cancels the analysis in the engine.
    func analyze(inputs: [URL], options: AnalyzeOptions,
                 onProgress: @escaping ProgressHandler) async throws -> AnalyzeResponse {
        let params: JSONValue = [
            "inputs": .array(inputs.map { .string($0.path) }),
            "options": options.json,
        ]
        let line = try await callRaw("analyze", params: params, timeout: configuration.analyzeInactivityTimeout,
                                     resetsOnProgress: true, hardCancel: true, onProgress: onProgress)
        let raw = try RPCResultExtractor.resultData(fromResponseLine: line)
        do {
            let result = try AnalysisResult.decode(from: raw)
            return AnalyzeResponse(result: result, rawResult: raw)
        } catch {
            throw EngineError.invalidResponse("analysis result: \(error)")
        }
    }

    func recompute(analysisDirectory: URL, overrides: LandmarkOverrides) async throws -> RecomputeResponse {
        let params: JSONValue = [
            "analysis_dir": .string(analysisDirectory.path),
            "landmark_overrides": overrides.json,
        ]
        let line = try await callRaw("recompute", params: params, timeout: 300, resetsOnProgress: true)
        let raw = try RPCResultExtractor.resultData(fromResponseLine: line)
        do { return try RecomputeResponse(raw: raw) } catch { throw EngineError.invalidResponse("recompute: \(error)") }
    }

    func simulate(analysisDirectory: URL, inputID: String, kind: String, params: JSONValue) async throws -> SimulationOutput {
        let p: JSONValue = [
            "analysis_dir": .string(analysisDirectory.path),
            "input_id": .string(inputID),
            "kind": .string(kind),
            "params": params,
        ]
        let line = try await callRaw("simulate", params: p, timeout: 300, resetsOnProgress: true)
        let raw = try RPCResultExtractor.resultData(fromResponseLine: line)
        let v = try ContractDecoder.decode(JSONValue.self, from: raw)
        guard let path = v.stringValue ?? v["path"]?.stringValue ?? v["output_path"]?.stringValue else {
            throw EngineError.invalidResponse("simulate: no output path")
        }
        let notes: [String] = (v["notes"] ?? v["caveats"])?.arrayValue?.compactMap { $0.stringValue }
            ?? [(v["notes"] ?? v["caveats"])?.stringValue].compactMap { $0 }
        return SimulationOutput(path: path, label: v["label"]?.stringValue ?? "Simulation", notes: notes,
                                comparePath: v["compare_path"]?.stringValue, educational: v["educational"]?.boolValue ?? false,
                                warnings: (v["warnings"]?.arrayValue ?? []).compactMap { $0.stringValue })
    }

    /// Simulation kinds, parameter specs and availability (`simulate {kind: "capabilities"}`; no analysis needed).
    func simulationCapabilities() async throws -> SimulationCapabilities {
        let line = try await callRaw("simulate", params: ["kind": "capabilities"], timeout: 60)
        let raw = try RPCResultExtractor.resultData(fromResponseLine: line)
        do { return try SimulationCapabilities.decode(from: raw) } catch {
            throw EngineError.invalidResponse("simulate capabilities: \(error)")
        }
    }

    /// `photos` maps input ids to local image files (the app keeps the photos; the engine only has
    /// the analysis folder). Sent only when photos are to be included.
    func export(analysisDirectory: URL, format: ExportFormat, privacy: ExportPrivacy,
                photos: [String: URL] = [:]) async throws -> String {
        var p: JSONValue = [
            "analysis_dir": .string(analysisDirectory.path),
            "format": .string(format.rawValue),
            "privacy": privacy.json,
        ]
        if privacy.includePhotos, !photos.isEmpty, case .object(var o) = p {
            o["photos"] = .object(photos.mapValues { .string($0.path) })
            p = .object(o)
        }
        let line = try await callRaw("export", params: p, timeout: 300, resetsOnProgress: true)
        let raw = try RPCResultExtractor.resultData(fromResponseLine: line)
        let v = try ContractDecoder.decode(JSONValue.self, from: raw)
        guard let path = v.stringValue ?? v["path"]?.stringValue else {
            throw EngineError.invalidResponse("export: no output path")
        }
        return path
    }

    func photoLab(paths: [URL]) async throws -> JSONValue {
        let p: JSONValue = ["paths": .array(paths.map { .string($0.path) })]
        let line = try await callRaw("photo_lab", params: p, timeout: 600, resetsOnProgress: true)
        let raw = try RPCResultExtractor.resultData(fromResponseLine: line)
        return try ContractDecoder.decode(JSONValue.self, from: raw)
    }

    func quickCheck(path: URL, timeout: TimeInterval = 30) async throws -> QuickCheckResult {
        try await call("quick_check", params: ["path": .string(path.path)], as: QuickCheckResult.self, timeout: timeout)
    }
}
