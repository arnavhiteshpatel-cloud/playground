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
            ScrollView { PhotoQualitySection(result: result).padding(20) }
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

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(alignment: .top, spacing: 16) {
                SectionCard(title: "Overall", systemImage: "chart.bar.xaxis") {
                    ScoreSummaryView(overall: result.assessment?.overall, compact: false)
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
                            FrameworkCard(framework: fw, quantitative: result.status.allowsQuantitativeContent)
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
                    let top = result.recommendations.filter { $0.priorityTier == .high }.prefix(4)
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
                    Text(formatScore(value)).font(.system(size: compact ? 28 : 46, weight: .bold, design: .rounded)).monospacedDigit()
                    if let confidence { Badge(text: "\(confidence.humanized) confidence", color: confidenceColor(confidence)) }
                }
                if let shown = overall?.displayText, overall?.percentileBeyond != nil || shown != formatScore(value) {
                    Text(shown).font(.callout)
                }
                if let p = overall?.percentile {
                    Text(percentileText(p)).font(.caption).foregroundStyle(.secondary)
                }
                if let interval {
                    Text("Likely range \(formatInterval(interval))").font(.callout)
                    if !compact { IntervalBar(value: value, interval: interval, domain: domain(scale: scale, value: value, interval: interval)) }
                }
                if !compact, let scale { Text("Scale: \(scale)").font(.caption).foregroundStyle(.secondary) }
                if !compact, let basis = overall?.basis { Text("Basis: \(basis)").font(.caption).foregroundStyle(.secondary) }
                if !compact, let probs = overall?.tierProbabilities, !probs.isEmpty {
                    TierProbabilityChart(probabilities: probs, highlighted: overall?.tier)
                }
                if !compact {
                    Text("An estimate of how this rater panel would rate these photos — not a measurement of worth. The range reflects rater disagreement and model error as well as photo conditions.")
                        .font(.caption2).foregroundStyle(.tertiary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityLabel("Overall score \(formatScore(value))\(interval.map { ", likely range \(formatInterval($0))" } ?? ""), \(confidence ?? "unknown") confidence")
        }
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
        let scored = components.filter { $0.score != nil }
        Chart {
            ForEach(scored) { c in
                if let i = c.interval {
                    RuleMark(xStart: .value("Score", i.lo), xEnd: .value("Score", i.hi), y: .value("Component", c.name))
                        .lineStyle(StrokeStyle(lineWidth: 6, lineCap: .round))
                        .foregroundStyle(Color.accentColor.opacity(0.3))
                }
                PointMark(x: .value("Score", c.score ?? 0), y: .value("Component", c.name))
                    .foregroundStyle(Color.accentColor)
                    .annotation(position: .trailing) {
                        Text(c.weight.map { "w \(String(format: "%.2f", $0))" } ?? "").font(.caption2).foregroundStyle(.secondary)
                    }
            }
        }
        .frame(height: max(80, CGFloat(scored.count) * 34))
        .accessibilityLabel("Score components with uncertainty intervals")
        let unscored = components.filter { $0.score == nil }
        if !unscored.isEmpty {
            Text("Not scored: " + unscored.map { $0.name }.joined(separator: ", ")).font(.caption).foregroundStyle(.secondary)
        }
    }
}

struct FrameworkCard: View {
    let framework: FrameworkResult
    let quantitative: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(framework.name).font(.headline)
                if let e = framework.evidenceClass { EvidenceBadge(evidence: e) }
                Spacer()
                if let tier = framework.tier, quantitative {
                    Text("Tier: \(tier)").font(.headline.monospaced())
                }
            }
            if quantitative, let s = framework.score {
                Text("Score \(formatScore(s))" + (framework.interval.map { " (likely \(formatInterval($0)))" } ?? ""))
                    .font(.callout)
            }
            if !framework.tierProbabilities.isEmpty {
                // D-011: tier probabilities are always displayed alongside any tier.
                TierProbabilityChart(probabilities: framework.tierProbabilities.map { TierProbability(tier: $0.tier, probability: $0.probability) },
                                     highlighted: framework.tier)
                    .accessibilityLabel("Tier probabilities for \(framework.name)")
            }
            ForEach(framework.notes, id: \.self) { n in
                Text(n).font(.caption).foregroundStyle(.secondary)
            }
            if framework.evidenceClass?.level == 4 {
                Text("Community convention — not an established scientific scale.").font(.caption).foregroundStyle(.purple)
            }
        }
        .padding(.vertical, 4)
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
