import SwiftUI
import AestheticaCore

/// Zoomable/pannable photo with landmark overlay, measurement geometry, per-measurement detail and
/// manual landmark correction (drag points → `recompute`; originals are preserved).
struct MeasurementExplorerView: View {
    @Environment(AppModel.self) private var model
    @Bindable var document: AnalysisDocument

    enum ViewMode: String, CaseIterable, Identifiable {
        case original, normalized, sideBySide
        var id: String { rawValue }
        var title: String {
            switch self {
            case .original: return "Original"
            case .normalized: return "Normalized"
            case .sideBySide: return "Side by side"
            }
        }
    }

    @State private var inputID: String?
    @State private var image: OrientedImage?
    @State private var normalizedImage: OrientedImage?
    @State private var imageMissing = false
    @State private var backgroundIsAnnotated = false
    @State private var viewMode: ViewMode = .original
    @State private var showContours = true
    @State private var showUncertainty = true
    @State private var showAllPoints = false
    @State private var editMode = false
    @State private var disabledCategories: Set<String> = []
    @State private var hiddenMeasurements: Set<String> = []
    @State private var selectedMeasurementID: String?
    @State private var showInspector = false
    @State private var viewport = Viewport()

    private var result: AnalysisResult { document.result }

    /// Inputs that can be drawn: frontal landmarks, or an analysed side profile (silhouette + profile points).
    private var inputsWithLandmarks: [InputSummary] {
        result.inputs.filter { !$0.landmarks.isEmpty || ($0.profile?.silhouette.isEmpty == false) }
    }

    private var currentInput: InputSummary? {
        let id = inputID ?? inputsWithLandmarks.first(where: { $0.selected == true })?.inputID ?? inputsWithLandmarks.first?.inputID
        return result.inputs.first { $0.inputID == id }
    }

    private var categories: [String] {
        Array(Set(result.measurements.map { $0.displayCategory })).sorted()
    }

    /// How a measurement can be drawn on the current photo.
    enum DrawSource: Equatable {
        /// The engine's exact drawing geometry for this photo.
        case exact
        /// Index geometry from the engine (older engines).
        case engineIndex
        /// Approximation derived from the methodology registry.
        case approximate
        /// The engine drew it on another photo of this analysis.
        case otherPhoto(String)
        case unavailable
    }

    private func drawSource(_ m: FaceMeasurement, input: InputSummary?, approximable: Set<String>) -> DrawSource {
        if let ex = m.geometry?.exact {
            if ex.inputID == nil || ex.inputID == input?.inputID { return .exact }
            let name = result.inputs.first { $0.inputID == ex.inputID }?.displayName ?? (ex.inputID ?? "another photo")
            return .otherPhoto(name)
        }
        if let g = m.geometry, !g.isEmpty { return .engineIndex }
        return approximable.contains(m.id) ? .approximate : .unavailable
    }

    /// Ids the registry can approximate on the current photo (only for measurements without engine geometry).
    private var approximableIDs: Set<String> {
        guard let reg = model.registry, let input = currentInput, !input.landmarks.isEmpty else { return [] }
        let missing = result.measurements.filter { $0.geometry?.isEmpty != false }.map { $0.id }
        return Set(reg.geometries(for: missing, landmarks: input.landmarks).geometries.keys)
    }

    private var drawSources: [String: DrawSource] {
        let approx = approximableIDs
        let input = currentInput
        var out: [String: DrawSource] = [:]
        for m in result.measurements { out[m.id] = drawSource(m, input: input, approximable: approx) }
        return out
    }

    /// Ids that can be drawn on the current photo.
    private var drawableIDs: Set<String> {
        Set(drawSources.compactMap { id, src -> String? in
            switch src {
            case .exact, .engineIndex, .approximate: return id
            case .otherPhoto, .unavailable: return nil
            }
        })
    }

    /// Measurements drawn on the canvas (drawable, category enabled, not individually hidden).
    private var visibleMeasurements: [FaceMeasurement] {
        let drawable = drawableIDs
        return result.measurements.filter { m in
            drawable.contains(m.id) && !disabledCategories.contains(m.displayCategory) && !hiddenMeasurements.contains(m.id)
        }
    }

    /// Correction applies to frontal photos with stored landmarks only (not to side profiles).
    private var correctionUnavailableReason: String? {
        guard let input = currentInput else { return "No photo selected." }
        return input.landmarkCorrectionUnavailableReason
    }

    var body: some View {
        HSplitView {
            measurementList
                .frame(minWidth: 220, idealWidth: 260, maxWidth: 340)
            VStack(spacing: 0) {
                controlBar.padding(8)
                Divider()
                canvasArea
                if editMode || !document.overrides.isEmpty || document.recomputeMessage != nil || document.corrected != nil {
                    Divider()
                    CorrectionBar(document: document, editMode: $editMode)
                        .padding(8)
                }
            }
            .frame(minWidth: 420)
        }
        .inspector(isPresented: $showInspector) {
            Group {
                if let id = selectedMeasurementID, let m = result.measurement(id) {
                    ScrollView { MeasurementDetailView(measurement: m, document: document).padding(14) }
                } else {
                    EmptyStateView(title: "No measurement selected", systemImage: "ruler",
                                   message: "Select a measurement in the list to see its definition and sources.")
                }
            }
            .inspectorColumnWidth(min: 280, ideal: 330, max: 460)
        }
        .task(id: currentInput?.inputID) {
            if correctionUnavailableReason != nil { editMode = false }
            await loadImages()
        }
    }

    // MARK: Measurement list

    private var measurementList: some View {
        List(selection: Binding(get: { selectedMeasurementID }, set: { id in
            selectedMeasurementID = id
            if id != nil { showInspector = true }
        })) {
            let sources = drawSources
            ForEach(categories, id: \.self) { cat in
                Section {
                    ForEach(result.measurements.filter { $0.displayCategory == cat }) { m in
                        ExplorerMeasurementRow(
                            measurement: m,
                            source: sources[m.id] ?? .unavailable,
                            isVisible: !hiddenMeasurements.contains(m.id),
                            isModified: document.modifiedMeasurementIDs.contains(m.id) || m.manualOverride,
                            toggle: {
                                if hiddenMeasurements.contains(m.id) { hiddenMeasurements.remove(m.id) } else { hiddenMeasurements.insert(m.id) }
                            })
                        .tag(m.id)
                    }
                } header: {
                    Toggle(isOn: Binding(
                        get: { !disabledCategories.contains(cat) },
                        set: { on in if on { disabledCategories.remove(cat) } else { disabledCategories.insert(cat) } }
                    )) {
                        Text(cat.humanized)
                    }
                    .toggleStyle(.checkbox)
                }
            }
        }
        .listStyle(.sidebar)
        .overlay {
            if result.measurements.isEmpty {
                EmptyStateView(title: "No measurements", systemImage: "ruler", message: "This analysis has no measurements.")
            }
        }
    }

    // MARK: Controls

    private var controlBar: some View {
        HStack(spacing: 10) {
            if inputsWithLandmarks.count > 1 {
                Picker("Photo", selection: Binding(get: { currentInput?.inputID }, set: { inputID = $0 })) {
                    ForEach(inputsWithLandmarks) { i in Text(i.displayName).tag(String?.some(i.inputID)) }
                }
                .frame(maxWidth: 200)
            }
            Picker("View", selection: $viewMode) {
                ForEach(ViewMode.allCases) { m in Text(m.title).tag(m) }
            }
            .pickerStyle(.segmented)
            .frame(maxWidth: 280)
            .disabled(normalizedImage == nil)
            .help(normalizedImage == nil ? "The engine did not provide a normalized image for this photo." : "Compare the original photo with the pose/perspective-normalized view")
            Divider().frame(height: 18)
            Toggle("Mesh", isOn: $showContours).toggleStyle(.button)
            Toggle("Uncertainty", isOn: $showUncertainty).toggleStyle(.button)
            Toggle("All points", isOn: $showAllPoints).toggleStyle(.button)
            Toggle(isOn: $editMode) { Label("Correct landmarks", systemImage: "hand.draw") }
                .toggleStyle(.button)
                .disabled(correctionUnavailableReason != nil)
                .help(correctionUnavailableReason ?? "Drag landmark points to correct them, then Recompute. The original analysis is kept.")
            Spacer()
            Button { viewport.zoom(by: 1 / 1.25) } label: { Image(systemName: "minus.magnifyingglass") }
                .accessibilityLabel("Zoom out")
                .keyboardShortcut("-", modifiers: .command)
            Text("\(Int(viewport.zoom * 100))%").font(.caption.monospacedDigit()).frame(width: 44)
            Button { viewport.zoom(by: 1.25) } label: { Image(systemName: "plus.magnifyingglass") }
                .accessibilityLabel("Zoom in")
                .keyboardShortcut("=", modifiers: .command)
            Button { viewport = Viewport() } label: { Image(systemName: "arrow.up.left.and.down.right.magnifyingglass") }
                .accessibilityLabel("Fit to window")
                .keyboardShortcut("0", modifiers: .command)
            Button { showInspector.toggle() } label: { Image(systemName: "sidebar.trailing") }
                .accessibilityLabel("Toggle measurement details")
        }
    }

    // MARK: Canvas

    @ViewBuilder private var canvasArea: some View {
        if let input = currentInput {
            switch viewMode {
            case .original:
                overlayCanvas(input)
            case .normalized:
                normalizedView
            case .sideBySide:
                HSplitView {
                    overlayCanvas(input)
                    normalizedView
                }
            }
        } else {
            EmptyStateView(title: "No landmarks", systemImage: "face.dashed",
                           message: "No face landmarks are available for this analysis, so nothing can be drawn.")
        }
    }

    private var normalizedView: some View {
        ZStack(alignment: .bottomLeading) {
            Color.black.opacity(0.85)
            if let n = normalizedImage {
                Image(decorative: n.cgImage, scale: 1).resizable().aspectRatio(contentMode: .fit)
                    .accessibilityLabel("Pose- and perspective-normalized version of the photo")
            }
            Text("Normalized view (geometry corrected by the engine; landmarks not drawn)")
                .font(.caption).padding(6).background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 6)).padding(8)
        }
    }

    private func overlayCanvas(_ input: InputSummary) -> some View {
        // Displayed landmarks (a corrected result already contains the applied corrections) plus pending edits.
        let landmarks = OverlayGeometry.applying(document.overrides, to: input.landmarks, inputID: input.inputID)
        // Landmarks are in the engine's image-pixel frame (input width/height); the photo is drawn
        // into that frame so both line up even if the engine worked on a resized copy.
        let fallbackW: Double = image.map { Double($0.originalPixelSize.width) } ?? 1000
        let fallbackH: Double = image.map { Double($0.originalPixelSize.height) } ?? 1000
        let frameSize = CGSize(width: CGFloat(input.width ?? fallbackW), height: CGFloat(input.height ?? fallbackH))
        let overridden = Set(document.overrides.indices(for: input.inputID))
        let selected = selectedMeasurementID
        let visible = visibleMeasurements
        let sources = drawSources
        let pending = document.hasPendingCorrections
        let registry = model.registry
        // Live preview while corrections are pending: exact engine points follow the moved landmarks.
        var namedPoint: ((String, [LandmarkPoint]) -> LandmarkPoint?)? = nil
        if let reg = registry { namedPoint = { id, lm in reg.point(id, in: lm) } }
        let displacement = OverlayGeometry.displacementResolver(original: input.landmarks, corrected: landmarks,
                                                                namedPoint: namedPoint)
        // Registry approximation only for measurements without engine geometry, from the current landmarks.
        let approxIDs = visible.filter { sources[$0.id] == .approximate }.map { $0.id }
        let derived = approxIDs.isEmpty ? nil : registry?.geometries(for: approxIDs, landmarks: landmarks)
        let geometryPoints = landmarks + (derived?.extraPoints ?? [])
        let showOriginalGhost = document.showCorrected && document.corrected != nil
        var items: [OverlayItem] = []
        for m in visible {
            switch sources[m.id] ?? MeasurementExplorerView.DrawSource.unavailable {
            case .exact:
                guard let ex = m.geometry?.exact else { continue }
                let ghost = showOriginalGhost ? m.original?.geometry?.exact : nil
                items.append(OverlayItem(measurement: m, exact: pending ? ex.adjusted(displacement: displacement) : ex,
                                         index: nil, approximate: false, originalExact: ghost))
            case .engineIndex:
                items.append(OverlayItem(measurement: m, exact: nil, index: m.geometry, approximate: false, originalExact: nil))
            case .approximate:
                if let g = derived?.geometries[m.id] {
                    items.append(OverlayItem(measurement: m, exact: nil, index: g, approximate: true, originalExact: nil))
                }
            case .otherPhoto, .unavailable:
                continue
            }
        }
        let overlayItems = items
        let usesApproximate = items.contains { $0.approximate }
        var highlightedSet = Set<Int>()
        for item in items {
            if let ex = item.exact {
                highlightedSet.formUnion(ex.landmarkIndices.compactMap { $0 })
            } else if let g = item.index {
                highlightedSet.formUnion(g.allIndices.filter { $0 < landmarks.count })
            }
        }
        let highlighted = highlightedSet
        let modified = document.modifiedMeasurementIDs
        let canCorrect = input.allowsLandmarkCorrection
        let options = OverlayOptions(showContours: showContours, showUncertainty: showUncertainty,
                                     showAllPoints: showAllPoints || (editMode && canCorrect), editMode: editMode && canCorrect)
        let img = image
        // Ghost positions: the landmarks of the ORIGINAL analysis (before any correction).
        let originals = document.original.inputs.first { $0.inputID == input.inputID }?.landmarks ?? input.landmarks
        let showsNote = imageMissing || backgroundIsAnnotated || pending || (editMode && !canCorrect)

        return GeometryReader { geo in
            let transform = viewport.transform(content: frameSize, in: geo.size)
            Canvas { ctx, _ in
                ctx.fill(Path(CGRect(origin: .zero, size: geo.size)), with: .color(Color.black.opacity(0.9)))
                if let img {
                    ctx.draw(Image(decorative: img.cgImage, scale: 1), in: transform.rect(for: frameSize))
                }
                if let profile = input.profile, profile.wasAnalyzed {
                    OverlayRenderer.drawProfile(in: &ctx, transform: transform, profile: profile, showLabels: true)
                }
                OverlayRenderer.draw(in: &ctx, transform: transform, landmarks: landmarks, geometryPoints: geometryPoints,
                                     items: overlayItems, originals: originals,
                                     input: input, selectedID: selected,
                                     highlighted: highlighted, overridden: overridden, modified: modified, options: options)
            }
            .contentShape(Rectangle())
            .gesture(dragGesture(transform: transform, landmarks: landmarks, input: input))
            .simultaneousGesture(
                MagnifyGesture()
                    .onChanged { value in viewport.magnify(value.magnification) }
                    .onEnded { _ in viewport.commitMagnification() }
            )
            .overlay(alignment: .topLeading) {
                VStack(alignment: .leading, spacing: 4) {
                    if imageMissing || backgroundIsAnnotated {
                        Text(backgroundIsAnnotated
                             ? "Video frame shown from the engine's annotated image (landmarks drawn in)."
                             : "Original photo not available — landmarks drawn on a blank canvas.")
                    }
                    if pending {
                        Label("Preview of your corrections — press Recompute for the engine's values.", systemImage: "hand.draw")
                            .foregroundStyle(Palette.override)
                    }
                    if editMode, let why = input.landmarkCorrectionUnavailableReason {
                        Text(why)
                    }
                }
                .font(.caption)
                .padding(showsNote ? 6 : 0)
                .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 6))
                .opacity(showsNote ? 1 : 0)
                .padding(8)
            }
            .overlay(alignment: .bottomTrailing) {
                VStack(alignment: .trailing, spacing: 4) {
                    if usesApproximate {
                        Text("Dashed lines are approximate (derived from the methodology registry); solid lines are the engine's exact geometry")
                            .font(.caption2).padding(4)
                            .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 4))
                    }
                    legend
                }
                .padding(8)
            }
            .accessibilityElement()
            .accessibilityLabel("Photo with \(landmarks.count) facial landmarks and \(overlayItems.count) measurement overlays")
            .accessibilityHint(options.editMode ? "Drag a landmark to correct its position." : "Drag to pan; pinch to zoom.")
        }
    }

    private var legend: some View {
        HStack(spacing: 10) {
            ForEach([Reliability.high, .moderate, .low], id: \.self) { r in
                HStack(spacing: 4) {
                    RoundedRectangle(cornerRadius: 1).fill(Palette.reliability(r)).frame(width: 14, height: 3)
                    Text(r.label).font(.caption2)
                }
            }
            HStack(spacing: 4) {
                Circle().fill(Palette.override).frame(width: 7, height: 7)
                Text("Corrected").font(.caption2)
            }
        }
        .padding(6)
        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 6))
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Legend: line colour shows measurement reliability; pink points are your corrections")
    }

    // MARK: Gestures

    @State private var dragState: DragState?

    enum DragState {
        case pan(start: CGSize)
        case landmark(index: Int)
    }

    private func dragGesture(transform: CanvasTransform, landmarks: [LandmarkPoint], input: InputSummary) -> some Gesture {
        DragGesture(minimumDistance: 0)
            .onChanged { value in
                if dragState == nil {
                    if editMode && input.allowsLandmarkCorrection {
                        let p = transform.toContent(value.startLocation)
                        let radius = 10 / transform.scale
                        if let idx = OverlayGeometry.nearestLandmark(to: Double(p.x), Double(p.y), in: landmarks, radius: Double(radius)) {
                            dragState = .landmark(index: idx)
                        } else {
                            dragState = .pan(start: viewport.offset)
                        }
                    } else {
                        dragState = .pan(start: viewport.offset)
                    }
                }
                switch dragState {
                case .pan(let start)?:
                    viewport.offset = CGSize(width: start.width + value.translation.width,
                                             height: start.height + value.translation.height)
                case .landmark(let idx)?:
                    let p = transform.toContent(value.location)
                    // The engine rejects corrections outside the image.
                    let c = input.clampedToImage(x: Double(p.x), y: Double(p.y))
                    document.overrides.set(inputID: input.inputID, index: idx, x: c.x, y: c.y)
                case nil:
                    break
                }
            }
            .onEnded { _ in
                if case .landmark? = dragState { model.persistOverrides(document) }
                dragState = nil
            }
    }

    // MARK: Loading

    private func loadImages() async {
        guard let input = currentInput else { return }
        var url = model.library.imageURL(for: input, in: document.id)
        var annotated = false
        if url == nil, let art = result.artifacts.annotated.first(where: { $0.inputID == input.inputID }) {
            // Video frames are not stored as images; fall back to the engine's annotated frame.
            url = model.library.resolve(art.path, in: document.id)
            annotated = true
        }
        let normRef = result.artifacts.normalized.first { $0.inputID == input.inputID }
        let normURL = normRef.map { model.library.resolve($0.path, in: document.id) }
        let imageURL = url
        let loaded = await Task.detached(priority: .userInitiated) { () -> (OrientedImage?, OrientedImage?) in
            (imageURL.flatMap { ImageLoader.load($0, maxPixel: 4096) }, normURL.flatMap { ImageLoader.load($0, maxPixel: 2048) })
        }.value
        image = loaded.0
        normalizedImage = loaded.1
        imageMissing = loaded.0 == nil
        backgroundIsAnnotated = annotated && loaded.0 != nil
        if normalizedImage == nil { viewMode = .original }
        viewport = Viewport()
    }
}

// MARK: - Measurement list row

private struct ExplorerMeasurementRow: View {
    let measurement: FaceMeasurement
    let source: MeasurementExplorerView.DrawSource
    let isVisible: Bool
    let isModified: Bool
    let toggle: () -> Void

    private var isDrawable: Bool {
        switch source {
        case .exact, .engineIndex, .approximate: return true
        case .otherPhoto, .unavailable: return false
        }
    }

    private var drawHelp: String {
        switch source {
        case .exact: return "Show or hide the engine's exact geometry for this measurement"
        case .engineIndex: return "Show or hide this measurement's geometry"
        case .approximate: return "Show or hide this measurement's approximate geometry (derived from the methodology registry)"
        case .otherPhoto(let name): return "Measured on \(name) — choose that photo to see its geometry"
        case .unavailable: return "No drawable geometry for this measurement"
        }
    }

    var body: some View {
        HStack(spacing: 6) {
            Button(action: toggle) {
                Image(systemName: isVisible ? "eye" : "eye.slash")
                    .foregroundStyle(isDrawable ? Color.primary : Color.secondary.opacity(0.4))
            }
            .buttonStyle(.plain)
            .disabled(!isDrawable)
            .help(drawHelp)
            .accessibilityLabel(isVisible ? "Hide \(measurement.name)" : "Show \(measurement.name)")
            Circle().fill(Palette.reliability(measurement.reliability)).frame(width: 7, height: 7)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 1) {
                Text(measurement.name).lineLimit(1)
                HStack(spacing: 4) {
                    Text(measurement.formattedValue).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                    if source == .approximate {
                        Text("≈ geometry").font(.caption2).foregroundStyle(.tertiary)
                    }
                }
                if measurement.attenuated { AttenuatedBadge(measurement: measurement, compact: true) }
            }
            Spacer(minLength: 0)
            if isModified { Image(systemName: "hand.draw").foregroundStyle(Palette.override).accessibilityLabel("Corrected") }
        }
    }
}

// MARK: - Correction bar

private struct CorrectionBar: View {
    @Environment(AppModel.self) private var model
    let document: AnalysisDocument
    @Binding var editMode: Bool

    private var statusText: String {
        if document.overrides.isEmpty { return "Drag landmark points to correct them." }
        let n = document.overrides.count
        return document.hasPendingCorrections ? "\(n) landmark(s) moved — not yet recomputed" : "\(n) landmark(s) corrected"
    }

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "hand.draw").foregroundStyle(Palette.override)
            VStack(alignment: .leading, spacing: 2) {
                Text(statusText).font(.callout.weight(.medium))
                if let msg = document.recomputeMessage {
                    Text(msg).font(.caption).foregroundStyle(.secondary).lineLimit(3)
                } else {
                    Text("Corrections are saved separately; the original analysis is never modified.")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            Spacer()
            if document.isRecomputing { ProgressView().controlSize(.small) }
            Button("Reset Corrections", role: .destructive) { model.resetCorrections(document) }
                .disabled((document.overrides.isEmpty && document.corrected == nil) || document.isRecomputing)
            Button {
                model.startRecompute(document)
            } label: {
                Label("Recompute", systemImage: "arrow.clockwise")
            }
            .buttonStyle(.borderedProminent)
            .disabled(document.overrides.isEmpty || document.isRecomputing || !document.hasPendingCorrections)
            .help(document.hasPendingCorrections ? "Re-measure with your corrected landmarks" : "No new corrections since the last recompute")
            Button("Done") { editMode = false }
        }
    }
}

// MARK: - Viewport & transform

struct Viewport: Equatable {
    var zoom: CGFloat = 1
    var offset: CGSize = .zero
    private var magnifyBase: CGFloat?

    mutating func zoom(by factor: CGFloat) { zoom = min(max(zoom * factor, 0.25), 16) }

    mutating func magnify(_ m: CGFloat) {
        if magnifyBase == nil { magnifyBase = zoom }
        zoom = min(max((magnifyBase ?? 1) * m, 0.25), 16)
    }

    mutating func commitMagnification() { magnifyBase = nil }

    func transform(content: CGSize, in size: CGSize) -> CanvasTransform {
        let fit = min(size.width / max(content.width, 1), size.height / max(content.height, 1))
        let s = fit * zoom
        let origin = CGPoint(x: (size.width - content.width * s) / 2 + offset.width,
                             y: (size.height - content.height * s) / 2 + offset.height)
        return CanvasTransform(scale: s, origin: origin)
    }
}

/// Maps engine image-pixel coordinates (content) to view points and back.
struct CanvasTransform {
    let scale: CGFloat
    let origin: CGPoint

    func toView(_ x: Double, _ y: Double) -> CGPoint {
        CGPoint(x: origin.x + CGFloat(x) * scale, y: origin.y + CGFloat(y) * scale)
    }
    func toView(_ p: LandmarkPoint) -> CGPoint { toView(p.x, p.y) }
    func toContent(_ p: CGPoint) -> CGPoint {
        CGPoint(x: (p.x - origin.x) / scale, y: (p.y - origin.y) / scale)
    }
    func rect(for content: CGSize) -> CGRect {
        CGRect(x: origin.x, y: origin.y, width: content.width * scale, height: content.height * scale)
    }
}

struct OverlayOptions {
    var showContours: Bool
    var showUncertainty: Bool
    var showAllPoints: Bool
    var editMode: Bool
}

// MARK: - Renderer

/// One measurement to draw: the engine's exact geometry, or index geometry (engine legacy / registry approximation).
struct OverlayItem {
    let measurement: FaceMeasurement
    let exact: ExactGeometry?
    let index: MeasurementGeometry?
    let approximate: Bool
    /// Geometry before manual correction (drawn as a ghost for the selected measurement).
    let originalExact: ExactGeometry?
}

enum OverlayRenderer {
    static func draw(in ctx: inout GraphicsContext, transform t: CanvasTransform, landmarks: [LandmarkPoint],
                     geometryPoints: [LandmarkPoint], items: [OverlayItem],
                     originals: [LandmarkPoint], input: InputSummary, selectedID: String?,
                     highlighted: Set<Int>, overridden: Set<Int>, modified: Set<String>, options: OverlayOptions) {
        func valid(_ i: Int) -> Bool { i >= 0 && i < landmarks.count }

        // Face-mesh contours.
        if options.showContours {
            var path = Path()
            for (_, edges) in FaceMeshTopology.contourGroups {
                for e in edges where valid(e[0]) && valid(e[1]) {
                    path.move(to: t.toView(landmarks[e[0]]))
                    path.addLine(to: t.toView(landmarks[e[1]]))
                }
            }
            ctx.stroke(path, with: .color(.white.opacity(0.45)), lineWidth: 0.8)
        }

        // Measurement geometry, coloured by reliability (pink when changed by your corrections).
        for item in items {
            let m = item.measurement
            let isSelected = m.id == selectedID
            let color = modified.contains(m.id) ? Palette.override : Palette.reliability(m.reliability)
            if let ex = item.exact {
                if isSelected, let ghost = item.originalExact {
                    drawExact(in: &ctx, t: t, geometry: ghost, color: .white.opacity(0.55), width: 1.2, dashed: true,
                              showLabels: false, title: nil)
                }
                drawExact(in: &ctx, t: t, geometry: ex, color: color, width: isSelected ? 3 : 1.6, dashed: false,
                          showLabels: isSelected, title: isSelected ? "\(m.name): \(m.formattedValue)" : nil)
            } else if let g = item.index {
                drawIndexGeometry(in: &ctx, t: t, geometry: g, points: geometryPoints, color: color,
                                  width: isSelected ? 3 : 1.6, dashed: item.approximate,
                                  title: isSelected ? "\(m.name): \(m.formattedValue)" : nil)
            }
        }

        // Landmark points & uncertainty circles.
        let pointIndices: [Int] = options.showAllPoints ? Array(landmarks.indices) : Array(highlighted.union(overridden)).sorted()
        for i in pointIndices where valid(i) {
            let p = t.toView(landmarks[i])
            if options.showUncertainty, let sd = input.landmarkRadiusSD(i), sd > 0 {
                let r = CGFloat(sd * 2) * t.scale   // ≈ 95% radius
                if r > 1.5 {
                    ctx.stroke(Path(ellipseIn: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r)),
                               with: .color(.yellow.opacity(0.55)), lineWidth: 0.8)
                }
            }
            let isOverride = overridden.contains(i)
            let size: CGFloat = isOverride ? 7 : (options.editMode ? 4 : 2.5)
            ctx.fill(Path(ellipseIn: CGRect(x: p.x - size / 2, y: p.y - size / 2, width: size, height: size)),
                     with: .color(isOverride ? Palette.override : .cyan.opacity(0.9)))
            if isOverride, i < originals.count {
                // Ghost of the original position.
                let o = t.toView(originals[i])
                ctx.stroke(Path(ellipseIn: CGRect(x: o.x - 3.5, y: o.y - 3.5, width: 7, height: 7)), with: .color(.white.opacity(0.7)), lineWidth: 1)
                var link = Path()
                link.move(to: o); link.addLine(to: p)
                ctx.stroke(link, with: .color(Palette.override.opacity(0.8)), style: StrokeStyle(lineWidth: 1, dash: [3, 2]))
            }
        }
    }

    /// The engine's exact geometry: segments between the measured points, the reference line (transverse axis,
    /// midline, vertical) dashed, angle arcs at the vertex, segment labels for the selected measurement.
    static func drawExact(in ctx: inout GraphicsContext, t: CanvasTransform, geometry g: ExactGeometry, color: Color,
                          width: CGFloat, dashed: Bool, showLabels: Bool, title: String?) {
        func pt(_ i: Int) -> CGPoint { t.toView(g.points[i].x, g.points[i].y) }
        if let ref = g.reference, ref.points.count >= 2 {
            // Extend the reference line a little beyond its two points.
            let a = t.toView(ref.points[0].x, ref.points[0].y), b = t.toView(ref.points[1].x, ref.points[1].y)
            let dx = b.x - a.x, dy = b.y - a.y
            var refPath = Path()
            refPath.move(to: CGPoint(x: a.x - 0.25 * dx, y: a.y - 0.25 * dy))
            refPath.addLine(to: CGPoint(x: b.x + 0.25 * dx, y: b.y + 0.25 * dy))
            ctx.stroke(refPath, with: .color(.white.opacity(0.6)), style: StrokeStyle(lineWidth: 1, dash: [5, 4]))
            if showLabels {
                ctx.draw(Text(ref.title).font(.caption2).foregroundColor(.white.opacity(0.85)),
                         at: CGPoint(x: b.x + 0.25 * dx + 4, y: b.y + 0.25 * dy), anchor: .leading)
            }
        }
        var path = Path()
        for s in g.segments where g.isValid(s[0]) && g.isValid(s[1]) {
            path.move(to: pt(s[0]))
            path.addLine(to: pt(s[1]))
        }
        if g.segments.isEmpty, g.type == "polyline" {
            let pts = g.points.indices.filter(g.isValid).map(pt)
            if let first = pts.first {
                path.move(to: first)
                for p in pts.dropFirst() { path.addLine(to: p) }
            }
        }
        ctx.stroke(path, with: .color(color),
                   style: StrokeStyle(lineWidth: width, lineCap: .round, lineJoin: .round, dash: dashed ? [4, 3] : []))
        for arm in g.vertexArms where g.isValid(arm.vertex) && g.isValid(arm.a) && g.isValid(arm.b) {
            let pv = pt(arm.vertex), pa = pt(arm.a), pb = pt(arm.b)
            let a1 = atan2(Double(pa.y - pv.y), Double(pa.x - pv.x))
            let a2 = atan2(Double(pb.y - pv.y), Double(pb.x - pv.x))
            var arc = Path()
            arc.addArc(center: pv, radius: 18, startAngle: .radians(a1), endAngle: .radians(a2), clockwise: shortestClockwise(a1, a2))
            ctx.stroke(arc, with: .color(color), lineWidth: 1.2)
        }
        for i in g.points.indices where g.isValid(i) {
            let p = pt(i)
            ctx.fill(Path(ellipseIn: CGRect(x: p.x - 2.5, y: p.y - 2.5, width: 5, height: 5)), with: .color(color))
        }
        if showLabels {
            for (k, s) in g.segments.enumerated() where g.isValid(s[0]) && g.isValid(s[1]) {
                guard let label = g.segmentLabel(k) else { continue }
                let a = pt(s[0]), b = pt(s[1])
                ctx.draw(Text(label).font(.caption2).foregroundColor(.white),
                         at: CGPoint(x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 - 8), anchor: .bottom)
            }
        }
        if let title, let anchorIndex = (g.segments.first?.first ?? g.points.indices.first(where: g.isValid)), g.isValid(anchorIndex) {
            let p = pt(anchorIndex)
            ctx.draw(Text(title).font(.caption.bold()).foregroundColor(.white),
                     at: CGPoint(x: p.x, y: p.y - 14), anchor: .bottom)
        }
    }

    /// Index geometry over landmark (and constructed) points; dashed when it is a registry approximation.
    static func drawIndexGeometry(in ctx: inout GraphicsContext, t: CanvasTransform, geometry g: MeasurementGeometry,
                                  points: [LandmarkPoint], color: Color, width: CGFloat, dashed: Bool, title: String?) {
        func gvalid(_ i: Int) -> Bool { i >= 0 && i < points.count }
        var path = Path()
        for s in g.segments where gvalid(s[0]) && gvalid(s[1]) {
            path.move(to: t.toView(points[s[0]]))
            path.addLine(to: t.toView(points[s[1]]))
        }
        for line in g.polylines {
            let pts = line.filter(gvalid).map { t.toView(points[$0]) }
            if let first = pts.first {
                path.move(to: first)
                for p in pts.dropFirst() { path.addLine(to: p) }
            }
        }
        for a in g.angles where a.allSatisfy(gvalid) {
            let pa = t.toView(points[a[0]]), pv = t.toView(points[a[1]]), pb = t.toView(points[a[2]])
            path.move(to: pa); path.addLine(to: pv); path.addLine(to: pb)
            let a1 = atan2(Double(pa.y - pv.y), Double(pa.x - pv.x))
            let a2 = atan2(Double(pb.y - pv.y), Double(pb.x - pv.x))
            var arc = Path()
            arc.addArc(center: pv, radius: 18, startAngle: .radians(a1), endAngle: .radians(a2), clockwise: shortestClockwise(a1, a2))
            ctx.stroke(arc, with: .color(color), lineWidth: 1.2)
        }
        ctx.stroke(path, with: .color(color),
                   style: StrokeStyle(lineWidth: width, lineCap: .round, lineJoin: .round, dash: dashed ? [4, 3] : []))
        for i in g.points where gvalid(i) {
            let p = t.toView(points[i])
            ctx.fill(Path(ellipseIn: CGRect(x: p.x - 2.5, y: p.y - 2.5, width: 5, height: 5)), with: .color(color))
        }
        if let title, let anchor = (g.segments.first ?? g.angles.first)?.first, gvalid(anchor) {
            let p = t.toView(points[anchor])
            ctx.draw(Text(title).font(.caption.bold()).foregroundColor(.white),
                     at: CGPoint(x: p.x, y: p.y - 12), anchor: .bottom)
        }
    }

    /// Side-profile silhouette and named profile landmarks (profile module output, image pixels).
    static func drawProfile(in ctx: inout GraphicsContext, transform t: CanvasTransform, profile: ProfileAnalysis, showLabels: Bool) {
        if let first = profile.silhouette.first {
            var path = Path()
            path.move(to: t.toView(first))
            for p in profile.silhouette.dropFirst() { path.addLine(to: t.toView(p)) }
            ctx.stroke(path, with: .color(.mint.opacity(0.85)), lineWidth: 1.5)
        }
        for lm in profile.landmarks {
            let p = t.toView(lm.x, lm.y)
            let color: Color = lm.fidelity == "good" ? .green : .yellow
            ctx.fill(Path(ellipseIn: CGRect(x: p.x - 3.5, y: p.y - 3.5, width: 7, height: 7)), with: .color(color))
            if showLabels {
                ctx.draw(Text(lm.id).font(.caption2.bold()).foregroundColor(.white), at: CGPoint(x: p.x + 6, y: p.y), anchor: .leading)
            }
        }
    }

    /// Chooses the arc direction that sweeps the smaller angle (y-down view space).
    private static func shortestClockwise(_ a1: Double, _ a2: Double) -> Bool {
        var d = a2 - a1
        while d > .pi { d -= 2 * .pi }
        while d < -.pi { d += 2 * .pi }
        return d < 0
    }
}
