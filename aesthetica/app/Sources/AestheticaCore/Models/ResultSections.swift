import Foundation

// Additional result sections emitted by the engine (2026-12-02 outputs): profile analysis, video frame
// selection, fusion report, capture plan, score uncertainty / reference percentiles. All tolerant.

// MARK: - Score framing (D-011)

public struct UncertaintyBreakdown: Decodable, Equatable, Sendable {
    public struct Part: Equatable, Sendable, Identifiable {
        public var name: String
        public var sd: Double?
        public var share: Double?
        public var id: String { name }
    }
    public var sdTotal: Double?
    public var parts: [Part]
    public var dominant: String?
    public var retakeWouldHelp: Bool?
    public var explanation: String?

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        sdTotal = c.double("sd_total")
        let sds = c.json("components_sd")?.objectValue ?? [:]
        let shares = c.json("variance_shares")?.objectValue ?? [:]
        var names = Set(sds.keys)
        names.formUnion(shares.keys)
        parts = names.sorted().map { Part(name: $0, sd: sds[$0]?.doubleValue, share: shares[$0]?.doubleValue) }
            .sorted { ($0.share ?? 0) > ($1.share ?? 0) }
        dominant = c.string("dominant")
        retakeWouldHelp = c.bool("retake_photos_would_help")
        explanation = c.string("explanation")
    }
}

public struct ReferencePercentile: Equatable, Sendable, Identifiable {
    public var panel: String
    public var value: Double?
    public var beyond: String?
    public var n: Int?
    public var text: String?
    public var id: String { panel }

    /// Display name of a panel key: "london" → "London", "3dsk" → "3DSK".
    public var panelName: String {
        if panel.contains(where: { $0.isNumber }) { return panel.uppercased() }
        return panel.replacingOccurrences(of: "_", with: " ").capitalizedFirst
    }

    static func parse(_ v: JSONValue?) -> [ReferencePercentile] {
        guard let o = v?.objectValue else { return [] }
        return o.keys.sorted().compactMap { k in
            guard let e = o[k] else { return nil }
            if let d = e.doubleValue, e.objectValue == nil { return ReferencePercentile(panel: k, value: d, beyond: nil, n: nil, text: nil) }
            return ReferencePercentile(panel: k, value: e["value"]?.doubleValue, beyond: e["beyond"]?.stringValue,
                                       n: e["n"]?.intValue, text: e["text"]?.stringValue)
        }
    }
}

public struct RaterRange: Decodable, Equatable, Sendable {
    public var q10: Double?
    public var q90: Double?
    public var text: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        q10 = c.double("q10"); q90 = c.double("q90"); text = c.string("text")
    }
}

public struct TierLabel: Equatable, Sendable {
    public var neutral: String
    public var community: String?
}

// MARK: - Profile (lateral) analysis

public struct ProfileLandmark: Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String?
    public var x: Double
    public var y: Double
    public var sdAlong: Double?
    public var fidelity: String?
    public var onSilhouette: Bool?
}

public struct ProfileAnalysis: Decodable, Equatable, Sendable {
    public var status: String
    public var used: Bool
    public var note: String?
    public var facing: String?
    public var facingConfidence: Double?
    public var headPitch: Double?
    /// Silhouette polyline in image pixels.
    public var silhouette: [LandmarkPoint]
    public var landmarks: [ProfileLandmark]
    public var measurements: [FaceMeasurement]
    public var qualityIssues: [QualityIssue]
    public var reasons: [String]

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        status = c.string("status") ?? "unknown"
        used = c.bool("used") ?? false
        note = c.string("note")
        facing = c.string("facing")
        facingConfidence = c.double("facing_confidence")
        headPitch = c.json("head_pitch")?["deg"]?.doubleValue ?? c.double("head_pitch")
        silhouette = (c.json("silhouette_px")?.arrayValue ?? []).compactMap { p in
            guard let a = p.arrayValue, a.count >= 2, let x = a[0].doubleValue, let y = a[1].doubleValue else { return nil }
            return LandmarkPoint(x: x, y: y)
        }
        var lms: [ProfileLandmark] = []
        for (k, v) in c.json("landmarks")?.objectValue ?? [:] {
            guard let xy = v["xy"]?.arrayValue, xy.count >= 2, let x = xy[0].doubleValue, let y = xy[1].doubleValue else { continue }
            lms.append(ProfileLandmark(id: v["id"]?.stringValue ?? k, name: v["name"]?.stringValue, x: x, y: y,
                                       sdAlong: v["sd_along_px"]?.doubleValue, fidelity: v["fidelity"]?.stringValue,
                                       onSilhouette: v["on_silhouette"]?.boolValue))
        }
        landmarks = lms.sorted { $0.id < $1.id }
        measurements = c.array(FaceMeasurement.self, "measurements")
        qualityIssues = c.array(QualityIssue.self, "quality_issues")
        reasons = c.strings("reasons")
    }

    public var wasAnalyzed: Bool { status == "analyzed" }
}

/// Video provenance of a frame input (`inputs[].video`).
public struct VideoFrameInfo: Decodable, Equatable, Sendable {
    public var videoID: String?
    public var fps: Double?
    public var selectionReason: String?
    public var bin: String?
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        videoID = c.string("video_id")
        fps = c.double("fps")
        let sel = c.json("selection")
        selectionReason = sel?["reason"]?.stringValue
        bin = sel?["bin"]?.stringValue
    }
}

// MARK: - Fusion report

public struct FusionInput: Decodable, Equatable, Sendable, Identifiable {
    public var inputID: String
    public var label: String?
    public var viewClass: String?
    public var yaw: Double?
    public var nUsed: Int
    public var nExcludedView: Int
    public var nExcludedQuality: Int
    public var nOutlier: Int
    public var meanWeight: Double?
    public var mostInformativeFor: [String]
    public var id: String { inputID }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        inputID = c.string("input_id") ?? "?"
        label = c.string("label")
        viewClass = c.string("view_class")
        yaw = c.double("yaw")
        nUsed = c.int("n_used") ?? 0
        nExcludedView = c.int("n_excluded_view") ?? 0
        nExcludedQuality = c.int("n_excluded_quality") ?? 0
        nOutlier = c.int("n_outlier") ?? 0
        meanWeight = c.double("mean_weight_when_used")
        mostInformativeFor = c.strings("most_informative_for")
    }

    public var nExcluded: Int { nExcludedView + nExcludedQuality + nOutlier }
}

public struct FusionReport: Decodable, Equatable, Sendable {
    public var method: String?
    public var inputs: [FusionInput]
    public var agree: [String]
    public var vary: [String]
    /// Outlier entries (shape not fixed): rendered as text.
    public var outliers: [String]
    public var mostInformative: [String: String]
    public var identityWarnings: [String]
    public var summary: [String]
    public var note: String?

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        method = c.string("method")
        inputs = c.array(FusionInput.self, "inputs")
        agree = c.strings("agree")
        vary = c.strings("vary")
        outliers = (c.json("outliers")?.arrayValue ?? []).map { o in
            if let s = o.stringValue { return s }
            let id = (o["measurement_id"] ?? o["measurement"] ?? o["id"])?.stringValue
            let input = o["input_id"]?.stringValue
            let why = (o["reason"] ?? o["cause"])?.stringValue
            let parts = [id, input.map { "in \($0)" }, why].compactMap { $0 }
            return parts.isEmpty ? o.displayString : parts.joined(separator: " — ")
        }
        var mi: [String: String] = [:]
        for (k, v) in c.json("most_informative")?.objectValue ?? [:] { if let s = v.stringValue { mi[k] = s } }
        mostInformative = mi
        let ic = c.json("identity_check")
        identityWarnings = (ic?["warnings"]?.arrayValue ?? []).compactMap { $0.stringValue ?? $0.displayString }
        summary = c.strings("summary")
        note = c.string("note")
    }

    public var isEmpty: Bool { inputs.isEmpty && summary.isEmpty }
}

// MARK: - Videos

public struct SelectedVideoFrame: Decodable, Equatable, Sendable, Identifiable {
    public var frameIndex: Int
    public var timestamp: Double?
    public var bin: String?
    public var reason: String?
    public var quality: Double?
    public var yaw: Double?
    public var pitch: Double?
    public var refinedFrom: Int?
    public var id: Int { frameIndex }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        frameIndex = c.int("frame_index") ?? c.int("index") ?? 0
        timestamp = c.double("timestamp_s") ?? c.double("t")
        bin = c.string("bin")
        reason = c.string("reason")
        quality = c.double("quality")
        yaw = c.double("yaw")
        pitch = c.double("pitch")
        refinedFrom = c.int("refined_from")
    }

    /// "0:02.3"
    public var timecode: String? {
        guard let t = timestamp, t.isFinite, t >= 0 else { return nil }
        let minutes = Int(t) / 60
        let seconds = t - Double(minutes * 60)
        return String(format: "%d:%04.1f", minutes, seconds)
    }
}

public struct VideoReport: Decodable, Equatable, Sendable, Identifiable {
    public var videoID: String
    public var sourceName: String?
    public var fps: Double?
    public var duration: Double?
    public var frameCount: Int?
    public var selected: [SelectedVideoFrame]
    public var selectedInputIDs: [String]
    public var notes: [String]
    /// bin → (candidates, selected)
    public var coverage: [(bin: String, candidates: Int, selected: Int)]
    public var id: String { videoID }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        videoID = c.string("video_id") ?? "video"
        sourceName = c.string("source_name")
        let meta = c.json("meta")
        fps = meta?["fps"]?.doubleValue
        duration = meta?["duration_s"]?.doubleValue
        frameCount = meta?["n_frames"]?.intValue
        let sel = c.json("selection")
        var frames: [SelectedVideoFrame] = []
        if let arr = sel?["selected"], let decoded = try? arr.decode(LossyArray<SelectedVideoFrame>.self) {
            frames = decoded.elements
        }
        selected = frames.sorted { $0.frameIndex < $1.frameIndex }
        selectedInputIDs = c.strings("selected_input_ids")
        notes = (sel?["notes"]?.arrayValue ?? []).compactMap { $0.stringValue }
        var cov: [(bin: String, candidates: Int, selected: Int)] = []
        for (k, v) in sel?["coverage"]?.objectValue ?? [:] {
            cov.append((bin: k, candidates: v["n_candidates"]?.intValue ?? 0, selected: v["n_selected"]?.intValue ?? 0))
        }
        coverage = cov.sorted { $0.bin < $1.bin }
    }

    public static func == (a: VideoReport, b: VideoReport) -> Bool {
        a.videoID == b.videoID && a.selected == b.selected && a.selectedInputIDs == b.selectedInputIDs && a.notes == b.notes
    }

    /// The frame input id ("vid0_f00008") that corresponds to a selected frame, if the engine analysed it.
    public func inputID(for frame: SelectedVideoFrame) -> String? {
        let candidates = [frame.frameIndex] + (frame.refinedFrom.map { [$0] } ?? [])
        for id in selectedInputIDs {
            if let n = Int(id.split(separator: "f").last ?? ""), candidates.contains(n) { return id }
        }
        // Refined frames: the engine may pick a neighbouring frame.
        return selectedInputIDs.min { a, b in
            abs((Int(a.split(separator: "f").last ?? "") ?? 0) - frame.frameIndex)
                < abs((Int(b.split(separator: "f").last ?? "") ?? 0) - frame.frameIndex)
        }
    }
}

// MARK: - Capture plan (guidance item `capture_plan`)

public struct CapturePlanView: Decodable, Equatable, Sendable, Identifiable {
    public var id: String
    /// Engine convention: + = subject turned to THEIR left.
    public var targetYaw: Double
    public var yawTolerance: Double
    public var acceptTolerance: Double?
    public var pitchTolerance: Double?
    public var burst: Int?
    public var required: Bool
    public var status: String?
    public var reason: String?
    public var expression: String?
    public var primaryMeasurements: String?

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        id = c.string("id") ?? "view"
        targetYaw = c.double("target_yaw_deg") ?? 0
        yawTolerance = c.double("yaw_tol_deg") ?? 5
        acceptTolerance = c.double("accept_tol_deg")
        pitchTolerance = c.double("pitch_tol_deg")
        burst = c.int("burst")
        required = c.bool("required") ?? false
        status = c.string("status")
        reason = c.string("reason")
        expression = c.string("expression")
        primaryMeasurements = c.string("primary_measurements")
    }

    public var title: String {
        var t = id.replacingOccurrences(of: "_", with: " ").capitalizedFirst
        if let e = expression { t += " (\(e))" }
        return t
    }
}

public struct CapturePlan: Decodable, Equatable, Sendable {
    public var version: String?
    public var views: [CapturePlanView]
    public var checklist: [String]
    public var distanceTarget: Double?
    public var distanceOKMin: Double?
    public var distanceBlockBelow: Double?
    public var rollMax: Double?
    public var ipdPreferredMin: Double?
    public var ipdHardMin: Double?
    public var holdSeconds: Double?
    public var lightingRatioRange: ClosedInterval?
    public var videoRecommended: Bool?
    public var videoProtocol: String?
    public var rotateWholeBody: Bool?
    public var pitchCalibration: String?

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        version = c.string("version")
        views = c.array(CapturePlanView.self, "views")
        checklist = c.strings("pre_capture_checklist")
        let g = c.json("gates")
        let dist = g?["distance_m"] ?? c.json("setup")?["distance_m"]
        distanceTarget = dist?["target"]?.doubleValue
        distanceOKMin = dist?["ok_min"]?.doubleValue
        distanceBlockBelow = dist?["block_below"]?.doubleValue
        rollMax = g?["roll_deg"]?["max"]?.doubleValue
        ipdPreferredMin = g?["ipd_px"]?["preferred_min"]?.doubleValue
        ipdHardMin = g?["ipd_px"]?["hard_min"]?.doubleValue
        holdSeconds = (g?["stability"]?["hold_s"] ?? g?["stability"]?["hold_seconds"])?.doubleValue
        lightingRatioRange = g?["lighting_balance"]?["lr_cheek_ratio_range"].flatMap(ClosedInterval.init(json:))
        let video = c.json("video_option")
        videoRecommended = video?["recommended"]?.boolValue
        videoProtocol = video?["protocol"]?.stringValue
        rotateWholeBody = c.bool("rotate_whole_body")
        pitchCalibration = c.json("pitch_calibration")?["procedure"]?.stringValue
    }
}
