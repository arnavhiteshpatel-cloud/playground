import Foundation
import AVFoundation
import Vision
import CoreImage
import AppKit
import AestheticaCore

enum CaptureError: LocalizedError {
    case noCamera, cannotAddInput, noPhotoData, busy, notConfigured

    var errorDescription: String? {
        switch self {
        case .noCamera: return "No camera is available."
        case .cannotAddInput: return "The camera could not be opened (it may be in use by another app)."
        case .noPhotoData: return "The camera returned no image."
        case .busy: return "A capture is already in progress."
        case .notConfigured: return "The camera is not ready yet."
        }
    }
}

/// Raw per-frame values for the optional diagnostics overlay.
struct CaptureDiagnostics: Equatable {
    var visionYaw: Double?
    var visionPitch: Double?
    var visionRoll: Double?
    var noseOffset: Double?
    var quality: Double?
    var luma: Double?
    var fps: Double
}

/// Owns the AVCaptureSession, runs Apple Vision on every (throttled) frame and evaluates the
/// frame with `CaptureGuide`. Published values are always updated on the main thread.
final class CameraController: NSObject, ObservableObject {
    enum Authorization { case unknown, authorized, denied, restricted, missingUsageDescription }

    @Published private(set) var authorization: Authorization = .unknown
    @Published private(set) var devices: [AVCaptureDevice] = []
    @Published var selectedDeviceID: String?
    @Published private(set) var evaluation: CaptureEvaluation?
    @Published private(set) var sample: CaptureFrameSample?
    @Published private(set) var diagnostics: CaptureDiagnostics?
    @Published private(set) var isRunning = false
    @Published private(set) var isRecording = false
    @Published private(set) var canRecordVideo = false
    @Published var errorMessage: String?

    let session = AVCaptureSession()
    private let sessionQueue = DispatchQueue(label: "app.aesthetica.capture.session")
    private let videoQueue = DispatchQueue(label: "app.aesthetica.capture.video", qos: .userInitiated)
    private let videoOutput = AVCaptureVideoDataOutput()
    private let photoOutput = AVCapturePhotoOutput()
    private let movieOutput = AVCaptureMovieFileOutput()
    private let ciContext = CIContext()

    // Accessed only on videoQueue.
    private let guide = CaptureGuide()
    private var step = CaptureStep(target: .frontal)
    private var autoCapture = false
    private var pitchSign: Double = 1
    private var lastProcessed: TimeInterval = 0
    private var frameTimes: [TimeInterval] = []
    private var latestPixelBuffer: CVPixelBuffer?

    private let lock = NSLock()
    private var photoContinuation: CheckedContinuation<Data, Error>?
    private var recordingCompletion: ((URL?) -> Void)?
    private var outputsConfigured = false

    /// Minimum seconds between analysed frames (~15 fps).
    private let frameInterval: TimeInterval = 1.0 / 15.0

    // MARK: Permissions & devices

    func checkAuthorization() {
        // Without NSCameraUsageDescription (e.g. `swift run` outside the .app bundle) the system
        // would terminate the app on camera access, so refuse early with an explanation.
        guard Bundle.main.object(forInfoDictionaryKey: "NSCameraUsageDescription") != nil else {
            authorization = .missingUsageDescription
            return
        }
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            authorization = .authorized
            discoverDevices()
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { granted in
                DispatchQueue.main.async {
                    self.authorization = granted ? .authorized : .denied
                    if granted { self.discoverDevices() }
                }
            }
        case .denied:
            authorization = .denied
        case .restricted:
            authorization = .restricted
        @unknown default:
            authorization = .denied
        }
    }

    func discoverDevices() {
        let discovery = AVCaptureDevice.DiscoverySession(
            deviceTypes: [.builtInWideAngleCamera, .external, .continuityCamera],
            mediaType: .video, position: .unspecified)
        devices = discovery.devices
        if selectedDeviceID == nil || !devices.contains(where: { $0.uniqueID == selectedDeviceID }) {
            selectedDeviceID = (AVCaptureDevice.default(for: .video) ?? devices.first)?.uniqueID
        }
    }

    // MARK: Session

    func start() {
        guard authorization == .authorized, let id = selectedDeviceID else { return }
        sessionQueue.async {
            do {
                try self.configure(deviceID: id)
                if !self.session.isRunning { self.session.startRunning() }
                let running = self.session.isRunning
                let canRecord = self.session.outputs.contains(self.movieOutput)
                DispatchQueue.main.async {
                    self.isRunning = running
                    self.canRecordVideo = canRecord
                }
            } catch {
                DispatchQueue.main.async { self.errorMessage = error.localizedDescription }
            }
        }
    }

    func stop() {
        sessionQueue.async {
            if self.movieOutput.isRecording { self.movieOutput.stopRecording() }
            if self.session.isRunning { self.session.stopRunning() }
            DispatchQueue.main.async { self.isRunning = false }
        }
    }

    func switchDevice(to id: String) {
        selectedDeviceID = id
        guard authorization == .authorized else { return }
        sessionQueue.async {
            do { try self.configure(deviceID: id) } catch {
                DispatchQueue.main.async { self.errorMessage = error.localizedDescription }
            }
        }
    }

    /// Must run on sessionQueue.
    private func configure(deviceID: String) throws {
        guard let device = AVCaptureDevice(uniqueID: deviceID) ?? AVCaptureDevice.default(for: .video) else {
            throw CaptureError.noCamera
        }
        session.beginConfiguration()
        defer { session.commitConfiguration() }
        for input in session.inputs { session.removeInput(input) }
        let input = try AVCaptureDeviceInput(device: device)
        guard session.canAddInput(input) else { throw CaptureError.cannotAddInput }
        session.addInput(input)
        if session.canSetSessionPreset(.high) { session.sessionPreset = .high }

        if !outputsConfigured {
            videoOutput.videoSettings = [kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA]
            videoOutput.alwaysDiscardsLateVideoFrames = true
            videoOutput.setSampleBufferDelegate(self, queue: videoQueue)
            if session.canAddOutput(videoOutput) { session.addOutput(videoOutput) }
            if session.canAddOutput(photoOutput) { session.addOutput(photoOutput) }
            if session.canAddOutput(movieOutput) { session.addOutput(movieOutput) }
            outputsConfigured = true
        }
        // Analyse the unmirrored image (the preview layer mirrors separately for the user).
        if let c = videoOutput.connection(with: .video), c.isVideoMirroringSupported {
            c.automaticallyAdjustsVideoMirroring = false
            c.isVideoMirrored = false
        }
    }

    // MARK: Guidance parameters

    func setStep(_ s: CaptureStep) {
        videoQueue.async {
            self.step = s
            self.guide.reset()
        }
    }

    /// Applies capture-plan gates (distance, roll, resolution, hold time) to the live guidance.
    func setCriteria(_ c: CaptureCriteria) {
        videoQueue.async {
            self.guide.criteria = c
            self.guide.reset()
        }
    }

    func setAutoCapture(_ on: Bool) { videoQueue.async { self.autoCapture = on } }

    func setPitchInverted(_ inverted: Bool) { videoQueue.async { self.pitchSign = inverted ? -1 : 1 } }

    func setFieldOfView(_ degrees: Double) { videoQueue.async { self.guide.horizontalFOVDegrees = degrees } }

    /// Resets the stillness/dwell state (e.g. right after a capture).
    func resetGuide() { videoQueue.async { self.guide.reset() } }

    // MARK: Capture

    /// Captures a full-resolution still. Falls back to the latest video frame if the photo output fails.
    func capturePhoto() async throws -> Data {
        do {
            return try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Data, Error>) in
                lock.lock()
                if photoContinuation != nil {
                    lock.unlock()
                    cont.resume(throwing: CaptureError.busy)
                    return
                }
                photoContinuation = cont
                lock.unlock()
                sessionQueue.async {
                    guard self.session.outputs.contains(self.photoOutput), self.session.isRunning else {
                        self.finishPhoto(.failure(CaptureError.notConfigured))
                        return
                    }
                    let settings: AVCapturePhotoSettings
                    if self.photoOutput.availablePhotoCodecTypes.contains(.jpeg) {
                        settings = AVCapturePhotoSettings(format: [AVVideoCodecKey: AVVideoCodecType.jpeg])
                    } else {
                        settings = AVCapturePhotoSettings()
                    }
                    self.photoOutput.capturePhoto(with: settings, delegate: self)
                }
            }
        } catch CaptureError.busy {
            throw CaptureError.busy
        } catch {
            if let data = grabFrameJPEG() { return data }
            throw error
        }
    }

    private func finishPhoto(_ result: Result<Data, Error>) {
        lock.lock()
        let cont = photoContinuation
        photoContinuation = nil
        lock.unlock()
        cont?.resume(with: result)
    }

    /// JPEG of the most recent video frame (used when stills are unavailable).
    func grabFrameJPEG() -> Data? {
        var buffer: CVPixelBuffer?
        videoQueue.sync { buffer = self.latestPixelBuffer }
        guard let pb = buffer else { return nil }
        let image = CIImage(cvPixelBuffer: pb)
        guard let cg = ciContext.createCGImage(image, from: image.extent) else { return nil }
        return ImageLoader.jpegData(cg)
    }

    func startRecording(to url: URL, completion: @escaping (URL?) -> Void) {
        lock.lock(); recordingCompletion = completion; lock.unlock()
        sessionQueue.async {
            guard self.session.outputs.contains(self.movieOutput), !self.movieOutput.isRecording else {
                DispatchQueue.main.async { completion(nil) }
                return
            }
            try? FileManager.default.removeItem(at: url)
            self.movieOutput.startRecording(to: url, recordingDelegate: self)
            DispatchQueue.main.async { self.isRecording = true }
        }
    }

    func stopRecording() {
        sessionQueue.async {
            if self.movieOutput.isRecording { self.movieOutput.stopRecording() }
        }
    }

    // MARK: Frame analysis (videoQueue)

    fileprivate func process(_ pixelBuffer: CVPixelBuffer) {
        let now = ProcessInfo.processInfo.systemUptime
        latestPixelBuffer = pixelBuffer
        guard now - lastProcessed >= frameInterval else { return }
        lastProcessed = now
        frameTimes.append(now)
        frameTimes.removeAll { now - $0 > 2 }
        let fps = Double(frameTimes.count) / 2

        let width = Double(CVPixelBufferGetWidth(pixelBuffer))
        let height = Double(CVPixelBufferGetHeight(pixelBuffer))
        let rectangles = VNDetectFaceRectanglesRequest()
        rectangles.revision = VNDetectFaceRectanglesRequestRevision3
        let landmarks = VNDetectFaceLandmarksRequest()
        let quality = VNDetectFaceCaptureQualityRequest()
        let handler = VNImageRequestHandler(cvPixelBuffer: pixelBuffer, orientation: .up, options: [:])
        do {
            try handler.perform([rectangles, landmarks, quality])
        } catch {
            return
        }
        let faces = rectangles.results ?? []
        func area(_ f: VNFaceObservation) -> CGFloat { f.boundingBox.width * f.boundingBox.height }
        let face = faces.max { area($0) < area($1) }
        let landmarkFace = (landmarks.results ?? []).max { area($0) < area($1) }
        let qualityFace = (quality.results ?? []).max { area($0) < area($1) }

        var sample = CaptureFrameSample(timestamp: now, faceCount: faces.count, faceRect: nil, yaw: nil, pitch: nil, roll: nil,
                                        imageWidthPixels: width, imageHeightPixels: height)
        var diag = CaptureDiagnostics(fps: fps)
        if let face {
            let bb = face.boundingBox   // normalised, origin bottom-left
            let rect = CaptureRect(x: Double(bb.minX), y: Double(1 - bb.maxY), width: Double(bb.width), height: Double(bb.height))
            sample.faceRect = rect
            // Bridged through NSNumber so this compiles whether the SDK exposes NSNumber? or Float?.
            let visionYaw = face.yaw.map { Double(truncating: $0 as NSNumber) * 180 / .pi }
            let visionPitch = face.pitch.map { Double(truncating: $0 as NSNumber) * 180 / .pi }
            let visionRoll = face.roll.map { Double(truncating: $0 as NSNumber) * 180 / .pi }
            diag.visionYaw = visionYaw
            diag.visionPitch = visionPitch
            diag.visionRoll = visionRoll
            sample.pitch = visionPitch.map { $0 * pitchSign }

            // Pose direction from landmark geometry (independent of the detector's sign conventions).
            if let lf = landmarkFace, let lm = lf.landmarks,
               let p1 = Self.imagePoint(lm.leftPupil, in: lf.boundingBox, width: width, height: height),
               let p2 = Self.imagePoint(lm.rightPupil, in: lf.boundingBox, width: width, height: height) {
                // Unmirrored image: the subject's right eye is the one on the image's left.
                let subjectRight = p1.x < p2.x ? p1 : p2
                let subjectLeft = p1.x < p2.x ? p2 : p1
                sample.interPupilPixels = hypot(subjectLeft.x - subjectRight.x, subjectLeft.y - subjectRight.y)
                sample.roll = FaceGeometryCues.roll(subjectRightEye: subjectRight, subjectLeftEye: subjectLeft)
                if let nose = Self.imagePoint(lm.nose, in: lf.boundingBox, width: width, height: height) {
                    let offset = FaceGeometryCues.noseOffset(subjectRightEye: subjectRight, subjectLeftEye: subjectLeft, noseTip: nose)
                    diag.noseOffset = offset
                    sample.yaw = FaceGeometryCues.signedYaw(detectorYawDegrees: visionYaw, noseOffset: offset)
                } else {
                    sample.yaw = visionYaw
                }
            } else {
                sample.yaw = visionYaw
                sample.roll = visionRoll
            }
            // faceCaptureQuality is `Float?` in current SDKs (was `NSNumber?` in older ones);
            // bridging through NSNumber compiles against both.
            if let rawQ = qualityFace?.faceCaptureQuality {
                let q = Double(truncating: rawQ as NSNumber)
                sample.captureQuality = q
                diag.quality = q
            }
            if let luma = Self.faceLuma(pixelBuffer, rect: rect) {
                sample.faceLuma = luma.all
                // Image-left half of the face is the subject's RIGHT side (unmirrored image).
                sample.faceLumaSubjectRight = luma.imageLeft
                sample.faceLumaSubjectLeft = luma.imageRight
                diag.luma = luma.all
            }
        }
        let eval = guide.evaluate(sample, step: step, autoCaptureEnabled: autoCapture)
        DispatchQueue.main.async {
            self.sample = sample
            self.evaluation = eval
            self.diagnostics = diag
        }
    }

    /// Centroid of a Vision landmark region in image pixels (y down).
    private static func imagePoint(_ region: VNFaceLandmarkRegion2D?, in bb: CGRect, width: Double, height: Double) -> (x: Double, y: Double)? {
        guard let region, region.pointCount > 0 else { return nil }
        let pts = region.normalizedPoints
        var sx = 0.0, sy = 0.0
        for p in pts { sx += Double(p.x); sy += Double(p.y) }
        let nx = sx / Double(pts.count), ny = sy / Double(pts.count)
        let ix = Double(bb.minX) + nx * Double(bb.width)
        let iyUp = Double(bb.minY) + ny * Double(bb.height)
        return (x: ix * width, y: (1 - iyUp) * height)
    }

    /// Mean luma (0…1) of the face box and of its image-left / image-right halves (BGRA buffers).
    private static func faceLuma(_ pb: CVPixelBuffer, rect: CaptureRect) -> (all: Double, imageLeft: Double, imageRight: Double)? {
        CVPixelBufferLockBaseAddress(pb, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
        guard CVPixelBufferGetPixelFormatType(pb) == kCVPixelFormatType_32BGRA,
              let base = CVPixelBufferGetBaseAddress(pb) else { return nil }
        let w = CVPixelBufferGetWidth(pb), h = CVPixelBufferGetHeight(pb), bpr = CVPixelBufferGetBytesPerRow(pb)
        let ptr = base.assumingMemoryBound(to: UInt8.self)
        let steps = 24
        var sumL = 0.0, nL = 0, sumR = 0.0, nR = 0
        for j in 0..<steps {
            for i in 0..<steps {
                let nx = rect.x + (Double(i) + 0.5) / Double(steps) * rect.width
                let ny = rect.y + (Double(j) + 0.5) / Double(steps) * rect.height
                let px = Int(nx * Double(w)), py = Int(ny * Double(h))
                guard px >= 0, px < w, py >= 0, py < h else { continue }
                let o = py * bpr + px * 4
                let l = (0.114 * Double(ptr[o]) + 0.587 * Double(ptr[o + 1]) + 0.299 * Double(ptr[o + 2])) / 255
                if i < steps / 2 { sumL += l; nL += 1 } else { sumR += l; nR += 1 }
            }
        }
        guard nL > 0, nR > 0 else { return nil }
        let left = sumL / Double(nL), right = sumR / Double(nR)
        return (all: (sumL + sumR) / Double(nL + nR), imageLeft: left, imageRight: right)
    }
}

extension CameraController: AVCaptureVideoDataOutputSampleBufferDelegate {
    func captureOutput(_ output: AVCaptureOutput, didOutput sampleBuffer: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard let pb = CMSampleBufferGetImageBuffer(sampleBuffer) else { return }
        process(pb)
    }
}

extension CameraController: AVCapturePhotoCaptureDelegate {
    func photoOutput(_ output: AVCapturePhotoOutput, didFinishProcessingPhoto photo: AVCapturePhoto, error: Error?) {
        if let error {
            finishPhoto(.failure(error))
        } else if let data = photo.fileDataRepresentation() {
            finishPhoto(.success(data))
        } else {
            finishPhoto(.failure(CaptureError.noPhotoData))
        }
    }
}

extension CameraController: AVCaptureFileOutputRecordingDelegate {
    func fileOutput(_ output: AVCaptureFileOutput, didFinishRecordingTo outputFileURL: URL,
                    from connections: [AVCaptureConnection], error: Error?) {
        lock.lock()
        let completion = recordingCompletion
        recordingCompletion = nil
        lock.unlock()
        // AVFoundation may report an error even though a usable file was written (e.g. max duration).
        let ok = error == nil || FileManager.default.fileExists(atPath: outputFileURL.path)
        DispatchQueue.main.async {
            self.isRecording = false
            completion?(ok ? outputFileURL : nil)
        }
    }
}
