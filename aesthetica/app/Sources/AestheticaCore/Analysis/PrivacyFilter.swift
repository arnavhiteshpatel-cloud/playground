import Foundation

/// App-side privacy filtering for JSON exports (used when the engine's `export` method is not
/// available, and to double-check what leaves the app).
///
/// Mirrors the engine's four export switches (report/privacy.py):
/// * `includeEXIF == false` removes `inputs[].exif` (camera make/model, timestamps, GPS if any).
/// * `includePhotos == false` removes paths that point to photos or derived images (`source_path`,
///   `artifacts`, reconstruction mesh).
/// * `includeLandmarks == false` removes landmark coordinates (`landmarks`, `landmark_sd`, `visibility`,
///   profile silhouettes and points) — together a biometric face template.
/// * `includeSourceNames == false` replaces original file names by input ids.
/// Measurements, uncertainty and the assessment are always kept.
public enum PrivacyFilter {
    public static func filteredResultJSON(_ raw: Data, privacy: ExportPrivacy) throws -> Data {
        var root = try ContractDecoder.decode(JSONValue.self, from: raw)
        guard var obj = root.objectValue else { return raw }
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
        obj["export_privacy"] = privacy.json
        root = .object(obj)
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        return try enc.encode(root)
    }
}
