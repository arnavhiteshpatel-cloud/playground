import Foundation
#if canImport(AVFoundation)
import AVFoundation
#endif

/// Removes location metadata from videos copied into the library, without re-encoding: an
/// `AVAssetExportSession` with the passthrough preset copies the media samples unchanged while the metadata is
/// rewritten through `AVMetadataItemFilter.forSharing()` (drops location and other user-identifying items) and
/// an explicit location filter. The result is verified; on any failure the caller falls back to a plain copy and
/// tells the user. Without AVFoundation (Linux builds of the Core) stripping is reported as unsupported.
public enum VideoLocationStripper {
    public enum Outcome: Equatable, Sendable {
        /// Copied without location metadata (verified).
        case stripped
        /// This platform cannot strip video metadata.
        case unsupported(String)
        /// Stripping failed; nothing usable was written to the destination.
        case failed(String)
    }

    /// True for metadata identifiers/keys that carry a location (QuickTime `©xyz`, `com.apple.quicktime.location.*`,
    /// common `location`, ID3/3GP location…).
    public static func isLocationKey(_ key: String) -> Bool {
        let k = key.lowercased()
        return k.contains("location") || k.contains("xyz") || k.contains("iso6709") || k.contains("gps") || k.contains("loci")
    }

    #if canImport(AVFoundation)
    /// Classified by content, never by object identity: AVAsset may hand out fresh `AVMetadataItem` instances on
    /// every read of `metadata`, so identity-based bookkeeping silently keeps everything.
    static func isLocationItem(_ item: AVMetadataItem) -> Bool {
        if item.commonKey == .commonKeyLocation { return true }
        if let id = item.identifier?.rawValue, isLocationKey(id) { return true }
        if let key = item.key as? String, isLocationKey(key) { return true }
        return false
    }

    static func locationItems(in items: [AVMetadataItem]) -> [AVMetadataItem] {
        items.filter(isLocationItem)
    }

    /// Asset- and track-level metadata of `asset`.
    static func allMetadata(_ asset: AVAsset) -> [AVMetadataItem] {
        var items = asset.metadata
        for track in asset.tracks { items += track.metadata }
        return items
    }

    static func fileType(forExtension ext: String) -> AVFileType? {
        switch ext.lowercased() {
        case "mov": return .mov
        case "mp4": return .mp4
        case "m4v": return .m4v
        default: return nil
        }
    }
    #endif

    /// Whether the video at `url` carries location metadata (asset or track level); nil when it cannot be read.
    public static func hasLocationMetadata(_ url: URL) -> Bool? {
        #if canImport(AVFoundation)
        let asset = AVURLAsset(url: url)
        let items = allMetadata(asset)
        if items.isEmpty && asset.tracks.isEmpty { return nil }
        return !locationItems(in: items).isEmpty
        #else
        return nil
        #endif
    }

    /// Copies `source` to `destination` (which must not exist) without location metadata, losslessly.
    public static func copyRemovingLocation(from source: URL, to destination: URL, timeout: TimeInterval = 900) -> Outcome {
        #if canImport(AVFoundation)
        let asset = AVURLAsset(url: source)
        guard let type = fileType(forExtension: source.pathExtension) else {
            return .failed("unsupported container .\(source.pathExtension)")
        }
        guard let session = AVAssetExportSession(asset: asset, presetName: AVAssetExportPresetPassthrough) else {
            return .failed("no passthrough export for this file")
        }
        guard session.supportedFileTypes.contains(type) else { return .failed("passthrough cannot write \(type.rawValue)") }
        session.outputURL = destination
        session.outputFileType = type
        session.shouldOptimizeForNetworkUse = false
        // Items set through `metadata` bypass `metadataItemFilter` (AVFoundation applies the filter only to items
        // transferred from the source), so location items are removed here explicitly; the sharing filter then
        // covers what passthrough carries over on its own (track-level items).
        session.metadata = asset.metadata.filter { !isLocationItem($0) }
        session.metadataItemFilter = AVMetadataItemFilter.forSharing()
        let done = DispatchSemaphore(value: 0)
        session.exportAsynchronously { done.signal() }
        if done.wait(timeout: .now() + timeout) == .timedOut {
            session.cancelExport()
            try? FileManager.default.removeItem(at: destination)
            return .failed("timed out")
        }
        guard session.status == .completed else {
            try? FileManager.default.removeItem(at: destination)
            return .failed(session.error?.localizedDescription ?? "export did not complete")
        }
        // Verify: media present, no location left.
        let out = AVURLAsset(url: destination)
        let left = locationItems(in: allMetadata(out))
        guard !out.tracks.isEmpty, left.isEmpty else {
            let ids = left.map { $0.identifier?.rawValue ?? ($0.key as? String) ?? "?" }
            try? FileManager.default.removeItem(at: destination)
            return .failed("location metadata could not be verified as removed "
                           + "(tracks: \(out.tracks.count), location items left: \(ids))")
        }
        return .stripped
        #else
        return .unsupported("AVFoundation is not available on this platform")
        #endif
    }
}
