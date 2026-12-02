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
        } message: { _ in
            Text("The photos, results and any corrections stored for this analysis are permanently removed from this Mac.")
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
    @State private var isExporting = false

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("Export Analysis").font(.title2.bold())
            Form {
                Picker("Format", selection: $format) {
                    ForEach(ExportFormat.allCases) { f in Text(f.label).tag(f) }
                }
                .pickerStyle(.segmented)
                Toggle("Include photos and landmark positions", isOn: $includePhotos)
                Toggle("Include camera metadata (EXIF)", isOn: $includeEXIF)
                Text("Exports are written only where you choose. Excluding photos also removes landmark coordinates, which form a biometric face template. Measurements and their uncertainty are always included.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            .formStyle(.grouped)
            HStack {
                Spacer()
                Button("Cancel", role: .cancel) { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button {
                    isExporting = true
                    let privacy = ExportPrivacy(includePhotos: includePhotos, includeEXIF: includeEXIF)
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
        }
    }
}
