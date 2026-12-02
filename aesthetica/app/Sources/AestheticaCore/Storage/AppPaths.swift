import Foundation

/// File-system layout (docs/ARCHITECTURE.md §6):
///
///     ~/Library/Application Support/Aesthetica/
///       engine/        venv/, models/, registry/, knowledge/   (scripts/install_engine.sh)
///       library/<id>/  result.json, inputs/, artifacts/, overrides.json, exports/
///       index.json
///       settings.json
///       captures/      temporary captures before they are analysed
///
/// The library (`library/` + `index.json`) can be relocated by the user ("data root").
/// `AESTHETICA_HOME` overrides the root (tests, CI, portable installs).
public struct AppPaths: Equatable, Sendable {
    public var root: URL
    public var dataRoot: URL

    public init(root: URL, dataRoot: URL? = nil) {
        self.root = root
        self.dataRoot = dataRoot ?? root
    }

    public static func defaultRoot(environment: [String: String] = ProcessInfo.processInfo.environment) -> URL {
        if let home = environment["AESTHETICA_HOME"], !home.isEmpty {
            return URL(fileURLWithPath: (home as NSString).expandingTildeInPath, isDirectory: true)
        }
        #if os(macOS)
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Library/Application Support")
        #else
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent(".local/share")
        #endif
        return base.appendingPathComponent("Aesthetica", isDirectory: true)
    }

    public static func standard(settings: AppSettings? = nil,
                                environment: [String: String] = ProcessInfo.processInfo.environment) -> AppPaths {
        let root = defaultRoot(environment: environment)
        var dataRoot: URL? = nil
        if let custom = settings?.dataLocation, !custom.isEmpty {
            dataRoot = URL(fileURLWithPath: (custom as NSString).expandingTildeInPath, isDirectory: true)
        }
        return AppPaths(root: root, dataRoot: dataRoot)
    }

    public var engineDir: URL { root.appendingPathComponent("engine", isDirectory: true) }
    public var venvDir: URL { engineDir.appendingPathComponent("venv", isDirectory: true) }
    public var venvPythonCandidates: [URL] {
        ["python3", "python"].map { venvDir.appendingPathComponent("bin/\($0)") }
    }
    public var modelsDir: URL { engineDir.appendingPathComponent("models", isDirectory: true) }
    public var registryDir: URL { engineDir.appendingPathComponent("registry", isDirectory: true) }
    public var knowledgeDir: URL { engineDir.appendingPathComponent("knowledge", isDirectory: true) }
    public var settingsFile: URL { root.appendingPathComponent("settings.json") }
    public var capturesDir: URL { root.appendingPathComponent("captures", isDirectory: true) }
    public var libraryDir: URL { dataRoot.appendingPathComponent("library", isDirectory: true) }
    public var indexFile: URL { dataRoot.appendingPathComponent("index.json") }

    public func ensureDirectories() throws {
        let fm = FileManager.default
        for d in [root, dataRoot, libraryDir, capturesDir] {
            try fm.createDirectory(at: d, withIntermediateDirectories: true)
        }
    }
}

/// Persistent user settings (`settings.json`). Decoding is tolerant: every key has a default,
/// so adding settings never breaks an existing file.
public struct AppSettings: Codable, Equatable, Sendable {
    public var enginePythonPath: String? = nil
    public var performanceMode: PerformanceMode = .standard
    public var dataLocation: String? = nil
    public var defaultSexPresentation: SexPresentation = .unspecified
    public var budget: PreferenceLevel = .any
    public var maintenance: PreferenceLevel = .any
    /// Default answers for the recommendation engine (editable per analysis).
    public var preferences = UserPreferences()
    public var exportIncludePhotos: Bool = false
    public var exportIncludeEXIF: Bool = false
    public var exportIncludeLandmarks: Bool = false
    public var exportIncludeSourceNames: Bool = false
    /// Mark the library folder as excluded from Time Machine backups.
    public var excludeLibraryFromBackups: Bool = true
    public var autoCaptureEnabled: Bool = false
    public var captureIncludeHeadTurnVideo: Bool = false
    /// Horizontal field of view assumed for distance guidance when the camera does not report one.
    public var cameraHorizontalFOVDegrees: Double = 70
    public var showCaptureDiagnostics: Bool = false
    public var analyzeInactivityTimeoutSeconds: Double = 600
    public var showCommunityFrameworks: Bool = true
    /// Show informal community tier terms (e.g. "LTN / LTB") as a secondary, marked label next to the neutral
    /// tier label. Offensive / do-not-use terms are never shown, whatever this setting says.
    public var showCommunityTierTerms: Bool = true

    public init() {}

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        let d = AppSettings()
        enginePythonPath = c.string("enginePythonPath")
        performanceMode = c.value(PerformanceMode.self, "performanceMode") ?? d.performanceMode
        dataLocation = c.string("dataLocation")
        defaultSexPresentation = c.value(SexPresentation.self, "defaultSexPresentation") ?? d.defaultSexPresentation
        budget = c.value(PreferenceLevel.self, "budget") ?? d.budget
        maintenance = c.value(PreferenceLevel.self, "maintenance") ?? d.maintenance
        preferences = c.value(UserPreferences.self, "preferences") ?? d.preferences
        exportIncludePhotos = c.bool("exportIncludePhotos") ?? d.exportIncludePhotos
        exportIncludeEXIF = c.bool("exportIncludeEXIF") ?? d.exportIncludeEXIF
        exportIncludeLandmarks = c.bool("exportIncludeLandmarks") ?? d.exportIncludeLandmarks
        exportIncludeSourceNames = c.bool("exportIncludeSourceNames") ?? d.exportIncludeSourceNames
        excludeLibraryFromBackups = c.bool("excludeLibraryFromBackups") ?? d.excludeLibraryFromBackups
        autoCaptureEnabled = c.bool("autoCaptureEnabled") ?? d.autoCaptureEnabled
        captureIncludeHeadTurnVideo = c.bool("captureIncludeHeadTurnVideo") ?? d.captureIncludeHeadTurnVideo
        cameraHorizontalFOVDegrees = c.double("cameraHorizontalFOVDegrees").map { min(max($0, 30), 120) } ?? d.cameraHorizontalFOVDegrees
        showCaptureDiagnostics = c.bool("showCaptureDiagnostics") ?? d.showCaptureDiagnostics
        analyzeInactivityTimeoutSeconds = c.double("analyzeInactivityTimeoutSeconds").map { max($0, 30) } ?? d.analyzeInactivityTimeoutSeconds
        showCommunityFrameworks = c.bool("showCommunityFrameworks") ?? d.showCommunityFrameworks
        showCommunityTierTerms = c.bool("showCommunityTierTerms") ?? d.showCommunityTierTerms
    }

    public var exportPrivacy: ExportPrivacy {
        ExportPrivacy(includePhotos: exportIncludePhotos, includeEXIF: exportIncludeEXIF,
                      includeLandmarks: exportIncludeLandmarks, includeSourceNames: exportIncludeSourceNames)
    }
}

public enum SettingsStore {
    /// Loads settings; a missing file yields defaults, a corrupt file is moved aside and defaults are used.
    public static func load(from url: URL) -> AppSettings {
        guard let data = try? Data(contentsOf: url) else { return AppSettings() }
        if let s = try? JSONDecoder().decode(AppSettings.self, from: data) { return s }
        let backup = url.deletingLastPathComponent().appendingPathComponent("settings.corrupt-\(Int(Date().timeIntervalSince1970)).json")
        try? FileManager.default.moveItem(at: url, to: backup)
        return AppSettings()
    }

    public static func save(_ settings: AppSettings, to url: URL) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        try enc.encode(settings).write(to: url, options: .atomic)
    }
}
