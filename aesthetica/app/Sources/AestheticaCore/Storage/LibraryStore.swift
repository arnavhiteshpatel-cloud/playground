import Foundation

/// One analysis in the local library (`index.json`).
public struct LibraryEntry: Codable, Identifiable, Hashable, Sendable {
    public enum State: String, Codable, Sendable {
        case pending, running, complete, failed, cancelled
    }

    /// Folder name under `library/` (app-generated UUID; distinct from the engine's analysis_id).
    public var id: String
    public var analysisID: String?
    public var title: String
    public var createdAt: Date
    public var updatedAt: Date
    public var state: State
    /// Engine `status` (complete | partial | qualitative_only | insufficient | failed).
    public var resultStatus: String?
    public var inputNames: [String]
    /// Relative to the analysis folder.
    public var thumbnailPath: String?
    public var overallScore: Double?
    public var scoreWithheld: Bool
    public var sexPresentation: SexPresentation
    public var engineVersion: String?
    public var errorMessage: String?
    public var hasOverrides: Bool

    public init(id: String, title: String, createdAt: Date = Date(), inputNames: [String],
                sexPresentation: SexPresentation) {
        self.id = id; self.title = title; self.createdAt = createdAt; self.updatedAt = createdAt
        self.state = .pending; self.inputNames = inputNames; self.sexPresentation = sexPresentation
        self.scoreWithheld = false; self.hasOverrides = false
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        guard let id = c.string("id") else {
            throw DecodingError.keyNotFound(AnyKey("id"), .init(codingPath: decoder.codingPath, debugDescription: "entry without id"))
        }
        self.id = id
        analysisID = c.string("analysisID")
        title = c.string("title") ?? "Analysis"
        createdAt = c.value(Date.self, "createdAt") ?? Date(timeIntervalSince1970: 0)
        updatedAt = c.value(Date.self, "updatedAt") ?? createdAt
        state = c.value(State.self, "state") ?? .complete
        resultStatus = c.string("resultStatus")
        inputNames = c.strings("inputNames")
        thumbnailPath = c.string("thumbnailPath")
        overallScore = c.double("overallScore")
        scoreWithheld = c.bool("scoreWithheld") ?? false
        sexPresentation = c.value(SexPresentation.self, "sexPresentation") ?? .unspecified
        engineVersion = c.string("engineVersion")
        errorMessage = c.string("errorMessage")
        hasOverrides = c.bool("hasOverrides") ?? false
    }

    /// Updates summary fields from a decoded result (never stores a score that was withheld).
    public mutating func absorb(_ result: AnalysisResult) {
        analysisID = result.analysisID ?? analysisID
        resultStatus = result.status.rawValue
        engineVersion = result.engineVersion
        switch result.assessment?.overall?.display {
        case .score(let v, _, _, _)?:
            overallScore = v; scoreWithheld = false
        case .withheld?:
            overallScore = nil; scoreWithheld = true
        case nil:
            overallScore = nil; scoreWithheld = true
        }
        state = result.status == .failed ? .failed : .complete
        updatedAt = Date()
    }
}

public enum LibraryError: Error, LocalizedError, Equatable {
    case invalidID(String)
    case notFound(String)
    case resultMissing(String)

    public var errorDescription: String? {
        switch self {
        case .invalidID(let id): return "Invalid library item id “\(id)”."
        case .notFound(let id): return "The analysis \(id) is no longer in the library."
        case .resultMissing(let id): return "The analysis \(id) has no saved result."
        }
    }
}

/// Local analysis library. Thread-safe; all file I/O is synchronous (call from a background task
/// for large deletions). Index writes are atomic. The index is a cache: if it is missing or
/// corrupt it is rebuilt from the folders on disk.
public final class LibraryStore: @unchecked Sendable {
    public static let resultFileName = "result.json"
    public static let recomputedFileName = "result_recomputed.json"
    /// Written by the engine's `recompute` next to result.json (manually corrected full result).
    public static let manualResultFileName = "result_manual.json"
    public static let recomputePatchFileName = "recompute_response.json"
    /// Media the library stores as analysis inputs (the engine also keeps e.g. `<input>_geometry.npz` there).
    public static let mediaExtensions: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "webp", "tif", "tiff", "mov", "mp4", "m4v"]
    public static let overridesFileName = "overrides.json"
    public static let inputsFolder = "inputs"
    public static let exportsFolder = "exports"

    public let paths: AppPaths
    private let lock = NSLock()
    private var cache: [LibraryEntry]?
    private let fm = FileManager.default

    public init(paths: AppPaths) {
        self.paths = paths
    }

    // MARK: Index

    public func entries() -> [LibraryEntry] {
        lock.lock(); defer { lock.unlock() }
        return loadIndexLocked().sorted { $0.createdAt > $1.createdAt }
    }

    public func entry(_ id: String) -> LibraryEntry? { entries().first { $0.id == id } }

    private func loadIndexLocked() -> [LibraryEntry] {
        if let cache { return cache }
        var loaded: [LibraryEntry] = []
        if let data = try? Data(contentsOf: paths.indexFile),
           let decoded = try? Self.decoder.decode(IndexFile.self, from: data) {
            loaded = decoded.entries
            // Drop entries whose folder disappeared (e.g. deleted in Finder).
            loaded = loaded.filter { fm.fileExists(atPath: directoryURL(for: $0.id).path) }
        } else {
            loaded = rebuildLocked()
        }
        cache = loaded
        return loaded
    }

    private func saveIndexLocked(_ entries: [LibraryEntry]) throws {
        try fm.createDirectory(at: paths.dataRoot, withIntermediateDirectories: true)
        let data = try Self.encoder.encode(IndexFile(version: 1, entries: entries))
        try data.write(to: paths.indexFile, options: .atomic)
        cache = entries
    }

    /// Re-creates the index by scanning `library/*/result.json`.
    @discardableResult
    public func rebuildIndex() throws -> [LibraryEntry] {
        lock.lock(); defer { lock.unlock() }
        let rebuilt = rebuildLocked()
        try saveIndexLocked(rebuilt)
        return rebuilt
    }

    private func rebuildLocked() -> [LibraryEntry] {
        guard let dirs = try? fm.contentsOfDirectory(at: paths.libraryDir, includingPropertiesForKeys: [.creationDateKey],
                                                     options: [.skipsHiddenFiles]) else { return [] }
        var out: [LibraryEntry] = []
        for dir in dirs where Self.isValidID(dir.lastPathComponent) {
            var isDir: ObjCBool = false
            guard fm.fileExists(atPath: dir.path, isDirectory: &isDir), isDir.boolValue else { continue }
            let created = (try? dir.resourceValues(forKeys: [.creationDateKey]).creationDate) ?? Date(timeIntervalSince1970: 0)
            let inputs = (try? fm.contentsOfDirectory(atPath: dir.appendingPathComponent(Self.inputsFolder).path)) ?? []
            var e = LibraryEntry(id: dir.lastPathComponent, title: "Recovered analysis", createdAt: created,
                                 inputNames: inputs.sorted(), sexPresentation: .unspecified)
            let resultURL = dir.appendingPathComponent(Self.resultFileName)
            if let data = try? Data(contentsOf: resultURL), let r = try? AnalysisResult.decode(from: data) {
                e.absorb(r)
                if let d = r.createdDate { e.createdAt = d }
                e.sexPresentation = r.options?.sexPresentation ?? .unspecified
            } else {
                e.state = .failed
                e.errorMessage = "No readable result.json"
            }
            e.hasOverrides = fm.fileExists(atPath: dir.appendingPathComponent(Self.overridesFileName).path)
            out.append(e)
        }
        return out
    }

    // MARK: Entries

    public static func isValidID(_ id: String) -> Bool {
        guard !id.isEmpty, id.count <= 128, id != ".", id != ".." else { return false }
        return id.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-" || $0 == "_") }
    }

    public func directoryURL(for id: String) -> URL {
        paths.libraryDir.appendingPathComponent(id, isDirectory: true)
    }

    /// Copies one input file into the library; returns a user-facing warning if something could not be
    /// done as intended (e.g. location metadata could not be removed). The default is a plain copy.
    public typealias FileCopier = @Sendable (_ source: URL, _ destination: URL) throws -> String?

    public static let plainCopier: FileCopier = { src, dst in
        try FileManager.default.copyItem(at: src, to: dst)
        return nil
    }

    /// Creates a new entry and folder, copying the inputs into `inputs/`. Returns the entry and the
    /// copied input URLs (the paths that should be sent to the engine).
    public func createEntry(title: String, inputs: [URL], sexPresentation: SexPresentation,
                            id: String = UUID().uuidString) throws -> (LibraryEntry, [URL]) {
        let r = try createEntry(title: title, inputs: inputs, sexPresentation: sexPresentation, id: id, copier: Self.plainCopier)
        return (r.entry, r.copied)
    }

    /// Like `createEntry(title:inputs:sexPresentation:id:)` with a custom copier (the app strips GPS
    /// metadata losslessly); also returns the copier's warnings.
    public func createEntry(title: String, inputs: [URL], sexPresentation: SexPresentation, id: String = UUID().uuidString,
                            copier: FileCopier) throws -> (entry: LibraryEntry, copied: [URL], warnings: [String]) {
        var warnings: [String] = []
        guard Self.isValidID(id) else { throw LibraryError.invalidID(id) }
        let dir = directoryURL(for: id)
        let inputsDir = dir.appendingPathComponent(Self.inputsFolder, isDirectory: true)
        try fm.createDirectory(at: inputsDir, withIntermediateDirectories: true)
        var copied: [URL] = []
        var usedNames = Set<String>()
        do {
            for (i, src) in inputs.enumerated() {
                var name = Self.sanitizedFileName(src.lastPathComponent, fallback: "input\(i)")
                if usedNames.contains(name.lowercased()) {
                    let ext = (name as NSString).pathExtension
                    let base = (name as NSString).deletingPathExtension
                    name = ext.isEmpty ? "\(base)-\(i)" : "\(base)-\(i).\(ext)"
                }
                usedNames.insert(name.lowercased())
                let dst = inputsDir.appendingPathComponent(name)
                if let w = try copier(src, dst) { warnings.append(w) }
                copied.append(dst)
            }
        } catch {
            try? fm.removeItem(at: dir)
            throw error
        }
        var entry = LibraryEntry(id: id, title: title, inputNames: copied.map { $0.lastPathComponent },
                                 sexPresentation: sexPresentation)
        entry.state = .pending
        lock.lock(); defer { lock.unlock() }
        var all = loadIndexLocked()
        all.removeAll { $0.id == id }
        all.append(entry)
        try saveIndexLocked(all)
        return (entry: entry, copied: copied, warnings: warnings)
    }

    /// Marks (or unmarks) the library and capture folders as excluded from Time Machine backups
    /// (NSURLIsExcludedFromBackupKey). No-op on platforms without the attribute.
    public func setExcludedFromBackup(_ exclude: Bool) throws {
        #if os(macOS)
        for dir in [paths.libraryDir, paths.capturesDir] {
            try fm.createDirectory(at: dir, withIntermediateDirectories: true)
            var url = dir
            var values = URLResourceValues()
            values.isExcludedFromBackup = exclude
            try url.setResourceValues(values)
        }
        #endif
    }

    public func update(_ entry: LibraryEntry) throws {
        lock.lock(); defer { lock.unlock() }
        var all = loadIndexLocked()
        if let i = all.firstIndex(where: { $0.id == entry.id }) { all[i] = entry } else { all.append(entry) }
        try saveIndexLocked(all)
    }

    public func update(id: String, _ mutate: (inout LibraryEntry) -> Void) throws {
        lock.lock(); defer { lock.unlock() }
        var all = loadIndexLocked()
        guard let i = all.firstIndex(where: { $0.id == id }) else { throw LibraryError.notFound(id) }
        mutate(&all[i])
        all[i].updatedAt = Date()
        try saveIndexLocked(all)
    }

    // MARK: Results

    public func resultURL(for id: String) -> URL { directoryURL(for: id).appendingPathComponent(Self.resultFileName) }

    /// Writes the engine's raw result JSON unless the engine already wrote `result.json`.
    public func storeResultIfMissing(_ raw: Data, for id: String) throws {
        let url = resultURL(for: id)
        if fm.fileExists(atPath: url.path) { return }
        try raw.write(to: url, options: .atomic)
    }

    public func loadResult(_ id: String) throws -> AnalysisResult {
        guard Self.isValidID(id) else { throw LibraryError.invalidID(id) }
        let url = resultURL(for: id)
        guard let data = try? Data(contentsOf: url) else { throw LibraryError.resultMissing(id) }
        return try AnalysisResult.decode(from: data)
    }

    public func loadRecomputed(_ id: String) -> AnalysisResult? {
        let url = directoryURL(for: id).appendingPathComponent(Self.recomputedFileName)
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? AnalysisResult.decode(from: data)
    }

    /// Saves a corrected result next to the original (the original is never modified).
    public func saveRecomputed(rawFullResult: Data, for id: String) throws {
        try rawFullResult.write(to: directoryURL(for: id).appendingPathComponent(Self.recomputedFileName), options: .atomic)
    }

    public func saveRecomputedPatch(_ raw: Data, for id: String) throws {
        try raw.write(to: directoryURL(for: id).appendingPathComponent(Self.recomputePatchFileName), options: .atomic)
    }

    /// The engine-written corrected result (`result_manual.json`), if any.
    public func loadManualResult(_ id: String) -> AnalysisResult? {
        let url = directoryURL(for: id).appendingPathComponent(Self.manualResultFileName)
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? AnalysisResult.decode(from: data)
    }

    public func hasManualResult(_ id: String) -> Bool {
        fm.fileExists(atPath: directoryURL(for: id).appendingPathComponent(Self.manualResultFileName).path)
    }

    /// The corrected result after manual landmark overrides, if any: the engine's result_manual.json, a full
    /// result saved by the app, or the saved recompute patch applied on top of `original`.
    public func loadCorrected(_ id: String, original: AnalysisResult) -> AnalysisResult? {
        if let manual = loadManualResult(id) { return manual }
        if let full = loadRecomputed(id) { return full }
        let url = directoryURL(for: id).appendingPathComponent(Self.recomputePatchFileName)
        guard let data = try? Data(contentsOf: url), let patch = try? RecomputeResponse(raw: data) else { return nil }
        return patch.applied(to: original)
    }

    public func loadOverrides(_ id: String) -> LandmarkOverrides? {
        let url = directoryURL(for: id).appendingPathComponent(Self.overridesFileName)
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(LandmarkOverrides.self, from: data)
    }

    /// Saves pending corrections in the engine's overrides.json layout. Empty overrides remove the corrections
    /// and every corrected result (the original result.json is never touched).
    public func saveOverrides(_ overrides: LandmarkOverrides, for id: String, analysisID: String? = nil) throws {
        let url = directoryURL(for: id).appendingPathComponent(Self.overridesFileName)
        if overrides.isEmpty {
            try? fm.removeItem(at: url)
            removeCorrectedResults(id)
        } else {
            let enc = JSONEncoder()
            enc.outputFormatting = [.prettyPrinted, .sortedKeys]
            try enc.encode(overrides.fileJSON(analysisID: analysisID)).write(to: url, options: .atomic)
        }
        try? update(id: id) { $0.hasOverrides = !overrides.isEmpty }
    }

    /// Removes result_manual.json / result_recomputed.json / the recompute patch.
    public func removeCorrectedResults(_ id: String) {
        for name in [Self.manualResultFileName, Self.recomputedFileName, Self.recomputePatchFileName] {
            try? fm.removeItem(at: directoryURL(for: id).appendingPathComponent(name))
        }
    }

    /// Resolves a path from the result JSON: absolute paths are kept, relative ones are resolved
    /// against the analysis folder.
    public func resolve(_ path: String, in id: String) -> URL {
        if path.hasPrefix("/") { return URL(fileURLWithPath: path) }
        if path.hasPrefix("~") { return URL(fileURLWithPath: (path as NSString).expandingTildeInPath) }
        return directoryURL(for: id).appendingPathComponent(path)
    }

    public func inputFiles(for id: String) -> [URL] {
        let dir = directoryURL(for: id).appendingPathComponent(Self.inputsFolder)
        let names = (try? fm.contentsOfDirectory(atPath: dir.path)) ?? []
        // Only the photos/videos themselves: the engine stores per-input state (e.g. `img0_geometry.npz` for
        // recompute) in the same folder.
        return names.filter { !$0.hasPrefix(".") && Self.mediaExtensions.contains(($0 as NSString).pathExtension.lowercased()) }
            .sorted().map { dir.appendingPathComponent($0) }
    }

    /// Best local image for an input: engine-provided path, then the copy whose name matches
    /// `source_name`, then (for single-input analyses) the only copied input.
    public func imageURL(for input: InputSummary, in id: String) -> URL? {
        if let p = input.sourcePath {
            let u = resolve(p, in: id)
            if fm.fileExists(atPath: u.path) { return u }
        }
        let files = inputFiles(for: id)
        if let name = input.sourceName {
            if let m = files.first(where: { $0.lastPathComponent == name }) { return m }
            if let m = files.first(where: { $0.lastPathComponent.lowercased() == name.lowercased() }) { return m }
        }
        if files.count == 1, !input.isVideoFrame { return files[0] }
        return nil
    }

    // MARK: Deletion

    public func delete(_ id: String) throws {
        guard Self.isValidID(id) else { throw LibraryError.invalidID(id) }
        let dir = directoryURL(for: id)
        // Only ever delete inside our own library folder.
        guard dir.standardizedFileURL.path.hasPrefix(paths.libraryDir.standardizedFileURL.path + "/") else {
            throw LibraryError.invalidID(id)
        }
        if fm.fileExists(atPath: dir.path) { try fm.removeItem(at: dir) }
        lock.lock(); defer { lock.unlock() }
        var all = loadIndexLocked()
        all.removeAll { $0.id == id }
        try saveIndexLocked(all)
    }

    /// Deletes every analysis, the index and temporary captures. Settings and the installed engine
    /// are kept (they contain no personal data); `includeSettings` also removes settings.json.
    public func deleteAll(includeSettings: Bool = false) throws {
        lock.lock(); defer { lock.unlock() }
        for url in [paths.libraryDir, paths.capturesDir] where fm.fileExists(atPath: url.path) {
            try fm.removeItem(at: url)
        }
        if fm.fileExists(atPath: paths.indexFile.path) { try fm.removeItem(at: paths.indexFile) }
        if includeSettings, fm.fileExists(atPath: paths.settingsFile.path) { try fm.removeItem(at: paths.settingsFile) }
        cache = []
        try fm.createDirectory(at: paths.libraryDir, withIntermediateDirectories: true)
    }

    /// Bytes used by the library (analyses + captures).
    public func diskUsage() -> Int64 {
        var total: Int64 = 0
        for root in [paths.libraryDir, paths.capturesDir] {
            guard let en = fm.enumerator(at: root, includingPropertiesForKeys: [.fileSizeKey, .isRegularFileKey]) else { continue }
            for case let url as URL in en {
                let v = try? url.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])
                if v?.isRegularFile == true { total += Int64(v?.fileSize ?? 0) }
            }
        }
        return total
    }

    // MARK: Helpers

    static func sanitizedFileName(_ name: String, fallback: String) -> String {
        let cleaned = name.replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: ":", with: "_")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        if cleaned.isEmpty || cleaned.hasPrefix(".") { return fallback + (cleaned.isEmpty ? "" : cleaned) }
        return cleaned
    }

    private struct IndexFile: Codable {
        var version: Int
        var entries: [LibraryEntry]
        init(version: Int, entries: [LibraryEntry]) { self.version = version; self.entries = entries }
        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: AnyKey.self)
            version = c.int("version") ?? 1
            entries = c.array(LibraryEntry.self, "entries")
        }
    }

    static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.outputFormatting = [.prettyPrinted, .sortedKeys]
        e.dateEncodingStrategy = .iso8601
        return e
    }()

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .iso8601
        return d
    }()
}

/// Copies engine exports to a user-chosen destination without overwriting existing files.
public enum ExportFiles {
    public static func uniqueDestination(for fileName: String, in directory: URL) -> URL {
        let fm = FileManager.default
        var candidate = directory.appendingPathComponent(fileName)
        let ext = (fileName as NSString).pathExtension
        let base = (fileName as NSString).deletingPathExtension
        var n = 2
        while fm.fileExists(atPath: candidate.path) {
            let name = ext.isEmpty ? "\(base) (\(n))" : "\(base) (\(n)).\(ext)"
            candidate = directory.appendingPathComponent(name)
            n += 1
        }
        return candidate
    }

    /// Copies (or replaces when `overwrite`) `source` to `destination`; returns the final URL.
    @discardableResult
    public static func copy(_ source: URL, to destination: URL, overwrite: Bool) throws -> URL {
        let fm = FileManager.default
        var dst = destination
        if fm.fileExists(atPath: dst.path) {
            if overwrite { try fm.removeItem(at: dst) }
            else { dst = uniqueDestination(for: dst.lastPathComponent, in: dst.deletingLastPathComponent()) }
        }
        try fm.createDirectory(at: dst.deletingLastPathComponent(), withIntermediateDirectories: true)
        try fm.copyItem(at: source, to: dst)
        return dst
    }

    /// Suggested file name for an export: "Aesthetica 2026-12-02 1430.pdf".
    public static func suggestedName(for entry: LibraryEntry, format: ExportFormat) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HHmm"
        return "Aesthetica \(f.string(from: entry.createdAt)).\(format.rawValue)"
    }
}
