import SwiftUI
import UniformTypeIdentifiers
import AestheticaCore

// MARK: - Photo Lab

/// Compares several photos of the same person for presentation & quality (RPC `photo_lab`).
struct PhotoLabView: View {
    @Environment(AppModel.self) private var model
    @State private var photos: [URL] = []
    @State private var result: JSONValue?
    @State private var isRunning = false
    @State private var unavailable = false
    @State private var error: String?
    @State private var isImporting = false
    @State private var isTargeted = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                Text("Photo Lab").font(.largeTitle.bold())
                Text("Compare how different photos of you present: lighting, lens distance, pose and expression change how a face looks. This compares photos, not people.")
                    .foregroundStyle(.secondary)
                dropArea
                if !photos.isEmpty {
                    ScrollView(.horizontal) {
                        HStack {
                            ForEach(photos, id: \.self) { url in
                                InputThumbnail(url: url) { photos.removeAll { $0 == url } }
                            }
                        }
                    }
                    HStack {
                        Button {
                            model.requireAttestation { Task { await run() } }
                        } label: {
                            Label("Compare Photos", systemImage: "rectangle.3.group")
                        }
                        .buttonStyle(.borderedProminent)
                        .disabled(photos.isEmpty || isRunning)
                        if isRunning { ProgressView().controlSize(.small) }
                        Spacer()
                        Button("Clear") { photos.removeAll(); result = nil; unavailable = false; error = nil }
                    }
                }
                if unavailable {
                    EmptyStateView(title: "Photo Lab isn't available yet", systemImage: "hourglass",
                                   message: "The installed analysis engine doesn't provide Photo Lab yet. It will appear automatically after an engine update.")
                        .frame(minHeight: 200)
                } else if let error {
                    CaveatBanner(title: "Photo Lab failed", message: error, systemImage: "xmark.octagon", tint: .red)
                } else if let result {
                    PhotoLabResultView(result: result, photos: photos)
                }
            }
            .padding(24)
        }
        .navigationTitle("Photo Lab")
        .fileImporter(isPresented: $isImporting, allowedContentTypes: [.image], allowsMultipleSelection: true) { r in
            if case .success(let urls) = r { add(urls) }
        }
    }

    private var dropArea: some View {
        HStack {
            Image(systemName: "photo.on.rectangle.angled").font(.title).foregroundStyle(.secondary)
            Text("Drop 2–8 photos here or").foregroundStyle(.secondary)
            Button("Choose Photos…") { isImporting = true }
        }
        .frame(maxWidth: .infinity, minHeight: 90)
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(style: StrokeStyle(lineWidth: 1.5, dash: [6, 4]))
            .foregroundStyle(isTargeted ? Color.accentColor : Color.secondary.opacity(0.5)))
        .onDrop(of: [UTType.fileURL], isTargeted: $isTargeted) { providers in
            loadDroppedURLs(providers) { urls in add(urls) }
            return true
        }
    }

    private func add(_ urls: [URL]) {
        for u in urls where MediaTypes.isImage(u) && !photos.contains(u) { photos.append(u) }
    }

    private func run() async {
        isRunning = true
        defer { isRunning = false }
        error = nil
        unavailable = false
        do {
            result = try await model.photoLab(paths: photos)
        } catch let e as EngineError where e.isFeatureUnavailable {
            unavailable = true
        } catch {
            self.error = AppModel.describe(error)
        }
    }
}

/// Renders Photo Lab output. Recognises `{"photos":[{path, overall_label, issues, metrics, ...}], "summary": ...}`
/// and falls back to a generic tree for any other shape.
struct PhotoLabResultView: View {
    let result: JSONValue
    let photos: [URL]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let summary = (result["summary"] ?? result["recommendation"])?.stringValue {
                CaveatBanner(title: "Summary", message: summary, systemImage: "text.badge.checkmark", tint: .blue)
            }
            if let items = (result["photos"] ?? result["results"] ?? result["inputs"])?.arrayValue {
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 260), spacing: 14)], spacing: 14) {
                    ForEach(Array(items.enumerated()), id: \.offset) { i, item in
                        photoCard(item, index: i)
                    }
                }
            } else {
                GroupBox { JSONTreeView(value: result, label: "Photo Lab result") }
            }
            let limitations = (result["limitations"]?.arrayValue ?? []).compactMap { $0.stringValue }
            if !limitations.isEmpty {
                SectionCard(title: "Limitations", systemImage: "exclamationmark.bubble") {
                    ForEach(limitations, id: \.self) { l in Text(l).font(.caption) }
                }
            }
        }
    }

    private func captureLine(_ item: JSONValue) -> String {
        var parts: [String] = []
        if let v = item["pose"]?["view_class"]?.stringValue { parts.append(v.humanized) }
        if let y = item["pose"]?["yaw"]?.doubleValue { parts.append(String(format: "yaw %.0f°", y)) }
        if let d = item["camera"]?["distance_m"]?["est"]?.doubleValue { parts.append(String(format: "≈ %.2f m", d)) }
        if let f = item["camera"]?["f35"]?.doubleValue { parts.append(String(format: "%.0f mm eq.", f)) }
        if let e = item["expression"]?["state"]?.stringValue { parts.append(e) }
        return parts.joined(separator: " · ")
    }

    private func photoCard(_ item: JSONValue, index: Int) -> some View {
        let path = item["path"]?.stringValue
        let url = path.map { URL(fileURLWithPath: $0) } ?? (index < photos.count ? photos[index] : nil)
        let issuesJSON: JSONValue = item["issues"] ?? item["quality"]?["issues"] ?? .array([])
        let issues: [QualityIssue] = (try? issuesJSON.decode(LossyArray<QualityIssue>.self))?.elements ?? []
        return GroupBox {
            VStack(alignment: .leading, spacing: 6) {
                AsyncLocalImage(url: url, maxPixel: 600).frame(height: 180)
                HStack {
                    Text(item["source_name"]?.stringValue ?? url?.lastPathComponent ?? "Photo \(index + 1)").font(.headline).lineLimit(1)
                    Spacer()
                    if let label = (item["overall_label"] ?? item["quality"]?["overall_label"])?.stringValue {
                        Badge(text: label.humanized)
                    }
                    if let rank = item["rank"]?.intValue { Badge(text: "#\(rank)", color: .blue) }
                }
                Text(captureLine(item)).font(.caption).foregroundStyle(.secondary)
                if item["face_detected"]?.boolValue == false {
                    Label("No face detected", systemImage: "person.crop.circle.badge.xmark").font(.caption).foregroundStyle(.orange)
                }
                ForEach(issues.prefix(5)) { issue in
                    HStack {
                        Text(issue.detection == .suspected ? "Possible: \(issue.title)" : issue.title).font(.caption)
                        Spacer()
                        SeverityBadge(severity: issue.severity)
                    }
                }
                if let metrics = item["metrics"], metrics.objectValue != nil {
                    JSONTreeView(value: metrics, label: "Metrics")
                }
            }
        }
    }
}

// MARK: - Style Lab

/// Simulations (RPC `simulate`), built from the engine's capabilities (kinds, parameter ranges, choices,
/// availability). Every output is watermarked "Simulation" and never re-analysed.
struct StyleLabView: View {
    @Environment(AppModel.self) private var model
    @State private var entryID: String?
    @State private var document: AnalysisDocument?
    @State private var inputID: String?
    @State private var kindID: String?
    @State private var values = SimulationParamValues()
    @State private var output: SimulationOutput?
    @State private var outputURL: URL?
    @State private var isRunning = false
    @State private var unavailable = false
    @State private var error: String?

    private var completed: [LibraryEntry] { model.entries.filter { $0.state == .complete } }
    private var kinds: [SimulationCapabilities.Kind] { model.simulationCapabilities?.offeredKinds ?? [] }
    private var kind: SimulationCapabilities.Kind? {
        kinds.first { $0.id == kindID } ?? kinds.first
    }

    var body: some View {
        HSplitView {
            Form {
                Section("Base photo") {
                    Picker("Analysis", selection: $entryID) {
                        Text("Choose…").tag(String?.none)
                        ForEach(completed) { e in Text(e.title).tag(String?.some(e.id)) }
                    }
                    if let doc = document {
                        Picker("Photo", selection: $inputID) {
                            ForEach(doc.result.inputs.filter { $0.faceDetected != false }) { i in
                                Text(i.displayName).tag(String?.some(i.inputID))
                            }
                        }
                    }
                }
                Section("Simulation") {
                    if kinds.isEmpty {
                        if let err = model.simulationCapabilitiesError {
                            Text("Simulation options are not available: \(err)").font(.caption).foregroundStyle(.secondary)
                        } else {
                            ProgressView().controlSize(.small)
                        }
                    } else {
                        Picker("Kind", selection: Binding(get: { kind?.id }, set: { kindID = $0; values = SimulationParamValues() })) {
                            ForEach(kinds) { k in Text(k.title).tag(String?.some(k.id)) }
                        }
                        if let k = kind {
                            HStack(spacing: 6) {
                                if k.educational { Badge(text: "Educational illustration", color: .blue) }
                                if k.experimental { Badge(text: "Experimental", color: .orange) }
                            }
                            ForEach(k.params) { p in paramControl(p) }
                            if !k.notAvailable.isEmpty {
                                Text("Not offered: " + k.notAvailable.map { "\($0.item.humanized) (\($0.reason))" }.joined(separator: "; "))
                                    .font(.caption).foregroundStyle(.secondary)
                            }
                        }
                    }
                }
                Section {
                    Button {
                        Task { await run() }
                    } label: {
                        Label("Simulate", systemImage: "wand.and.stars")
                    }
                    .disabled(document == nil || inputID == nil || kind == nil || isRunning)
                    Text("Simulations are illustrations, not predictions of results, and are never fed back into an analysis.")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            .formStyle(.grouped)
            .frame(minWidth: 320, idealWidth: 360, maxWidth: 440)

            ZStack {
                Color(nsColor: .underPageBackgroundColor)
                if isRunning {
                    ProgressView("Simulating…")
                } else if unavailable {
                    EmptyStateView(title: "Not available yet", systemImage: "hourglass",
                                   message: "The installed engine does not support “\(kind?.title ?? "this")” simulations yet.")
                } else if let error {
                    EmptyStateView(title: "Simulation failed", systemImage: "exclamationmark.triangle", message: error)
                } else if let url = outputURL {
                    VStack(spacing: 8) {
                        HStack(spacing: 12) {
                            if let doc = document, let input = doc.result.input(inputID ?? "") {
                                VStack {
                                    AsyncLocalImage(url: model.library.imageURL(for: input, in: doc.id), maxPixel: 1400)
                                    Text("Original").font(.caption)
                                }
                            }
                            VStack {
                                AsyncLocalImage(url: url, maxPixel: 1400)
                                    .simulationWatermark()
                                Text(output?.label ?? "Simulation").font(.caption.bold()).foregroundStyle(.orange)
                            }
                        }
                        ForEach(output?.notes ?? [], id: \.self) { n in Text(n).font(.caption).foregroundStyle(.secondary) }
                    }
                    .padding()
                } else {
                    EmptyStateView(title: "Style Lab", systemImage: "wand.and.stars",
                                   message: "Pick an analysed photo and a simulation. Results are clearly labelled simulations.")
                }
            }
            .frame(minWidth: 420, maxWidth: .infinity, maxHeight: .infinity)
        }
        .navigationTitle("Style Lab")
        .task { await model.loadSimulationCapabilities() }
        .task(id: entryID) {
            document = nil
            inputID = nil
            output = nil
            outputURL = nil
            guard let id = entryID, let entry = model.entries.first(where: { $0.id == id }) else { return }
            if let doc = try? await model.loadDocument(entry) {
                document = doc
                inputID = doc.result.inputs.first { $0.selected == true }?.inputID ?? doc.result.inputs.first?.inputID
            }
        }
    }

    @ViewBuilder private func paramControl(_ p: SimulationCapabilities.Param) -> some View {
        switch p.kind {
        case .float, .int:
            if let r = p.range, r.hi > r.lo {
                VStack(alignment: .leading, spacing: 2) {
                    HStack {
                        Text(p.title)
                        Spacer()
                        Text(String(format: p.kind == .int ? "%.0f" : "%.2f", values.double(p))).monospacedDigit().foregroundStyle(.secondary)
                    }
                    Slider(value: Binding(get: { values.double(p) }, set: { values.set(p.name, .double($0)) }), in: r.lo...r.hi)
                    if let h = p.help { Text(h).font(.caption2).foregroundStyle(.secondary) }
                }
            }
        case .bool:
            Toggle(p.title, isOn: Binding(get: { values.bool(p) }, set: { values.set(p.name, .bool($0)) }))
                .help(p.help ?? "")
        case .enumeration:
            Picker(p.title, selection: Binding(get: { values.choice(p) }, set: { values.set(p.name, .string($0)) })) {
                ForEach(p.choices, id: \.self) { c in Text(c.humanized).tag(c) }
            }
            .help(p.help ?? "")
        case .color:
            ColorPicker(p.title, selection: Binding(
                get: { Color(hex: values.values[p.name]?.stringValue) ?? .brown },
                set: { values.set(p.name, .string(hexString($0))) }
            ), supportsOpacity: false)
        case .string:
            if p.name == "measurement_id", let doc = document {
                Picker("Proportion", selection: Binding(get: { values.values[p.name]?.stringValue ?? "" },
                                                        set: { values.set(p.name, $0.isEmpty ? nil : .string($0)) })) {
                    Text("Use the feature above").tag("")
                    ForEach(doc.result.measurements.filter { $0.isMeasurable }) { m in Text(m.name).tag(m.id) }
                }
            }
        default:
            EmptyView()
        }
    }

    private func hexString(_ c: Color) -> String {
        let ns = NSColor(c).usingColorSpace(.sRGB) ?? NSColor.black
        return String(format: "#%02X%02X%02X", Int(ns.redComponent * 255), Int(ns.greenComponent * 255), Int(ns.blueComponent * 255))
    }

    private func run() async {
        guard let doc = document, let input = inputID, let k = kind else { return }
        isRunning = true
        defer { isRunning = false }
        unavailable = false
        error = nil
        do {
            let out = try await model.simulate(doc, inputID: input, kind: k.id, params: values.params(for: k))
            output = out
            outputURL = model.library.resolve(out.path, in: doc.id)
        } catch let e as EngineError where e.isFeatureUnavailable {
            unavailable = true
        } catch {
            self.error = AppModel.describe(error)
        }
    }
}

extension Color {
    /// "#RRGGBB" → Color (nil for invalid input).
    init?(hex: String?) {
        guard var h = hex?.trimmingCharacters(in: .whitespaces), !h.isEmpty else { return nil }
        if h.hasPrefix("#") { h.removeFirst() }
        guard h.count == 6, let v = Int(h, radix: 16) else { return nil }
        self.init(red: Double((v >> 16) & 0xFF) / 255, green: Double((v >> 8) & 0xFF) / 255, blue: Double(v & 0xFF) / 255)
    }
}
