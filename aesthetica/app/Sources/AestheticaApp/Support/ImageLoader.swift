import AestheticaCore
import Foundation
import AppKit
import ImageIO
import UniformTypeIdentifiers

/// An image decoded with its EXIF orientation applied (engine coordinates are in oriented pixels).
struct OrientedImage: @unchecked Sendable {
    let cgImage: CGImage
    /// Size of the full-resolution image after orientation, in pixels.
    let originalPixelSize: CGSize
    /// Decoded pixels per original pixel (< 1 when downsampled for display).
    var decodeScale: CGFloat {
        originalPixelSize.width > 0 ? CGFloat(cgImage.width) / originalPixelSize.width : 1
    }
    var nsImage: NSImage { NSImage(cgImage: cgImage, size: NSSize(width: cgImage.width, height: cgImage.height)) }
}

/// Wraps a non-Sendable value (AppKit/CoreGraphics object) that is handed over between tasks
/// without concurrent mutation.
struct UncheckedSendable<T>: @unchecked Sendable {
    let value: T
    init(_ value: T) { self.value = value }
}

enum ImageLoader {
    private static let cache = NSCache<NSString, CGImageBox>()

    final class CGImageBox {
        let image: OrientedImage
        init(_ image: OrientedImage) { self.image = image }
    }

    /// Loads `url` with orientation applied, downsampled so the long side is at most `maxPixel`.
    static func load(_ url: URL, maxPixel: Int = 4096) -> OrientedImage? {
        let key = "\(url.path)#\(maxPixel)" as NSString
        if let hit = cache.object(forKey: key) { return hit.image }
        guard let src = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }
        let props = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString: Any] ?? [:]
        let w = (props[kCGImagePropertyPixelWidth] as? NSNumber)?.doubleValue ?? 0
        let h = (props[kCGImagePropertyPixelHeight] as? NSNumber)?.doubleValue ?? 0
        let orientation = (props[kCGImagePropertyOrientation] as? NSNumber)?.intValue ?? 1
        let swapped = (5...8).contains(orientation)
        let original = CGSize(width: swapped ? h : w, height: swapped ? w : h)
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceThumbnailMaxPixelSize: max(1, min(maxPixel, Int(max(w, h)))),
        ]
        guard let cg = CGImageSourceCreateThumbnailAtIndex(src, 0, options as CFDictionary) else { return nil }
        let size = original.width > 0 ? original : CGSize(width: cg.width, height: cg.height)
        let img = OrientedImage(cgImage: cg, originalPixelSize: size)
        cache.setObject(CGImageBox(img), forKey: key)
        return img
    }

    /// Writes a small JPEG thumbnail. Returns false on failure.
    @discardableResult
    static func writeThumbnail(from source: URL, to destination: URL, maxPixel: Int = 320) -> Bool {
        guard let img = load(source, maxPixel: maxPixel),
              let dest = CGImageDestinationCreateWithURL(destination as CFURL, UTType.jpeg.identifier as CFString, 1, nil) else {
            return false
        }
        let props: [CFString: Any] = [kCGImageDestinationLossyCompressionQuality: 0.8]
        CGImageDestinationAddImage(dest, img.cgImage, props as CFDictionary)
        return CGImageDestinationFinalize(dest)
    }

    /// Encodes a CGImage as JPEG data (used by the capture assistant's frame-grab fallback).
    static func jpegData(_ image: CGImage, quality: Double = 0.92) -> Data? {
        let data = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(data as CFMutableData, UTType.jpeg.identifier as CFString, 1, nil) else { return nil }
        let props: [CFString: Any] = [kCGImageDestinationLossyCompressionQuality: quality]
        CGImageDestinationAddImage(dest, image, props as CFDictionary)
        guard CGImageDestinationFinalize(dest) else { return nil }
        return data as Data
    }
}

/// Copies photos into the library, removing GPS/location metadata LOSSLESSLY (no re-encoding) while
/// keeping camera and focal-length EXIF, which the engine needs for perspective correction.
enum LibraryImport {
    static let copyStrippingLocation: LibraryStore.FileCopier = { source, destination in
        if MediaTypes.isVideo(source) {
            // Passthrough export (no re-encoding) without location metadata; verified, else plain copy + warning.
            if case .stripped = VideoLocationStripper.copyRemovingLocation(from: source, to: destination) { return nil }
            try? FileManager.default.removeItem(at: destination)
            try FileManager.default.copyItem(at: source, to: destination)
            if VideoLocationStripper.hasLocationMetadata(source) == false { return nil }
            return "Location data could not be removed from the video \(source.lastPathComponent); the library copy may keep it. It stays on this Mac."
        }
        guard MediaTypes.isImage(source) else {
            try FileManager.default.copyItem(at: source, to: destination)
            return nil
        }
        if stripLocation(from: source, to: destination) { return nil }
        // Lossless path unavailable for this format: plain copy, and say so.
        try? FileManager.default.removeItem(at: destination)
        try FileManager.default.copyItem(at: source, to: destination)
        return "Location data could not be removed from \(source.lastPathComponent) without re-encoding; the library copy keeps it. It stays on this Mac."
    }

    private static func stripLocation(from source: URL, to destination: URL) -> Bool {
        guard let src = CGImageSourceCreateWithURL(source as CFURL, nil),
              let type = CGImageSourceGetType(src),
              let dest = CGImageDestinationCreateWithURL(destination as CFURL, type, 1, nil) else { return false }
        let options: [CFString: Any] = [kCGImageMetadataShouldExcludeGPS: true]
        // Copies the encoded image data unchanged; only the metadata is rewritten. Finalizes on success.
        return CGImageDestinationCopyImageSource(dest, src, options as CFDictionary, nil)
    }
}
