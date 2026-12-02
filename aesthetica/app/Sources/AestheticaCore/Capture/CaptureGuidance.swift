import Foundation

// Capture-assistant decision logic. The app measures each camera frame with Apple Vision and
// feeds a `CaptureFrameSample` here; this file decides what the user should adjust and when a
// frame is good enough to capture. Kept Foundation-only so it is unit-tested on every platform.
//
// Sign conventions (match the engine, docs/ARCHITECTURE.md §3):
//   yaw   + = subject turned to THEIR left (camera sees more of their right cheek)
//   pitch + = chin up
//   roll  + = head tilted toward the subject's LEFT shoulder
// Image coordinates: unmirrored camera image, normalised 0…1, origin top-left.
//
// Thresholds are provisional engineering defaults (see app/README.md); they should be aligned with
// the photography team's capture protocol (research/photography) once it is finalised.

public struct CaptureRect: Equatable, Sendable {
    public var x: Double, y: Double, width: Double, height: Double
    public init(x: Double, y: Double, width: Double, height: Double) {
        self.x = x; self.y = y; self.width = width; self.height = height
    }
    public var midX: Double { x + width / 2 }
    public var midY: Double { y + height / 2 }
}

public struct CaptureFrameSample: Equatable, Sendable {
    public var timestamp: TimeInterval
    public var faceCount: Int
    public var faceRect: CaptureRect?
    public var yaw: Double?
    public var pitch: Double?
    public var roll: Double?
    /// Apple Vision face-capture quality, 0…1 (relative; only meaningful between frames of one session).
    public var captureQuality: Double?
    /// Mean luma of the face region, 0…1.
    public var faceLuma: Double?
    /// Mean luma of the subject's left / right half of the face, 0…1.
    public var faceLumaSubjectLeft: Double?
    public var faceLumaSubjectRight: Double?
    /// Distance between pupil centres in pixels (for distance estimation).
    public var interPupilPixels: Double?
    public var imageWidthPixels: Double
    public var imageHeightPixels: Double

    public init(timestamp: TimeInterval, faceCount: Int, faceRect: CaptureRect?, yaw: Double?, pitch: Double?,
                roll: Double?, captureQuality: Double? = nil, faceLuma: Double? = nil,
                faceLumaSubjectLeft: Double? = nil, faceLumaSubjectRight: Double? = nil,
                interPupilPixels: Double? = nil, imageWidthPixels: Double, imageHeightPixels: Double) {
        self.timestamp = timestamp; self.faceCount = faceCount; self.faceRect = faceRect
        self.yaw = yaw; self.pitch = pitch; self.roll = roll; self.captureQuality = captureQuality
        self.faceLuma = faceLuma; self.faceLumaSubjectLeft = faceLumaSubjectLeft
        self.faceLumaSubjectRight = faceLumaSubjectRight; self.interPupilPixels = interPupilPixels
        self.imageWidthPixels = imageWidthPixels; self.imageHeightPixels = imageHeightPixels
    }
}

/// Views of the guided multi-view sequence. Named by the side of the face that is visible.
public enum CaptureTarget: String, CaseIterable, Codable, Identifiable, Sendable {
    case frontal
    case threeQuarterLeftSide
    case threeQuarterRightSide
    case profileLeftSide
    case profileRightSide

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .frontal: return "Frontal"
        case .threeQuarterLeftSide: return "¾ view — left side"
        case .threeQuarterRightSide: return "¾ view — right side"
        case .profileLeftSide: return "Profile — left side"
        case .profileRightSide: return "Profile — right side"
        }
    }

    public var instruction: String {
        switch self {
        case .frontal: return "Look straight into the camera with a relaxed, neutral expression."
        case .threeQuarterLeftSide: return "Turn your head to your right until your left cheek faces the camera (about 30°)."
        case .threeQuarterRightSide: return "Turn your head to your left until your right cheek faces the camera (about 30°)."
        case .profileLeftSide: return "Turn your head fully to your right so the camera sees your left profile."
        case .profileRightSide: return "Turn your head fully to your left so the camera sees your right profile."
        }
    }

    /// Target yaw in degrees (+ = turned to the subject's left). Fallback values when the engine has not
    /// provided a capture plan: ¾ views at ~30° (frontal measurements are excluded from 35°, while the
    /// multi-view 3-D fit benefits up to ~40°); profiles aim at 85° and accept ≥ 80°.
    public var targetYaw: Double {
        switch self {
        case .frontal: return 0
        case .threeQuarterLeftSide: return -30
        case .threeQuarterRightSide: return 30
        case .profileLeftSide: return -85
        case .profileRightSide: return 85
        }
    }

    public var yawTolerance: Double {
        switch self {
        case .frontal: return 5
        case .threeQuarterLeftSide, .threeQuarterRightSide: return 4
        case .profileLeftSide, .profileRightSide: return 5
        }
    }

    /// Face detectors become unreliable near profile; these views fall back to timer capture.
    public var isProfile: Bool { self == .profileLeftSide || self == .profileRightSide }

    public var fileStem: String {
        switch self {
        case .frontal: return "frontal"
        case .threeQuarterLeftSide: return "three_quarter_left_side"
        case .threeQuarterRightSide: return "three_quarter_right_side"
        case .profileLeftSide: return "profile_left_side"
        case .profileRightSide: return "profile_right_side"
        }
    }
}

public struct CaptureCriteria: Equatable, Sendable {
    public var pitchTolerance: Double = 8
    public var rollTolerance: Double = 4
    /// Minimum camera distance (perspective distortion grows quickly below ~1 m).
    public var minDistanceMeters: Double = 0.9
    /// Face box wider than this fraction of the frame is too close / cropped.
    public var maxFaceWidthFraction: Double = 0.6
    /// Advisory: below this face width (px) landmark precision drops.
    public var minFaceWidthPixels: Double = 180
    public var horizontalCenterTolerance: Double = 0.18
    public var targetCenterY: Double = 0.45
    public var verticalCenterTolerance: Double = 0.2
    public var minLuma: Double = 0.22
    public var maxLuma: Double = 0.85
    /// Brighter/darker half ratio above which lighting is called uneven.
    public var maxSideLumaRatio: Double = 1.6
    public var minCaptureQuality: Double = 0.25
    public var stillnessWindow: TimeInterval = 0.7
    public var maxCenterMotion: Double = 0.015
    public var maxAngularMotion: Double = 3
    public var autoCaptureDwell: TimeInterval = 1.0
    public var assumedInterPupilMillimetres: Double = 63
    /// Advisory: below this distance a "move back if you can" hint is shown (blocking below `minDistanceMeters`).
    public var warnDistanceMeters: Double? = nil
    /// Inter-pupil distance in pixels: advisory below `preferred`, blocking below `hard`.
    public var minInterPupilPixelsPreferred: Double? = nil
    public var minInterPupilPixelsHard: Double? = nil
    public init() {}

    /// Applies the engine's capture-plan gates (guidance `capture_plan.gates`); missing gates keep defaults.
    public mutating func apply(_ plan: CapturePlan) {
        if let r = plan.rollMax { rollTolerance = r }
        if let b = plan.distanceBlockBelow { minDistanceMeters = b }
        if let w = plan.distanceOKMin { warnDistanceMeters = w }
        if let p = plan.ipdPreferredMin { minInterPupilPixelsPreferred = p }
        if let h = plan.ipdHardMin { minInterPupilPixelsHard = h }
        if let hold = plan.holdSeconds, hold > 0 { autoCaptureDwell = hold }
        if let range = plan.lightingRatioRange, range.lo > 0 { maxSideLumaRatio = max(range.hi, 1 / range.lo) }
    }
}

/// One step of the guided capture sequence: the built-in defaults or a view of the engine's capture plan.
public struct CaptureStep: Identifiable, Equatable, Sendable {
    public var id: String
    public var title: String
    public var instruction: String
    /// + = subject turned to THEIR left (engine convention).
    public var targetYaw: Double
    public var yawTolerance: Double
    public var pitchTolerance: Double?
    public var required: Bool
    /// Engine status for this view ("have", "retake", "recommended", …) and why.
    public var status: String?
    public var reason: String?
    public var burst: Int?
    public var fileStem: String

    public var isProfile: Bool { abs(targetYaw) >= 60 }

    public init(target: CaptureTarget) {
        id = target.rawValue
        title = target.title
        instruction = target.instruction
        targetYaw = target.targetYaw
        yawTolerance = target.yawTolerance
        pitchTolerance = nil
        required = target == .frontal
        status = nil
        reason = nil
        burst = nil
        fileStem = target.fileStem
    }

    public init(planView v: CapturePlanView, rotateWholeBody: Bool = false) {
        id = v.id
        title = v.title
        targetYaw = v.targetYaw
        // Accept within the plan's accept tolerance (the tighter yaw_tol is the aim).
        yawTolerance = max(v.acceptTolerance ?? v.yawTolerance, v.yawTolerance)
        pitchTolerance = v.pitchTolerance
        required = v.required
        status = v.status
        reason = v.reason
        burst = v.burst
        fileStem = v.id.filter { $0.isLetter || $0.isNumber || $0 == "_" }
        let turn = rotateWholeBody ? "Turn your whole body" : "Turn your head"
        let degrees = Int(abs(v.targetYaw).rounded())
        let side = v.targetYaw > 0 ? "left" : "right"
        var text: String
        switch abs(v.targetYaw) {
        case ..<10: text = "Face the camera squarely, eyes on the lens."
        case ..<60: text = "\(turn) about \(degrees)° to your \(side)."
        default: text = "\(turn) to your \(side) until the camera sees your profile (about \(degrees)°)."
        }
        if let e = v.expression { text += " Expression: \(e)." } else if abs(v.targetYaw) < 10 { text += " Relaxed, neutral expression." }
        instruction = text
    }

    /// Steps from the engine's capture plan (required first, then by expected value as listed), or the defaults.
    public static func steps(from plan: CapturePlan?) -> [CaptureStep] {
        guard let plan, !plan.views.isEmpty else { return CaptureTarget.allCases.map { CaptureStep(target: $0) } }
        let views = plan.views.enumerated().sorted { a, b in
            if a.element.required != b.element.required { return a.element.required }
            return a.offset < b.offset
        }.map { $0.element }
        return views.map { CaptureStep(planView: $0, rotateWholeBody: plan.rotateWholeBody ?? false) }
    }
}

public struct CaptureAdjustment: Identifiable, Equatable, Sendable {
    public enum Kind: String, Sendable {
        case noFace, multipleFaces, tooDark, tooBright, unevenLight, moveBack, moveCloser
        case moveLeft, moveRight, cameraUp, cameraDown, turnLeft, turnRight, chinUp, chinDown
        case tiltLeft, tiltRight, holdStill, lowQuality, lowResolution, profileTimer
    }
    public var kind: Kind
    public var message: String
    /// Blocking adjustments prevent (auto-)capture; advisory ones are shown but don't block.
    public var blocking: Bool
    public var id: String { kind.rawValue }

    /// SF Symbol name for the UI.
    public var symbolName: String {
        switch kind {
        case .noFace: return "faceid"
        case .multipleFaces: return "person.2.fill"
        case .tooDark: return "moon.fill"
        case .tooBright: return "sun.max.fill"
        case .unevenLight: return "circle.lefthalf.filled"
        case .moveBack: return "arrow.down.right.and.arrow.up.left"
        case .moveCloser: return "arrow.up.left.and.arrow.down.right"
        case .moveLeft: return "arrow.left"
        case .moveRight: return "arrow.right"
        case .cameraUp: return "arrow.up"
        case .cameraDown: return "arrow.down"
        case .turnLeft: return "arrow.turn.up.left"
        case .turnRight: return "arrow.turn.up.right"
        case .chinUp: return "chevron.up"
        case .chinDown: return "chevron.down"
        case .tiltLeft: return "arrow.counterclockwise"
        case .tiltRight: return "arrow.clockwise"
        case .holdStill: return "hand.raised.fill"
        case .lowQuality: return "exclamationmark.triangle"
        case .lowResolution: return "photo"
        case .profileTimer: return "timer"
        }
    }
}

public struct CaptureEvaluation: Equatable, Sendable {
    public var adjustments: [CaptureAdjustment]
    public var isReady: Bool
    /// How long the frame has continuously been ready.
    public var readyDuration: TimeInterval
    public var shouldAutoCapture: Bool
    public var estimatedDistanceMeters: Double?
    public var yawError: Double?
    /// 0…1 share of satisfied checks (for a progress ring).
    public var score: Double

    public var primaryMessage: String {
        adjustments.first(where: { $0.blocking })?.message ?? (isReady ? "Hold still — looks good." : adjustments.first?.message ?? "")
    }
}

/// Stateful evaluator (keeps a short history for stillness and auto-capture dwell time).
public final class CaptureGuide {
    public var criteria: CaptureCriteria
    public var horizontalFOVDegrees: Double
    private var history: [CaptureFrameSample] = []
    private var readySince: TimeInterval?

    public init(criteria: CaptureCriteria = CaptureCriteria(), horizontalFOVDegrees: Double = 70) {
        self.criteria = criteria
        self.horizontalFOVDegrees = horizontalFOVDegrees
    }

    public func reset() { history.removeAll(); readySince = nil }

    /// Distance from inter-pupil distance and the camera's horizontal field of view (pinhole model).
    public func estimateDistance(_ s: CaptureFrameSample) -> Double? {
        guard let ipd = s.interPupilPixels, ipd > 1, s.imageWidthPixels > 0 else { return nil }
        let yawRad = (s.yaw ?? 0) * .pi / 180
        guard abs(yawRad) < 1.0 else { return nil }   // foreshortening too strong beyond ~57°
        let correctedIPD = ipd / max(cos(yawRad), 0.5)
        let fovRad = horizontalFOVDegrees * .pi / 180
        let fPx = (s.imageWidthPixels / 2) / tan(fovRad / 2)
        return (criteria.assumedInterPupilMillimetres / 1000) * fPx / correctedIPD
    }

    public func evaluate(_ s: CaptureFrameSample, target: CaptureTarget, autoCaptureEnabled: Bool) -> CaptureEvaluation {
        evaluate(s, step: CaptureStep(target: target), autoCaptureEnabled: autoCaptureEnabled)
    }

    public func evaluate(_ s: CaptureFrameSample, step target: CaptureStep, autoCaptureEnabled: Bool) -> CaptureEvaluation {
        history.append(s)
        history.removeAll { s.timestamp - $0.timestamp > max(criteria.stillnessWindow, 0.1) * 2 }
        var adj: [CaptureAdjustment] = []
        var checks = 0, passed = 0
        func check(_ ok: Bool) { checks += 1; if ok { passed += 1 } }
        let c = criteria

        // Face presence.
        if s.faceCount == 0 || s.faceRect == nil {
            if target.isProfile {
                adj.append(.init(kind: .profileTimer, message: "Face detection is unreliable in profile. Use the timer capture and keep your head level.", blocking: true))
            } else {
                adj.append(.init(kind: .noFace, message: "No face found. Face the camera and make sure your face is well lit.", blocking: true))
            }
            readySince = nil
            return CaptureEvaluation(adjustments: adj, isReady: false, readyDuration: 0, shouldAutoCapture: false,
                                     estimatedDistanceMeters: nil, yawError: nil, score: 0)
        }
        if s.faceCount > 1 {
            adj.append(.init(kind: .multipleFaces, message: "More than one face is visible. Make sure only you are in the frame.", blocking: true))
        }
        check(s.faceCount == 1)
        let rect = s.faceRect!

        // Exposure.
        if let l = s.faceLuma {
            if l < c.minLuma {
                adj.append(.init(kind: .tooDark, message: "Your face is too dark. Face a window or add soft light in front of you.", blocking: true))
            } else if l > c.maxLuma {
                adj.append(.init(kind: .tooBright, message: "Your face is overexposed. Move away from direct light or reduce brightness.", blocking: true))
            }
            check(l >= c.minLuma && l <= c.maxLuma)
        }
        if let left = s.faceLumaSubjectLeft, let right = s.faceLumaSubjectRight, min(left, right) > 0.01 {
            let ratio = max(left, right) / min(left, right)
            if ratio > c.maxSideLumaRatio {
                let brighter = left > right ? "left" : "right"
                adj.append(.init(kind: .unevenLight,
                                 message: "Lighting is uneven (brighter on your \(brighter) side). Face the light source so both sides are lit evenly.",
                                 blocking: ratio > c.maxSideLumaRatio * 1.4))
            }
            check(ratio <= c.maxSideLumaRatio)
        }

        // Distance / framing.
        let distance = estimateDistance(s)
        let tooCloseByDistance = (distance.map { $0 < c.minDistanceMeters } ?? false) && !target.isProfile
        let tooCloseByFraming = rect.width > c.maxFaceWidthFraction
        if tooCloseByDistance || tooCloseByFraming {
            let msg = tooCloseByDistance
                ? String(format: "Move back (or move the camera further away): about %.1f m now, at least %.1f m reduces close-range distortion.", distance ?? 0, c.minDistanceMeters)
                : "Move back — your face fills too much of the frame."
            adj.append(.init(kind: .moveBack, message: msg, blocking: true))
        } else if let warn = c.warnDistanceMeters, let d = distance, d < warn, !target.isProfile {
            adj.append(.init(kind: .moveBack,
                             message: String(format: "If you can, move back to about %.1f m and zoom in (now ≈ %.1f m): less nose/midface enlargement.", warn, d),
                             blocking: false))
        }
        check(!(tooCloseByDistance || tooCloseByFraming))
        if let ipd = s.interPupilPixels, !target.isProfile {
            if let hard = c.minInterPupilPixelsHard, ipd < hard {
                adj.append(.init(kind: .lowResolution, message: "Your face is too small in the image for reliable landmarks. Move closer or use a higher-resolution camera.", blocking: true))
            } else if let pref = c.minInterPupilPixelsPreferred, ipd < pref {
                adj.append(.init(kind: .lowResolution, message: "Your eyes span fewer pixels than recommended. A higher-resolution camera (e.g. iPhone via Continuity Camera) or zoom improves precision.", blocking: false))
            }
        }
        let faceWidthPx = rect.width * s.imageWidthPixels
        if faceWidthPx < c.minFaceWidthPixels && !tooCloseByDistance {
            let canMoveCloser = distance.map { $0 > c.minDistanceMeters * 1.3 } ?? true
            if canMoveCloser {
                adj.append(.init(kind: .moveCloser, message: "Move a little closer — your face is small in the frame.", blocking: false))
            } else {
                adj.append(.init(kind: .lowResolution, message: "Your face is small at this distance. A higher-resolution camera (e.g. iPhone via Continuity Camera) gives more precise measurements.", blocking: false))
            }
        }

        // Centring (directions phrased from the user's own point of view).
        let dx = rect.midX - 0.5
        if abs(dx) > c.horizontalCenterTolerance {
            // Face on the image's left = the subject is off to their own right → move to their left.
            adj.append(dx < 0
                ? .init(kind: .moveLeft, message: "Move a little to your left to centre your face.", blocking: true)
                : .init(kind: .moveRight, message: "Move a little to your right to centre your face.", blocking: true))
        }
        check(abs(dx) <= c.horizontalCenterTolerance)
        let dy = rect.midY - c.targetCenterY
        if abs(dy) > c.verticalCenterTolerance {
            adj.append(dy < 0
                ? .init(kind: .cameraUp, message: "Raise the camera (or tilt it up) so your face is centred.", blocking: true)
                : .init(kind: .cameraDown, message: "Lower the camera (or tilt it down) so your face is centred.", blocking: true))
        }
        check(abs(dy) <= c.verticalCenterTolerance)

        // Head pose.
        var yawError: Double? = nil
        if let yaw = s.yaw {
            let err = yaw - target.targetYaw
            yawError = err
            if err > target.yawTolerance {
                adj.append(.init(kind: .turnRight, message: "Turn your head slightly to your right (about \(Int(err.rounded()))°).", blocking: true))
            } else if err < -target.yawTolerance {
                adj.append(.init(kind: .turnLeft, message: "Turn your head slightly to your left (about \(Int((-err).rounded()))°).", blocking: true))
            }
            check(abs(err) <= target.yawTolerance)
        }
        let pitchTolerance = target.pitchTolerance.map { max($0, 2) } ?? c.pitchTolerance
        if let pitch = s.pitch {
            if pitch > pitchTolerance {
                adj.append(.init(kind: .chinDown, message: "Lower your chin slightly (or raise the camera to eye level).", blocking: true))
            } else if pitch < -pitchTolerance {
                adj.append(.init(kind: .chinUp, message: "Raise your chin slightly (or lower the camera to eye level).", blocking: true))
            }
            check(abs(pitch) <= pitchTolerance)
        }
        if let roll = s.roll {
            if roll > c.rollTolerance {
                adj.append(.init(kind: .tiltRight, message: "Level your head — tilt it slightly toward your right shoulder.", blocking: true))
            } else if roll < -c.rollTolerance {
                adj.append(.init(kind: .tiltLeft, message: "Level your head — tilt it slightly toward your left shoulder.", blocking: true))
            }
            check(abs(roll) <= c.rollTolerance)
        }

        // Image quality.
        if let q = s.captureQuality {
            if q < c.minCaptureQuality {
                adj.append(.init(kind: .lowQuality, message: "Image quality is low (blur, noise or lighting). Hold still and improve the light.", blocking: true))
            }
            check(q >= c.minCaptureQuality)
        }

        // Stillness over the recent window.
        let window = history.filter { s.timestamp - $0.timestamp <= c.stillnessWindow }
        var still = true
        if let first = window.first, s.timestamp - first.timestamp >= c.stillnessWindow * 0.5 {
            var maxCenter = 0.0, maxAngle = 0.0
            for h in window {
                if let r = h.faceRect {
                    maxCenter = max(maxCenter, hypot(r.midX - rect.midX, r.midY - rect.midY), abs(r.width - rect.width))
                }
                for (a, b) in [(h.yaw, s.yaw), (h.pitch, s.pitch), (h.roll, s.roll)] {
                    if let a, let b { maxAngle = max(maxAngle, abs(a - b)) }
                }
            }
            still = maxCenter <= c.maxCenterMotion && maxAngle <= c.maxAngularMotion
        } else {
            still = false   // not enough history yet
        }
        let otherBlocking = adj.contains { $0.blocking }
        if !still && !otherBlocking {
            adj.append(.init(kind: .holdStill, message: "Hold still…", blocking: true))
        }
        check(still)

        let ready = !adj.contains { $0.blocking }
        if ready {
            if readySince == nil { readySince = s.timestamp }
        } else {
            readySince = nil
        }
        let readyDuration = readySince.map { s.timestamp - $0 } ?? 0
        return CaptureEvaluation(adjustments: adj, isReady: ready, readyDuration: readyDuration,
                                 shouldAutoCapture: autoCaptureEnabled && ready && readyDuration >= c.autoCaptureDwell,
                                 estimatedDistanceMeters: distance, yawError: yawError,
                                 score: checks == 0 ? 0 : Double(passed) / Double(checks))
    }
}

/// Pure geometry helpers used by the app to derive pose cues from 2-D face landmarks.
public enum FaceGeometryCues {
    /// Signed horizontal nose offset relative to the eye midpoint, normalised by inter-ocular
    /// distance, in the UNMIRRORED image. Positive = nose toward the image right = subject turned
    /// to their LEFT (yaw +). Returns nil if the eyes coincide.
    public static func noseOffset(subjectRightEye: (x: Double, y: Double), subjectLeftEye: (x: Double, y: Double),
                                  noseTip: (x: Double, y: Double)) -> Double? {
        let ex = subjectLeftEye.x - subjectRightEye.x
        let ey = subjectLeftEye.y - subjectRightEye.y
        let d = (ex * ex + ey * ey).squareRoot()
        guard d > 1e-6 else { return nil }
        let mx = (subjectLeftEye.x + subjectRightEye.x) / 2
        let my = (subjectLeftEye.y + subjectRightEye.y) / 2
        // Project nose displacement on the inter-ocular axis (robust to roll).
        return ((noseTip.x - mx) * ex + (noseTip.y - my) * ey) / (d * d)
    }

    /// Roll in degrees from eye centres in an image with y DOWN: + = head tilted toward the
    /// subject's left shoulder (their left eye lower in the image).
    public static func roll(subjectRightEye: (x: Double, y: Double), subjectLeftEye: (x: Double, y: Double)) -> Double {
        atan2(subjectLeftEye.y - subjectRightEye.y, subjectLeftEye.x - subjectRightEye.x) * 180 / .pi
    }

    /// Combines a detector's yaw magnitude with the landmark-derived turning direction, so the
    /// guidance does not depend on the detector's (platform-specific) sign convention.
    public static func signedYaw(detectorYawDegrees: Double?, noseOffset: Double?) -> Double? {
        switch (detectorYawDegrees, noseOffset) {
        case let (y?, n?):
            // Direction from geometry, magnitude from the detector.
            return n >= 0 ? y.magnitude : -y.magnitude
        case let (y?, nil):
            return y
        case let (nil, n?):
            // Rough fallback: offset 0.5 of inter-ocular distance ≈ 45°.
            return max(-90, min(90, n * 90))
        default:
            return nil
        }
    }
}
