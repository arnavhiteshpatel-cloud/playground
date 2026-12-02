import Foundation

/// Triangle mesh loaded from the engine's reconstruction output. Platform-neutral (SceneKit
/// geometry is built from this in the app).
public struct MeshData: Equatable, Sendable {
    /// Flattened xyz positions.
    public var positions: [Float]
    /// Flattened triangle indices.
    public var triangles: [UInt32]
    /// Per-vertex flag: true = observed in the photos, false = inferred from the statistical prior.
    /// `nil` when the engine did not provide a mask.
    public var observed: [Bool]?
    /// Per-vertex evidence class from the engine: 0 inferred (prior only), 1 observed in 2-D (depth from
    /// the prior), 2 observed in 3-D (triangulated from ≥ 2 views). `nil` when not provided.
    public var flags: [Int]?

    public init(positions: [Float], triangles: [UInt32], observed: [Bool]?, flags: [Int]? = nil) {
        self.positions = positions; self.triangles = triangles; self.observed = observed; self.flags = flags
    }

    /// Vertex count per flag (0/1/2).
    public var flagCounts: [Int: Int] {
        var out: [Int: Int] = [:]
        for f in flags ?? [] { out[f, default: 0] += 1 }
        return out
    }

    public var vertexCount: Int { positions.count / 3 }
    public var triangleCount: Int { triangles.count / 3 }

    public var observedFraction: Double? {
        guard let o = observed, !o.isEmpty else { return nil }
        return Double(o.filter { $0 }.count) / Double(o.count)
    }

    /// Axis-aligned bounds (min, max) for camera framing.
    public var bounds: (min: (Float, Float, Float), max: (Float, Float, Float))? {
        guard vertexCount > 0 else { return nil }
        var lo = (Float.infinity, Float.infinity, Float.infinity)
        var hi = (-Float.infinity, -Float.infinity, -Float.infinity)
        for i in 0..<vertexCount {
            let x = positions[3 * i], y = positions[3 * i + 1], z = positions[3 * i + 2]
            lo = (min(lo.0, x), min(lo.1, y), min(lo.2, z))
            hi = (max(hi.0, x), max(hi.1, y), max(hi.2, z))
        }
        return (lo, hi)
    }

    public static func == (a: MeshData, b: MeshData) -> Bool {
        a.positions == b.positions && a.triangles == b.triangles && a.observed == b.observed && a.flags == b.flags
    }

    /// Area-weighted per-vertex normals (flattened xyz), for lighting in the 3-D viewer.
    public func vertexNormals() -> [Float] {
        var n = [Float](repeating: 0, count: positions.count)
        var i = 0
        while i + 2 < triangles.count {
            let a = Int(triangles[i]), b = Int(triangles[i + 1]), c = Int(triangles[i + 2])
            i += 3
            guard max(a, b, c) < vertexCount else { continue }
            let ax = positions[3 * a], ay = positions[3 * a + 1], az = positions[3 * a + 2]
            let e1 = (positions[3 * b] - ax, positions[3 * b + 1] - ay, positions[3 * b + 2] - az)
            let e2 = (positions[3 * c] - ax, positions[3 * c + 1] - ay, positions[3 * c + 2] - az)
            let fx = e1.1 * e2.2 - e1.2 * e2.1, fy = e1.2 * e2.0 - e1.0 * e2.2, fz = e1.0 * e2.1 - e1.1 * e2.0
            for v in [a, b, c] { n[3 * v] += fx; n[3 * v + 1] += fy; n[3 * v + 2] += fz }
        }
        for v in 0..<vertexCount {
            let x = n[3 * v], y = n[3 * v + 1], z = n[3 * v + 2]
            let len = (x * x + y * y + z * z).squareRoot()
            if len > 0 { n[3 * v] = x / len; n[3 * v + 1] = y / len; n[3 * v + 2] = z / len } else { n[3 * v + 2] = 1 }
        }
        return n
    }

    /// Drops triangles that reference missing vertices.
    public func validated() -> MeshData {
        let n = UInt32(vertexCount)
        var tris: [UInt32] = []
        tris.reserveCapacity(triangles.count)
        var i = 0
        while i + 2 < triangles.count {
            let a = triangles[i], b = triangles[i + 1], c = triangles[i + 2]
            if a < n && b < n && c < n { tris += [a, b, c] }
            i += 3
        }
        var obs = observed
        if let o = obs, o.count != vertexCount { obs = nil }
        var fl = flags
        if let f = fl, f.count != vertexCount { fl = nil }
        if obs == nil, let f = fl { obs = f.map { $0 > 0 } }
        return MeshData(positions: positions, triangles: tris, observed: obs, flags: fl)
    }
}

public enum MeshLoaderError: Error, LocalizedError, Equatable {
    case unreadable(String)
    case unsupportedFormat(String)
    case empty

    public var errorDescription: String? {
        switch self {
        case .unreadable(let p): return "Could not read the mesh file \(p)."
        case .unsupportedFormat(let f): return "Unsupported mesh format “\(f)”. Supported: .obj, ASCII .ply, .json."
        case .empty: return "The reconstruction contains no geometry."
        }
    }
}

public enum MeshLoader {
    /// Loads a mesh from `url` (.obj, ASCII .ply, .json). Faces missing from the file fall back to
    /// the MediaPipe canonical triangulation when the vertex count matches (468/478).
    public static func load(url: URL, observedMask: JSONValue?, resolve: (String) -> URL) throws -> MeshData {
        guard let data = try? Data(contentsOf: url) else { throw MeshLoaderError.unreadable(url.path) }
        var mesh: MeshData
        switch url.pathExtension.lowercased() {
        case "obj": mesh = try parseOBJ(String(decoding: data, as: UTF8.self))
        case "ply": mesh = try parsePLY(String(decoding: data, as: UTF8.self))
        case "json": mesh = try parseJSON(data)
        default: throw MeshLoaderError.unsupportedFormat(url.pathExtension)
        }
        if mesh.triangles.isEmpty, mesh.vertexCount >= 468 {
            mesh.triangles = FaceMeshTopology.triangles.map { UInt32($0) }
        }
        if mesh.observed == nil, let mask = observedMask.flatMap({ resolveMask($0, resolve: resolve) }) {
            mesh.observed = mask
        }
        mesh = mesh.validated()
        guard mesh.vertexCount > 0 else { throw MeshLoaderError.empty }
        return mesh
    }

    /// Mask may be inline (`[true,false,...]` / `[1,0,...]`), a list of observed vertex indices
    /// (`{"indices":[...], "count": n}`), or a path to a JSON file with either form.
    public static func resolveMask(_ v: JSONValue, resolve: (String) -> URL) -> [Bool]? {
        if let a = v.arrayValue {
            return a.map { $0.boolValue ?? false }
        }
        if let o = v.objectValue, let idx = o["indices"]?.arrayValue, let n = o["count"]?.intValue, n > 0 {
            var mask = [Bool](repeating: false, count: n)
            for i in idx.compactMap({ $0.intValue }) where i >= 0 && i < n { mask[i] = true }
            return mask
        }
        if let s = v.stringValue {
            let url = resolve(s)
            guard let data = try? Data(contentsOf: url), let j = try? ContractDecoder.decode(JSONValue.self, from: data) else { return nil }
            if case .string = j { return nil }   // avoid recursion through another path
            return resolveMask(j["observed_vertex_mask"] ?? j["mask"] ?? j, resolve: resolve)
        }
        return nil
    }

    public static func parseOBJ(_ text: String) throws -> MeshData {
        var positions: [Float] = []
        var tris: [UInt32] = []
        for rawLine in text.split(whereSeparator: { $0 == "\n" || $0 == "\r" }) {
            let parts = rawLine.split(separator: " ", omittingEmptySubsequences: true)
            guard let head = parts.first else { continue }
            if head == "v", parts.count >= 4 {
                for k in 1...3 { positions.append(Float(parts[k]) ?? 0) }
            } else if head == "f", parts.count >= 4 {
                // Vertex refs may be "i", "i/t", "i/t/n" or "i//n"; 1-based, negatives are relative.
                let count = positions.count / 3
                let idx: [UInt32] = parts.dropFirst().compactMap { token in
                    guard let first = token.split(separator: "/", omittingEmptySubsequences: false).first,
                          let i = Int(first) else { return nil }
                    let resolved = i > 0 ? i - 1 : count + i
                    return resolved >= 0 ? UInt32(resolved) : nil
                }
                guard idx.count >= 3 else { continue }
                for k in 1..<(idx.count - 1) { tris += [idx[0], idx[k], idx[k + 1]] }   // fan triangulation
            }
        }
        return MeshData(positions: positions, triangles: tris, observed: nil)
    }

    public static func parsePLY(_ text: String) throws -> MeshData {
        let lines = text.split(whereSeparator: { $0 == "\n" || $0 == "\r" }).map(String.init)
        guard lines.first?.trimmingCharacters(in: .whitespaces) == "ply" else { throw MeshLoaderError.unsupportedFormat("ply (bad header)") }
        guard lines.contains(where: { $0.hasPrefix("format ascii") }) else { throw MeshLoaderError.unsupportedFormat("binary ply") }
        var nVertex = 0, nFace = 0
        var vertexProps: [String] = []
        var inVertex = false
        var headerEnd = 0
        for (i, l) in lines.enumerated() {
            let p = l.split(separator: " ").map(String.init)
            if p.first == "element", p.count >= 3 {
                inVertex = p[1] == "vertex"
                if p[1] == "vertex" { nVertex = Int(p[2]) ?? 0 }
                if p[1] == "face" { nFace = Int(p[2]) ?? 0 }
            } else if p.first == "property", inVertex, let name = p.last {
                vertexProps.append(name)
            } else if l.trimmingCharacters(in: .whitespaces) == "end_header" {
                headerEnd = i + 1; break
            }
        }
        let xi = vertexProps.firstIndex(of: "x") ?? 0, yi = vertexProps.firstIndex(of: "y") ?? 1, zi = vertexProps.firstIndex(of: "z") ?? 2
        let oi = vertexProps.firstIndex(of: "observed")
        var positions: [Float] = []
        var observed: [Bool] = []
        var tris: [UInt32] = []
        var row = headerEnd
        for _ in 0..<nVertex where row < lines.count {
            let v = lines[row].split(separator: " ").compactMap { Float($0) }
            row += 1
            guard v.count > max(xi, yi, zi) else { positions += [0, 0, 0]; continue }
            positions += [v[xi], v[yi], v[zi]]
            if let oi, v.count > oi { observed.append(v[oi] != 0) }
        }
        for _ in 0..<nFace where row < lines.count {
            let f = lines[row].split(separator: " ").compactMap { UInt32($0) }
            row += 1
            guard let n = f.first, Int(n) + 1 <= f.count, n >= 3 else { continue }
            let idx = Array(f[1...Int(n)])
            for k in 1..<(idx.count - 1) { tris += [idx[0], idx[k], idx[k + 1]] }
        }
        return MeshData(positions: positions, triangles: tris,
                        observed: observed.count == positions.count / 3 && !observed.isEmpty ? observed : nil)
    }

    /// `{"vertices": [[x,y,z],...], "faces": [[i,j,k],...], "observed": [bool,...]}` (keys tolerant).
    public static func parseJSON(_ data: Data) throws -> MeshData {
        let v = try ContractDecoder.decode(JSONValue.self, from: data)
        let verts = (v["vertices"] ?? v["positions"] ?? v["v"])?.arrayValue ?? []
        var positions: [Float] = []
        positions.reserveCapacity(verts.count * 3)
        for p in verts {
            let a = (p.arrayValue ?? []).compactMap { $0.doubleValue }
            positions += a.count >= 3 ? [Float(a[0]), Float(a[1]), Float(a[2])] : [0, 0, 0]
        }
        var tris: [UInt32] = []
        for f in (v["faces"] ?? v["triangles"] ?? v["f"])?.arrayValue ?? [] {
            let idx = (f.arrayValue ?? []).compactMap { $0.intValue }.filter { $0 >= 0 }.map { UInt32($0) }
            guard idx.count >= 3 else { continue }
            for k in 1..<(idx.count - 1) { tris += [idx[0], idx[k], idx[k + 1]] }
        }
        let obs = (v["observed"] ?? v["observed_vertex_mask"])?.arrayValue?.map { $0.boolValue ?? false }
        var flags = v["vertex_flags"]?.arrayValue?.map { $0.intValue ?? 0 }
        if flags == nil, let o = obs, let depth = v["depth_observed_mask"]?.arrayValue?.map({ $0.boolValue ?? false }), depth.count == o.count {
            flags = zip(o, depth).map { $0 ? ($1 ? 2 : 1) : 0 }
        }
        return MeshData(positions: positions, triangles: tris, observed: obs, flags: flags)
    }
}
