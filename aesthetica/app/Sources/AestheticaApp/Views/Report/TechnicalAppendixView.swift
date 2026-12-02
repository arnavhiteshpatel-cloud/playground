import SwiftUI
import Charts
import AestheticaCore

extension FaceMeasurement {
    /// Sort keys for `Table` (KeyPathComparator needs non-optional Comparable values).
    var sortValue: Double { isMeasurable ? (value ?? -Double.infinity) : -Double.infinity }
    var reliabilityRank: Int { reliability.rank }
    var uncertaintySort: Double { relativeUncertainty ?? Double.infinity }
    var statusText: String { status.label }
    var evidenceSort: Int { evidenceClass?.level ?? 9 }
    var roleText: String { role.label }
}

struct TechnicalAppendixView: View {
    let document: AnalysisDocument
    @State private var query = MeasurementQuery()
    @State private var sortOrder: [KeyPathComparator<FaceMeasurement>] = [KeyPathComparator(\FaceMeasurement.region)]
    @State private var selection: FaceMeasurement.ID?
    @State private var showInspector = false

    private var result: AnalysisResult { document.result }

    private var rows: [FaceMeasurement] {
        query.apply(result.measurements).sorted(using: sortOrder)
    }

    private var regions: [String] { Array(Set(result.measurements.map { $0.region })).sorted() }

    var body: some View {
        VStack(spacing: 0) {
            filterBar.padding(10)
            Divider()
            Table(rows, selection: $selection, sortOrder: $sortOrder) {
                TableColumn("Measurement", value: \.name) { m in
                    HStack(spacing: 4) {
                        Text(m.name)
                        if m.manualOverride || document.modifiedMeasurementIDs.contains(m.id) {
                            Image(systemName: "hand.draw").foregroundStyle(Palette.override).help("Changed by your landmark corrections")
                        }
                        if m.attenuated { AttenuatedBadge(measurement: m, compact: true) }
                    }
                }
                .width(min: 160, ideal: 220)
                TableColumn("Region", value: \.region) { m in Text(m.region.humanized) }
                    .width(min: 70, ideal: 90)
                TableColumn("Value", value: \.sortValue) { m in
                    Text(m.formattedValue).monospacedDigit().foregroundStyle(m.isMeasurable ? Color.primary : Color.secondary)
                }
                .width(min: 80, ideal: 100)
                TableColumn("Uncertainty", value: \.uncertaintySort) { m in
                    Text(m.formattedUncertainty ?? "—").font(.caption).monospacedDigit()
                }
                .width(min: 110, ideal: 150)
                TableColumn("Status", value: \.statusText) { m in Text(m.status.label) }
                    .width(min: 70, ideal: 90)
                TableColumn("Reliability", value: \.reliabilityRank) { m in
                    HStack(spacing: 4) {
                        Circle().fill(Palette.reliability(m.reliability)).frame(width: 8, height: 8)
                        Text(m.reliability.label)
                    }
                }
                .width(min: 80, ideal: 100)
                TableColumn("Evidence", value: \.evidenceSort) { m in
                    if let e = m.evidenceClass { EvidenceBadge(evidence: e) } else { Text("—").foregroundStyle(.tertiary) }
                }
                .width(min: 50, ideal: 60)
                TableColumn("Role", value: \.roleText) { m in Text(m.role.label).foregroundStyle(.secondary) }
                    .width(min: 60, ideal: 80)
            }
            .onChange(of: selection) {
                if selection != nil { showInspector = true }
            }
            .frame(minHeight: 260)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    UncertaintyChart(measurements: result.measurements)
                    ProvenanceView(result: result)
                }
                .padding(16)
            }
            .frame(minHeight: 180, idealHeight: 260)
        }
        .inspector(isPresented: $showInspector) {
            Group {
                if let id = selection, let m = result.measurement(id) {
                    ScrollView {
                        MeasurementDetailView(measurement: m, document: document).padding(14)
                    }
                } else {
                    EmptyStateView(title: "No measurement selected", systemImage: "ruler", message: "Select a row to see its definition, sources and per-photo values.")
                }
            }
            .inspectorColumnWidth(min: 280, ideal: 340, max: 480)
        }
    }

    private var filterBar: some View {
        HStack(spacing: 12) {
            TextField("Filter measurements", text: $query.search)
                .textFieldStyle(.roundedBorder)
                .frame(maxWidth: 240)
            Picker("Region", selection: $query.region) {
                Text("All regions").tag(String?.none)
                ForEach(regions, id: \.self) { r in Text(r.humanized).tag(String?.some(r)) }
            }
            .frame(maxWidth: 180)
            Picker("Minimum reliability", selection: $query.minimumReliability) {
                Text("Any reliability").tag(Reliability?.none)
                Text("Low or better").tag(Reliability?.some(.low))
                Text("Moderate or better").tag(Reliability?.some(.moderate))
                Text("High only").tag(Reliability?.some(.high))
            }
            .frame(maxWidth: 190)
            Toggle("Not measurable", isOn: $query.includeNotMeasurable).toggleStyle(.checkbox)
            Toggle("Corrected only", isOn: $query.onlyManualOverrides).toggleStyle(.checkbox)
            Spacer()
            Text("\(rows.count) of \(result.measurements.count)").font(.caption).foregroundStyle(.secondary)
            Button { showInspector.toggle() } label: { Label("Details", systemImage: "sidebar.trailing") }
        }
    }
}

struct UncertaintyChart: View {
    let measurements: [FaceMeasurement]

    var body: some View {
        let items = measurements.compactMap { m -> (name: String, rel: Double, reliability: Reliability)? in
            guard m.isMeasurable, let r = m.relativeUncertainty, r.isFinite else { return nil }
            return (name: m.name, rel: min(r, 1), reliability: m.reliability)
        }
        .sorted { $0.rel > $1.rel }
        .prefix(20)
        VStack(alignment: .leading, spacing: 6) {
            Text("Relative uncertainty (SD ÷ value, largest 20)").font(.headline)
            if items.isEmpty {
                Text("No uncertainty estimates available.").foregroundStyle(.secondary)
            } else {
                Chart {
                    ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                        BarMark(x: .value("Relative SD", item.rel), y: .value("Measurement", item.name))
                            .foregroundStyle(Palette.reliability(item.reliability))
                    }
                }
                .chartXScale(domain: 0...1)
                .frame(height: CGFloat(items.count) * 18 + 30)
                .accessibilityLabel("Bar chart of relative measurement uncertainty")
            }
        }
    }
}

struct ProvenanceView: View {
    let result: AnalysisResult

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Versions & provenance").font(.headline)
            KeyValueRow(key: "Schema", value: result.schemaVersion ?? "—")
            KeyValueRow(key: "Engine", value: result.engineVersion ?? "—")
            KeyValueRow(key: "Methodology", value: result.methodologyVersion ?? "—")
            KeyValueRow(key: "Analysis id", value: result.analysisID ?? "—")
            if let o = result.options {
                KeyValueRow(key: "Reference norms", value: o.sexPresentation.label)
                if !o.frameworks.isEmpty { KeyValueRow(key: "Frameworks", value: o.frameworks.joined(separator: ", ")) }
            }
            if let p = result.provenance {
                ForEach(Array(p.models.enumerated()), id: \.offset) { _, m in
                    KeyValueRow(key: "Model \(m.id)", value: [m.version, m.sha256.map { "sha256 " + String($0.prefix(12)) + "…" }].compactMap { $0 }.joined(separator: " · "))
                }
                ForEach(p.registryVersions.keys.sorted(), id: \.self) { k in
                    KeyValueRow(key: "Registry \(k)", value: p.registryVersions[k]?.displayString ?? "—")
                }
                if !p.other.isEmpty { JSONTreeView(value: .object(p.other), label: "Other provenance") }
            }
            if let trace = result.assessment?.explanationTrace, !trace.isEmpty {
                JSONTreeView(value: .array(trace), label: "Explanation trace")
            }
            if let s = result.assessment?.sensitivity {
                JSONTreeView(value: s, label: "Sensitivity analysis")
            }
        }
    }
}

/// Detail panel for one measurement (definition, formula, sources, values, inclusion reasons).
struct MeasurementDetailView: View {
    @Environment(AppModel.self) private var model
    let measurement: FaceMeasurement
    let document: AnalysisDocument

    private var original: FaceMeasurement? { document.original.measurement(measurement.id) }

    /// Pre-correction value: the engine's `original` block, else the value in the original result.
    private var originalValueText: String {
        let m = measurement
        if let o = m.original {
            guard o.status?.hasValue ?? (o.value != nil), let v = o.value else { return "not measurable" }
            var t = ValueFormatter.format(v, unit: m.unit)
            if let ci = o.ci95 { t += " (95% CI \(ValueFormatter.format(ci.lo, unit: nil))–\(ValueFormatter.format(ci.hi, unit: m.unit)))" }
            return t
        }
        return original.map { $0.formattedValue } ?? "—"
    }
    /// Methodology-registry entry (definitions, formulas, sources) when the result itself lacks them.
    private var entry: MeasurementRegistry.Entry? { model.registry?.entry(measurement.id) }

    var body: some View {
        let m = measurement
        VStack(alignment: .leading, spacing: 10) {
            Text(m.name).font(.title3.bold())
            HStack(spacing: 6) {
                ReliabilityBadge(reliability: m.reliability)
                Badge(text: m.status.label)
                Badge(text: m.role.label, color: m.role == .community ? .purple : .secondary)
                if let e = m.evidenceClass { EvidenceBadge(evidence: e) }
            }
            HStack(alignment: .firstTextBaseline) {
                Text(m.formattedValue).font(.title2.monospacedDigit())
                if let u = m.formattedUncertainty { Text(u).font(.callout).foregroundStyle(.secondary) }
            }
            if m.attenuated {
                VStack(alignment: .leading, spacing: 4) {
                    AttenuatedBadge(measurement: m)
                    if let a = m.attenuation {
                        if let p = a.policyText { Text(p).font(.caption) }
                        if let ci = a.interpretationCI95 {
                            Text("Interpretation range (95%): \(ValueFormatter.format(ci.lo, unit: nil))–\(ValueFormatter.format(ci.hi, unit: m.unit))")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        if let g = a.gainText { Text(g).font(.caption).foregroundStyle(.secondary) }
                        if let n = a.note { Text(n).font(.caption2).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true) }
                    }
                }
            }
            if document.modifiedMeasurementIDs.contains(m.id) || m.manualOverride {
                CaveatBanner(title: "Changed by your landmark corrections",
                             message: "Original value: \(originalValueText). The original analysis is preserved; switch versions in the toolbar.",
                             systemImage: "hand.draw", tint: Palette.override)
            }
            if !m.reasons.isEmpty {
                section("Why this status") { Text(m.reasons.joined(separator: "\n")) }
            }
            if let d = m.definition ?? entry?.definition { section("Definition") { Text(d) } }
            if let f = m.formula ?? entry?.formula { section("Formula") { Text(f).font(.callout.monospaced()).textSelection(.enabled) } }
            if let e = entry, !e.anatomicalLandmarks.isEmpty {
                section("Landmarks") {
                    Text(e.anatomicalLandmarks.map { id in model.registry?.landmarkName(id).map { "\(id) (\($0))" } ?? id }
                        .joined(separator: ", "))
                }
            }
            if let e = entry, !e.sources.isEmpty, (m.reference?.sourceIDs.isEmpty ?? true) {
                section("Sources") {
                    ForEach(Array(e.sources.prefix(8).enumerated()), id: \.offset) { _, src in
                        Text(src).font(.caption).textSelection(.enabled)
                    }
                }
            }
            if entry != nil && m.definition == nil {
                Text("Definition and formula from the methodology registry (\(m.id)).")
                    .font(.caption2).foregroundStyle(.tertiary)
            }
            if let i = m.interpretation {
                section("Interpretation") {
                    if let t = i.text { Text(t) }
                    if let fw = i.framework { Text("Framework: \(fw)").font(.caption).foregroundStyle(.secondary) }
                    if let e = i.evidenceClass { Text(e.title).font(.caption).foregroundStyle(Palette.evidence(e)) }
                }
            }
            if let ref = m.reference {
                section("Reference") {
                    if let d = ref.description { Text(d) }
                    if let r = ref.range { Text("Range: \(ValueFormatter.format(r.lo, unit: nil))–\(ValueFormatter.format(r.hi, unit: m.unit))") }
                    if let t = ref.rangeText { Text("Range: \(t)") }
                    if !ref.sourceIDs.isEmpty { Text("Sources: " + ref.sourceIDs.joined(separator: ", ")).font(.caption).foregroundStyle(.secondary) }
                }
            }
            if let note = m.inclusionNote { section("Why included / excluded") { Text(note) } }
            if !m.perInput.isEmpty {
                section("Per-photo values") {
                    PerInputChart(measurement: m)
                    ForEach(Array(m.perInput.enumerated()), id: \.offset) { _, p in
                        HStack {
                            Text(document.result.input(p.inputID)?.displayName ?? p.inputID).font(.caption)
                            Spacer()
                            if let v = p.value { Text(ValueFormatter.format(v, unit: m.unit)).font(.caption.monospacedDigit()) }
                            if let method = p.method { Badge(text: method) }
                            if let w = p.weight { Text(String(format: "w %.2f", w)).font(.caption2).foregroundStyle(.secondary) }
                        }
                        if let ex = p.excludedReason { Text("Excluded: \(ex)").font(.caption2).foregroundStyle(.orange) }
                    }
                }
            }
            if let pc = m.percentileClaim, !pc.isNull {
                section("Percentile claim") { Text(pc.displayString) }
            }
            if let article = model.knowledge?.article(forMeasurement: m.id) {
                Button {
                    model.openArticle(article.id)
                } label: {
                    Label("Read more: \(article.title)", systemImage: "book")
                }
                .buttonStyle(.link)
            }
            Text("Id: \(m.id)").font(.caption2.monospaced()).foregroundStyle(.tertiary).textSelection(.enabled)
        }
    }

    private func section<Content: View>(_ title: String, @ViewBuilder _ content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.subheadline.weight(.semibold))
            content().font(.callout).fixedSize(horizontal: false, vertical: true)
        }
    }
}

struct PerInputChart: View {
    let measurement: FaceMeasurement

    var body: some View {
        let points = measurement.perInput.filter { $0.value != nil }
        if points.count >= 1 {
            Chart {
                ForEach(Array(points.enumerated()), id: \.offset) { _, p in
                    if let v = p.value, let sd = p.sd {
                        RuleMark(xStart: .value("Value", v - 1.96 * sd), xEnd: .value("Value", v + 1.96 * sd), y: .value("Photo", p.inputID))
                            .lineStyle(StrokeStyle(lineWidth: 4, lineCap: .round))
                            .foregroundStyle(Color.accentColor.opacity(0.3))
                    }
                    PointMark(x: .value("Value", p.value ?? 0), y: .value("Photo", p.inputID))
                        .foregroundStyle(p.excludedReason == nil ? Color.accentColor : Color.gray)
                }
                if let v = measurement.value, measurement.isMeasurable {
                    RuleMark(x: .value("Fused", v))
                        .lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 3]))
                        .foregroundStyle(.secondary)
                }
            }
            .frame(height: CGFloat(points.count) * 26 + 34)
            .accessibilityLabel("Per-photo values with 95% intervals; dashed line is the fused value")
        }
    }
}
