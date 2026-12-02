import XCTest
@testable import AestheticaCore
#if canImport(AVFoundation)
import AVFoundation
import CoreVideo
#endif

/// Videos copied into the library lose their location metadata (lossless passthrough export). The real
/// round trip runs where AVFoundation exists (macOS CI); on Linux only the platform-independent parts run.
final class VideoLocationTests: XCTestCase {
    func testLocationKeyDetection() {
        XCTAssertTrue(VideoLocationStripper.isLocationKey("mdta/com.apple.quicktime.location.ISO6709"))
        XCTAssertTrue(VideoLocationStripper.isLocationKey("udta/%A9xyz"))
        XCTAssertTrue(VideoLocationStripper.isLocationKey("common/location"))
        XCTAssertFalse(VideoLocationStripper.isLocationKey("mdta/com.apple.quicktime.make"))
        XCTAssertFalse(VideoLocationStripper.isLocationKey("mdta/com.apple.quicktime.camera.focal_length.35mm_equivalent"))
    }

    func testStripsLocationLosslessly() throws {
        #if canImport(AVFoundation)
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let src = dir.appendingPathComponent("clip.mov")
        try Self.writeTestMovie(to: src)
        XCTAssertEqual(VideoLocationStripper.hasLocationMetadata(src), true, "test movie must carry a location")

        let dst = dir.appendingPathComponent("library-copy.mov")
        XCTAssertEqual(VideoLocationStripper.copyRemovingLocation(from: src, to: dst), .stripped)
        XCTAssertEqual(VideoLocationStripper.hasLocationMetadata(dst), false)
        let a = AVURLAsset(url: src), b = AVURLAsset(url: dst)
        let va = try XCTUnwrap(a.tracks(withMediaType: .video).first)
        let vb = try XCTUnwrap(b.tracks(withMediaType: .video).first)
        XCTAssertEqual(CMTimeGetSeconds(b.duration), CMTimeGetSeconds(a.duration), accuracy: 0.05)
        XCTAssertEqual(vb.totalSampleDataLength, va.totalSampleDataLength, "passthrough must not re-encode the frames")

        // Unsupported container → failure (the app then falls back to a plain copy + warning).
        let odd = dir.appendingPathComponent("clip.avi")
        try FileManager.default.copyItem(at: src, to: odd)
        guard case .failed = VideoLocationStripper.copyRemovingLocation(from: odd, to: dir.appendingPathComponent("x.avi")) else {
            return XCTFail("expected failure for an unsupported container")
        }
        #else
        let r = VideoLocationStripper.copyRemovingLocation(from: URL(fileURLWithPath: "/nonexistent.mov"),
                                                           to: URL(fileURLWithPath: "/nonexistent-copy.mov"))
        guard case .unsupported = r else { return XCTFail("expected unsupported without AVFoundation, got \(r)") }
        XCTAssertNil(VideoLocationStripper.hasLocationMetadata(URL(fileURLWithPath: "/nonexistent.mov")))
        #endif
    }

    #if canImport(AVFoundation)
    /// 10 frames of 64×64 Photo-JPEG with a QuickTime ISO 6709 location and a camera make. JPEG is encoded in
    /// software everywhere, so the test does not depend on a hardware H.264 encoder (absent on virtualised CI Macs).
    static func writeTestMovie(to url: URL) throws {
        let writer = try AVAssetWriter(outputURL: url, fileType: .mov)
        let input = AVAssetWriterInput(mediaType: .video, outputSettings: [
            AVVideoCodecKey: AVVideoCodecType.jpeg, AVVideoWidthKey: 64, AVVideoHeightKey: 64,
        ])
        input.expectsMediaDataInRealTime = false
        let adaptor = AVAssetWriterInputPixelBufferAdaptor(assetWriterInput: input, sourcePixelBufferAttributes: [
            kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
            kCVPixelBufferWidthKey as String: 64, kCVPixelBufferHeightKey as String: 64,
        ])
        writer.add(input)
        let location = AVMutableMetadataItem()
        location.identifier = .quickTimeMetadataLocationISO6709
        location.value = "+48.8584+002.2945+035.000/" as NSString
        location.dataType = kCMMetadataBaseDataType_UTF8 as String
        let make = AVMutableMetadataItem()
        make.identifier = .quickTimeMetadataMake
        make.value = "TestCam" as NSString
        make.dataType = kCMMetadataBaseDataType_UTF8 as String
        writer.metadata = [location, make]
        guard writer.startWriting() else { throw writer.error ?? NSError(domain: "test", code: 1) }
        writer.startSession(atSourceTime: .zero)
        for i in 0..<10 {
            while !input.isReadyForMoreMediaData { Thread.sleep(forTimeInterval: 0.01) }
            var buffer: CVPixelBuffer?
            guard let pool = adaptor.pixelBufferPool,
                  CVPixelBufferPoolCreatePixelBuffer(nil, pool, &buffer) == kCVReturnSuccess, let pb = buffer else {
                throw NSError(domain: "test", code: 2)
            }
            CVPixelBufferLockBaseAddress(pb, [])
            if let base = CVPixelBufferGetBaseAddress(pb) {
                memset(base, Int32(40 + i * 15), CVPixelBufferGetBytesPerRow(pb) * CVPixelBufferGetHeight(pb))
            }
            CVPixelBufferUnlockBaseAddress(pb, [])
            adaptor.append(pb, withPresentationTime: CMTime(value: CMTimeValue(i), timescale: 10))
        }
        input.markAsFinished()
        let done = DispatchSemaphore(value: 0)
        writer.finishWriting { done.signal() }
        done.wait()
        guard writer.status == .completed else { throw writer.error ?? NSError(domain: "test", code: 3) }
    }
    #endif
}
