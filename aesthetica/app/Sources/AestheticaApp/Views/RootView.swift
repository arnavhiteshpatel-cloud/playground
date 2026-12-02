import SwiftUI
import UniformTypeIdentifiers
import AestheticaCore

struct RootView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        NavigationSplitView {
            List(selection: $model.selection) {
                Section("Analysis") {
                    sidebarRow(.analyze)
                    sidebarRow(.capture)
                    sidebarRow(.library)
                }
                Section("Labs") {
                    sidebarRow(.photoLab)
                    sidebarRow(.styleLab)
                }
                Section("Reference") {
                    sidebarRow(.encyclopedia)
                    sidebarRow(.settings)
                }
            }
            .listStyle(.sidebar)
            .navigationSplitViewColumnWidth(min: 180, ideal: 200, max: 260)
            .safeAreaInset(edge: .bottom) { EngineStatusFooter().padding(8) }
        } detail: {
            detail
        }
        .fileImporter(isPresented: $model.isImporting, allowedContentTypes: MediaTypes.contentTypes,
                      allowsMultipleSelection: true) { result in
            switch result {
            case .success(let urls):
                model.selection = .analyze
                model.addInputs(urls)
            case .failure(let error):
                model.alert = AppAlert(title: "Could not open files", message: error.localizedDescription)
            }
        }
        .alert(model.alert?.title ?? "", isPresented: Binding(
            get: { model.alert != nil },
            set: { if !$0 { model.alert = nil } }
        ), presenting: model.alert) { _ in
            Button("OK", role: .cancel) {}
        } message: { a in
            Text(a.message)
        }
        .sheet(isPresented: Binding(
            get: { model.isAttestationPresented },
            set: { if !$0 { model.declineAttestation() } }
        )) {
            AttestationSheet()
        }
        .sheet(isPresented: $model.isExportSheetPresented) {
            if let doc = model.openDocument {
                ExportSheet(document: doc)
            }
        }
        .confirmationDialog("Delete this analysis?", isPresented: Binding(
            get: { model.pendingDeletion != nil },
            set: { if !$0 { model.pendingDeletion = nil } }
        ), titleVisibility: .visible, presenting: model.pendingDeletion) { entry in
            Button("Delete “\(entry.title)”", role: .destructive) { model.delete(entry) }
            Button("Cancel", role: .cancel) {}
        } message: { entry in
            Text(model.isAnalysisRunning(for: entry.id)
                 ? "This analysis is still running: it is cancelled first, and the files are removed once the engine has stopped. The photos, results and any corrections are permanently removed from this Mac."
                 : "The photos, results and any corrections stored for this analysis are permanently removed from this Mac.")
        }
        .onChange(of: model.settings) {
            model.settingsDidChange()
        }
        .task {
            await model.refreshEngineStatus()
        }
    }

    private func sidebarRow(_ item: SidebarItem) -> some View {
        Label(item.title, systemImage: item.symbol)
            .tag(item)
            .badge(badgeCount(item))
    }

    private func badgeCount(_ item: SidebarItem) -> Int {
        if item == .analyze, model.currentJob?.isRunning == true { return 1 }
        return 0
    }

    @ViewBuilder
    private var detail: some View {
        switch model.selection ?? .analyze {
        case .analyze: AnalyzeView()
        case .capture: CaptureView()
        case .library: LibraryView()
        case .photoLab: PhotoLabView()
        case .styleLab: StyleLabView()
        case .encyclopedia: EncyclopediaView()
        case .settings: SettingsView()
        }
    }
}

/// Small engine indicator at the bottom of the sidebar.
struct EngineStatusFooter: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(color).frame(width: 8, height: 8).accessibilityHidden(true)
            Text(text).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            Spacer()
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Engine status: \(text)")
        .help(model.engineProblem ?? model.engineOrigin ?? "")
    }

    private var color: Color {
        if model.engineProblem != nil { return .red }
        switch model.engineState {
        case .running: return model.engineInfo?.isHealthy == false ? .orange : .green
        case .crashed: return .orange
        case .unavailable: return .red
        case .stopped: return .gray
        }
    }

    private var text: String {
        if model.engineProblem != nil { return "Engine unavailable" }
        switch model.engineState {
        case .running: return "Engine \(model.engineInfo?.version ?? "running")"
        case .crashed: return "Engine restarting"
        case .unavailable: return "Engine unavailable"
        case .stopped: return "Engine idle"
        }
    }
}

/// Export options: format and privacy toggles (defaults from Settings → Privacy).
struct ExportSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let document: AnalysisDocument
    @State private var format: ExportFormat = .pdf
    @State private var includePhotos = false
    @State private var includeEXIF = false
    @State private var includeLandmarks = false
    @State private var includeSourceNames = false
    @State private var isExporting = false

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("Export Analysis").font(.title2.bold())
            Form {
                Picker("Format", selection: $format) {
                    ForEach(ExportFormat.allCases) { f in Text(f.label).tag(f) }
                }
                .pickerStyle(.segmented)
                Toggle("Include photos", isOn: $includePhotos)
                Toggle("Include landmark coordinates", isOn: $includeLandmarks)
                Toggle("Include camera metadata (EXIF)", isOn: $includeEXIF)
                Toggle("Include original file names", isOn: $includeSourceNames)
                Text("Exports are written only where you choose. Landmark coordinates form a biometric face template. Measurements and their uncertainty are always included.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            .formStyle(.grouped)
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button {
                    isExporting = true
                    let privacy = ExportPrivacy(includePhotos: includePhotos, includeEXIF: includeEXIF,
                                                includeLandmarks: includeLandmarks, includeSourceNames: includeSourceNames)
                    let f = format
                    Task {
                        await model.export(document, format: f, privacy: privacy)
                        isExporting = false
                        dismiss()
                    }
                } label: {
                    if isExporting { ProgressView().controlSize(.small) } else { Text("Export…") }
                }
                .keyboardShortcut(.defaultAction)
                .disabled(isExporting)
            }
        }
        .padding(20)
        .frame(width: 460)
        .onAppear {
            includePhotos = model.settings.exportIncludePhotos
            includeEXIF = model.settings.exportIncludeEXIF
            includeLandmarks = model.settings.exportIncludeLandmarks
            includeSourceNames = model.settings.exportIncludeSourceNames
        }
    }
}

/// D-014: one-time-per-session attestation before any analysis. No automated age estimation is used.
struct AttestationSheet: View {
    @Environment(AppModel.self) private var model
    @State private var confirmed = false

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Label("Before analysing", systemImage: "person.badge.shield.checkmark")
                .font(.title2.bold())
            Text("Aesthetica only analyses photos of adults who have agreed to it. Please confirm:")
                .fixedSize(horizontal: false, vertical: true)
            Toggle(isOn: $confirmed) {
                Text("The person in these photos is an adult (18+) who has consented to this analysis.")
                    .fixedSize(horizontal: false, vertical: true)
            }
            .toggleStyle(.checkbox)
            Text("You are asked once per session. Aesthetica does not estimate age from photos.")
                .font(.caption).foregroundStyle(.secondary)
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { model.declineAttestation() }
                    .keyboardShortcut(.cancelAction)
                Button("Continue") { model.confirmAttestation() }
                    .keyboardShortcut(.defaultAction)
                    .disabled(!confirmed)
            }
        }
        .padding(22)
        .frame(width: 460)
    }
}
