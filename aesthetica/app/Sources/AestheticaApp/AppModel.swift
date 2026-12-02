import SwiftUI
import AppKit
import Observation
import UniformTypeIdentifiers
import AestheticaCore

enum SidebarItem: String, CaseIterable, Identifiable, Hashable {
    case analyze, capture, library, photoLab, styleLab, encyclopedia, settings

    var id: String { rawValue }

    var title: String {
        switch self {
        case .analyze: return "Analyze"
        case .capture: return "Capture"
        case .library: return "Library"
        case .photoLab: return "Photo Lab"
        case .styleLab: return "Style Lab"
        case .encyclopedia: return "Encyclopedia"
        case .settings: return "Settings"
        }
    }

    var symbol: String {
        switch self {
        case .analyze: return "viewfinder"
        case .capture: return "camera"
        case .library: return "books.vertical"
        case .photoLab: return "camera.aperture"
        case .styleLab: return "wand.and.stars"
        case .encyclopedia: return "book"
        case .settings: return "gearshape"
        }
    }
}

struct AppAlert: Identifiable {
    let id = UUID()
    let title: String
    let message: String
}

/// A running (or just finished) analysis.
@MainActor
@Observable
final class AnalysisJob: Identifiable {
    enum Phase: Equatable {
        case preparing, running, finishing, done, failed(String), cancelled
    }

    let id = UUID()
    let title: String
    let inputCount: Int
    var libraryID: String?
    var phase: Phase = .preparing
    var stage: String = "Preparing inputs"
    var fraction: Double?
    var message: String?
    var stagesSeen: [String] = []
    /// Non-fatal notes from importing the photos (e.g. location data could not be removed).
    var importWarnings: [String] = []
    let startedAt = Date()
    @ObservationIgnored var task: Task<Void, Never>?

    init(title: String, inputCount: Int) {
        self.title = title
        self.inputCount = inputCount
    }

    var isRunning: Bool {
        switch phase {
        case .preparing, .running, .finishing: return true
        default: return false
        }
    }

    func apply(_ p: EngineProgress) {
        stage = p.stageTitle
        if let f = p.fraction { fraction = f }
        message = p.message
        if stagesSeen.last != p.stageTitle { stagesSeen.append(p.stageTitle) }
    }
}

/// An analysis opened for viewing (original result + optional manually corrected result).
@MainActor
@Observable
final class AnalysisDocument: Identifiable {
    let id: String
    var entry: LibraryEntry
    let directory: URL
    let original: AnalysisResult
    var corrected: AnalysisResult?
    var overrides: LandmarkOverrides
    var showCorrected = true
    var isRecomputing = false
    var recomputeMessage: String?
    /// The running `recompute` (deleting the analysis waits for it: the engine cannot interrupt it).
    @ObservationIgnored var recomputeTask: Task<Void, Never>?

    init(entry: LibraryEntry, directory: URL, original: AnalysisResult, corrected: AnalysisResult?, overrides: LandmarkOverrides) {
        self.id = entry.id
        self.entry = entry
        self.directory = directory
        self.original = original
        self.corrected = corrected
        self.overrides = overrides
    }

    /// The result currently displayed (corrected when available and selected).
    var result: AnalysisResult {
        if showCorrected, let corrected { return corrected }
        return original
    }

    var modifiedMeasurementIDs: Set<String> {
        guard let corrected else { return [] }
        return OverlayGeometry.modifiedMeasurementIDs(original: original, corrected: corrected)
    }

    /// Landmark corrections made since the last Recompute (the displayed values do not include them yet).
    var hasPendingCorrections: Bool {
        if overrides.isEmpty { return false }
        guard let applied = corrected?.manualOverrides?.overrides else { return true }
        return !overrides.matches(applied)
    }
}

@MainActor
@Observable
final class AppModel {
    // MARK: Persistent state
    var settings: AppSettings
    private(set) var paths: AppPaths
    @ObservationIgnored private(set) var library: LibraryStore
    @ObservationIgnored private var savedSettings: AppSettings

    // MARK: Navigation & library
    var selection: SidebarItem? = .analyze
    private(set) var selectedEntryID: String?
    var entries: [LibraryEntry] = []
    var openDocument: AnalysisDocument?
    var isLoadingDocument = false
    var documentError: String?

    // MARK: Analyze form
    var pendingInputs: [URL] = []
    var sexPresentation: SexPresentation
    var budget: PreferenceLevel
    var maintenance: PreferenceLevel
    /// Answers for the recommendation engine for the next analysis (starts from the Settings defaults).
    var analysisPreferences: UserPreferences
    var isPreferencesSheetPresented = false
    var currentJob: AnalysisJob?

    // MARK: Engine
    var engineState: EngineState = .stopped
    var engineInfo: PingInfo?
    var engineProblem: String?
    var engineOrigin: String?
    var engineLog: [String] = []
    var isCheckingEngine = false
    var installerLog: [String] = []
    var isInstalling = false
    @ObservationIgnored private var engine: EngineClient?
    /// Whether the engine runs inside the deny-network sandbox, and whether that was verified (A-11).
    var engineSandboxed = false
    var engineNetworkIsolation: EngineSandbox.Verification = .unknown
    /// Analyses being deleted (waiting for the engine to stop writing into them).
    var deletingEntryIDs: Set<String> = []

    // MARK: Attestation (D-014) — once per app session, never persisted, no automated age estimation.
    private(set) var hasAttestedThisSession = false
    var isAttestationPresented = false
    @ObservationIgnored private var afterAttestation: (() -> Void)?

    // MARK: UI flags
    var isImporting = false
    var isExportSheetPresented = false
    var pendingDeletion: LibraryEntry?
    var alert: AppAlert?
    var encyclopedia: [EncyclopediaArticle] = []
    var encyclopediaLoaded = false
    /// Methodology registry (definitions, formulas, landmark constructions) for explorer/detail views.
    var registry: MeasurementRegistry?
    /// Prebuilt knowledge base (knowledge/index.json); nil → Markdown fallback (`encyclopedia`).
    var knowledge: KnowledgeBase?
    /// Article to show in the Encyclopedia (set by "Read more" links).
    var encyclopediaSelection: String?
    /// Capture plan from the most recent analysis (drives the guided capture targets).
    var capturePlan: CapturePlan?
    var simulationCapabilities: SimulationCapabilities?
    var simulationCapabilitiesError: String?
    /// Blocked community terms (registry terminology); the show/hide switch comes from Settings.
    private var termPolicyBase = CommunityTermPolicy()
    var communityTerms: CommunityTermPolicy {
        var p = termPolicyBase
        p.showCommunityTerms = settings.showCommunityTierTerms
        return p
    }

    init() {
        let rootPaths = AppPaths.standard(settings: nil)
        let loaded = SettingsStore.load(from: rootPaths.settingsFile)
        let p = AppPaths.standard(settings: loaded)
        settings = loaded
        savedSettings = loaded
        paths = p
        library = LibraryStore(paths: p)
        sexPresentation = loaded.defaultSexPresentation
        budget = loaded.budget
        maintenance = loaded.maintenance
        analysisPreferences = loaded.preferences
        try? p.ensureDirectories()
        entries = library.entries()
        try? library.setExcludedFromBackup(loaded.excludeLibraryFromBackups)
        loadRegistry()
    }

    /// Loads the registry JSON exported by install_engine.sh (installed engine, app bundle or dev checkout).
    func loadRegistry() {
        var candidates: [URL] = [paths.registryDir]
        if let r = Bundle.main.resourceURL { candidates.append(r.appendingPathComponent("registry", isDirectory: true)) }
        if let dev = ProcessInfo.processInfo.environment["AESTHETICA_DEV_ROOT"] {
            candidates.append(URL(fileURLWithPath: dev).appendingPathComponent("registry", isDirectory: true))
        }
        Task {
            let loaded = await Task.detached(priority: .utility) { () -> (MeasurementRegistry?, JSONValue?) in
                var reg: MeasurementRegistry?
                var terms: JSONValue?
                for c in candidates where reg == nil { reg = MeasurementRegistry.load(registryDirectory: c) }
                for c in candidates where terms == nil { terms = CommunityTermPolicy.loadTerminology(registryDirectory: c) }
                return (reg, terms)
            }.value
            self.registry = loaded.0
            // The embedded blocklist always applies; the registry's terminology adds to it.
            self.termPolicyBase = CommunityTermPolicy(terminology: loaded.1)
        }
    }

    // MARK: Settings

    /// Called whenever `settings` changes (RootView observes it).
    func settingsDidChange() {
        let old = savedSettings
        let new = settings
        guard old != new else { return }
        do {
            try SettingsStore.save(new, to: paths.settingsFile)
            savedSettings = new
        } catch {
            alert = AppAlert(title: "Could not save settings", message: error.localizedDescription)
        }
        if old.enginePythonPath != new.enginePythonPath || old.analyzeInactivityTimeoutSeconds != new.analyzeInactivityTimeoutSeconds {
            resetEngine()
        }
        if old.dataLocation != new.dataLocation {
            paths = AppPaths.standard(settings: new)
            library = LibraryStore(paths: paths)
            try? paths.ensureDirectories()
            select(entryID: nil)
            refreshEntries()
        }
        if old.dataLocation != new.dataLocation || old.excludeLibraryFromBackups != new.excludeLibraryFromBackups {
            do { try library.setExcludedFromBackup(new.excludeLibraryFromBackups) } catch {
                alert = AppAlert(title: "Could not change the backup setting", message: Self.describe(error))
            }
        }
    }

    // MARK: Engine

    private func engineClient() throws -> EngineClient {
        if let engine { return engine }
        let launch = try EngineLocator.resolve(settings: settings, paths: paths)
        var config = EngineClient.Configuration()
        config.analyzeInactivityTimeout = settings.analyzeInactivityTimeoutSeconds
        let client = EngineClient(launch: launch, configuration: config)
        engine = client
        engineOrigin = launch.origin
        engineSandboxed = launch.sandboxed
        engineNetworkIsolation = launch.sandboxed ? .unknown : .unavailable
        if launch.sandboxed {
            // Claim "network access denied" only once the sandbox demonstrably refuses connections.
            Task { [weak self] in
                let verdict = await EngineSandbox.verifyNetworkDenied(launch)
                guard let self, self.engine === client else { return }
                self.engineNetworkIsolation = verdict
                if case .notConfirmed(let why) = verdict { self.appendLog("Network sandbox not confirmed: \(why)") }
            }
        }
        Task { [weak self] in
            await client.observeState { state in
                Task { @MainActor in self?.engineState = state }
            }
            await client.setLogHandler { line in
                Task { @MainActor in self?.appendLog(line) }
            }
        }
        return client
    }

    private func appendLog(_ line: String) {
        engineLog.append(line)
        if engineLog.count > 300 { engineLog.removeFirst(engineLog.count - 300) }
    }

    func resetEngine() {
        let old = engine
        engine = nil
        engineInfo = nil
        Task { await old?.stop() }
    }

    func shutdownEngine() {
        let e = engine
        Task { await e?.stop() }
    }

    func refreshEngineStatus() async {
        isCheckingEngine = true
        defer { isCheckingEngine = false }
        do {
            let client = try engineClient()
            engineInfo = try await client.ping()
            engineProblem = nil
        } catch {
            engineInfo = nil
            engineProblem = Self.describe(error)
            if case .notInstalled? = error as? EngineError { engineState = .unavailable("not installed") }
        }
    }

    func restartEngine() async {
        if let engine {
            do { try await engine.restart() } catch { engineProblem = Self.describe(error) }
        }
        await refreshEngineStatus()
    }

    /// Runs the bundled `install_engine.sh` (the only step that uses the network; user-initiated).
    func runInstaller() async {
        guard let script = EngineLocator.installerScript(bundleResources: Bundle.main.resourceURL) else {
            alert = AppAlert(title: "Installer not found",
                             message: "The engine installer script is not bundled with this build. Run scripts/install_engine.sh from the project folder.")
            return
        }
        isInstalling = true
        installerLog = ["$ bash \(script.path)"]
        defer { isInstalling = false }
        var env = ProcessInfo.processInfo.environment
        env["AESTHETICA_HOME"] = paths.root.path
        if let resources = Bundle.main.resourceURL { env["AESTHETICA_BUNDLE_RESOURCES"] = resources.path }
        let runner = ProcessRunner()
        do {
            let status = try await runner.run(executable: URL(fileURLWithPath: "/bin/bash"), arguments: [script.path],
                                              environment: env, currentDirectory: script.deletingLastPathComponent()) { line in
                Task { @MainActor [weak self] in
                    self?.installerLog.append(line)
                }
            }
            installerLog.append(status == 0 ? "✓ Installer finished." : "✗ Installer exited with status \(status).")
        } catch {
            installerLog.append("✗ \(error.localizedDescription)")
        }
        resetEngine()
        loadRegistry()
        await refreshEngineStatus()
    }

    // MARK: Library

    func refreshEntries() {
        entries = library.entries()
    }

    func select(entryID: String?) {
        selectedEntryID = entryID
        documentError = nil
        guard let id = entryID else { openDocument = nil; return }
        if openDocument?.id == id { return }
        guard let entry = entries.first(where: { $0.id == id }) else { openDocument = nil; return }
        guard entry.state == .complete || entry.state == .failed else {
            openDocument = nil
            documentError = entry.state == .running ? "This analysis is still running." : (entry.errorMessage ?? "This analysis did not complete.")
            return
        }
        isLoadingDocument = true
        let lib = library
        Task {
            do {
                let loaded = try await Task.detached(priority: .userInitiated) { () -> (AnalysisResult, AnalysisResult?, LandmarkOverrides?) in
                    let original = try lib.loadResult(id)
                    return (original, lib.loadCorrected(id, original: original), lib.loadOverrides(id))
                }.value
                guard self.selectedEntryID == id else { return }
                self.openDocument = AnalysisDocument(entry: entry, directory: lib.directoryURL(for: id), original: loaded.0,
                                                     corrected: loaded.1, overrides: loaded.2 ?? LandmarkOverrides())
                if let plan = loaded.0.capturePlan { self.capturePlan = plan }
            } catch {
                if self.selectedEntryID == id {
                    self.openDocument = nil
                    self.documentError = Self.describe(error)
                }
            }
            self.isLoadingDocument = false
        }
    }

    func requestDeleteSelected() {
        guard let id = selectedEntryID else { return }
        pendingDeletion = entries.first { $0.id == id }
    }

    /// True when the running analysis writes into `entryID` (any running analysis when nil).
    func isAnalysisRunning(for entryID: String?) -> Bool {
        guard let job = currentJob, job.isRunning else { return false }
        guard let entryID else { return true }
        return job.libraryID == entryID
    }

    /// Stops whatever is still writing into `entryID` (every analysis when nil) and waits until it has stopped:
    /// the running analysis is cancelled (RPC `cancel`), then we wait for the engine's acknowledgement — or, if it
    /// does not acknowledge within the grace period, for the recycled engine process to exit. A running manual
    /// recompute cannot be interrupted by the engine, so it is awaited. Returns false if that did not happen in time.
    private func stopWritersBeforeDeleting(_ entryID: String?) async -> Bool {
        if let job = currentJob, job.isRunning, entryID == nil || job.libraryID == entryID {
            job.task?.cancel()
            await job.task?.value
        }
        if let doc = openDocument, entryID == nil || doc.id == entryID, let t = doc.recomputeTask {
            await t.value
        }
        guard let engine else { return true }
        let grace = EngineClient.Configuration().cancelGracePeriod
        return await engine.waitUntilCancellationsSettled(timeout: grace + 10)
    }

    func delete(_ entry: LibraryEntry) {
        let lib = library
        deletingEntryIDs.insert(entry.id)
        Task {
            defer { deletingEntryIDs.remove(entry.id) }
            guard await stopWritersBeforeDeleting(entry.id) else {
                alert = AppAlert(title: "Analysis not deleted",
                                 message: "The engine did not confirm that it stopped working on this analysis. Try again in a moment.")
                refreshEntries()
                return
            }
            do {
                try await Task.detached { try lib.delete(entry.id) }.value
            } catch {
                alert = AppAlert(title: "Could not delete analysis", message: Self.describe(error))
            }
            if selectedEntryID == entry.id { select(entryID: nil) }
            if currentJob?.libraryID == entry.id, currentJob?.isRunning == false { currentJob = nil }
            refreshEntries()
        }
    }

    /// Deletes every analysis, capture and the index (settings and engine are kept). A running analysis is
    /// cancelled first and the engine must have stopped before anything is removed.
    func deleteAllData() {
        let lib = library
        Task {
            guard await stopWritersBeforeDeleting(nil) else {
                alert = AppAlert(title: "Data not deleted",
                                 message: "The engine did not confirm that it stopped the running analysis. Try again in a moment.")
                return
            }
            do {
                try await Task.detached { try lib.deleteAll() }.value
            } catch {
                alert = AppAlert(title: "Could not delete all data", message: Self.describe(error))
            }
            currentJob = nil
            select(entryID: nil)
            refreshEntries()
        }
    }

    func rebuildIndex() {
        do { _ = try library.rebuildIndex() } catch { alert = AppAlert(title: "Rebuild failed", message: Self.describe(error)) }
        refreshEntries()
    }

    func thumbnailURL(for entry: LibraryEntry) -> URL? {
        guard let t = entry.thumbnailPath else { return nil }
        return library.directoryURL(for: entry.id).appendingPathComponent(t)
    }

    // MARK: Analysis

    func newAnalysis() {
        selection = .analyze
        if currentJob?.isRunning != true { currentJob = nil }
        pendingInputs = []
        sexPresentation = settings.defaultSexPresentation
        budget = settings.budget
        maintenance = settings.maintenance
        analysisPreferences = settings.preferences
    }

    /// Re-runs an analysis on the same photos with a chosen reference panel (the score is only defined
    /// relative to a same-sex-presentation panel; the app never infers it). Both choices are allowed.
    func reanalyze(_ entry: LibraryEntry, with sex: SexPresentation) {
        guard currentJob?.isRunning != true else {
            alert = AppAlert(title: "An analysis is already running", message: "Wait for it to finish, then try again.")
            return
        }
        let files = library.inputFiles(for: entry.id)
        guard !files.isEmpty else {
            alert = AppAlert(title: "Photos not available", message: "The photos of this analysis are no longer in the library.")
            return
        }
        pendingInputs = files
        sexPresentation = sex
        selection = .analyze
        startAnalysis()
    }

    func addInputs(_ urls: [URL]) {
        let accepted = urls.filter { MediaTypes.isSupported($0) }
        var seen = Set(pendingInputs.map { $0.standardizedFileURL.path })
        for u in accepted where !seen.contains(u.standardizedFileURL.path) {
            pendingInputs.append(u)
            seen.insert(u.standardizedFileURL.path)
        }
        if accepted.count < urls.count {
            alert = AppAlert(title: "Some files were skipped",
                             message: "Only photos (JPEG, PNG, HEIC, WebP, TIFF) and videos (MOV, MP4, M4V) can be analysed.")
        }
    }

    /// Runs `action` once the user has attested (D-014); asks first if not yet attested this session.
    func requireAttestation(then action: @escaping () -> Void) {
        if hasAttestedThisSession {
            action()
        } else {
            afterAttestation = action
            isAttestationPresented = true
        }
    }

    func confirmAttestation() {
        hasAttestedThisSession = true
        isAttestationPresented = false
        let action = afterAttestation
        afterAttestation = nil
        action?()
    }

    func declineAttestation() {
        isAttestationPresented = false
        afterAttestation = nil
    }

    func startAnalysis() {
        guard !pendingInputs.isEmpty, currentJob?.isRunning != true else { return }
        guard hasAttestedThisSession else {
            requireAttestation { [weak self] in self?.startAnalysis() }
            return
        }
        let inputs = pendingInputs
        let title = inputs.count == 1 ? inputs[0].deletingPathExtension().lastPathComponent : "\(inputs.count) photos/videos"
        let job = AnalysisJob(title: title, inputCount: inputs.count)
        currentJob = job
        job.task = Task { [weak self] in
            await self?.runAnalysis(job: job, inputs: inputs)
        }
    }

    func cancelAnalysis() {
        guard let job = currentJob, job.isRunning else { return }
        job.task?.cancel()
    }

    private func runAnalysis(job: AnalysisJob, inputs: [URL]) async {
        let lib = library
        let sex = sexPresentation
        var entryID: String?
        do {
            let client = try engineClient()
            let title = job.title
            let created = try await Task.detached(priority: .userInitiated) {
                try lib.createEntry(title: title, inputs: inputs, sexPresentation: sex, copier: LibraryImport.copyStrippingLocation)
            }.value
            let entry = created.entry
            let copied = created.copied
            job.importWarnings = created.warnings
            entryID = entry.id
            job.libraryID = entry.id
            try lib.update(id: entry.id) { $0.state = .running }
            refreshEntries()
            try Task.checkCancellation()

            var options = AnalyzeOptions(outputDirectory: lib.directoryURL(for: entry.id))
            options.sexPresentation = sex
            options.budget = budget
            options.maintenance = maintenance
            options.preferences = analysisPreferences
            options.performance = settings.performanceMode
            options.libraryID = entry.id
            job.phase = .running
            job.stage = "Starting engine"
            let response = try await client.analyze(inputs: copied, options: options) { progress in
                Task { @MainActor in job.apply(progress) }
            }
            job.phase = .finishing
            job.stage = "Saving results"
            let firstImage = copied.first { MediaTypes.isImage($0) }
            let dir = lib.directoryURL(for: entry.id)
            let thumb: String? = try await Task.detached(priority: .utility) { () -> String? in
                try lib.storeResultIfMissing(response.rawResult, for: entry.id)
                guard let firstImage else { return nil }
                return ImageLoader.writeThumbnail(from: firstImage, to: dir.appendingPathComponent("thumbnail.jpg")) ? "thumbnail.jpg" : nil
            }.value
            try lib.update(id: entry.id) {
                $0.absorb(response.result)
                $0.thumbnailPath = thumb
            }
            job.phase = .done
            job.fraction = 1
            if let plan = response.result.capturePlan { capturePlan = plan }
            pendingInputs = []
            refreshEntries()
            selection = .library
            select(entryID: entry.id)
        } catch is CancellationError {
            job.phase = .cancelled
            if let id = entryID { try? lib.update(id: id) { $0.state = .cancelled; $0.errorMessage = "Cancelled by you." } }
            refreshEntries()
        } catch {
            let message = Self.describe(error)
            job.phase = (error as? EngineError) == .cancelled ? .cancelled : .failed(message)
            if let id = entryID {
                try? lib.update(id: id) { $0.state = .failed; $0.errorMessage = message }
            }
            refreshEntries()
        }
    }

    // MARK: Landmark correction

    /// Starts a recompute; the task is kept on the document so deleting the analysis can wait for it.
    func startRecompute(_ doc: AnalysisDocument) {
        guard doc.recomputeTask == nil, !doc.isRecomputing else { return }
        doc.recomputeTask = Task { [weak self] in
            await self?.recompute(doc)
            doc.recomputeTask = nil
        }
    }

    /// Sends the pending landmark corrections to the engine (`recompute`), which re-measures from the stored
    /// state and writes `result_manual.json` next to the untouched `result.json`.
    func recompute(_ doc: AnalysisDocument) async {
        // Profile inputs are measured from the silhouette; the engine rejects corrections on them.
        for input in doc.original.inputs where !input.allowsLandmarkCorrection {
            for i in doc.overrides.indices(for: input.inputID) { doc.overrides.remove(inputID: input.inputID, index: i) }
        }
        guard !doc.overrides.isEmpty else {
            doc.recomputeMessage = "Nothing to recompute: no landmark has been moved."
            return
        }
        doc.isRecomputing = true
        doc.recomputeMessage = nil
        defer { doc.isRecomputing = false }
        do {
            try library.saveOverrides(doc.overrides, for: doc.id, analysisID: doc.original.analysisID)
            let client = try engineClient()
            let response = try await client.recompute(analysisDirectory: doc.directory, overrides: doc.overrides)
            doc.corrected = response.applied(to: doc.original)
            doc.showCorrected = true
            if response.fullResult != nil {
                // The engine already wrote result_manual.json; older engines only answer.
                if !library.hasManualResult(doc.id) { try library.saveRecomputed(rawFullResult: response.raw, for: doc.id) }
            } else {
                try library.saveRecomputedPatch(response.raw, for: doc.id)
            }
            let n = response.changedMeasurementIDs.isEmpty ? doc.modifiedMeasurementIDs.count : response.changedMeasurementIDs.count
            doc.recomputeMessage = n == 0
                ? "Recomputed — no measurement depends on the moved landmarks."
                : "Recomputed — \(n) measurement(s) depend on your corrections (marked). The original analysis is kept."
        } catch let e as EngineError where e.isFeatureUnavailable {
            doc.recomputeMessage = "Landmark correction is not available in the installed engine yet. Your corrections are saved and can be recomputed later."
        } catch let e as EngineError where e.isInvalidLandmarkOverride {
            var detail = ""
            if case .rpc(_, let message, _) = e { detail = message }
            doc.recomputeMessage = "The engine rejected the correction: \(detail). Move the point back onto the face inside the photo, or reset corrections."
        } catch is CancellationError {
            doc.recomputeMessage = "Recompute cancelled."
        } catch {
            doc.recomputeMessage = Self.describe(error)
        }
        refreshEntries()
    }

    /// Saves in-progress landmark corrections (called when a drag ends).
    func persistOverrides(_ doc: AnalysisDocument) {
        try? library.saveOverrides(doc.overrides, for: doc.id, analysisID: doc.original.analysisID)
    }

    func resetCorrections(_ doc: AnalysisDocument) {
        doc.overrides.removeAll()
        doc.corrected = nil
        doc.showCorrected = true
        doc.recomputeMessage = "Corrections removed — showing the original analysis."
        // Removes overrides.json and every corrected result (result_manual.json, ...); result.json is untouched.
        try? library.saveOverrides(doc.overrides, for: doc.id)
        refreshEntries()
    }

    // MARK: Export

    func requestExport() {
        guard openDocument != nil else { return }
        isExportSheetPresented = true
    }

    func export(_ doc: AnalysisDocument, format: ExportFormat, privacy: ExportPrivacy) async {
        do {
            var produced: URL
            do {
                let client = try engineClient()
                var photos: [String: URL] = [:]
                if privacy.includePhotos {
                    for input in doc.result.inputs {
                        if let url = library.imageURL(for: input, in: doc.id) { photos[input.inputID] = url }
                    }
                }
                let path = try await client.export(analysisDirectory: doc.directory, format: format, privacy: privacy, photos: photos)
                produced = library.resolve(path, in: doc.id)
                if format == .json, let data = try? Data(contentsOf: produced) {
                    // Double-check what leaves the app: the engine keeps measurement geometry (drawn from
                    // landmark coordinates) even when landmarks are excluded.
                    try PrivacyFilter.filteredResultJSON(data, privacy: privacy).write(to: produced, options: .atomic)
                }
            } catch let e as EngineError where e.isFeatureUnavailable && format == .json {
                // App-side JSON export with the same privacy rules.
                let raw = try Data(contentsOf: library.resultURL(for: doc.id))
                let filtered = try PrivacyFilter.filteredResultJSON(raw, privacy: privacy)
                let dir = doc.directory.appendingPathComponent(LibraryStore.exportsFolder, isDirectory: true)
                try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
                produced = dir.appendingPathComponent("result_export.json")
                try filtered.write(to: produced, options: .atomic)
            }
            let panel = NSSavePanel()
            panel.title = "Export Analysis"
            panel.nameFieldStringValue = ExportFiles.suggestedName(for: doc.entry, format: format)
            panel.allowedContentTypes = [format.contentType]
            panel.canCreateDirectories = true
            guard panel.runModal() == .OK, let destination = panel.url else { return }
            let final = try ExportFiles.copy(produced, to: destination, overwrite: true)
            NSWorkspace.shared.activateFileViewerSelecting([final])
        } catch let e as EngineError where e.isFeatureUnavailable {
            alert = AppAlert(title: "\(format.label) export not available",
                             message: "The installed engine cannot export \(format.label) yet. JSON export is always available.")
        } catch {
            alert = AppAlert(title: "Export failed", message: Self.describe(error))
        }
    }

    // MARK: Labs

    func photoLab(paths urls: [URL]) async throws -> JSONValue {
        try await engineClient().photoLab(paths: urls)
    }

    func simulate(_ doc: AnalysisDocument, inputID: String, kind: String, params: JSONValue) async throws -> SimulationOutput {
        try await engineClient().simulate(analysisDirectory: doc.directory, inputID: inputID, kind: kind, params: params)
    }

    func quickCheck(_ url: URL) async throws -> QuickCheckResult {
        try await engineClient().quickCheck(path: url)
    }

    /// Loads a library analysis without making it the selected report (Style Lab, comparison).
    func loadDocument(_ entry: LibraryEntry) async throws -> AnalysisDocument {
        let lib = library
        let id = entry.id
        let loaded = try await Task.detached(priority: .userInitiated) { () -> (AnalysisResult, AnalysisResult?, LandmarkOverrides?) in
            let original = try lib.loadResult(id)
            return (original, lib.loadCorrected(id, original: original), lib.loadOverrides(id))
        }.value
        return AnalysisDocument(entry: entry, directory: lib.directoryURL(for: id), original: loaded.0,
                                corrected: loaded.1, overrides: loaded.2 ?? LandmarkOverrides())
    }

    // MARK: Capture hand-off

    func analyzeCaptures(_ urls: [URL]) {
        pendingInputs = []
        addInputs(urls)
        selection = .analyze
    }

    // MARK: Encyclopedia

    func loadEncyclopediaIfNeeded() {
        guard !encyclopediaLoaded else { return }
        encyclopediaLoaded = true
        let dirs = KnowledgeBase.defaultDirectories(bundleResources: Bundle.main.resourceURL, paths: paths)
        let roots = EncyclopediaIndex.defaultRoots(bundleResources: Bundle.main.resourceURL, paths: paths)
        Task {
            let kb = await Task.detached(priority: .utility) { () -> KnowledgeBase? in
                for d in dirs { if let k = KnowledgeBase.load(directory: d) { return k } }
                return nil
            }.value
            if let kb {
                self.knowledge = kb
            } else {
                let articles = await Task.detached(priority: .utility) { EncyclopediaIndex.load(roots: roots) }.value
                self.encyclopedia = articles
            }
        }
    }

    /// Opens an Encyclopedia article (id or slug), e.g. from a measurement or recommendation.
    func openArticle(_ id: String) {
        loadEncyclopediaIfNeeded()
        encyclopediaSelection = knowledge?.article(id)?.id ?? id
        selection = .encyclopedia
    }

    // MARK: Capture plan & simulation capabilities

    /// Uses the capture plan of the most recent completed analysis when none is loaded yet.
    func loadLatestCapturePlan() {
        guard capturePlan == nil else { return }
        guard let latest = entries.first(where: { $0.state == .complete }) else { return }
        let lib = library
        let id = latest.id
        Task {
            let plan = await Task.detached(priority: .utility) { () -> CapturePlan? in
                (try? lib.loadResult(id))?.capturePlan
            }.value
            if self.capturePlan == nil { self.capturePlan = plan }
        }
    }

    /// Asks the engine for simulation kinds/bounds; falls back to the bundled / installed snapshot.
    func loadSimulationCapabilities() async {
        if simulationCapabilities != nil { return }
        do {
            simulationCapabilities = try await engineClient().simulationCapabilities()
            simulationCapabilitiesError = nil
            return
        } catch {
            simulationCapabilitiesError = Self.describe(error)
        }
        var files: [URL] = [paths.engineDir.appendingPathComponent("simulate_capabilities.json")]
        if let r = Bundle.main.resourceURL { files.insert(r.appendingPathComponent("simulate_capabilities.json"), at: 0) }
        for f in files {
            if let data = try? Data(contentsOf: f), let caps = try? SimulationCapabilities.decode(from: data) {
                simulationCapabilities = caps
                return
            }
        }
    }

    // MARK: Helpers

    nonisolated static func describe(_ error: Error) -> String {
        if let e = error as? LocalizedError {
            return [e.errorDescription, e.recoverySuggestion].compactMap { $0 }.joined(separator: "\n\n")
        }
        return error.localizedDescription
    }
}

enum MediaTypes {
    static let imageExtensions: Set<String> = ["jpg", "jpeg", "png", "heic", "heif", "webp", "tif", "tiff"]
    static let videoExtensions: Set<String> = ["mov", "mp4", "m4v"]
    static func isImage(_ url: URL) -> Bool { imageExtensions.contains(url.pathExtension.lowercased()) }
    static func isVideo(_ url: URL) -> Bool { videoExtensions.contains(url.pathExtension.lowercased()) }
    static func isSupported(_ url: URL) -> Bool { isImage(url) || isVideo(url) }
    static var contentTypes: [UTType] { [.image, .movie, .mpeg4Movie, .quickTimeMovie] }
}

extension ExportFormat {
    var contentType: UTType {
        switch self {
        case .pdf: return .pdf
        case .json: return .json
        case .html: return .html
        }
    }
}
