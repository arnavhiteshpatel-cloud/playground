import Foundation

/// App-side privacy filtering for JSON exports (used when the engine's `export` method is not
/// available, and to double-check what leaves the app).
///
/// * `includeEXIF == false` removes `inputs[].exif` (camera make/model, timestamps, GPS if any).
/// * `includePhotos == false` removes every file path that could point to a photo or derived image
///   (`source_path`, `artifacts`, reconstruction mesh) AND the landmark coordinates
///   (`landmarks`, `landmark_sd`, `visibility`), which together form a biometric face template.
///   Measurements, uncertainty and the assessment are kept.
public enum PrivacyFilter {
    public static func filteredResultJSON(_ raw: Data, privacy: ExportPrivacy) throws -> Data {
        var root = try ContractDecoder.decode(JSONValue.self, from: raw)
        guard var obj = root.objectValue else { return raw }
        if var inputs = obj["inputs"]?.arrayValue {
            for i in inputs.indices {
                guard var input = inputs[i].objectValue else { continue }
                if !privacy.includeEXIF { input["exif"] = nil }
                if !privacy.includePhotos {
                    for k in ["source_path", "path", "frame_path", "landmarks", "landmark_sd", "visibility"] { input[k] = nil }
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
        obj["export_privacy"] = ["include_photos": .bool(privacy.includePhotos), "include_exif": .bool(privacy.includeEXIF)]
        root = .object(obj)
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try enc.encode(root)
    }
}
