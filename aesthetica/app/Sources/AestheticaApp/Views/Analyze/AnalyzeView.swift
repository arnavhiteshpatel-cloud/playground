import SwiftUI
import UniformTypeIdentifiers
import AestheticaCore

struct AnalyzeView: View {
    @Environment(AppModel.self) private var model
    @State private var isDropTargeted = false
    @State private var selectedInputs = Set<URL>()

    var body: some View {
        @Bindable var model = model
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                header
                if model.engineProblem != nil {
                    EngineMissingBanner()
                }
                if let job = model.currentJob {
                    AnalysisProgressPanel(job: job)
                }
                if model.currentJob?.isRunning != true {
                    dropZone
                    if !model.pendingInputs.isEmpty { inputList }
                    optionsForm
                    startRow
                }
            }
            .padding(24)
            .frame(maxWidth: 860, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .navigationTitle("Analyze")
        .sheet(isPresented: $model.isPreferencesSheetPresented) {
            PreferencesSheet(title: "Preferences for this analysis", preferences: $model.analysisPreferences,
                             secondaryActionTitle: "Save as My Defaults",
                             secondaryAction: { model.settings.preferences = model.analysisPreferences })
        }
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { model.isImporting = true } label: { Label("Add Photos…", systemImage: "plus") }
                    .help("Add photos or videos (⌘O)")
                    .disabled(model.currentJob?.isRunning == true)
            }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("New analysis").font(.largeTitle.bold())
            Text("Add one or more photos or a short head-turn video of the same person. Several views (frontal, ¾, profile) give more measurements and narrower uncertainty. Everything runs on this Mac.")
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var dropZone: some View {
        VStack(spacing: 10) {
            Image(systemName: "square.and.arrow.down.on.square")
                .font(.system(size: 38))
                .foregroundStyle(isDropTargeted ? Color.accentColor : .secondary)
                .accessibilityHidden(true)
            Text("Drop photos or videos here").font(.title3.weight(.semibold))
            Text("JPEG, PNG, HEIC, WebP, TIFF · MOV, MP4").font(.caption).foregroundStyle(.secondary)
            HStack {
                Button("Choose Files…") { model.isImporting = true }
                Button("Use Guided Capture") { model.selection = .capture }
            }
        }
        .frame(maxWidth: .infinity, minHeight: 170)
        .background(RoundedRectangle(cornerRadius: 14).fill(isDropTargeted ? Color.accentColor.opacity(0.08) : Color.clear))
        .overlay(
            RoundedRectangle(cornerRadius: 14)
                .strokeBorder(style: StrokeStyle(lineWidth: 2, dash: [7, 5]))
                .foregroundStyle(isDropTargeted ? Color.accentColor : Color.secondary.opacity(0.5))
        )
        .onDrop(of: [UTType.fileURL], isTargeted: $isDropTargeted) { providers in
            loadDroppedURLs(providers) { urls in model.addInputs(urls) }
            return true
        }
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Drop zone for photos and videos")
    }

    private var inputList: some View {
        SectionCard(title: "Inputs (\(model.pendingInputs.count))", systemImage: "photo.stack") {
            ScrollView(.horizontal) {
                HStack(spacing: 10) {
                    ForEach(model.pendingInputs, id: \.self) { url in
                        InputThumbnail(url: url, isSelected: selectedInputs.contains(url)) {
                            model.pendingInputs.removeAll { $0 == url }
                            selectedInputs.remove(url)
                        }
                        .onTapGesture {
                            if selectedInputs.contains(url) { selectedInputs.remove(url) } else { selectedInputs.insert(url) }
                        }
                    }
                }
                .padding(.vertical, 4)
            }
            HStack {
                Button("Remove Selected") {
                    model.pendingInputs.removeAll { selectedInputs.contains($0) }
                    selectedInputs.removeAll()
                }
                .disabled(selectedInputs.isEmpty)
                Button("Clear All") {
                    model.pendingInputs.removeAll()
                    selectedInputs.removeAll()
                }
                Spacer()
                if model.pendingInputs.count == 1 {
                    Text("Tip: add ¾ and profile photos for jaw, chin and nose-profile measurements.")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
        }
    }

    private var optionsForm: some View {
        @Bindable var model = model
        return SectionCard(title: "Options", systemImage: "slider.horizontal.3") {
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 12) {
                GridRow {
                    Text("Reference panel")
                    VStack(alignment: .leading, spacing: 4) {
                        Picker("Reference panel", selection: $model.sexPresentation) {
                            ForEach(SexPresentation.allCases) { s in Text(s.label).tag(s) }
                        }
                        .labelsHidden()
                        .pickerStyle(.segmented)
                        .frame(maxWidth: 320)
                        Text("Chosen by you; Aesthetica never infers it. The overall estimate is only defined relative to a rater panel of the chosen presentation — with “Unspecified” you get measurements, photo feedback and advice, but the score and reference positions are withheld. You can re-run with either reference later.")
                            .font(.caption).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                GridRow {
                    Text("Budget")
                    Picker("Budget", selection: $model.budget) {
                        ForEach(PreferenceLevel.allCases) { p in Text(p.label).tag(p) }
                    }
                    .labelsHidden()
                    .frame(maxWidth: 220)
                }
                GridRow {
                    Text("Maintenance")
                    Picker("Maintenance", selection: $model.maintenance) {
                        ForEach(PreferenceLevel.allCases) { p in Text(p.label).tag(p) }
                    }
                    .labelsHidden()
                    .frame(maxWidth: 220)
                }
                GridRow {
                    Text("Preferences")
                    HStack {
                        Button("Edit Preferences…") { model.isPreferencesSheetPresented = true }
                        Text("\(model.analysisPreferences.answeredCount) answered").font(.caption).foregroundStyle(.secondary)
                    }
                }
                GridRow {
                    Text("Performance")
                    Picker("Performance", selection: $model.settings.performanceMode) {
                        ForEach(PerformanceMode.allCases) { p in Text(p.label).tag(p) }
                    }
                    .labelsHidden()
                    .frame(maxWidth: 360)
                }
            }
        }
    }

    private var startRow: some View {
        HStack {
            if model.pendingInputs.isEmpty {
                Text("Add at least one photo or video to begin.").foregroundStyle(.secondary)
            }
            Spacer()
            Button {
                model.startAnalysis()
            } label: {
                Label("Analyze", systemImage: "play.fill").frame(minWidth: 120)
            }
            .controlSize(.large)
            .buttonStyle(.borderedProminent)
            .keyboardShortcut(.return, modifiers: .command)
            .disabled(model.pendingInputs.isEmpty || model.currentJob?.isRunning == true)
        }
    }
}

/// Resolves dropped file URLs from item providers (Finder drags).
func loadDroppedURLs(_ providers: [NSItemProvider], completion: @escaping @MainActor ([URL]) -> Void) {
    let group = DispatchGroup()
    let collected = URLCollector()
    for provider in providers where provider.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) {
        group.enter()
        provider.loadItem(forTypeIdentifier: UTType.fileURL.identifier, options: nil) { item, _ in
            defer { group.leave() }
            if let data = item as? Data, let url = URL(dataRepresentation: data, relativeTo: nil) {
                collected.add(url)
            } else if let url = item as? URL {
                collected.add(url)
            }
        }
    }
    group.notify(queue: .main) {
        let urls = collected.urls
        MainActor.assumeIsolated { completion(urls) }
    }
}

private final class URLCollector: @unchecked Sendable {
    private let lock = NSLock()
    private var storage: [URL] = []
    func add(_ u: URL) { lock.lock(); storage.append(u); lock.unlock() }
    var urls: [URL] { lock.lock(); defer { lock.unlock() }; return storage }
}

struct InputThumbnail: View {
    let url: URL
    var isSelected = false
    let onRemove: () -> Void

    var body: some View {
        VStack(spacing: 4) {
            ZStack(alignment: .topTrailing) {
                Group {
                    if MediaTypes.isVideo(url) {
                        Image(systemName: "film").font(.largeTitle).foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .background(Color.secondary.opacity(0.1))
                    } else {
                        AsyncLocalImage(url: url, maxPixel: 240, contentMode: .fill)
                    }
                }
                .frame(width: 110, height: 110)
                .clipShape(RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(isSelected ? Color.accentColor : Color.clear, lineWidth: 3))
                Button(action: onRemove) {
                    Image(systemName: "xmark.circle.fill").symbolRenderingMode(.palette)
                        .foregroundStyle(.white, .black.opacity(0.6))
                }
                .buttonStyle(.plain)
                .padding(4)
                .accessibilityLabel("Remove \(url.lastPathComponent)")
            }
            Text(url.lastPathComponent).font(.caption2).lineLimit(1).truncationMode(.middle).frame(width: 110)
        }
        .accessibilityElement(children: .contain)
    }
}

struct EngineMissingBanner: View {
    @Environment(AppModel.self) private var model
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            CaveatBanner(title: "Analysis engine not available",
                         message: model.engineProblem ?? "The local analysis engine could not be started.",
                         systemImage: "cpu", tint: .red)
            HStack {
                Button("Open Engine Settings") { model.selection = .settings }
                Button("Check Again") { Task { await model.refreshEngineStatus() } }
            }
        }
    }
}

struct AnalysisProgressPanel: View {
    @Environment(AppModel.self) private var model
    let job: AnalysisJob

    var body: some View {
        SectionCard(title: job.title, systemImage: "waveform.path.ecg") {
            switch job.phase {
            case .preparing, .running, .finishing:
                VStack(alignment: .leading, spacing: 8) {
                    HStack {
                        Text(job.stage).font(.headline)
                        Spacer()
                        if let f = job.fraction { Text("\(Int(f * 100))%").monospacedDigit().foregroundStyle(.secondary) }
                    }
                    if let f = job.fraction {
                        ProgressView(value: f).accessibilityLabel("Analysis progress")
                    } else {
                        ProgressView().progressViewStyle(.linear).accessibilityLabel("Analysis in progress")
                    }
                    if let m = job.message { Text(m).font(.caption).foregroundStyle(.secondary) }
                    ForEach(job.importWarnings, id: \.self) { w in
                        Label(w, systemImage: "location.slash").font(.caption).foregroundStyle(.orange)
                    }
                    if !job.stagesSeen.isEmpty {
                        Text("Completed stages: " + job.stagesSeen.dropLast().joined(separator: " › "))
                            .font(.caption2).foregroundStyle(.tertiary).lineLimit(2)
                    }
                    HStack {
                        TimelineView(.periodic(from: job.startedAt, by: 1)) { ctx in
                            Text("Elapsed \(Int(ctx.date.timeIntervalSince(job.startedAt)))s")
                                .font(.caption).monospacedDigit().foregroundStyle(.secondary)
                        }
                        Spacer()
                        Button(role: .cancel) { model.cancelAnalysis() } label: {
                            Label("Cancel", systemImage: "stop.fill")
                        }
                        .keyboardShortcut(".", modifiers: .command)
                    }
                }
            case .done:
                Label("Analysis complete — opened in the Library.", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
            case .cancelled:
                HStack {
                    Label("Analysis cancelled.", systemImage: "stop.circle").foregroundStyle(.secondary)
                    Spacer()
                    Button("Dismiss") { model.currentJob = nil }
                }
            case .failed(let message):
                VStack(alignment: .leading, spacing: 6) {
                    Label("Analysis failed", systemImage: "xmark.octagon.fill").foregroundStyle(.red).font(.headline)
                    Text(message).font(.callout).textSelection(.enabled)
                    HStack {
                        Button("Try Again") { model.currentJob = nil; model.startAnalysis() }
                            .disabled(model.pendingInputs.isEmpty)
                        Button("Dismiss") { model.currentJob = nil }
                    }
                }
            }
        }
    }
}
