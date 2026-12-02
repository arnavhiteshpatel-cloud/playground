import SwiftUI
import Charts
import AestheticaCore

struct LibraryView: View {
    @Environment(AppModel.self) private var model
    @State private var search = ""
    @State private var comparing = false

    private var filtered: [LibraryEntry] {
        let q = search.trimmingCharacters(in: .whitespaces).lowercased()
        guard !q.isEmpty else { return model.entries }
        return model.entries.filter { e in
            e.title.lowercased().contains(q) || e.inputNames.contains { $0.lowercased().contains(q) }
        }
    }

    var body: some View {
        HSplitView {
            VStack(spacing: 0) {
                TextField("Search", text: $search)
                    .textFieldStyle(.roundedBorder)
                    .padding(8)
                List(selection: Binding(get: { model.selectedEntryID }, set: { model.select(entryID: $0) })) {
                    ForEach(filtered) { entry in
                        LibraryRow(entry: entry, thumbnail: model.thumbnailURL(for: entry))
                            .tag(entry.id)
                            .opacity(model.deletingEntryIDs.contains(entry.id) ? 0.4 : 1)
                            .contextMenu {
                                Button("Delete…", role: .destructive) { model.pendingDeletion = entry }
                                    .disabled(model.deletingEntryIDs.contains(entry.id))
                                Button("Show in Finder") {
                                    NSWorkspace.shared.activateFileViewerSelecting([model.library.directoryURL(for: entry.id)])
                                }
                            }
                    }
                }
                .listStyle(.inset)
                .overlay {
                    if model.entries.isEmpty {
                        EmptyStateView(title: "No analyses yet", systemImage: "books.vertical",
                                       message: "Analyses you run are stored only on this Mac.")
                    }
                }
                Divider()
                HStack {
                    Button { comparing = true } label: { Label("Compare…", systemImage: "rectangle.split.2x1") }
                        .disabled(model.entries.filter { $0.state == .complete }.count < 2)
                    Spacer()
                    Button(role: .destructive) { model.requestDeleteSelected() } label: { Image(systemName: "trash") }
                        .help("Delete the selected analysis (⌘⌫)")
                        .accessibilityLabel("Delete selected analysis")
                        .disabled(model.selectedEntryID == nil)
                }
                .padding(8)
            }
            .frame(minWidth: 230, idealWidth: 270, maxWidth: 380)

            Group {
                if let doc = model.openDocument {
                    ReportView(document: doc)
                } else if model.isLoadingDocument {
                    ProgressView("Loading analysis…").frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if let err = model.documentError {
                    EmptyStateView(title: "Cannot show this analysis", systemImage: "exclamationmark.triangle", message: err)
                } else {
                    EmptyStateView(title: "Select an analysis", systemImage: "doc.text.magnifyingglass",
                                   message: "Choose an analysis on the left to see its report.")
                }
            }
            .frame(minWidth: 560, maxWidth: .infinity, maxHeight: .infinity)
        }
        .navigationTitle("Library")
        .sheet(isPresented: $comparing) {
            ComparisonView().environment(model)
        }
    }
}

struct LibraryRow: View {
    let entry: LibraryEntry
    let thumbnail: URL?

    var body: some View {
        HStack(spacing: 10) {
            AsyncLocalImage(url: thumbnail, maxPixel: 160, contentMode: .fill)
                .frame(width: 46, height: 46)
                .clipShape(RoundedRectangle(cornerRadius: 6))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(entry.title).font(.headline).lineLimit(1)
                Text(entry.createdAt, format: .dateTime.year().month().day().hour().minute())
                    .font(.caption).foregroundStyle(.secondary)
                HStack(spacing: 4) {
                    stateBadge
                    if entry.hasOverrides { Badge(text: "Corrected", color: Palette.override, systemImage: "hand.draw") }
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.vertical, 3)
        .accessibilityElement(children: .combine)
    }

    @ViewBuilder private var stateBadge: some View {
        switch entry.state {
        case .complete:
            if let s = entry.resultStatus { StatusBadge(status: AnalysisStatus(rawValue: s)) }
        case .running, .pending:
            Badge(text: "Running", color: .blue, systemImage: "hourglass")
        case .failed:
            Badge(text: "Failed", color: .red, systemImage: "xmark.octagon")
        case .cancelled:
            Badge(text: "Cancelled", color: .secondary, systemImage: "stop.circle")
        }
    }
}

/// Side-by-side comparison of two analyses with a prominent caveat.
struct ComparisonView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var leftID: String?
    @State private var rightID: String?
    @State private var left: AnalysisDocument?
    @State private var right: AnalysisDocument?
    @State private var error: String?
    @State private var onlySignificant = false

    private var completed: [LibraryEntry] { model.entries.filter { $0.state == .complete } }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("Compare analyses").font(.title2.bold())
                Spacer()
                Button("Done") { dismiss() }.keyboardShortcut(.defaultAction)
            }
            CaveatBanner(title: "Differences may be photographic, not real",
                         message: ResultComparison.generalCaveat)
            HStack(alignment: .top, spacing: 16) {
                picker("Earlier / A", selection: $leftID)
                picker("Later / B", selection: $rightID)
            }
            if let left, let right {
                let cmp = ResultComparison(a: left.result, b: right.result)
                HStack(alignment: .top, spacing: 16) {
                    ComparisonSide(document: left).frame(maxWidth: .infinity)
                    ComparisonSide(document: right).frame(maxWidth: .infinity)
                }
                if !cmp.photographicCaveats.isEmpty {
                    CaveatBanner(title: "Capture conditions differ", message: cmp.photographicCaveats.joined(separator: " "),
                                 systemImage: "camera.badge.ellipsis", tint: .yellow)
                }
                Toggle("Only show differences larger than the combined uncertainty", isOn: $onlySignificant)
                Table(cmp.deltas.filter { !onlySignificant || $0.exceedsUncertainty == true }) {
                    TableColumn("Measurement") { d in Text(d.name) }
                    TableColumn("A") { d in Text(d.a.map { ValueFormatter.format($0, unit: d.unit) } ?? "—") }
                    TableColumn("B") { d in Text(d.b.map { ValueFormatter.format($0, unit: d.unit) } ?? "—") }
                    TableColumn("Δ") { d in Text(d.difference.map { ValueFormatter.format($0, unit: d.unit) } ?? "—") }
                    TableColumn("Beyond uncertainty?") { d in
                        switch d.exceedsUncertainty {
                        case true?: Label("Yes", systemImage: "arrow.up.arrow.down").foregroundStyle(.orange)
                        case false?: Text("No — within noise").foregroundStyle(.secondary)
                        case nil: Text("Unknown").foregroundStyle(.tertiary)
                        }
                    }
                }
                .frame(minHeight: 220)
            } else if let error {
                Text(error).foregroundStyle(.red)
            } else {
                Text("Choose two completed analyses.").foregroundStyle(.secondary)
            }
        }
        .padding(20)
        .frame(minWidth: 860, minHeight: 640)
        .task(id: leftID) { left = await load(leftID) }
        .task(id: rightID) { right = await load(rightID) }
        .onAppear {
            if leftID == nil, completed.count >= 2 {
                rightID = completed[0].id
                leftID = completed[1].id
            }
        }
    }

    private func picker(_ title: String, selection: Binding<String?>) -> some View {
        Picker(title, selection: selection) {
            Text("Choose…").tag(String?.none)
            ForEach(completed) { e in
                Text("\(e.title) — \(e.createdAt.formatted(date: .abbreviated, time: .shortened))").tag(String?.some(e.id))
            }
        }
        .frame(maxWidth: .infinity)
    }

    private func load(_ id: String?) async -> AnalysisDocument? {
        guard let id, let entry = model.entries.first(where: { $0.id == id }) else { return nil }
        do { return try await model.loadDocument(entry) } catch { self.error = AppModel.describe(error); return nil }
    }
}

private struct ComparisonSide: View {
    @Environment(AppModel.self) private var model
    let document: AnalysisDocument

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            AsyncLocalImage(url: model.thumbnailURL(for: document.entry), maxPixel: 400)
                .frame(height: 140)
            Text(document.entry.createdAt.formatted(date: .long, time: .shortened)).font(.headline)
            ScoreSummaryView(overall: document.result.assessment?.overall, compact: true)
            if let input = document.result.inputs.first(where: { $0.selected == true }) ?? document.result.inputs.first {
                Text(captureSummary(input)).font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(10)
        .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
    }

    private func captureSummary(_ i: InputSummary) -> String {
        var parts: [String] = []
        if let y = i.pose?.yaw { parts.append(String(format: "yaw %.0f°", y)) }
        if let d = i.camera?.distance?.estimate { parts.append(String(format: "≈%.2f m", d)) }
        if let f = i.camera?.f35 { parts.append(String(format: "%.0f mm eq.", f)) }
        if let q = i.quality?.overallLabel { parts.append("quality: \(q)") }
        return parts.joined(separator: " · ")
    }
}
