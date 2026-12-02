import SwiftUI
import AppKit
import AestheticaCore

struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @State private var confirmDeleteAll = false
    @State private var showLog = false
    @State private var diskUsage: Int64?
    @State private var frameworksText = ""

    var body: some View {
        @Bindable var model = model
        Form {
            engineSection
            Section("Analysis defaults") {
                Picker("Performance", selection: $model.settings.performanceMode) {
                    ForEach(PerformanceMode.allCases) { p in Text(p.label).tag(p) }
                }
                Picker("Reference norms", selection: $model.settings.defaultSexPresentation) {
                    ForEach(SexPresentation.allCases) { s in Text(s.label).tag(s) }
                }
                Text("Used only to pick reference ranges. You choose it for each analysis; it is never inferred from your photos.")
                    .font(.caption).foregroundStyle(.secondary)
                Picker("Budget", selection: $model.settings.budget) {
                    ForEach(PreferenceLevel.allCases) { p in Text(p.label).tag(p) }
                }
                Picker("Maintenance", selection: $model.settings.maintenance) {
                    ForEach(PreferenceLevel.allCases) { p in Text(p.label).tag(p) }
                }
                TextField("Frameworks (comma-separated ids; empty = engine default)", text: $frameworksText)
                    .onSubmit { applyFrameworks() }
                Toggle("Show community frameworks (evidence class 4)", isOn: $model.settings.showCommunityFrameworks)
                Stepper(value: $model.settings.analyzeInactivityTimeoutSeconds, in: 60...3600, step: 60) {
                    Text("Stop waiting after \(Int(model.settings.analyzeInactivityTimeoutSeconds / 60)) min without progress")
                }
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
        .onDisappear { applyFrameworks() }
        .onAppear {
            frameworksText = model.settings.frameworks.joined(separator: ", ")
            refreshUsage()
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
            Label("No notifications, streaks or leaderboards.", systemImage: "bell.slash")
            Toggle("Include photos and landmark positions in exports by default", isOn: $model.settings.exportIncludePhotos)
            Toggle("Include camera metadata (EXIF) in exports by default", isOn: $model.settings.exportIncludeEXIF)
            Text("Engine logs never contain image data or landmark coordinates and are kept in memory only.")
                .font(.caption).foregroundStyle(.secondary)
            Button(role: .destructive) {
                confirmDeleteAll = true
            } label: {
                Label("Delete All Data…", systemImage: "trash")
            }
        }
    }

    private func applyFrameworks() {
        model.settings.frameworks = frameworksText.split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
    }

    private func refreshUsage() {
        let lib = model.library
        Task {
            let bytes = await Task.detached(priority: .utility) { lib.diskUsage() }.value
            diskUsage = bytes
        }
    }
}
