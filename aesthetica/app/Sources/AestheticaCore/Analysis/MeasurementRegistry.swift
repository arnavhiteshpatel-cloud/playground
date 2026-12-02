import Foundation

/// Read-only view of the engine's measurement methodology registry (`registry/measurements.yaml` +
/// `registry/landmark_map.yaml`), loaded from the JSON copies that `scripts/install_engine.sh`
/// exports to `<registry>/json/`. Used to (a) show definitions, formulas and sources for a
/// measurement and (b) derive APPROXIMATE drawable geometry when the engine's result does not
/// carry a `geometry` field. The engine's own values are never recomputed here.
public struct MeasurementRegistry: Sendable {
    public struct Entry: Sendable, Equatable {
        public var id: String
        public var name: String?
        public var definition: String?
        public var formula: String?
        public var sources: [String]
        public var tags: [String]
        public var views: [String]
        public var anatomicalLandmarks: [String]
        public var compute: String?
        public var params: JSONValue?
        public var notes: String?
    }

    public let entries: [String: Entry]
    let constructions: [String: JSONValue]
    let landmarkNames: [String: String]
    let mirror: [Int: Int]

    public init(measurements: JSONValue, landmarkMap: JSONValue?) {
        var out: [String: Entry] = [:]
        let list = measurements["measurements"]?.arrayValue ?? measurements.arrayValue ?? []
        for m in list {
            guard let id = m["id"]?.stringValue else { continue }
            func strings(_ v: JSONValue?) -> [String] {
                guard let v else { return [] }
                if let a = v.arrayValue {
                    return a.compactMap { e in
                        if let s = e.stringValue { return s }
                        if let o = e.objectValue {
                            return (o["citation"] ?? o["title"] ?? o["id"] ?? o["ref"])?.stringValue ?? e.displayString
                        }
                        return nil
                    }
                }
                return v.stringValue.map { [$0] } ?? []
            }
            out[id] = Entry(id: id, name: m["name"]?.stringValue, definition: m["definition"]?.stringValue,
                            formula: m["formula"]?.stringValue,
                            sources: strings(m["academic_sources"] ?? m["sources"]) + strings(m["community_sources"]),
                            tags: strings(m["tags"]), views: strings(m["view"]),
                            anatomicalLandmarks: strings(m["anatomical_landmarks"]),
                            compute: m["compute"]?.stringValue, params: m["compute_params"],
                            notes: m["notes"]?.stringValue)
        }
        entries = out
        var cons: [String: JSONValue] = [:]
        var names: [String: String] = [:]
        if let lms = landmarkMap?["landmarks"]?.objectValue {
            for (k, v) in lms {
                if let c = v["mediapipe_construction"] ?? v["construction"] { cons[k] = c }
                if let n = v["name"]?.stringValue { names[k] = n }
            }
        }
        constructions = cons
        landmarkNames = names
        mirror = MeasurementRegistry.faceOvalMirrorPairs()
    }

    /// Loads `<dir>/json/measurements.json` and `<dir>/json/landmark_map.json` (or the same names in `dir`).
    public static func load(registryDirectory dir: URL) -> MeasurementRegistry? {
        func read(_ name: String) -> JSONValue? {
            for url in [dir.appendingPathComponent("json/\(name).json"), dir.appendingPathComponent("\(name).json")] {
                if let d = try? Data(contentsOf: url), let v = try? ContractDecoder.decode(JSONValue.self, from: d) { return v }
            }
            return nil
        }
        guard let m = read("measurements") else { return nil }
        return MeasurementRegistry(measurements: m, landmarkMap: read("landmark_map"))
    }

    public func entry(_ id: String) -> Entry? { entries[id] }
    public func landmarkName(_ id: String) -> String? { landmarkNames[id] }

    // MARK: Point resolution

    /// A resolved anatomical point: a real MediaPipe landmark index, or a constructed position.
    public enum PointRef: Equatable, Sendable {
        case index(Int)
        case constructed(LandmarkPoint)
    }

    /// Resolves an anatomical landmark id (e.g. "n", "zy_r") against the current landmarks.
    public func resolve(_ id: String, in lm: [LandmarkPoint]) -> PointRef? {
        guard let c = constructions[id] else { return nil }
        func valid(_ i: Int) -> Bool { i >= 0 && i < lm.count }
        func ints(_ v: JSONValue?) -> [Int] { (v?.arrayValue ?? []).compactMap { $0.intValue }.filter(valid) }
        func mean(_ idx: [Int]) -> LandmarkPoint? {
            guard !idx.isEmpty else { return nil }
            var x = 0.0, y = 0.0, z = 0.0
            for i in idx { x += lm[i].x; y += lm[i].y; z += lm[i].z }
            let n = Double(idx.count)
            return LandmarkPoint(x: x / n, y: y / n, z: z / n)
        }
        switch c["type"]?.stringValue ?? "" {
        case "index":
            guard let i = c["index"]?.intValue, valid(i) else { return nil }
            return .index(i)
        case "midpoint", "mean", "centroid":
            return mean(ints(c["indices"])).map(PointRef.constructed)
        case "extreme":
            let idx = ints(c["indices"])
            guard let dir = c["direction"]?.stringValue, !idx.isEmpty else { return nil }
            return extreme(idx, dir, lm).map(PointRef.index)
        case "widest_pair":
            let idx = ints(c["indices"])
            let all = Array(Set(idx + idx.compactMap { mirror[$0] }.filter(valid)))
            guard !all.isEmpty else { return nil }
            // Unmirrored image: the subject's right side is on the image left (smaller x).
            let side = c["side"]?.stringValue ?? "r"
            return extreme(all, side == "r" ? "-x" : "+x", lm).map(PointRef.index)
        case "contour_at":
            let contour = ints(c["contour"])
            guard contour.count >= 2, let atID = c["at"]?.stringValue, let at = resolve(atID, in: lm) else { return nil }
            let target = position(at, lm)
            let axisIsX = (c["axis"]?.stringValue ?? "x") == "x"
            for k in 0..<(contour.count - 1) {
                let a = lm[contour[k]], b = lm[contour[k + 1]]
                let (av, bv, tv) = axisIsX ? (a.x, b.x, target.x) : (a.y, b.y, target.y)
                if (av - tv) * (bv - tv) <= 0, av != bv {
                    let t = (tv - av) / (bv - av)
                    return .constructed(LandmarkPoint(x: a.x + t * (b.x - a.x), y: a.y + t * (b.y - a.y), z: a.z + t * (b.z - a.z)))
                }
            }
            let nearest = contour.min { abs((axisIsX ? lm[$0].x : lm[$0].y) - (axisIsX ? target.x : target.y))
                < abs((axisIsX ? lm[$1].x : lm[$1].y) - (axisIsX ? target.x : target.y)) }
            return nearest.map(PointRef.index)
        default:
            return nil   // not_available or unknown construction
        }
    }

    /// Position of an anatomical landmark id ("n", "zy_r", ...) on `lm`, if the registry can construct it.
    public func point(_ id: String, in lm: [LandmarkPoint]) -> LandmarkPoint? {
        resolve(id, in: lm).map { position($0, lm) }
    }

    public func position(_ ref: PointRef, _ lm: [LandmarkPoint]) -> LandmarkPoint {
        switch ref {
        case .index(let i): return lm[i]
        case .constructed(let p): return p
        }
    }

    private func extreme(_ idx: [Int], _ direction: String, _ lm: [LandmarkPoint]) -> Int? {
        // Image-frame approximation of the registry's aligned face frame (fine for drawing).
        func key(_ i: Int) -> Double {
            switch direction {
            case "-x": return lm[i].x
            case "+x": return -lm[i].x
            case "-y": return lm[i].y
            case "+y": return -lm[i].y
            case "-z": return lm[i].z
            case "+z": return -lm[i].z
            default: return 0
            }
        }
        return idx.min { key($0) < key($1) }
    }

    /// Mirror pairs of the face-oval contour (symmetric about the midline points 10 and 152).
    static func faceOvalMirrorPairs() -> [Int: Int] {
        var next: [Int: Int] = [:]
        for e in FaceMeshTopology.faceOval where e.count == 2 { next[e[0]] = e[1] }
        var cycle: [Int] = [10]
        while let n = next[cycle.last!], n != 10, cycle.count <= next.count { cycle.append(n) }
        var out: [Int: Int] = [:]
        let n = cycle.count
        guard n > 2 else { return out }
        for k in 1..<n where k != n - k {
            out[cycle[k]] = cycle[n - k]
        }
        return out
    }

    // MARK: Geometry

    /// Point specification from compute_params: a landmark id, or a list of ids (their mean).
    indirect enum Spec: Equatable {
        case id(String)
        case mean([String])

        init?(_ v: JSONValue) {
            if let s = v.stringValue, case .string = v { self = .id(s); return }
            if let a = v.arrayValue {
                let ids = a.compactMap { $0.stringValue }
                if ids.isEmpty { return nil }
                self = ids.count == 1 ? .id(ids[0]) : .mean(ids)
                return
            }
            return nil
        }
    }

    struct Plan: Equatable {
        var segments: [(Spec, Spec)] = []
        var angles: [(Spec, Spec, Spec)] = []
        var points: [Spec] = []
        var approximate = false
        static func == (a: Plan, b: Plan) -> Bool {
            a.segments.count == b.segments.count && a.angles.count == b.angles.count && a.points == b.points
        }
    }

    /// Which segments / angles / points to draw for a measurement, from its registry parameters.
    func plan(for e: Entry) -> Plan {
        var p = Plan()
        func walk(_ v: JSONValue) {
            guard let o = v.objectValue else { return }
            if let a = o["a"].flatMap(Spec.init), let vx = o["vertex"].flatMap(Spec.init), let b = o["b"].flatMap(Spec.init) {
                p.angles.append((a, vx, b))
            } else {
                for (k1, k2) in [("a", "b"), ("top", "bottom"), ("medial", "lateral"), ("lower", "upper"),
                                 ("a1", "b1"), ("a2", "b2"), ("start", "end"), ("from", "to")] {
                    if let s1 = o[k1].flatMap(Spec.init), let s2 = o[k2].flatMap(Spec.init) { p.segments.append((s1, s2)) }
                }
            }
            if let pts = o["pts"]?.arrayValue, pts.count == 2, let s1 = Spec(pts[0]), let s2 = Spec(pts[1]) {
                p.segments.append((s1, s2))
            }
            for k in ["point", "point_r", "point_l"] {
                if let s = o[k].flatMap(Spec.init) { p.points.append(s) }
            }
            for (k, child) in o where child.objectValue != nil && k != "reference_norms" { walk(child) }
        }
        if let params = e.params { walk(params) }
        if p.segments.isEmpty && p.angles.isEmpty {
            // Fallback: consecutive pairs of the listed anatomical landmarks.
            let ids = e.anatomicalLandmarks.filter { constructions[$0] != nil }
            if ids.count >= 2 && ids.count % 2 == 0 {
                for k in stride(from: 0, to: ids.count, by: 2) { p.segments.append((.id(ids[k]), .id(ids[k + 1]))) }
                p.approximate = true
            } else if ids.count == 3, e.compute?.contains("angle") == true {
                p.angles.append((.id(ids[0]), .id(ids[1]), .id(ids[2])))
            } else {
                p.points += ids.map { Spec.id($0) }
                p.approximate = true
            }
        }
        return p
    }

    /// Drawable geometry for several measurements at once. Constructed points are appended after the
    /// real landmarks (`extraPoints[k]` has index `landmarks.count + k`) and shared between measurements.
    public func geometries(for ids: [String], landmarks lm: [LandmarkPoint])
        -> (geometries: [String: MeasurementGeometry], extraPoints: [LandmarkPoint]) {
        var extras: [LandmarkPoint] = []
        var cache: [String: Int] = [:]
        func index(_ spec: Spec) -> Int? {
            let key: String
            switch spec {
            case .id(let s): key = s
            case .mean(let ids): key = ids.joined(separator: "+")
            }
            if let c = cache[key] { return c }
            var result: Int?
            switch spec {
            case .id(let s):
                switch resolve(s, in: lm) {
                case .index(let i)?: result = i
                case .constructed(let p)?: extras.append(p); result = lm.count + extras.count - 1
                case nil: result = nil
                }
            case .mean(let ids):
                let pts = ids.compactMap { resolve($0, in: lm) }.map { position($0, lm) }
                if !pts.isEmpty {
                    let n = Double(pts.count)
                    extras.append(LandmarkPoint(x: pts.map { $0.x }.reduce(0, +) / n, y: pts.map { $0.y }.reduce(0, +) / n,
                                                z: pts.map { $0.z }.reduce(0, +) / n))
                    result = lm.count + extras.count - 1
                }
            }
            if let result { cache[key] = result }
            return result
        }
        var out: [String: MeasurementGeometry] = [:]
        for id in ids {
            guard let e = entries[id] else { continue }
            let plan = plan(for: e)
            var g = MeasurementGeometry()
            for (a, b) in plan.segments { if let i = index(a), let j = index(b), i != j { g.segments.append([i, j]) } }
            for (a, v, b) in plan.angles { if let i = index(a), let j = index(v), let k = index(b) { g.angles.append([i, j, k]) } }
            for s in plan.points { if let i = index(s) { g.points.append(i) } }
            for seg in g.segments { g.points += seg }
            for ang in g.angles { g.points += ang }
            g.points = Array(Set(g.points)).sorted()
            if !g.isEmpty { out[id] = g }
        }
        return (out, extras)
    }
}
