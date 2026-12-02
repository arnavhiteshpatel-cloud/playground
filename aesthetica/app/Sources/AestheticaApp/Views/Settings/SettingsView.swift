import SwiftUI
import AppKit
import AestheticaCore

struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @State private var confirmDeleteAll = false
    @State private var showLog = false
    @State private var diskUsage: Int64?
    @State private var editingPreferences = false

    var body: some View {
        @Bindable var model = model
        Form {
            engineSection
            Section("Analysis defaults") {
                Picker("Performance", selection: $model.settings.performanceMode) {
                    ForEach(PerformanceMode.allCases) { p in Text(p.label).tag(p) }
                }
                Picker("Reference panel", selection: $model.settings.defaultSexPresentation) {
                    ForEach(SexPresentation.allCases) { s in Text(s.label).tag(s) }
                }
                Text("The overall estimate is defined only relative to a rater panel of the chosen sex presentation. With “Unspecified”, measurements and advice are shown but the score and reference positions are withheld. You choose for each analysis (you may run both); it is never inferred from your photos.")
                    .font(.caption).foregroundStyle(.secondary)
                Picker("Budget", selection: $model.settings.budget) {
                    ForEach(PreferenceLevel.allCases) { p in Text(p.label).tag(p) }
                }
                Picker("Maintenance", selection: $model.settings.maintenance) {
                    ForEach(PreferenceLevel.allCases) { p in Text(p.label).tag(p) }
                }
                Toggle("Show community frameworks (evidence class 4)", isOn: $model.settings.showCommunityFrameworks)
                Toggle("Show community tier terms", isOn: $model.settings.showCommunityTierTerms)
                Text("Informal forum labels such as “LTN / LTB” are shown only next to the neutral tier label and marked “community term”. Offensive terms are never shown.")
                    .font(.caption).foregroundStyle(.secondary)
                Stepper(value: $model.settings.analyzeInactivityTimeoutSeconds, in: 60...3600, step: 60) {
                    Text("Stop waiting after \(Int(model.settings.analyzeInactivityTimeoutSeconds / 60)) min without progress")
                }
            }
            Section("Preferences for suggestions") {
                LabeledContent("Answered", value: "\(model.settings.preferences.answeredCount) of \(PreferenceCatalog.questions.count)")
                Text("Goals, style openness (makeup, facial hair, hair length), self-reported habits and opt-in topics (educational procedure information, well-being). Used only to choose and rank suggestions; you can change them for each analysis.")
                    .font(.caption).foregroundStyle(.secondary)
                Button("Edit Preferences…") { editingPreferences = true }
            }
            Section("Capture") {
                Toggle("Auto-capture when the frame is ready", isOn: $model.settings.autoCaptureEnabled)
                Toggle("Offer a head-turn video in the guided sequence", isOn: $model.settings.captureIncludeHeadTurnVideo)
                Toggle("Show sensor values over the preview", isOn: $model.settings.showCaptureDiagnostics)
                Slider(value: $model.settings.cameraHorizontalFOVDegrees, in: 40...110, step: 1) {
                    Text("Camera field of view: \(Int(model.settings.cameraHorizontalFOVDegrees))°")
                }
                Text("Used to estimate camera distance from eye spacing during capture guidance (Mac cameras are typically 65–80°).")
                    .font(.caption).foregroundStyle(.secondary)
            }
            storageSection
            privacySection
        }
        .formStyle(.grouped)
        .navigationTitle("Settings")
        .onAppear { refreshUsage() }
        .sheet(isPresented: $editingPreferences) {
            PreferencesSheet(title: "Default preferences", preferences: $model.settings.preferences)
        }
        .confirmationDialog("Delete all Aesthetica data?", isPresented: $confirmDeleteAll, titleVisibility: .visible) {
            Button("Delete All Analyses, Photos and Captures", role: .destructive) {
                model.deleteAllData()
                refreshUsage()
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("This permanently removes every analysis, copied photo, correction, export and capture stored by Aesthetica on this Mac. Settings and the installed engine are kept.")
        }
    }

    // MARK: Engine

    private var engineSection: some View {
        @Bindable var model = model
        return Section("Analysis engine") {
            HStack {
                Circle().fill(statusColor).frame(width: 10, height: 10)
                Text(statusText)
                Spacer()
                if model.isCheckingEngine { ProgressView().controlSize(.small) }
                Button("Check") { Task { await model.refreshEngineStatus() } }
                Button("Restart") { Task { await model.restartEngine() } }
            }
            .accessibilityElement(children: .combine)
            if let info = model.engineInfo {
                LabeledContent("Version", value: info.version ?? "unknown")
                if let m = info.methodologyVersion { LabeledContent("Methodology", value: m) }
                LabeledContent("Models", value: info.modelsOK == true ? "OK (verified)" : (info.modelsOK == false ? "Missing or failed verification" : "Unknown"))
                LabeledContent("Registries", value: info.registryOK == true ? "OK" : (info.registryOK == false ? "Missing" : "Unknown"))
            }
            if let problem = model.engineProblem {
                Text(problem).font(.caption).foregroundStyle(.red).textSelection(.enabled)
            }
            if let origin = model.engineOrigin {
                LabeledContent("Location", value: origin)
            }
            EngineNetworkStatusRow()
            HStack {
                TextField("Python interpreter (optional override)", text: Binding(
                    get: { model.settings.enginePythonPath ?? "" },
                    set: { model.settings.enginePythonPath = $0.isEmpty ? nil : $0 }
                ))
                Button("Choose…") {
                    let panel = NSOpenPanel()
                    panel.canChooseFiles = true
                    panel.canChooseDirectories = false
                    panel.showsHiddenFiles = true
                    panel.message = "Choose the python3 of a virtual environment that has the aesthetica engine installed"
                    if panel.runModal() == .OK, let url = panel.url { model.settings.enginePythonPath = url.path }
                }
            }
            HStack {
                Button {
                    Task { await model.runInstaller() }
                } label: {
                    Label("Install / Repair Engine…", systemImage: "arrow.down.circle")
                }
                .disabled(model.isInstalling)
                if model.isInstalling { ProgressView().controlSize(.small) }
                Spacer()
                Button("Show Engine Folder") {
                    NSWorkspace.shared.activateFileViewerSelecting([model.paths.engineDir])
                }
            }
            Text("Installing downloads Python packages and model files (verified by SHA-256). It is the only time Aesthetica uses the network; analysis itself is fully offline.")
                .font(.caption).foregroundStyle(.secondary)
            if !model.installerLog.isEmpty {
                ScrollView {
                    Text(model.installerLog.suffix(400).joined(separator: "\n"))
                        .font(.caption.monospaced())
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                }
                .frame(height: 140)
            }
            DisclosureGroup("Recent engine log", isExpanded: $showLog) {
                ScrollView {
                    Text(model.engineLog.isEmpty ? "No log output." : model.engineLog.suffix(200).joined(separator: "\n"))
                        .font(.caption.monospaced())
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                }
                .frame(height: 140)
            }
        }
    }

    private var statusColor: Color {
        if model.engineProblem != nil { return .red }
        switch model.engineState {
        case .running: return model.engineInfo?.isHealthy == false ? .orange : .green
        case .crashed: return .orange
        case .unavailable: return .red
        case .stopped: return .gray
        }
    }

    private var statusText: String {
        if model.engineProblem != nil { return "Not available" }
        switch model.engineState {
        case .running(let pid): return "Running (pid \(pid))"
        case .crashed(let status): return "Crashed (status \(status)) — restarts automatically"
        case .unavailable(let why): return "Unavailable: \(why)"
        case .stopped: return "Idle (starts on demand)"
        }
    }

    // MARK: Storage

    private var storageSection: some View {
        @Bindable var model = model
        return Section("Storage") {
            LabeledContent("Library location", value: model.paths.dataRoot.path)
            HStack {
                Button("Change…") {
                    let panel = NSOpenPanel()
                    panel.canChooseDirectories = true
                    panel.canChooseFiles = false
                    panel.canCreateDirectories = true
                    panel.message = "Choose where Aesthetica stores analyses (existing analyses are not moved)"
                    if panel.runModal() == .OK, let url = panel.url {
                        model.settings.dataLocation = url.path
                        refreshUsage()
                    }
                }
                Button("Use Default") { model.settings.dataLocation = nil; refreshUsage() }
                    .disabled(model.settings.dataLocation == nil)
                Spacer()
                Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([model.paths.libraryDir]) }
            }
            LabeledContent("Analyses", value: "\(model.entries.count)")
            LabeledContent("Space used", value: diskUsage.map { ByteCountFormatter.string(fromByteCount: $0, countStyle: .file) } ?? "…")
            Button("Rebuild Library Index") { model.rebuildIndex() }
        }
    }

    // MARK: Privacy

    private var privacySection: some View {
        @Bindable var model = model
        return Section("Privacy") {
            Label("Everything runs locally. No telemetry, no accounts, no network access during analysis.", systemImage: "lock.shield")
            EngineNetworkStatusRow()
            Label("No notifications, streaks or leaderboards.", systemImage: "bell.slash")
            Text("Export defaults (each can be changed when exporting):").font(.callout)
            Toggle("Include photos", isOn: $model.settings.exportIncludePhotos)
            Toggle("Include landmark coordinates (a biometric face template)", isOn: $model.settings.exportIncludeLandmarks)
            Toggle("Include camera metadata (EXIF)", isOn: $model.settings.exportIncludeEXIF)
            Toggle("Include original file names", isOn: $model.settings.exportIncludeSourceNames)
            Toggle("Exclude the library from Time Machine backups", isOn: $model.settings.excludeLibraryFromBackups)
            Text("Location (GPS) data is removed from photos and videos when they are copied into the library, without re-encoding; photo camera and lens data are kept because the analysis needs them. If removal is not possible you are told.")
                .font(.caption).foregroundStyle(.secondary)
            Text("Engine logs never contain image data or landmark coordinates and are kept in memory only.")
                .font(.caption).foregroundStyle(.secondary)
            Button(role: .destructive) {
                confirmDeleteAll = true
            } label: {
                Label("Delete All Data…", systemImage: "trash")
            }
        }
    }

    private func refreshUsage() {
        let lib = model.library
        Task {
            let bytes = await Task.detached(priority: .utility) { lib.diskUsage() }.value
            diskUsage = bytes
        }
    }
}

/// States that the engine runs with network access denied — only once the sandbox demonstrably applied
/// (verified by a probe inside the same sandbox); otherwise a warning (adversarial audit A-11).
struct EngineNetworkStatusRow: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        switch model.engineNetworkIsolation {
        case .denied:
            Label("The analysis engine runs with network access denied (macOS sandbox profile, verified when it started).",
                  systemImage: "network.slash")
                .foregroundStyle(.green)
                .fixedSize(horizontal: false, vertical: true)
        case .unknown:
            Label(model.engineSandboxed
                  ? "Checking that the engine's network access is denied…"
                  : "The engine's network isolation is checked when the engine starts.",
                  systemImage: "network.slash")
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        case .unavailable:
            Label("Warning: the engine is not sandboxed on this system (sandbox-exec is unavailable). Its network requests are only redirected to a closed local port.",
                  systemImage: "exclamationmark.triangle.fill")
                .foregroundStyle(.orange)
                .fixedSize(horizontal: false, vertical: true)
        case .notConfirmed(let why):
            VStack(alignment: .leading, spacing: 2) {
                Label("Warning: the engine runs in a deny-network sandbox, but denial could not be confirmed. Network requests are also redirected to a closed local port.",
                      systemImage: "exclamationmark.triangle.fill")
                    .foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
                Text(why).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
            }
        }
    }
}
