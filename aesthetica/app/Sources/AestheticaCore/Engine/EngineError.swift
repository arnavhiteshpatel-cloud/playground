import Foundation

public enum EngineError: Error, Equatable, Sendable {
    /// No usable Python interpreter / engine installation was found.
    case notInstalled(String)
    /// The process could not be launched.
    case launchFailed(String)
    /// The engine process exited (crash or shutdown) while requests were pending.
    case terminated(status: Int32, stderrTail: String)
    /// No response (or, for streaming calls, no progress) within the allowed time.
    case timeout(method: String, seconds: Double)
    /// The engine answered with a JSON-RPC error.
    case rpc(code: Int, message: String, data: JSONValue?)
    /// The engine does not implement this feature yet (method not found / NotImplementedError).
    case featureUnavailable(method: String, detail: String)
    /// The response could not be understood.
    case invalidResponse(String)
    /// Writing to the engine's stdin failed (pipe closed).
    case writeFailed(String)
    /// The engine crashed repeatedly; automatic restarts are paused until the user restarts it.
    case restartLimitReached(String)
    /// The request was cancelled by the user.
    case cancelled

    /// Whether this error means "the engine does not offer this yet" rather than a failure.
    public var isFeatureUnavailable: Bool {
        if case .featureUnavailable = self { return true }
        return false
    }

    // Engine-specific JSON-RPC error codes (engine/aesthetica/server.py).
    public static let codeCancelled = -32800
    public static let codeInputError = -32001
    public static let codeModelError = -32002
    public static let codeNotImplemented = -32004

    static func fromRPC(_ e: RPCErrorObject, method: String) -> EngineError {
        if e.code == JSONRPC.methodNotFound || e.code == codeNotImplemented {
            return .featureUnavailable(method: method, detail: e.message)
        }
        if e.code == codeCancelled { return .cancelled }
        let type = (e.data?["type"] ?? e.data?["error_type"] ?? e.data?["kind"])?.stringValue?.lowercased() ?? ""
        let msg = e.message.lowercased()
        if type.contains("notimplemented") || type.contains("not_implemented") || type == "unavailable"
            || msg.contains("not implemented") || msg.contains("notimplementederror") || msg.contains("not available yet") {
            return .featureUnavailable(method: method, detail: e.message)
        }
        if type == "cancelled" || type == "canceled" || msg == "cancelled" || msg == "canceled" { return .cancelled }
        return .rpc(code: e.code, message: e.message, data: e.data)
    }
}

extension EngineError {
    /// User-facing text for engine InputError codes (engine/aesthetica/errors.py).
    static let inputErrorText: [String: String] = [
        "not_found": "A photo could not be found.",
        "unreadable": "A photo could not be read (permission or disk error).",
        "no_image_data": "A file contains no image data.",
        "unsupported_format": "A file is not a supported photo or video format.",
        "corrupted": "A photo appears to be damaged and could not be decoded.",
        "too_small": "A photo is too small to analyse reliably.",
        "too_large": "A photo is too large to analyse.",
        "video_decode_failed": "No frame of the video could be decoded.",
        "invalid_landmark_override": "The landmark correction was rejected by the engine.",
    ]

    /// True for a `recompute` request the engine rejected (OverrideError: -32001, data.code invalid_landmark_override).
    public var isInvalidLandmarkOverride: Bool {
        if case .rpc(let code, _, let data) = self, code == EngineError.codeInputError,
           (data?["code"] ?? data?["kind"])?.stringValue == "invalid_landmark_override" { return true }
        return false
    }
}

extension EngineError: LocalizedError {
    public var errorDescription: String? {
        switch self {
        case .notInstalled(let detail):
            return "The analysis engine is not installed. \(detail)"
        case .launchFailed(let detail):
            return "The analysis engine could not be started: \(detail)"
        case .terminated(let status, _):
            return "The analysis engine stopped unexpectedly (exit status \(status)). It will be restarted automatically for the next request."
        case .timeout(let method, let seconds):
            return "The analysis engine did not respond to “\(method)” within \(Int(seconds)) seconds."
        case .rpc(let code, let message, let data):
            let detailCode = (data?["code"] ?? data?["kind"])?.stringValue
            if code == EngineError.codeInputError, let c = detailCode, let friendly = EngineError.inputErrorText[c] {
                return friendly + " (\(message))"
            }
            if code == EngineError.codeModelError {
                return "A model file is missing or failed verification: \(message). Run Settings → Engine → Install / Repair Engine."
            }
            if let kind = detailCode ?? data?["type"]?.stringValue {
                return "\(message) (\(kind))"
            }
            return message
        case .featureUnavailable(let method, _):
            return "This feature (“\(method)”) is not available in the installed engine version yet."
        case .invalidResponse(let detail):
            return "The analysis engine returned a response the app could not read: \(detail)"
        case .writeFailed(let detail):
            return "Could not send the request to the analysis engine: \(detail)"
        case .restartLimitReached(let detail):
            return "The analysis engine crashed repeatedly and automatic restarts are paused. Use Settings → Engine → Restart. \(detail)"
        case .cancelled:
            return "Cancelled."
        }
    }

    public var recoverySuggestion: String? {
        switch self {
        case .notInstalled, .launchFailed:
            return "Open Settings → Engine and run “Install / Repair Engine…”, or choose a Python interpreter that has the aesthetica engine installed."
        case .terminated(_, let tail), .restartLimitReached(let tail):
            return tail.isEmpty ? nil : "Last engine log lines:\n" + tail
        default:
            return nil
        }
    }
}
