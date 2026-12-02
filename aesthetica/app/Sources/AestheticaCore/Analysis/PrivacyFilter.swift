import Foundation

/// App-side privacy filtering for JSON exports (used when the engine's `export` method is not
/// available, and to double-check what leaves the app).
///
/// Mirrors the engine's four export switches (report/privacy.py):
/// * `includeEXIF == false` removes `inputs[].exif` (camera make/model, timestamps, GPS if any).
/// * `includePhotos == false` removes paths that point to photos or derived images (`source_path`,
///   `artifacts`, reconstruction mesh).
/// * `includeLandmarks == false` removes landmark coordinates (`landmarks`, `landmark_sd`, `visibility`,
///   profile silhouettes and points, the exact measurement `geometry` drawn from them, and the manual
///   landmark overrides) — together a biometric face template.
/// The engine's own JSON export (wrapped under `analysis`) is passed through the same filter, because the
/// engine keeps `measurements[].geometry` when landmarks are excluded.
/// * `includeSourceNames == false` replaces original file names by input ids.
/// Measurements, uncertainty and the assessment are always kept.
public enum PrivacyFilter {
    public static func filteredResultJSON(_ raw: Data, privacy: ExportPrivacy) throws -> Data {
        let root = try ContractDecoder.decode(JSONValue.self, from: raw)
        guard var obj = root.objectValue else { return raw }
        if let analysis = obj["analysis"]?.objectValue, obj["export_schema"] != nil {
            // The engine's JSON export wraps the result: {"export_schema", "privacy", "analysis": {...}, ...}.
            // File names were already replaced by the engine's neutral names; everything else is re-applied.
            var p = privacy
            p.includeSourceNames = true
            obj["analysis"] = .object(filterResult(analysis, privacy: p))
        } else {
            obj = filterResult(obj, privacy: privacy)
            obj["export_privacy"] = privacy.json
        }
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try enc.encode(JSONValue.object(obj))
    }

    /// Exact measurement geometry is drawn from landmark coordinates (image pixels), so it is part of the
    /// landmark template: removed with the landmarks (also the pre-correction copy and the manual overrides).
    static func strippingGeometry(_ measurements: [JSONValue]) -> [JSONValue] {
        measurements.map { m in
            guard var o = m.objectValue else { return m }
            o["geometry"] = nil
            if var orig = o["original"]?.objectValue { orig["geometry"] = nil; o["original"] = .object(orig) }
            return .object(o)
        }
    }

    static func filterResult(_ input: [String: JSONValue], privacy: ExportPrivacy) -> [String: JSONValue] {
        var obj = input
        if !privacy.includeLandmarks {
            if let ms = obj["measurements"]?.arrayValue { obj["measurements"] = .array(strippingGeometry(ms)) }
            if var mo = obj["manual_overrides"]?.objectValue {
                mo["overrides"] = nil
                obj["manual_overrides"] = .object(mo)
            }
        }
        if var inputs = obj["inputs"]?.arrayValue {
            for i in inputs.indices {
                guard var input = inputs[i].objectValue else { continue }
                if !privacy.includeEXIF { input["exif"] = nil }
                if !privacy.includePhotos {
                    for k in ["source_path", "path", "frame_path"] { input[k] = nil }
                }
                if !privacy.includeLandmarks {
                    for k in ["landmarks", "landmark_sd", "visibility", "landmark_samples", "bbox"] { input[k] = nil }
                    if var profile = input["profile"]?.objectValue {
                        profile["silhouette_px"] = nil
                        profile["landmarks"] = nil
                        if let ms = profile["measurements"]?.arrayValue { profile["measurements"] = .array(strippingGeometry(ms)) }
                        input["profile"] = .object(profile)
                    }
                }
                if !privacy.includeSourceNames, input["source_name"] != nil {
                    input["source_name"] = input["input_id"] ?? .string("input")
                }
                inputs[i] = .object(input)
            }
            obj["inputs"] = .array(inputs)
        }
        if !privacy.includePhotos {
            obj["artifacts"] = ["annotated": [], "normalized": []]
            if var rec = obj["reconstruction"]?.objectValue {
                rec["mesh_path"] = nil
                rec["observed_vertex_mask"] = nil
                obj["reconstruction"] = .object(rec)
            }
        }
        if !privacy.includeSourceNames {
            if var videos = obj["videos"]?.arrayValue {
                for i in videos.indices {
                    guard var v = videos[i].objectValue else { continue }
                    v["source_name"] = v["video_id"] ?? .string("video")
                    videos[i] = .object(v)
                }
                obj["videos"] = .array(videos)
            }
            if var fusion = obj["fusion"]?.objectValue, var finputs = fusion["inputs"]?.arrayValue {
                for i in finputs.indices {
                    guard var fi = finputs[i].objectValue else { continue }
                    fi["label"] = fi["input_id"] ?? .string("input")
                    finputs[i] = .object(fi)
                }
                fusion["inputs"] = .array(finputs)
                obj["fusion"] = .object(fusion)
            }
        }
        return obj
    }
}
