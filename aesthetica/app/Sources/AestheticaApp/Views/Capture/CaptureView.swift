import SwiftUI
import AVFoundation
import AppKit
import AestheticaCore

/// Guided multi-view capture: live Vision-based guidance, optional auto-capture, hand-off to analysis.
struct CaptureView: View {
    @Environment(AppModel.self) private var model
    @StateObject private var camera = CameraController()
    @State private var stepID: String = CaptureTarget.frontal.rawValue
    @State private var captures: [String: URL] = [:]
    @State private var quickChecks: [String: QuickCheckResult] = [:]
    @State private var headTurnVideo: URL?
    @State private var countdown: Int?
    @State private var isCapturing = false
    @State private var mirrored = true
    @State private var invertPitch = false
    @State private var sessionFolder: URL?
    @State private var flash = false

    /// Steps from the engine's capture plan (latest analysis) or the built-in sequence.
    private var steps: [CaptureStep] { CaptureStep.steps(from: model.capturePlan) }
    private var target: CaptureStep {
        steps.first { $0.id == stepID } ?? steps.first ?? CaptureStep(target: .frontal)
    }
    private var criteria: CaptureCriteria {
        var c = CaptureCriteria()
        if let plan = model.capturePlan { c.apply(plan) }
        return c
    }

    var body: some View {
        Group {
            switch camera.authorization {
            case .authorized:
                HSplitView {
                    previewArea.frame(minWidth: 520)
                    sidePanel.frame(minWidth: 260, idealWidth: 300, maxWidth: 360)
                }
            case .unknown:
                ProgressView("Checking camera access…").frame(maxWidth: .infinity, maxHeight: .infinity)
            case .denied, .restricted:
                VStack(spacing: 12) {
                    EmptyStateView(title: "Camera access is off", systemImage: "video.slash",
                                   message: "Allow Aesthetica to use the camera in System Settings › Privacy & Security › Camera. Photos never leave this Mac.")
                    Button("Open Privacy Settings") {
                        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera") {
                            NSWorkspace.shared.open(url)
                        }
                    }
                    Button("Choose Photos Instead") { model.isImporting = true }
                }
                .padding()
            case .missingUsageDescription:
                EmptyStateView(title: "Camera unavailable in this build", systemImage: "video.slash",
                               message: "Camera capture needs the bundled app (it declares camera usage). Build it with scripts/build_app.sh, or import photos instead.")
            }
        }
        .navigationTitle("Guided Capture")
        .onAppear {
            camera.checkAuthorization()
            camera.setAutoCapture(model.settings.autoCaptureEnabled)
            camera.setFieldOfView(model.settings.cameraHorizontalFOVDegrees)
            camera.setPitchInverted(invertPitch)
            model.loadLatestCapturePlan()
            camera.setCriteria(criteria)
            camera.setStep(target)
        }
        .onDisappear { camera.stop() }
        .onChange(of: camera.authorization) {
            if camera.authorization == .authorized { camera.start() }
        }
        .onChange(of: stepID) { camera.setStep(target) }
        .onChange(of: model.capturePlan) {
            camera.setCriteria(criteria)
            if !steps.contains(where: { $0.id == stepID }) { stepID = steps.first?.id ?? CaptureTarget.frontal.rawValue }
            camera.setStep(target)
        }
        .onChange(of: model.settings.autoCaptureEnabled) { camera.setAutoCapture(model.settings.autoCaptureEnabled) }
        .onChange(of: invertPitch) { camera.setPitchInverted(invertPitch) }
        .onChange(of: camera.evaluation?.shouldAutoCapture ?? false) {
            if camera.evaluation?.shouldAutoCapture == true, !isCapturing, captures[target.id] == nil {
                Task { await capture() }
            }
        }
    }

    // MARK: Preview & overlays

    private var previewArea: some View {
        ZStack {
            Color.black
            CameraPreview(session: camera.session, mirrored: mirrored)
                .accessibilityLabel("Live camera preview")
            GeometryReader { geo in
                overlay(in: geo.size)
            }
            VStack {
                instructionBanner
                Spacer()
                if let c = countdown {
                    Text("\(c)").font(.system(size: 96, weight: .bold, design: .rounded)).foregroundStyle(.white)
                        .shadow(radius: 6)
                        .accessibilityLabel("Capturing in \(c)")
                }
                Spacer()
                adjustmentsList
            }
            .padding(14)
            if flash { Color.white.opacity(0.7).allowsHitTesting(false) }
        }
    }

    private func overlay(in size: CGSize) -> some View {
        let s = camera.sample
        let aspect = s.map { $0.imageWidthPixels / max($0.imageHeightPixels, 1) } ?? (16.0 / 9.0)
        let video = fittedRect(aspect: CGFloat(aspect), in: size)
        let ready = camera.evaluation?.isReady == true
        return ZStack(alignment: .topLeading) {
            // Target guide (where the face should be).
            Ellipse()
                .strokeBorder(style: StrokeStyle(lineWidth: 2, dash: [8, 6]))
                .foregroundStyle(.white.opacity(0.6))
                .frame(width: video.width * 0.32, height: video.height * 0.62)
                .position(x: video.midX, y: video.minY + video.height * 0.45)
            if let r = s?.faceRect {
                let x = mirrored ? (1 - r.x - r.width) : r.x
                RoundedRectangle(cornerRadius: 8)
                    .stroke(ready ? Color.green : Color.orange, lineWidth: 3)
                    .frame(width: video.width * r.width, height: video.height * r.height)
                    .position(x: video.minX + video.width * (x + r.width / 2), y: video.minY + video.height * (r.y + r.height / 2))
            }
            if model.settings.showCaptureDiagnostics, let d = camera.diagnostics {
                diagnosticsView(d)
                    .position(x: video.minX + 110, y: video.maxY - 80)
            }
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }

    private func fittedRect(aspect: CGFloat, in size: CGSize) -> CGRect {
        guard size.width > 0, size.height > 0, aspect > 0 else { return .zero }
        if size.width / size.height > aspect {
            let w = size.height * aspect
            return CGRect(x: (size.width - w) / 2, y: 0, width: w, height: size.height)
        } else {
            let h = size.width / aspect
            return CGRect(x: 0, y: (size.height - h) / 2, width: size.width, height: h)
        }
    }

    private var instructionBanner: some View {
        let eval = camera.evaluation
        let ready = eval?.isReady == true
        return HStack(spacing: 12) {
            ZStack {
                Circle().stroke(Color.white.opacity(0.25), lineWidth: 5)
                Circle().trim(from: 0, to: CGFloat(eval?.score ?? 0))
                    .stroke(ready ? Color.green : Color.orange, style: StrokeStyle(lineWidth: 5, lineCap: .round))
                    .rotationEffect(.degrees(-90))
            }
            .frame(width: 34, height: 34)
            .accessibilityLabel("Readiness \(Int((eval?.score ?? 0) * 100)) percent")
            VStack(alignment: .leading, spacing: 2) {
                Text(target.title).font(.caption).foregroundStyle(.white.opacity(0.8))
                Text(eval?.primaryMessage ?? target.instruction)
                    .font(.title3.weight(.semibold)).foregroundStyle(.white)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
            if let d = eval?.estimatedDistanceMeters {
                Text(String(format: "≈ %.1f m", d)).font(.callout.monospacedDigit()).foregroundStyle(.white.opacity(0.85))
                    .help("Estimated camera distance (from eye spacing; approximate)")
            }
        }
        .padding(12)
        .background(.black.opacity(0.55), in: RoundedRectangle(cornerRadius: 12))
        .accessibilityElement(children: .combine)
    }

    private var adjustmentsList: some View {
        let items = camera.evaluation?.adjustments ?? []
        return VStack(alignment: .leading, spacing: 4) {
            ForEach(items.prefix(4)) { a in
                Label(a.message, systemImage: a.symbolName)
                    .font(.callout)
                    .foregroundStyle(a.blocking ? Color.white : Color.white.opacity(0.75))
            }
        }
        .padding(items.isEmpty ? 0 : 10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(items.isEmpty ? Color.clear : Color.black.opacity(0.5), in: RoundedRectangle(cornerRadius: 10))
        .accessibilityElement(children: .combine)
    }

    private func diagnosticsView(_ d: CaptureDiagnostics) -> some View {
        let s = camera.sample
        func f(_ v: Double?) -> String { v.map { String(format: "%.1f", $0) } ?? "—" }
        return VStack(alignment: .leading, spacing: 1) {
            Text("yaw \(f(s?.yaw)) (vision \(f(d.visionYaw)), nose \(f(d.noseOffset)))")
            Text("pitch \(f(s?.pitch)) (vision \(f(d.visionPitch)))  roll \(f(s?.roll))")
            Text("quality \(f(d.quality))  luma \(f(d.luma))  \(f(d.fps)) fps")
        }
        .font(.caption2.monospaced())
        .foregroundStyle(.white)
        .padding(6)
        .background(.black.opacity(0.6), in: RoundedRectangle(cornerRadius: 6))
    }

    // MARK: Side panel

    private var sidePanel: some View {
        @Bindable var model = model
        return ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Capture sequence").font(.title3.bold())
                if let plan = model.capturePlan {
                    Label("Personalised plan from your latest analysis", systemImage: "list.bullet.clipboard")
                        .font(.caption.weight(.semibold))
                    ForEach(plan.checklist, id: \.self) { item in
                        Label(item, systemImage: "checkmark.square").font(.caption2).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Button("Use the standard sequence instead") { model.capturePlan = nil }
                        .buttonStyle(.link).font(.caption)
                } else {
                    Text("Use even, frontal light (face a window), a neutral expression, hair off the face, and keep the camera at eye level about 1–1.5 m away.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                ForEach(steps) { t in
                    stepRow(t)
                }
                if model.settings.captureIncludeHeadTurnVideo || model.capturePlan?.videoRecommended == true {
                    headTurnRow
                }
                Divider()
                Toggle("Auto-capture when ready", isOn: $model.settings.autoCaptureEnabled)
                Toggle("Mirror preview", isOn: $mirrored)
                Toggle("Show sensor values", isOn: $model.settings.showCaptureDiagnostics)
                Toggle("Invert up/down guidance", isOn: $invertPitch)
                    .help("Use if “raise/lower your chin” points the wrong way with your camera.")
                if camera.devices.count > 1 {
                    Picker("Camera", selection: Binding(get: { camera.selectedDeviceID ?? "" }, set: { camera.switchDevice(to: $0) })) {
                        ForEach(camera.devices, id: \.uniqueID) { d in Text(d.localizedName).tag(d.uniqueID) }
                    }
                }
                Divider()
                HStack {
                    Button {
                        Task { await capture() }
                    } label: {
                        Label("Capture", systemImage: "camera.shutter.button")
                    }
                    .buttonStyle(.borderedProminent)
                    .keyboardShortcut(.space, modifiers: [])
                    .disabled(isCapturing || !camera.isRunning)
                    Button {
                        startCountdown()
                    } label: {
                        Label("Timer (3 s)", systemImage: "timer")
                    }
                    .disabled(isCapturing || countdown != nil || !camera.isRunning)
                }
                if camera.evaluation?.isReady != true, camera.isRunning {
                    Text("You can still capture manually; the analysis will report any quality problems.")
                        .font(.caption).foregroundStyle(.secondary)
                }
                if let err = camera.errorMessage {
                    Text(err).font(.caption).foregroundStyle(.red)
                }
                Divider()
                let urls = capturedURLs
                Button {
                    model.analyzeCaptures(urls)
                } label: {
                    Label("Analyze \(urls.count) capture\(urls.count == 1 ? "" : "s")…", systemImage: "arrow.right.circle.fill")
                }
                .disabled(urls.isEmpty)
                Button("Discard captures", role: .destructive) {
                    captures.removeAll(); quickChecks.removeAll(); headTurnVideo = nil
                    if let f = sessionFolder { try? FileManager.default.removeItem(at: f) }
                    sessionFolder = nil
                    stepID = steps.first?.id ?? CaptureTarget.frontal.rawValue
                }
                .disabled(urls.isEmpty)
            }
            .padding(14)
        }
    }

    private var capturedURLs: [URL] {
        steps.compactMap { captures[$0.id] } + (headTurnVideo.map { [$0] } ?? [])
    }

    private func stepRow(_ t: CaptureStep) -> some View {
        Button {
            stepID = t.id
        } label: {
            HStack(spacing: 10) {
                ZStack {
                    if let url = captures[t.id] {
                        AsyncLocalImage(url: url, maxPixel: 120, contentMode: .fill)
                    } else {
                        Image(systemName: t.isProfile ? "person.crop.square.filled.and.at.rectangle" : "person.crop.square")
                            .font(.title2).foregroundStyle(.secondary)
                    }
                }
                .frame(width: 44, height: 44)
                .clipShape(RoundedRectangle(cornerRadius: 6))
                VStack(alignment: .leading, spacing: 2) {
                    Text(t.title).font(.callout.weight(t.id == target.id ? .bold : .regular))
                    if let status = t.status, captures[t.id] == nil {
                        Text(stepStatusText(t, status)).font(.caption2).foregroundStyle(status == "retake" ? Color.orange : Color.secondary)
                            .lineLimit(2)
                    }
                    if let qc = quickChecks[t.id], !qc.issues.isEmpty {
                        Text("\(qc.issues.count) quality note(s): " + qc.issues.prefix(2).map { $0.title }.joined(separator: ", "))
                            .font(.caption2).foregroundStyle(.orange).lineLimit(2)
                    } else if captures[t.id] != nil {
                        Text("Captured").font(.caption2).foregroundStyle(.green)
                    } else if t.isProfile {
                        Text((t.required ? "Required" : "Optional") + " · use the timer").font(.caption2).foregroundStyle(.secondary)
                    }
                }
                Spacer()
                if captures[t.id] != nil { Image(systemName: "checkmark.circle.fill").foregroundStyle(.green) }
            }
            .padding(6)
            .background(t.id == target.id ? Color.accentColor.opacity(0.12) : Color.clear, in: RoundedRectangle(cornerRadius: 8))
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(t.title)\(captures[t.id] != nil ? ", captured" : "")")
    }

    private func stepStatusText(_ t: CaptureStep, _ status: String) -> String {
        var text: String
        switch status {
        case "have": text = "Already have a good one"
        case "retake": text = "Retake recommended"
        case "recommended": text = t.required ? "Required" : "Recommended"
        default: text = status.humanized
        }
        if let r = t.reason { text += " — " + r }
        return text
    }

    private var headTurnRow: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Head-turn video (optional)").font(.callout.weight(.semibold))
            Text(model.capturePlan?.videoProtocol ?? "Camera fixed at eye level about 1.5 m away. Start at one profile and turn slowly to the other over about 15 seconds with a neutral face.")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                if camera.isRecording {
                    Button("Stop") { camera.stopRecording() }
                    ProgressView().controlSize(.small)
                } else {
                    Button(headTurnVideo == nil ? "Record" : "Record Again") { recordHeadTurn() }
                        .disabled(!camera.canRecordVideo || !camera.isRunning)
                }
                if headTurnVideo != nil { Image(systemName: "checkmark.circle.fill").foregroundStyle(.green) }
            }
            if !camera.canRecordVideo { Text("Video recording is not supported by this camera.").font(.caption2).foregroundStyle(.secondary) }
        }
    }

    // MARK: Actions

    private func folder() throws -> URL {
        if let f = sessionFolder { return f }
        let stamp = ISO8601.string(Date()).replacingOccurrences(of: ":", with: "-")
        let f = model.paths.capturesDir.appendingPathComponent("capture-\(stamp)", isDirectory: true)
        try FileManager.default.createDirectory(at: f, withIntermediateDirectories: true)
        sessionFolder = f
        return f
    }

    private func startCountdown() {
        Task {
            for i in stride(from: 3, through: 1, by: -1) {
                countdown = i
                try? await Task.sleep(nanoseconds: 1_000_000_000)
            }
            countdown = nil
            await capture()
        }
    }

    private func capture() async {
        guard !isCapturing else { return }
        isCapturing = true
        defer { isCapturing = false }
        let current = target
        do {
            let data = try await camera.capturePhoto()
            let url = try folder().appendingPathComponent("\(current.fileStem).jpg")
            try data.write(to: url, options: .atomic)
            withAnimation(.easeOut(duration: 0.25)) { flash = true }
            try? await Task.sleep(nanoseconds: 150_000_000)
            withAnimation { flash = false }
            captures[current.id] = url
            quickChecks[current.id] = nil
            camera.resetGuide()
            advance(from: current)
            // Optional engine check of the saved still (graceful if unavailable).
            if let qc = try? await model.quickCheck(url) { quickChecks[current.id] = qc }
        } catch {
            camera.errorMessage = error.localizedDescription
        }
    }

    private func advance(from current: CaptureStep) {
        let all = steps
        guard let i = all.firstIndex(where: { $0.id == current.id }) else { return }
        if let next = all[(i + 1)...].first(where: { captures[$0.id] == nil }) ?? all.first(where: { captures[$0.id] == nil }) {
            stepID = next.id
        }
    }

    private func recordHeadTurn() {
        guard let url = try? folder().appendingPathComponent("head_turn.mov") else { return }
        camera.startRecording(to: url) { result in
            headTurnVideo = result
        }
        // Protocol: a slow turn over 12–18 s (≤ 15°/s); recording stops after 15 s (or earlier with Stop).
        let seconds: UInt64 = 15
        Task {
            try? await Task.sleep(nanoseconds: seconds * 1_000_000_000)
            camera.stopRecording()
        }
    }
}

/// AVCaptureVideoPreviewLayer hosted in an NSView.
struct CameraPreview: NSViewRepresentable {
    let session: AVCaptureSession
    var mirrored: Bool

    func makeNSView(context: Context) -> PreviewNSView {
        let v = PreviewNSView()
        v.previewLayer.session = session
        v.mirrored = mirrored
        return v
    }

    func updateNSView(_ nsView: PreviewNSView, context: Context) {
        nsView.mirrored = mirrored
        nsView.applyMirroring()
    }
}

final class PreviewNSView: NSView {
    let previewLayer = AVCaptureVideoPreviewLayer()
    var mirrored = true

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        wantsLayer = true
        layer = CALayer()
        layer?.backgroundColor = NSColor.black.cgColor
        previewLayer.videoGravity = .resizeAspect
        layer?.addSublayer(previewLayer)
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) is not supported")
    }

    override func layout() {
        super.layout()
        previewLayer.frame = bounds
        applyMirroring()
    }

    func applyMirroring() {
        guard let c = previewLayer.connection, c.isVideoMirroringSupported else { return }
        c.automaticallyAdjustsVideoMirroring = false
        c.isVideoMirrored = mirrored
    }
}
