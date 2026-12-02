import SwiftUI
import Charts
import AestheticaCore

enum ReportSection: String, CaseIterable, Identifiable {
    case overview, regions, findings, photo, recommendations, explorer, mesh, appendix
    var id: String { rawValue }
    var title: String {
        switch self {
        case .overview: return "Overview"
        case .regions: return "Regions"
        case .findings: return "Findings"
        case .photo: return "Photo"
        case .recommendations: return "Advice"
        case .explorer: return "Explorer"
        case .mesh: return "3D"
        case .appendix: return "Appendix"
        }
    }
}

struct ReportView: View {
    @Environment(AppModel.self) private var model
    @Bindable var document: AnalysisDocument
    @State private var section: ReportSection = .overview

    var body: some View {
        VStack(spacing: 0) {
            ReportHeader(document: document)
                .padding(.horizontal, 20)
                .padding(.top, 14)
            Picker("Report section", selection: $section) {
                ForEach(ReportSection.allCases) { s in Text(s.title).tag(s) }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .padding(.horizontal, 20)
            .padding(.vertical, 10)
            Divider()
            content
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .onAppear { model.loadEncyclopediaIfNeeded() }
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                if document.corrected != nil {
                    Picker("Version", selection: $document.showCorrected) {
                        Text("Original").tag(false)
                        Text("Corrected").tag(true)
                    }
                    .pickerStyle(.segmented)
                    .help("Switch between the original analysis and the one recomputed with your landmark corrections")
                }
                Button { model.requestExport() } label: { Label("Export…", systemImage: "square.and.arrow.up") }
                    .help("Export as PDF, HTML or JSON (⌘E)")
            }
        }
    }

    @ViewBuilder private var content: some View {
        let result = document.result
        switch section {
        case .overview:
            ScrollView { OverviewSection(result: result, document: document).padding(20) }
        case .regions:
            ScrollView { RegionsSection(result: result, modified: document.modifiedMeasurementIDs).padding(20) }
        case .findings:
            ScrollView { FindingsSection(result: result).padding(20) }
        case .photo:
            ScrollView { PhotoQualitySection(result: result, analysisID: document.id).padding(20) }
        case .recommendations:
            ScrollView { RecommendationsSection(result: result).padding(20) }
        case .explorer:
            MeasurementExplorerView(document: document)
        case .mesh:
            MeshViewerView(document: document)
        case .appendix:
            TechnicalAppendixView(document: document)
        }
    }
}

struct ReportHeader: View {
    let document: AnalysisDocument

    var body: some View {
        let r = document.result
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Text(document.entry.title).font(.title.bold()).lineLimit(1)
                StatusBadge(status: r.status)
                if document.corrected != nil && document.showCorrected {
                    Badge(text: "Includes your landmark corrections", color: Palette.override, systemImage: "hand.draw")
                }
                Spacer()
            }
            HStack(spacing: 12) {
                Text((r.createdDate ?? document.entry.createdAt).formatted(date: .long, time: .shortened))
                if let v = r.engineVersion { Text("Engine \(v)") }
                if let m = r.methodologyVersion { Text("Methodology \(m)") }
                Text("Reference norms: \(r.options?.sexPresentation.label ?? document.entry.sexPresentation.label)")
            }
            .font(.caption)
            .foregroundStyle(.secondary)
            if !r.isSchemaSupported {
                CaveatBanner(title: "Newer result format",
                             message: "This result uses schema \(r.schemaVersion ?? "?"), newer than this app understands. Some sections may be missing; update the app.")
            }
            switch r.status {
            case .qualitativeOnly:
                CaveatBanner(title: "Qualitative analysis only",
                             message: "The photos did not allow reliable measurements. Observations are shown, but no numeric scores.",
                             systemImage: "text.alignleft", tint: .orange)
            case .insufficient:
                CaveatBanner(title: "Insufficient input",
                             message: "The input could not be analysed reliably. See the Photo section for what to change.",
                             systemImage: "exclamationmark.octagon", tint: .red)
            case .failed:
                CaveatBanner(title: "Analysis failed", message: r.limitations.first ?? "The engine reported a failure.",
                             systemImage: "xmark.octagon", tint: .red)
            default:
                EmptyView()
            }
        }
    }
}

// MARK: - Overview

struct OverviewSection: View {
    @Environment(AppModel.self) private var model
    let result: AnalysisResult
    let document: AnalysisDocument

    /// Analysed with "Unspecified" → the engine withholds the score and reference positions.
    private var needsReferenceChoice: Bool {
        let sex = result.options?.sexPresentation ?? document.entry.sexPresentation
        guard sex == .unspecified else { return false }
        if case .score? = result.assessment?.overall?.display { return false }
        return true
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            if needsReferenceChoice {
                SectionCard(title: "Choose a reference panel to see the estimate", systemImage: "person.2") {
                    Text("The overall estimate is only defined relative to a rater panel of a chosen sex presentation, so it was withheld. Aesthetica never infers this from your photos. You can re-run the same photos with either reference — viewing both is fine.")
                        .font(.callout).fixedSize(horizontal: false, vertical: true)
                    HStack {
                        Button("View with Female Reference") { model.reanalyze(document.entry, with: .female) }
                        Button("View with Male Reference") { model.reanalyze(document.entry, with: .male) }
                    }
                    .disabled(model.currentJob?.isRunning == true)
                }
            }
            HStack(alignment: .top, spacing: 16) {
                SectionCard(title: "Overall", systemImage: "chart.bar.xaxis") {
                    ScoreSummaryView(overall: result.assessment?.overall, compact: false, terms: model.communityTerms)
                }
                .frame(maxWidth: .infinity)
                SectionCard(title: "Reliability", systemImage: "gauge.with.dots.needle.50percent") {
                    ReliabilitySummary(result: result)
                }
                .frame(maxWidth: .infinity)
            }

            if let comps = result.assessment?.components, !comps.isEmpty, result.status.allowsQuantitativeContent {
                SectionCard(title: "Score components", systemImage: "square.stack.3d.up") {
                    ComponentsChart(components: comps)
                }
            }

            if let fws = result.assessment?.frameworks, !fws.isEmpty {
                SectionCard(title: "Frameworks & tiers", systemImage: "list.number") {
                    ForEach(fws) { fw in
                        if model.settings.showCommunityFrameworks || (fw.evidenceClass?.level ?? 0) != 4 {
                            FrameworkCard(framework: fw, quantitative: result.status.allowsQuantitativeContent,
                                          terms: model.communityTerms)
                            if fw.id != fws.last?.id { Divider() }
                        }
                    }
                }
            }

            let findings = result.regions.compactMap { r -> (String, String)? in
                guard let s = r.summary, !s.isEmpty else { return nil }
                return (r.name, s)
            }
            if !findings.isEmpty {
                SectionCard(title: "Key findings", systemImage: "text.magnifyingglass") {
                    ForEach(Array(findings.prefix(8).enumerated()), id: \.offset) { _, f in
                        HStack(alignment: .firstTextBaseline) {
                            Text(f.0).font(.callout.weight(.semibold)).frame(width: 110, alignment: .leading)
                            Text(f.1).font(.callout).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }

            HStack(alignment: .top, spacing: 16) {
                SectionCard(title: "Strengths", systemImage: "star") {
                    if let s = result.assessment?.strengths, !s.isEmpty {
                        ForEach(Array(s.prefix(4).enumerated()), id: \.offset) { _, item in
                            VStack(alignment: .leading, spacing: 2) {
                                Text(item.title).font(.callout.weight(.semibold))
                                if let e = item.explanation { Text(e).font(.caption).foregroundStyle(.secondary) }
                            }
                        }
                    } else {
                        Text("No strengths were identified with enough confidence.").font(.callout).foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: .infinity)
                SectionCard(title: "Most valuable improvements", systemImage: "arrow.up.forward.circle") {
                    let top = result.recommendations.filter { $0.priorityTier == .high && !$0.isEducationalOnly && !$0.isSafetyCard }.prefix(4)
                    if !top.isEmpty {
                        ForEach(Array(top)) { rec in
                            HStack(alignment: .firstTextBaseline) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(rec.title).font(.callout.weight(.semibold))
                                    if let p = rec.proposedChange { Text(p).font(.caption).foregroundStyle(.secondary) }
                                }
                                Spacer()
                                if let c = rec.category { CategoryBadge(category: c) }
                            }
                        }
                    } else if let w = result.assessment?.weakerPoints, !w.isEmpty {
                        ForEach(Array(w.prefix(4).enumerated()), id: \.offset) { _, item in
                            HStack(alignment: .firstTextBaseline) {
                                Text(item.title).font(.callout.weight(.semibold))
                                Spacer()
                                if let c = item.category { CategoryBadge(category: c) }
                            }
                        }
                    } else {
                        Text("No high-priority improvements were identified.").font(.callout).foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: .infinity)
            }

            let limits = result.limitations + (result.assessment?.limitations ?? [])
            if !limits.isEmpty {
                SectionCard(title: "Limitations", systemImage: "exclamationmark.bubble") {
                    ForEach(Array(limits.enumerated()), id: \.offset) { _, l in
                        Label(l, systemImage: "minus").font(.callout).labelStyle(.titleAndIcon)
                    }
                }
            }
        }
    }
}

/// Score with interval and confidence, or an explicit "score withheld" state. Never shows a
/// number when the engine withheld the score (contract rule, docs/ARCHITECTURE.md §4).
struct ScoreSummaryView: View {
    let overall: OverallScore?
    var compact = false
    /// Blocked-term policy for tier labels (the embedded never-shown list applies by default).
    var terms = CommunityTermPolicy()

    var body: some View {
        switch overall?.display ?? .withheld(reason: "No overall assessment is available for this analysis.") {
        case .withheld(let reason):
            VStack(alignment: .leading, spacing: 6) {
                Label("Score withheld", systemImage: "eye.slash").font(compact ? Font.headline : Font.title2.bold())
                Text(reason).font(compact ? Font.caption : Font.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
        case .score(let value, let interval, let confidence, let scale):
            VStack(alignment: .leading, spacing: 6) {
                // D-011: the score is an estimated position relative to a named rater panel.
                Text("Estimated position relative to \(panelName(scale))")
                    .font(compact ? Font.caption : Font.callout).foregroundStyle(.secondary)
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(headline(value)).font(.system(size: compact ? 24 : 34, weight: .bold, design: .rounded)).monospacedDigit()
                    if let confidence { Badge(text: "\(confidence.humanized) confidence", color: confidenceColor(confidence)) }
                }
                if overall?.beyondReferenceRange == true {
                    Label("Beyond the reference panel's measurable range — shown capped.", systemImage: "arrow.up.and.down.square")
                        .font(.caption).foregroundStyle(.orange)
                }
                if let interval {
                    Text("Model estimate \(formatScore(value)) · \(rangeLabel) \(formatInterval(interval))").font(.callout)
                    if !compact { IntervalBar(value: value, interval: interval, domain: domain(scale: scale, value: value, interval: interval)) }
                }
                if let p = overall?.percentile {
                    Text(percentileText(p)).font(.caption).foregroundStyle(.secondary)
                }
                if !compact { ScoreContextView(overall: overall) }
                if !compact, let probs = overall?.tierProbabilities, !probs.isEmpty {
                    TierProbabilityChart(probabilities: probs.map { TierProbability(tier: terms.sanitizedLabel($0.tier), probability: $0.probability) },
                                         highlighted: overall?.tier.map { terms.sanitizedLabel($0) })
                }
                if !compact, let basis = overall?.basis {
                    Text("Basis: \(basis)").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                if !compact {
                    Text("An estimate of how these rater panels would rate these photos — not a measurement of worth. Other people and cultures may disagree.")
                        .font(.caption2).foregroundStyle(.tertiary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityLabel("Overall estimate \(headline(value))\(interval.map { ", \(rangeLabel) \(formatInterval($0))" } ?? ""), \(confidence ?? "unknown") confidence")
        }
    }

    /// The engine's capped display text (e.g. "≈ 4.0 (80% range 3.0–5.7)") wins over the raw number.
    private func headline(_ value: Double) -> String {
        if let t = overall?.displayText, !t.isEmpty { return t }
        return formatScore(value)
    }

    private var rangeLabel: String {
        if let l = overall?.intervalLevel, l > 0, l < 1 { return "\(Int((l * 100).rounded()))% range" }
        return "likely range"
    }

    private func panelName(_ scale: String?) -> String {
        if let p = overall?.referencePanel, !p.isEmpty { return p }
        if let s = scale, !s.isEmpty { return "the reference rater panel (\(s))" }
        return "the reference rater panel"
    }

    private func percentileText(_ p: Double) -> String {
        switch overall?.percentileBeyond {
        case "above"?: return "Above the panel's measurable range (top ~\(max(1, Int((100 - p).rounded())))%)"
        case "below"?: return "Below the panel's measurable range (bottom ~\(max(1, Int(p.rounded())))%)"
        default: return "≈ \(Int(p.rounded()))th percentile of the reference panel"
        }
    }

    private func confidenceColor(_ c: String) -> Color {
        switch c.lowercased() {
        case "high": return .green
        case "moderate", "medium": return .yellow
        default: return .orange
        }
    }

    private func domain(scale: String?, value: Double, interval: ClosedInterval) -> ClosedRange<Double> {
        if let s = scale?.lowercased(), s.contains("0_10") || s.contains("0-10") { return 0...10 }
        if let s = scale?.lowercased(), s.contains("0_100") || s.contains("0-100") { return 0...100 }
        if interval.lo >= 0 && interval.hi <= 10 { return 0...10 }
        let pad = max(interval.width, 1)
        return (interval.lo - pad)...(interval.hi + pad)
    }
}

struct IntervalBar: View {
    let value: Double
    let interval: ClosedInterval
    let domain: ClosedRange<Double>

    var body: some View {
        Chart {
            RuleMark(xStart: .value("Score", interval.lo), xEnd: .value("Score", interval.hi), y: .value("Row", "Score"))
                .lineStyle(StrokeStyle(lineWidth: 8, lineCap: .round))
                .foregroundStyle(Color.accentColor.opacity(0.35))
            PointMark(x: .value("Score", value), y: .value("Row", "Score"))
                .symbolSize(120)
                .foregroundStyle(Color.accentColor)
        }
        .chartXScale(domain: domain)
        .chartYAxis(.hidden)
        .frame(height: 44)
        .accessibilityHidden(true)
    }
}

struct ComponentsChart: View {
    let components: [ScoreComponent]

    var body: some View {
        let shown = components.filter { $0.score != nil }
        Chart {
            ForEach(shown) { c in
                if let i = c.interval {
                    RuleMark(xStart: .value("Points", i.lo), xEnd: .value("Points", i.hi), y: .value("Component", c.name))
                        .lineStyle(StrokeStyle(lineWidth: 6, lineCap: .round))
                        .foregroundStyle(Color.accentColor.opacity(0.3))
                }
                PointMark(x: .value("Points", c.score ?? 0), y: .value("Component", c.name))
                    .foregroundStyle(c.isScored ? Color.accentColor : Color.secondary)
            }
            RuleMark(x: .value("Reference median", 0.0))
                .lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 3]))
                .foregroundStyle(.secondary)
        }
        .frame(height: max(80, CGFloat(shown.count) * 34))
        .accessibilityLabel("Score components relative to the reference median, with intervals")
        ForEach(components) { c in
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(c.name).font(.caption.weight(.medium))
                Badge(text: c.isScored ? "Feeds the score" : "Explanatory", color: c.isScored ? .blue : .secondary)
                if let e = c.evidenceClass { EvidenceBadge(evidence: e) }
                Spacer()
                if let u = c.unit { Text(u).font(.caption2).foregroundStyle(.tertiary) }
            }
            if let note = c.positionNote ?? c.intervalNote {
                Text(note).font(.caption2).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
        let unscored = components.filter { $0.score == nil }
        if !unscored.isEmpty {
            Text("Not available: " + unscored.map { $0.name }.joined(separator: ", ")).font(.caption).foregroundStyle(.secondary)
        }
    }
}

struct FrameworkCard: View {
    let framework: FrameworkResult
    let quantitative: Bool
    /// Community-term display policy (Settings switch + never-shown terms).
    var terms = CommunityTermPolicy()

    /// The chart is labelled with the neutral tier labels only.
    private var labelledProbabilities: [TierProbability] {
        framework.tierProbabilities.map { tp in
            TierProbability(tier: framework.neutralLabel(forTier: tp.tier, policy: terms), probability: tp.probability)
        }
    }

    private var highlightedLabel: String? {
        guard let id = framework.mostLikelyTier ?? framework.tierID else { return nil }
        return framework.neutralLabel(forTier: id, policy: terms)
    }

    struct CommunityTermRow: Identifiable {
        let id: String
        let neutral: String
        let term: String
    }

    /// Community terms per tier that may be shown (secondary; in chart order).
    private var communityTermsByTier: [CommunityTermRow] {
        var rows: [CommunityTermRow] = []
        for tp in framework.tierProbabilities {
            if let term = framework.communityTerm(forTier: tp.tier, policy: terms) {
                rows.append(CommunityTermRow(id: tp.tier, neutral: framework.neutralLabel(forTier: tp.tier, policy: terms), term: term))
            }
        }
        return rows
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(framework.name).font(.headline).fixedSize(horizontal: false, vertical: true)
                if let e = framework.evidenceClass { EvidenceBadge(evidence: e) }
                Spacer()
            }
            if let summary = framework.displayedTierSummary(policy: terms) {
                // Primary: the neutral label.
                Text(summary).font(.callout.weight(.semibold)).fixedSize(horizontal: false, vertical: true)
            }
            if let community = framework.displayedCommunityLabel(policy: terms) {
                // Secondary and marked; hidden when switched off in Settings, never shown for offensive terms.
                CommunityTermLabel(term: community)
            }
            if quantitative, let s = framework.score {
                Text("Score \(formatScore(s))" + (framework.interval.map { " (range \(formatInterval($0)))" } ?? ""))
                    .font(.caption).foregroundStyle(.secondary)
            }
            if !framework.tierProbabilities.isEmpty {
                // D-011: tier probabilities are always displayed alongside any tier.
                TierProbabilityChart(probabilities: labelledProbabilities, highlighted: highlightedLabel)
                    .accessibilityLabel("Tier probabilities for \(framework.name)")
                let communityRows = communityTermsByTier
                if communityRows.count > 1 {
                    DisclosureGroup("Community terms for these tiers") {
                        VStack(alignment: .leading, spacing: 3) {
                            ForEach(communityRows) { row in
                                HStack(spacing: 6) {
                                    Text(row.neutral).font(.caption)
                                    CommunityTermLabel(term: row.term)
                                }
                            }
                        }
                        .padding(.top, 2)
                    }
                    .font(.caption)
                }
            }
            ForEach(framework.notes, id: \.self) { n in
                Text(n).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if framework.evidenceClass?.level == 4 {
                Text("Community convention — not an established scientific scale.").font(.caption).foregroundStyle(.purple)
            }
        }
        .padding(.vertical, 4)
    }
}

/// D-011 context for the overall estimate: per-panel percentiles, individual-rater spread, what drives
/// the uncertainty (and whether better photos would help), photo-condition notes.
struct ScoreContextView: View {
    let overall: OverallScore?

    var body: some View {
        if let o = overall {
            VStack(alignment: .leading, spacing: 6) {
                ForEach(o.referencePercentiles) { p in
                    Text(p.text ?? "\(p.panelName): \(Int(p.value ?? 0))th percentile")
                        .font(.caption).fixedSize(horizontal: false, vertical: true)
                }
                if let rr = o.individualRaterRange?.text {
                    Label(rr, systemImage: "person.3").font(.caption).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let u = o.uncertainty {
                    UncertaintyBreakdownView(uncertainty: u)
                }
                ForEach(o.photoConditionNotes, id: \.self) { n in
                    Label(n, systemImage: "camera.badge.ellipsis").font(.caption).foregroundStyle(.orange)
                }
            }
        }
    }
}

struct UncertaintyBreakdownView: View {
    let uncertainty: UncertaintyBreakdown

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Where the uncertainty comes from").font(.caption.weight(.semibold))
            ForEach(uncertainty.parts.filter { ($0.share ?? 0) > 0.005 }) { part in
                HStack(spacing: 6) {
                    Text(part.name.humanized).font(.caption2).frame(width: 120, alignment: .leading)
                    GeometryReader { geo in
                        RoundedRectangle(cornerRadius: 2)
                            .fill(part.name == uncertainty.dominant ? Color.orange : Color.secondary.opacity(0.5))
                            .frame(width: max(2, geo.size.width * CGFloat(part.share ?? 0)))
                    }
                    .frame(height: 8)
                    Text("\(Int(((part.share ?? 0) * 100).rounded()))%").font(.caption2).monospacedDigit().frame(width: 36, alignment: .trailing)
                }
                .accessibilityElement(children: .combine)
            }
            if let e = uncertainty.explanation {
                Text(e).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if let help = uncertainty.retakeWouldHelp {
                Label(help ? "Better photos would narrow this estimate." : "Retaking photos would not narrow this estimate much.",
                      systemImage: help ? "camera" : "info.circle")
                    .font(.caption).foregroundStyle(help ? Color.accentColor : Color.secondary)
            }
        }
    }
}

struct ReliabilitySummary: View {
    let result: AnalysisResult

    private var primary: InputSummary? {
        result.inputs.first { $0.selected == true } ?? result.inputs.first { $0.faceDetected == true } ?? result.inputs.first
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            let used = result.inputs.filter { !$0.usedFor.isEmpty || $0.selected == true }.count
            KeyValueRow(key: "Inputs used", value: "\(used) of \(result.inputs.count)")
            let measured = result.measurements.filter { $0.isMeasurable }.count
            KeyValueRow(key: "Measurements", value: "\(measured) measured · \(result.measurements.count - measured) not measurable")
            if let p = primary {
                if let q = p.quality?.overallLabel { KeyValueRow(key: "Photo quality", value: q.humanized) }
                if let v = p.pose?.viewClass { KeyValueRow(key: "View", value: v.label) }
                if let d = p.camera?.distance?.estimate {
                    KeyValueRow(key: "Camera distance", value: String(format: "≈ %.2f m", d))
                }
                let regions = p.regionReliability.sorted { $0.key < $1.key }
                if !regions.isEmpty {
                    Text("Region reliability").font(.caption).foregroundStyle(.secondary)
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 120), alignment: .leading)], alignment: .leading, spacing: 4) {
                        ForEach(regions, id: \.key) { k, v in
                            HStack(spacing: 4) {
                                Circle().fill(Palette.reliability(v.label)).frame(width: 7, height: 7)
                                Text(k.humanized).font(.caption)
                                Text(v.label.label).font(.caption2).foregroundStyle(.secondary)
                            }
                            .help(v.reasons.joined(separator: "; "))
                            .accessibilityElement(children: .combine)
                        }
                    }
                }
            }
        }
    }
}

/// Horizontal bar chart of tier probabilities (D-011: always shown with a tier).
struct TierProbabilityChart: View {
    let probabilities: [TierProbability]
    var highlighted: String? = nil

    var body: some View {
        Chart {
            ForEach(probabilities) { tp in
                BarMark(x: .value("Probability", tp.probability), y: .value("Tier", tp.tier))
                    .foregroundStyle(tp.tier == highlighted ? Color.accentColor : Color.secondary.opacity(0.5))
                    .annotation(position: .trailing) {
                        Text("\(Int((tp.probability * 100).rounded()))%").font(.caption2)
                    }
            }
        }
        .chartXScale(domain: 0...1)
        .frame(height: max(60, CGFloat(probabilities.count) * 24))
    }
}
