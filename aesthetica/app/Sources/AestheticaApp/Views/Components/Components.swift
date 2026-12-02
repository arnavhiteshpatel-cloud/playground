import SwiftUI
import AppKit
import AestheticaCore

// MARK: - Colours

enum Palette {
    static func reliability(_ r: Reliability) -> Color {
        switch r {
        case .high: return .green
        case .moderate: return .yellow
        case .low: return .orange
        case .unavailable, .unusable: return .gray
        default: return .secondary
        }
    }

    static func severity(_ s: Severity) -> Color {
        switch s {
        case .critical: return .red
        case .major: return .orange
        case .moderate: return .yellow
        case .minor: return .blue
        default: return .secondary
        }
    }

    static func evidence(_ e: EvidenceClass) -> Color {
        switch e.level {
        case 1: return .teal
        case 2: return .green
        case 3: return .indigo
        case 4: return .purple
        case 5: return .gray
        default: return .secondary
        }
    }

    static func category(_ c: ImprovementCategory) -> Color {
        switch c {
        case .anatomy: return .brown
        case .grooming: return .mint
        case .expression: return .pink
        case .styling: return .indigo
        case .photography: return .cyan
        default: return .secondary
        }
    }

    static let observed = Color.teal
    static let inferred = Color.orange
    static let override = Color.pink
}

// MARK: - Badges

struct Badge: View {
    let text: String
    var color: Color = .secondary
    var systemImage: String? = nil

    var body: some View {
        HStack(spacing: 3) {
            if let systemImage { Image(systemName: systemImage).imageScale(.small) }
            Text(text).lineLimit(1)
        }
        .font(.caption.weight(.medium))
        .padding(.horizontal, 6)
        .padding(.vertical, 2)
        .foregroundStyle(color)
        .background(color.opacity(0.14), in: Capsule())
        .overlay(Capsule().strokeBorder(color.opacity(0.35), lineWidth: 0.5))
    }
}

/// Marks a measurement the engine flags as attenuated: MediaPipe landmarks compress individual differences for
/// this feature (engine validation "gain"), so it is shown descriptively or with a widened interpretation.
struct AttenuatedBadge: View {
    let measurement: FaceMeasurement
    /// Compact rows show the short word; the full text is in the tooltip and the accessibility label.
    var compact = false

    var body: some View {
        Badge(text: compact ? "attenuated" : FaceMeasurement.attenuatedBadgeText, color: .teal, systemImage: "waveform.path")
            .help(helpText)
            .accessibilityLabel(FaceMeasurement.attenuatedBadgeText)
    }

    private var helpText: String {
        var parts: [String] = ["Attenuated: MediaPipe under-represents individual differences for this feature."]
        if let a = measurement.attenuation {
            if let p = a.policyText { parts.append(p) }
            if let g = a.gainText { parts.append(g + ".") }
        }
        return parts.joined(separator: " ")
    }
}

/// Secondary, explicitly marked community tier term (never the primary label).
struct CommunityTermLabel: View {
    let term: String

    var body: some View {
        HStack(spacing: 4) {
            Text(CommunityTermPolicy.communityTermCaption)
                .font(.caption2.weight(.semibold))
                .padding(.horizontal, 4).padding(.vertical, 1)
                .foregroundStyle(.purple)
                .background(Color.purple.opacity(0.12), in: Capsule())
            Text(term).font(.caption).foregroundStyle(.secondary)
        }
        .help("Informal label used in online rating communities — not a scientific category. You can hide community terms in Settings.")
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Community term: \(term)")
    }
}

struct EvidenceBadge: View {
    let evidence: EvidenceClass
    var body: some View {
        Badge(text: evidence.shortLabel, color: Palette.evidence(evidence), systemImage: "checkmark.seal")
            .help("Evidence class \(evidence.level.map(String.init) ?? evidence.raw): \(evidence.title)")
            .accessibilityLabel("Evidence: \(evidence.title)")
    }
}

struct ReliabilityBadge: View {
    let reliability: Reliability
    var body: some View {
        Badge(text: reliability.label, color: Palette.reliability(reliability), systemImage: "gauge.with.dots.needle.33percent")
            .help("Measurement reliability: \(reliability.label)")
            .accessibilityLabel("Reliability \(reliability.label)")
    }
}

struct CategoryBadge: View {
    let category: ImprovementCategory
    var body: some View {
        Badge(text: category.label, color: Palette.category(category), systemImage: symbol)
            .accessibilityLabel("Category \(category.label)")
    }
    private var symbol: String {
        switch category {
        case .anatomy: return "figure.stand"
        case .grooming: return "scissors"
        case .expression: return "face.smiling"
        case .styling: return "tshirt"
        case .photography: return "camera"
        default: return "tag"
        }
    }
}

struct SeverityBadge: View {
    let severity: Severity
    var body: some View {
        Badge(text: severity.label, color: Palette.severity(severity), systemImage: "exclamationmark.circle")
            .accessibilityLabel("Severity \(severity.label)")
    }
}

struct StatusBadge: View {
    let status: AnalysisStatus
    var body: some View {
        Badge(text: title, color: color, systemImage: symbol)
            .accessibilityLabel("Analysis status \(title)")
    }
    private var title: String {
        switch status {
        case .complete: return "Complete"
        case .partial: return "Partial"
        case .qualitativeOnly: return "Qualitative only"
        case .insufficient: return "Insufficient input"
        case .failed: return "Failed"
        default: return status.label
        }
    }
    private var color: Color {
        switch status {
        case .complete: return .green
        case .partial: return .yellow
        case .qualitativeOnly: return .orange
        default: return .red
        }
    }
    private var symbol: String {
        switch status {
        case .complete: return "checkmark.circle"
        case .partial: return "circle.lefthalf.filled"
        case .qualitativeOnly: return "text.alignleft"
        default: return "xmark.octagon"
        }
    }
}

// MARK: - Banners & containers

struct CaveatBanner: View {
    let title: String
    let message: String
    var systemImage = "exclamationmark.triangle.fill"
    var tint: Color = .orange

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: systemImage)
                .foregroundStyle(tint)
                .font(.title3)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(.headline)
                Text(message).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
        }
        .padding(12)
        .background(tint.opacity(0.1), in: RoundedRectangle(cornerRadius: 10))
        .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(tint.opacity(0.3)))
        .accessibilityElement(children: .combine)
    }
}

struct SectionCard<Content: View>: View {
    let title: String
    var systemImage: String? = nil
    @ViewBuilder var content: Content

    var body: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 8) { content }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(4)
        } label: {
            if let systemImage {
                Label(title, systemImage: systemImage).font(.headline)
            } else {
                Text(title).font(.headline)
            }
        }
    }
}

struct KeyValueRow: View {
    let key: String
    let value: String
    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(key).foregroundStyle(.secondary)
            Spacer(minLength: 12)
            Text(value).multilineTextAlignment(.trailing).textSelection(.enabled)
        }
        .font(.callout)
        .accessibilityElement(children: .combine)
    }
}

/// Watermark overlay for every simulated image. Simulations are never analysis results.
struct SimulationWatermark: ViewModifier {
    func body(content: Content) -> some View {
        content
            .overlay(alignment: .center) {
                Text("SIMULATION")
                    .font(.system(size: 44, weight: .black, design: .rounded))
                    .foregroundStyle(.white.opacity(0.35))
                    .shadow(color: .black.opacity(0.4), radius: 2)
                    .rotationEffect(.degrees(-24))
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
            .overlay(alignment: .topLeading) {
                Label("Simulation — not a prediction", systemImage: "wand.and.stars")
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 8).padding(.vertical, 4)
                    .background(.orange, in: Capsule())
                    .foregroundStyle(.white)
                    .padding(8)
            }
            .accessibilityLabel("Simulated image. This is a simulation, not a prediction or an analysis result.")
    }
}

extension View {
    func simulationWatermark() -> some View { modifier(SimulationWatermark()) }
}

/// Generic viewer for JSON whose shape is not fixed yet (Photo Lab, quick check, provenance).
struct JSONTreeView: View {
    let value: JSONValue
    var label: String = "Result"

    var body: some View {
        node(label, value)
    }

    private func node(_ key: String, _ v: JSONValue) -> AnyView {
        switch v {
        case .object(let o):
            return AnyView(DisclosureGroup {
                ForEach(o.keys.sorted(), id: \.self) { k in node(k, o[k]!) }
            } label: {
                Text(key).font(.callout.weight(.medium))
            })
        case .array(let a) where a.contains(where: { $0.objectValue != nil || $0.arrayValue != nil }):
            return AnyView(DisclosureGroup {
                ForEach(Array(a.enumerated()), id: \.offset) { i, item in node("\(key)[\(i)]", item) }
            } label: {
                Text("\(key) (\(a.count))").font(.callout.weight(.medium))
            })
        default:
            return AnyView(KeyValueRow(key: key, value: v.displayString))
        }
    }
}

/// Image view that loads asynchronously with orientation applied.
struct AsyncLocalImage: View {
    let url: URL?
    var maxPixel: Int = 1600
    var contentMode: ContentMode = .fit
    @State private var image: NSImage?
    @State private var failed = false

    var body: some View {
        Group {
            if let image {
                Image(nsImage: image).resizable().aspectRatio(contentMode: contentMode)
            } else if failed || url == nil {
                Image(systemName: "photo").font(.largeTitle).foregroundStyle(.tertiary)
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .task(id: url) {
            image = nil
            failed = false
            guard let url else { return }
            let px = maxPixel
            let loaded = await Task.detached(priority: .userInitiated) { ImageLoader.load(url, maxPixel: px) }.value
            if let loaded { image = loaded.nsImage } else { failed = true }
        }
    }
}

struct EmptyStateView: View {
    let title: String
    let systemImage: String
    let message: String
    var body: some View {
        ContentUnavailableView(title, systemImage: systemImage, description: Text(message))
    }
}

extension String {
    var humanized: String { replacingOccurrences(of: "_", with: " ").capitalizedFirst }
}

func formatScore(_ v: Double) -> String { String(format: "%.1f", v) }

func formatInterval(_ i: ClosedInterval) -> String { "\(formatScore(i.lo))–\(formatScore(i.hi))" }
