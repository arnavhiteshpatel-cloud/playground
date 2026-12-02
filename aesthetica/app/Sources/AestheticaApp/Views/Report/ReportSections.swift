import SwiftUI
import AestheticaCore

// MARK: - Regions & interactions

struct RegionsSection: View {
    let result: AnalysisResult
    let modified: Set<String>
    @State private var expanded: Set<String> = []

    private var regionIDs: [String] {
        // Regions reported by the engine, plus regions that only have measurements.
        var ids = result.regions.map { $0.id }
        for m in result.measurements where !ids.contains(m.region) { ids.append(m.region) }
        return ids
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Regions").font(.title2.bold())
                Spacer()
                Button(expanded.count == regionIDs.count ? "Collapse All" : "Expand All") {
                    expanded = expanded.count == regionIDs.count ? [] : Set(regionIDs)
                }
            }
            ForEach(regionIDs, id: \.self) { id in
                let region = result.regions.first { $0.id == id }
                let measurements = result.measurements.filter { $0.region == id }
                DisclosureGroup(isExpanded: Binding(
                    get: { expanded.contains(id) },
                    set: { if $0 { expanded.insert(id) } else { expanded.remove(id) } }
                )) {
                    RegionDetail(region: region, measurements: measurements, result: result, modified: modified)
                        .padding(.leading, 6)
                        .padding(.vertical, 6)
                } label: {
                    HStack {
                        Text(region?.name ?? id.humanized).font(.headline)
                        if let rel = region?.reliability { ReliabilityBadge(reliability: rel.label) }
                        Text("\(measurements.filter { $0.isMeasurable }.count)/\(measurements.count) measured")
                            .font(.caption).foregroundStyle(.secondary)
                        Spacer()
                        if let s = region?.summary {
                            Text(s).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        }
                    }
                }
                Divider()
            }
            if let inter = result.assessment?.interactions, !inter.isEmpty {
                Text("Interactions").font(.title2.bold()).padding(.top, 8)
                Text("How features combine — perception of one region depends on others.").font(.callout).foregroundStyle(.secondary)
                ForEach(Array(inter.enumerated()), id: \.offset) { _, i in
                    SectionCard(title: i.title, systemImage: "arrow.triangle.merge") {
                        if let e = i.explanation { Text(e).fixedSize(horizontal: false, vertical: true) }
                        if !i.regions.isEmpty {
                            HStack { ForEach(i.regions, id: \.self) { r in Badge(text: r.humanized) } }
                        }
                        if !i.basis.isEmpty {
                            Text("Based on: " + ReportLinks.names(for: i.basis, in: result).joined(separator: ", "))
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
            }
        }
    }
}

struct RegionDetail: View {
    let region: RegionReport?
    let measurements: [FaceMeasurement]
    let result: AnalysisResult
    let modified: Set<String>

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let region {
                if let s = region.summary { Text(s).fixedSize(horizontal: false, vertical: true) }
                ForEach(Array(region.observations.enumerated()), id: \.offset) { _, o in
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Image(systemName: "circle.fill").font(.system(size: 5)).foregroundStyle(.secondary)
                        VStack(alignment: .leading, spacing: 3) {
                            Text(o.text).fixedSize(horizontal: false, vertical: true)
                            HStack(spacing: 6) {
                                if let e = o.evidenceClass { EvidenceBadge(evidence: e) }
                                if let c = o.certainty { Badge(text: "certainty: \(c)") }
                                if !o.basisMeasurements.isEmpty {
                                    Text(ReportLinks.names(for: o.basisMeasurements, in: result).joined(separator: ", "))
                                        .font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                                }
                            }
                        }
                    }
                }
                if let rel = region.reliability, !rel.reasons.isEmpty {
                    Label("Uncertainty: " + rel.reasons.joined(separator: "; "), systemImage: "questionmark.diamond")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            if !measurements.isEmpty {
                Text("Measurements").font(.subheadline.weight(.semibold))
                ForEach(measurements) { m in
                    MeasurementRow(measurement: m, isModified: modified.contains(m.id))
                }
            }
            let limits = result.inputs.compactMap { $0.regionReliability[region?.id ?? ""] }.flatMap { $0.reasons }
            if !limits.isEmpty {
                Text("Limitations: " + Array(Set(limits)).sorted().joined(separator: "; "))
                    .font(.caption).foregroundStyle(.orange)
            }
        }
    }
}

struct MeasurementRow: View {
    let measurement: FaceMeasurement
    var isModified = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(measurement.name).font(.callout.weight(.medium))
                    if measurement.manualOverride || isModified {
                        Badge(text: "Corrected", color: Palette.override, systemImage: "hand.draw")
                    }
                    if measurement.role == .community { Badge(text: "Community", color: .purple) }
                }
                if let t = measurement.interpretation?.text {
                    Text(t).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                if !measurement.isMeasurable, !measurement.reasons.isEmpty {
                    Text(measurement.reasons.joined(separator: "; ")).font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                Text(measurement.formattedValue)
                    .font(.callout.monospacedDigit())
                    .foregroundStyle(measurement.isMeasurable ? Color.primary : Color.secondary)
                if let u = measurement.formattedUncertainty { Text(u).font(.caption2).foregroundStyle(.secondary) }
                HStack(spacing: 4) {
                    if let e = measurement.evidenceClass { EvidenceBadge(evidence: e) }
                    ReliabilityBadge(reliability: measurement.reliability)
                }
            }
        }
        .padding(.vertical, 2)
        .accessibilityElement(children: .combine)
    }
}

// MARK: - Strengths & improvement opportunities

struct FindingsSection: View {
    let result: AnalysisResult
    @State private var category: ImprovementCategory? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Strengths").font(.title2.bold())
            let strengths = result.assessment?.strengths ?? []
            if strengths.isEmpty {
                Text("No strengths could be stated with enough confidence from these photos.").foregroundStyle(.secondary)
            }
            ForEach(Array(strengths.enumerated()), id: \.offset) { _, s in
                SectionCard(title: s.title, systemImage: "star.fill") {
                    if let e = s.explanation { Text(e).fixedSize(horizontal: false, vertical: true) }
                    footer(basis: s.basis, confidence: s.confidence)
                }
            }

            HStack {
                Text("Improvement opportunities").font(.title2.bold())
                Spacer()
                Picker("Category", selection: $category) {
                    Text("All categories").tag(ImprovementCategory?.none)
                    ForEach(ImprovementCategory.allCases, id: \.self) { c in Text(c.label).tag(ImprovementCategory?.some(c)) }
                }
                .frame(maxWidth: 220)
            }
            .padding(.top, 8)
            Text("Opportunities are not flaws. Many relate to photography or grooming and are easy to change; anatomy items are descriptive and never a judgement.")
                .font(.callout).foregroundStyle(.secondary)
            let weaker = (result.assessment?.weakerPoints ?? []).filter { category == nil || $0.category == category }
            if weaker.isEmpty {
                Text("Nothing to show for this filter.").foregroundStyle(.secondary)
            }
            ForEach(Array(weaker.enumerated()), id: \.offset) { _, w in
                SectionCard(title: w.title, systemImage: "arrow.up.right.circle") {
                    if let c = w.category { CategoryBadge(category: c) }
                    if let e = w.explanation { Text(e).fixedSize(horizontal: false, vertical: true) }
                    footer(basis: w.basis, confidence: w.confidence)
                }
            }
        }
    }

    @ViewBuilder private func footer(basis: [String], confidence: String?) -> some View {
        HStack {
            if !basis.isEmpty {
                Text("Based on: " + ReportLinks.names(for: basis, in: result).joined(separator: ", "))
                    .font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if let c = confidence { Badge(text: "\(c.humanized) confidence") }
        }
    }
}

// MARK: - Photo quality & retake guidance

struct PhotoQualitySection: View {
    let result: AnalysisResult

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Photo-quality report").font(.title2.bold())
            Text("How each photo affects what can be measured. “Suspected” items are indicators only.")
                .font(.callout).foregroundStyle(.secondary)
            ForEach(result.inputs) { input in
                SectionCard(title: input.displayName, systemImage: input.isVideoFrame ? "film" : "photo") {
                    InputCaptureSummary(input: input)
                    let issues = (input.quality?.issues ?? []).sorted { $0.severity > $1.severity }
                    if issues.isEmpty {
                        Label(input.faceDetected == false ? "No face detected in this input." : "No quality issues detected.",
                              systemImage: input.faceDetected == false ? "person.crop.circle.badge.xmark" : "checkmark.circle")
                            .foregroundStyle(input.faceDetected == false ? Color.orange : Color.green)
                    }
                    ForEach(issues) { issue in
                        Divider()
                        QualityIssueView(issue: issue, result: result)
                    }
                }
            }

            Text("Retake guidance").font(.title2.bold()).padding(.top, 8)
            let guidance = ReportLinks.sortedGuidance(result.guidance)
            if guidance.isEmpty {
                Text("No retake suggestions — these photos were adequate for the analysis performed.").foregroundStyle(.secondary)
            }
            ForEach(Array(guidance.enumerated()), id: \.offset) { index, g in
                HStack(alignment: .top, spacing: 12) {
                    Text("\(index + 1)")
                        .font(.headline.monospacedDigit())
                        .frame(width: 28, height: 28)
                        .background(Circle().fill(Color.accentColor.opacity(0.15)))
                        .accessibilityLabel("Priority \(index + 1)")
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(g.title).font(.headline)
                            if let k = g.kind {
                                Badge(text: k == .measuredAdjustment ? "Based on your photo" : "Target setup",
                                      color: k == .measuredAdjustment ? .blue : .secondary)
                            }
                        }
                        if let i = g.instruction { Text(i).fixedSize(horizontal: false, vertical: true) }
                        if let r = g.rationale { Text("Why: \(r)").font(.callout).foregroundStyle(.secondary) }
                        if let b = g.expectedBenefit { Label(b, systemImage: "arrow.up.circle").font(.callout).foregroundStyle(.green) }
                        if !g.affectedMeasurements.isEmpty {
                            Text("Improves: " + ReportLinks.names(for: g.affectedMeasurements, in: result).joined(separator: ", "))
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
                .padding(.vertical, 4)
            }
        }
    }
}

struct InputCaptureSummary: View {
    let input: InputSummary

    private var parts: [String] {
        var out: [String] = []
        if let w = input.width, let h = input.height { out.append("\(Int(w))×\(Int(h)) px") }
        if let v = input.pose?.viewClass { out.append(v.label) }
        if let y = input.pose?.yaw { out.append(String(format: "yaw %.0f°", y)) }
        if let p = input.pose?.pitch { out.append(String(format: "pitch %.0f°", p)) }
        if let f = input.camera?.f35 {
            let source = input.camera?.f35Source ?? "unknown source"
            out.append(String(format: "%.0f mm eq.", f) + " (" + source + ")")
        }
        if let d = input.camera?.distance?.estimate { out.append(String(format: "≈ %.2f m", d)) }
        if let n = input.camera?.noseMagnificationPct { out.append(String(format: "nose magnified ≈ %.0f%%", n)) }
        if let e = input.expression?.state { out.append("expression: " + e) }
        if let q = input.quality?.overallLabel { out.append("quality: " + q) }
        return out
    }

    var body: some View {
        Text(parts.joined(separator: " · ")).font(.caption).foregroundStyle(.secondary)
        if let reason = input.selectionReason {
            Text((input.selected == true ? "Used: " : "Not used: ") + reason).font(.caption)
        }
        if let err = input.errorText, !err.isEmpty {
            Label(err, systemImage: "xmark.octagon").font(.caption).foregroundStyle(.red)
        }
        ForEach(input.reasons, id: \.self) { r in
            Text(r).font(.caption2).foregroundStyle(.secondary)
        }
    }
}

struct QualityIssueView: View {
    let issue: QualityIssue
    let result: AnalysisResult

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                Text(issue.detection == .suspected ? "Possible: \(issue.title)" : issue.title).font(.headline)
                SeverityBadge(severity: issue.severity)
                Badge(text: detectionLabel, color: issue.detection == .suspected ? .secondary : .blue)
                Spacer()
            }
            if let impact = issue.impact, !impact.isEmpty {
                KeyValueRow(key: "Impact", value: impact)
            }
            if !issue.evidence.isEmpty {
                KeyValueRow(key: "Evidence", value: evidenceText)
            }
            if !issue.affectedRegions.isEmpty {
                KeyValueRow(key: "Affected regions", value: issue.affectedRegions.map { $0.humanized }.joined(separator: ", "))
            }
            let affected = ReportLinks.affectedMeasurements(for: issue, in: result)
            if !affected.isEmpty || !issue.affectedMeasurements.isEmpty {
                KeyValueRow(key: "Affected measurements",
                            value: affected.isEmpty ? issue.affectedMeasurements.joined(separator: ", ") : affected.map { $0.name }.joined(separator: ", "))
            }
            if let c = issue.correction {
                KeyValueRow(key: "Correction", value: correctionText(c))
                if let note = c.residualNote, !note.isEmpty { KeyValueRow(key: "Remaining uncertainty", value: note) }
            }
            if let ru = issue.remainingUncertainty { KeyValueRow(key: "Remaining uncertainty", value: ru) }
            let fixes = ReportLinks.guidance(for: issue, in: result)
            if let instruction = issue.instruction ?? fixes.first?.instruction {
                Label(instruction, systemImage: "lightbulb").font(.callout).foregroundStyle(Color.accentColor)
            }
        }
        .accessibilityElement(children: .combine)
    }

    private var evidenceText: String {
        issue.evidence.keys.sorted().map { key -> String in
            let v = issue.evidence[key]?.displayString ?? "—"
            return key.humanized + ": " + v
        }.joined(separator: ", ")
    }

    private func correctionText(_ c: Correction) -> String {
        guard c.performed else { return "Not corrected" }
        var text = "Corrected"
        if let m = c.method { text += " (" + m + ")" }
        text += c.validated ? " — validated" : " — not yet validated"
        return text
    }

    private var detectionLabel: String {
        switch issue.detection {
        case .measured: return "Measured"
        case .reliableDetection: return "Reliable detection"
        case .suspected: return "Indicator only"
        default: return issue.detection.label
        }
    }
}

// MARK: - Recommendations

struct RecommendationsSection: View {
    @Environment(AppModel.self) private var model
    let result: AnalysisResult
    @State private var filter = RecommendationFilter()
    @State private var didInit = false

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Recommendations").font(.title2.bold())
            CaveatBanner(title: "Information, not medical advice",
                         message: "Suggestions are ranked by expected value given your preferences and the evidence. Anything involving procedures or medication needs a qualified professional. Simulations elsewhere in the app are illustrations, not predictions.",
                         systemImage: "info.circle", tint: .blue)
            filterBar
            let groups = filter.grouped(result.recommendations)
            if groups.isEmpty {
                Text(result.recommendations.isEmpty ? "No recommendations for this analysis." : "No recommendations match these filters.")
                    .foregroundStyle(.secondary)
            }
            ForEach(groups, id: \.tier) { group in
                Text(RecommendationFilter.tierTitle(group.tier)).font(.title3.weight(.semibold)).padding(.top, 6)
                ForEach(group.items) { rec in
                    RecommendationCard(recommendation: rec, result: result)
                }
            }
        }
        .onAppear {
            guard !didInit else { return }
            didInit = true
            filter.budget = PreferenceLevel(rawValue: result.options?.budget ?? "") ?? model.budget
            filter.maintenance = PreferenceLevel(rawValue: result.options?.maintenance ?? "") ?? model.maintenance
        }
    }

    private var filterBar: some View {
        HStack(spacing: 14) {
            Picker("Budget", selection: $filter.budget) {
                ForEach(PreferenceLevel.allCases) { p in Text(p == .any ? "Any budget" : "Budget: \(p.label)").tag(p) }
            }
            .labelsHidden()
            .frame(maxWidth: 190)
            Picker("Maintenance", selection: $filter.maintenance) {
                ForEach(PreferenceLevel.allCases) { p in Text(p == .any ? "Any maintenance" : "Maintenance: \(p.label)").tag(p) }
            }
            .labelsHidden()
            .frame(maxWidth: 230)
            Menu {
                ForEach(ImprovementCategory.allCases, id: \.self) { c in
                    Toggle(c.label, isOn: Binding(
                        get: { filter.categories.contains(c.rawValue) },
                        set: { on in if on { filter.categories.insert(c.rawValue) } else { filter.categories.remove(c.rawValue) } }
                    ))
                }
                Divider()
                Button("All categories") { filter.categories.removeAll() }
            } label: {
                Label(filter.categories.isEmpty ? "All categories" : "\(filter.categories.count) categories", systemImage: "line.3.horizontal.decrease.circle")
            }
            .frame(maxWidth: 190)
            Toggle("Include unknown cost", isOn: $filter.includeUnknownLevels)
                .toggleStyle(.checkbox)
        }
    }
}

struct RecommendationCard: View {
    let recommendation: Recommendation
    let result: AnalysisResult
    @State private var showSteps = false

    var body: some View {
        let r = recommendation
        SectionCard(title: r.title) {
            HStack(spacing: 6) {
                if let c = r.category { CategoryBadge(category: c) }
                if let d = r.domain { Badge(text: d.humanized) }
                if let e = r.evidenceClass { EvidenceBadge(evidence: e) }
                if let c = r.confidence { Badge(text: "\(c.humanized) confidence") }
            }
            if let p = r.proposedChange { Text(p).font(.body.weight(.medium)).fixedSize(horizontal: false, vertical: true) }
            if let why = r.rationale, !why.isEmpty { Text(why).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true) }
            if let ev = r.evidenceText { Text("Evidence: \(ev)").font(.caption).foregroundStyle(.secondary) }
            Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 4) {
                GridRow {
                    attribute("Cost", r.cost, level: r.costLevel)
                    attribute("Effort", r.effort, level: r.effortLevel)
                    attribute("Maintenance", r.maintenance, level: r.maintenanceLevel)
                    attribute("Reversibility", r.reversibility, level: nil)
                }
            }
            if !r.risks.isEmpty {
                Label("Risks: " + r.risks.joined(separator: "; "), systemImage: "exclamationmark.triangle").font(.caption).foregroundStyle(.orange)
            }
            if !r.limitations.isEmpty {
                Text("Limitations: " + r.limitations.joined(separator: "; ")).font(.caption).foregroundStyle(.secondary)
            }
            if !r.observationBasis.isEmpty {
                Text("Because of: " + ReportLinks.names(for: r.observationBasis, in: result).joined(separator: ", "))
                    .font(.caption2).foregroundStyle(.tertiary)
            }
            if !r.steps.isEmpty {
                DisclosureGroup("Steps (\(r.steps.count))", isExpanded: $showSteps) {
                    VStack(alignment: .leading, spacing: 3) {
                        ForEach(Array(r.steps.enumerated()), id: \.offset) { i, s in
                            Text("\(i + 1). \(s)").font(.callout).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(.top, 4)
                }
            }
        }
    }

    private func attribute(_ title: String, _ value: JSONValue?, level: OrdinalLevel?) -> some View {
        let text: String
        if let v = value {
            text = v.stringValue?.humanized ?? v.displayString
        } else {
            text = level?.label ?? "Unknown"
        }
        return VStack(alignment: .leading, spacing: 1) {
            Text(title).font(.caption2).foregroundStyle(.secondary)
            Text(text).font(.caption.weight(.medium))
        }
        .accessibilityElement(children: .combine)
    }
}
