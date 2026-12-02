import XCTest
@testable import AestheticaCore

final class MarkdownTests: XCTestCase {
    func testFrontMatterParsing() {
        let doc = """
        ---
        title: "Beard styling: what the evidence says"
        evidence_class: 3
        tags: [grooming, jaw, "facial hair"]
        sources:
          - smith2019
          - lee2021 # comment
        meta:
          reviewed: true
        ---
        # Heading

        Body text.
        """
        let (fm, body) = FrontMatter.split(doc)
        XCTAssertEqual(fm.string("title"), "Beard styling: what the evidence says")
        XCTAssertEqual(fm["evidence_class"], .int(3))
        XCTAssertEqual(fm.strings("tags"), ["grooming", "jaw", "facial hair"])
        XCTAssertEqual(fm.strings("sources"), ["smith2019", "lee2021"])
        XCTAssertEqual(fm["meta.reviewed"], .bool(true))
        XCTAssertTrue(body.hasPrefix("# Heading"))
    }

    func testNoFrontMatter() {
        let (fm, body) = FrontMatter.split("# Title\ntext")
        XCTAssertTrue(fm.values.isEmpty)
        XCTAssertEqual(body, "# Title\ntext")
    }

    func testBlocks() {
        let md = """
        # Title
        Intro line one
        line two with **bold**.

        - item a
        - item b
          continued
        1. first
        2. second

        > quoted
        > text

        ```python
        x = 1
        ```

        | A | B |
        |---|:-:|
        | 1 | 2 |
        ---
        ## Sub
        """
        let b = MarkdownParser.blocks(md)
        XCTAssertEqual(b, [
            .heading(level: 1, text: "Title"),
            .paragraph("Intro line one line two with **bold**."),
            .bullet(items: ["item a", "item b continued"], ordered: false),
            .bullet(items: ["first", "second"], ordered: true),
            .quote("quoted text"),
            .code(language: "python", text: "x = 1"),
            .table(header: ["A", "B"], rows: [["1", "2"]]),
            .rule,
            .heading(level: 2, text: "Sub"),
        ])
    }

    func testEncyclopediaLoadAndSearch() throws {
        let root = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: root) }
        let enc = root.appendingPathComponent("research/improvement/encyclopedia/grooming")
        try FileManager.default.createDirectory(at: enc, withIntermediateDirectories: true)
        try "---\ntitle: Brow grooming\nevidence_class: [1, 3]\ntags: [brows]\n---\nShape the brows.".write(
            to: enc.appendingPathComponent("brows.md"), atomically: true, encoding: .utf8)
        try "# Skin care basics\n\nSunscreen daily.".write(to: enc.appendingPathComponent("skin_care.md"), atomically: true, encoding: .utf8)
        try "progress".write(to: root.appendingPathComponent("research/improvement/PROGRESS.md"), atomically: true, encoding: .utf8)
        let notes = root.appendingPathComponent("research/improvement/notes")
        try FileManager.default.createDirectory(at: notes, withIntermediateDirectories: true)
        try "# Raw note".write(to: notes.appendingPathComponent("n.md"), atomically: true, encoding: .utf8)
        let docs = root.appendingPathComponent("docs")
        try FileManager.default.createDirectory(at: docs, withIntermediateDirectories: true)
        try "# State".write(to: docs.appendingPathComponent("PROJECT_STATE.md"), atomically: true, encoding: .utf8)
        try "# Architecture".write(to: docs.appendingPathComponent("ARCHITECTURE.md"), atomically: true, encoding: .utf8)
        try "# Report\n\nImprovement report.".write(to: root.appendingPathComponent("research/improvement/REPORT.md"), atomically: true, encoding: .utf8)
        let cache = root.appendingPathComponent("research/improvement/_cache")
        try FileManager.default.createDirectory(at: cache, withIntermediateDirectories: true)
        try "# Hidden".write(to: cache.appendingPathComponent("x.md"), atomically: true, encoding: .utf8)

        // Go through a symlink to the root, as macOS temp dirs (/var → /private/var) do.
        let link = root.deletingLastPathComponent().appendingPathComponent(root.lastPathComponent + "-link")
        try? FileManager.default.removeItem(at: link)
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: root)
        defer { try? FileManager.default.removeItem(at: link) }
        let roots = EncyclopediaIndex.defaultRoots(bundleResources: nil, paths: AppPaths(root: root.appendingPathComponent("none")),
                                                   environment: ["AESTHETICA_DEV_ROOT": link.path])
        let articles = EncyclopediaIndex.load(roots: roots)
        XCTAssertEqual(Set(articles.map { $0.title }), ["Brow grooming", "Skin care basics", "Report", "Architecture"])
        let brows = try XCTUnwrap(articles.first { $0.title == "Brow grooming" })
        XCTAssertEqual(brows.evidenceClasses.map { $0.level }, [1, 3])
        XCTAssertEqual(brows.category, "Encyclopedia › Grooming")
        XCTAssertEqual(brows.summary, "Shape the brows.")
        XCTAssertEqual(EncyclopediaIndex.search("sunscreen", in: articles).map { $0.title }, ["Skin care basics"])
        XCTAssertEqual(EncyclopediaIndex.search("brows", in: articles).first?.title, "Brow grooming")
        XCTAssertTrue(EncyclopediaIndex.search("zzz", in: articles).isEmpty)
        XCTAssertEqual(EncyclopediaIndex.search("  ", in: articles).count, 4)
    }
}

final class CaptureGuidanceTests: XCTestCase {
    private func sample(t: TimeInterval = 0, yaw: Double = 0, pitch: Double = 0, roll: Double = 0,
                        rect: CaptureRect = CaptureRect(x: 0.35, y: 0.25, width: 0.3, height: 0.4),
                        luma: Double = 0.5, ipd: Double = 60, faces: Int = 1) -> CaptureFrameSample {
        CaptureFrameSample(timestamp: t, faceCount: faces, faceRect: faces > 0 ? rect : nil, yaw: yaw, pitch: pitch, roll: roll,
                           captureQuality: 0.6, faceLuma: luma, faceLumaSubjectLeft: luma, faceLumaSubjectRight: luma,
                           interPupilPixels: ipd, imageWidthPixels: 1920, imageHeightPixels: 1080)
    }

    func testNoFace() {
        let g = CaptureGuide()
        let e = g.evaluate(sample(faces: 0), target: .frontal, autoCaptureEnabled: true)
        XCTAssertEqual(e.adjustments.first?.kind, .noFace)
        XCTAssertFalse(e.isReady)
        let p = g.evaluate(sample(faces: 0), target: .profileLeftSide, autoCaptureEnabled: true)
        XCTAssertEqual(p.adjustments.first?.kind, .profileTimer)
    }

    func testDistanceEstimate() {
        let g = CaptureGuide(horizontalFOVDegrees: 70)
        // f_px = 960 / tan(35°) ≈ 1371; d = 0.063 * 1371 / 60 ≈ 1.44 m
        XCTAssertEqual(g.estimateDistance(sample(ipd: 60)) ?? 0, 1.44, accuracy: 0.02)
        let close = g.evaluate(sample(ipd: 200), target: .frontal, autoCaptureEnabled: false)
        XCTAssertTrue(close.adjustments.contains { $0.kind == .moveBack && $0.blocking })
    }

    func testTurnDirections() {
        let g = CaptureGuide()
        // Subject looking straight; target shows the LEFT side → must turn to their right.
        let e = g.evaluate(sample(yaw: 0), target: .threeQuarterLeftSide, autoCaptureEnabled: false)
        XCTAssertTrue(e.adjustments.contains { $0.kind == .turnRight })
        XCTAssertEqual(e.yawError ?? 0, 30, accuracy: 1e-9)
        let e2 = CaptureGuide().evaluate(sample(yaw: -12), target: .frontal, autoCaptureEnabled: false)
        XCTAssertTrue(e2.adjustments.contains { $0.kind == .turnLeft })
        let e3 = CaptureGuide().evaluate(sample(yaw: -33), target: .threeQuarterLeftSide, autoCaptureEnabled: false)
        XCTAssertFalse(e3.adjustments.contains { $0.kind == .turnLeft || $0.kind == .turnRight })
    }

    func testPitchRollLightAndCentering() {
        let e = CaptureGuide().evaluate(sample(pitch: 15, roll: -6, rect: CaptureRect(x: 0.0, y: 0.6, width: 0.3, height: 0.4), luma: 0.1),
                                        target: .frontal, autoCaptureEnabled: false)
        let kinds = Set(e.adjustments.map { $0.kind })
        XCTAssertTrue(kinds.isSuperset(of: [.chinDown, .tiltLeft, .tooDark, .moveLeft, .cameraDown]), "\(kinds)")
        var s = sample()
        s.faceLumaSubjectLeft = 0.8
        s.faceLumaSubjectRight = 0.3
        let uneven = CaptureGuide().evaluate(s, target: .frontal, autoCaptureEnabled: false)
        XCTAssertTrue(uneven.adjustments.contains { $0.kind == .unevenLight && $0.message.contains("left") })
    }

    func testStillnessAndAutoCaptureDwell() {
        let g = CaptureGuide()
        var last: CaptureEvaluation?
        var t = 0.0
        while t <= 2.0 {
            last = g.evaluate(sample(t: t), target: .frontal, autoCaptureEnabled: true)
            if t < 0.3 { XCTAssertTrue(last!.adjustments.contains { $0.kind == .holdStill }) }
            t += 0.1
        }
        XCTAssertTrue(last!.isReady)
        XCTAssertTrue(last!.shouldAutoCapture)
        XCTAssertGreaterThanOrEqual(last!.readyDuration, 1.0)
        XCTAssertEqual(last!.score, 1.0)
        // Disabled auto-capture never triggers.
        XCTAssertFalse(g.evaluate(sample(t: 2.1), target: .frontal, autoCaptureEnabled: false).shouldAutoCapture)
        // Movement breaks stillness and resets the dwell.
        let moved = g.evaluate(sample(t: 2.2, rect: CaptureRect(x: 0.4, y: 0.25, width: 0.3, height: 0.4)), target: .frontal, autoCaptureEnabled: true)
        XCTAssertFalse(moved.isReady)
        XCTAssertEqual(moved.readyDuration, 0)
    }

    func testGeometryCues() {
        // Unmirrored image: subject's right eye on the image left.
        let r = (x: 100.0, y: 100.0), l = (x: 200.0, y: 100.0)
        XCTAssertEqual(FaceGeometryCues.noseOffset(subjectRightEye: r, subjectLeftEye: l, noseTip: (x: 170, y: 150)) ?? 0, 0.2, accuracy: 1e-9)
        XCTAssertEqual(FaceGeometryCues.roll(subjectRightEye: r, subjectLeftEye: (x: 200, y: 110)), atan2(10, 100) * 180 / .pi, accuracy: 1e-9)
        XCTAssertEqual(FaceGeometryCues.signedYaw(detectorYawDegrees: -20, noseOffset: 0.2), 20)
        XCTAssertEqual(FaceGeometryCues.signedYaw(detectorYawDegrees: 20, noseOffset: -0.2), -20)
        XCTAssertEqual(FaceGeometryCues.signedYaw(detectorYawDegrees: nil, noseOffset: 0.5), 45)
        XCTAssertNil(FaceGeometryCues.signedYaw(detectorYawDegrees: nil, noseOffset: nil))
    }

    func testViewsHaveDistinctTargets() {
        XCTAssertEqual(Set(CaptureTarget.allCases.map { $0.targetYaw }).count, CaptureTarget.allCases.count)
        XCTAssertTrue(CaptureTarget.profileRightSide.isProfile)
    }
}

final class ReportLogicTests: XCTestCase {
    func testRecommendationFilterByBudgetAndMaintenance() throws {
        let r = try Fixtures.sampleResult()
        var f = RecommendationFilter()
        XCTAssertEqual(f.grouped(r.recommendations).map { $0.tier }, [.high, .optional, .lowConfidence])
        f.budget = .low
        XCTAssertEqual(r.recommendations.filter(f.accepts).map { $0.ruleID }, ["groom.brow.shape", "photo.distance"])
        f.maintenance = .low
        XCTAssertEqual(r.recommendations.filter(f.accepts).map { $0.ruleID }, ["photo.distance"])
        f = RecommendationFilter()
        f.categories = ["styling"]
        XCTAssertEqual(r.recommendations.filter(f.accepts).map { $0.ruleID }, ["style.hair.cut"])
        f = RecommendationFilter()
        f.tiers = [.high]
        XCTAssertEqual(r.recommendations.filter(f.accepts).count, 1)
    }

    func testUnknownCostHandling() throws {
        let rec = try JSONDecoder().decode(Recommendation.self, from: Data(#"{"rule_id":"x","cost":"varies"}"#.utf8))
        var f = RecommendationFilter()
        f.budget = .low
        XCTAssertTrue(f.accepts(rec))
        f.includeUnknownLevels = false
        XCTAssertFalse(f.accepts(rec))
    }

    func testMeasurementQuery() throws {
        let r = try Fixtures.sampleResult()
        var q = MeasurementQuery()
        q.sortKey = .name
        XCTAssertEqual(q.apply(r.measurements).map { $0.id }, ["canthal_tilt", "gonial_angle", "nasal_width_ratio"])
        q.ascending = false
        XCTAssertEqual(q.apply(r.measurements).first?.id, "nasal_width_ratio")
        q = MeasurementQuery()
        q.includeNotMeasurable = false
        XCTAssertEqual(q.apply(r.measurements).count, 2)
        q.search = "nasal"
        XCTAssertEqual(q.apply(r.measurements).map { $0.id }, ["nasal_width_ratio"])
        q = MeasurementQuery()
        q.minimumReliability = .high
        XCTAssertEqual(q.apply(r.measurements).map { $0.id }, ["canthal_tilt"])
        q = MeasurementQuery()
        q.roles = [.community]
        XCTAssertEqual(q.apply(r.measurements).map { $0.id }, ["canthal_tilt"])
        q = MeasurementQuery()
        q.sortKey = .uncertainty
        XCTAssertEqual(q.apply(r.measurements).first?.id, "nasal_width_ratio")
    }

    func testIssueLinks() throws {
        let r = try Fixtures.sampleResult()
        let issue = try XCTUnwrap(r.inputs[0].quality?.issues.first)
        XCTAssertEqual(ReportLinks.guidance(for: issue, in: r).map { $0.title }, ["Step back"])
        XCTAssertEqual(ReportLinks.affectedMeasurements(for: issue, in: r).map { $0.id }, ["nasal_width_ratio"])
        XCTAssertEqual(ReportLinks.names(for: ["nasal_width_ratio", "zzz"], in: r), ["Nasal width / intercanthal width", "zzz"])
    }

    func testComparisonCaveats() throws {
        let a = try Fixtures.sampleResult()
        var raw = try JSONDecoder().decode(JSONValue.self, from: Fixtures.data("sample_result.json")).objectValue!
        var inputs = raw["inputs"]!.arrayValue!
        var i0 = inputs[0].objectValue!
        i0["pose"] = ["yaw": 20, "pitch": 0, "roll": 0]
        var cam = i0["camera"]!.objectValue!
        cam["distance_m"] = ["est": 1.5]
        i0["camera"] = .object(cam)
        inputs[0] = .object(i0)
        raw["inputs"] = .array(inputs)
        var ms = raw["measurements"]!.arrayValue!
        var m0 = ms[0].objectValue!
        m0["value"] = 1.3
        ms[0] = .object(m0)
        raw["measurements"] = .array(ms)
        let b = try AnalysisResult.decode(from: JSONEncoder().encode(JSONValue.object(raw)))
        let cmp = ResultComparison(a: a, b: b)
        XCTAssertTrue(cmp.photographicCaveats.contains { $0.contains("yaw") })
        XCTAssertTrue(cmp.photographicCaveats.contains { $0.contains("distance") })
        let nasal = try XCTUnwrap(cmp.deltas.first { $0.id == "nasal_width_ratio" })
        XCTAssertEqual(nasal.difference ?? 0, 0.22, accuracy: 1e-9)
        XCTAssertEqual(nasal.exceedsUncertainty, true)
        XCTAssertEqual(cmp.deltas.first?.id, "nasal_width_ratio", "largest z-score first")
        let gonial = try XCTUnwrap(cmp.deltas.first { $0.id == "gonial_angle" })
        XCTAssertNil(gonial.difference)
        XCTAssertFalse(ResultComparison.generalCaveat.isEmpty)
    }

    func testOverlayGeometry() {
        let a = LandmarkPoint(x: 1, y: 0), v = LandmarkPoint(x: 0, y: 0), b = LandmarkPoint(x: 0, y: 1)
        XCTAssertEqual(OverlayGeometry.angle(a: a, vertex: v, b: b) ?? 0, 90, accuracy: 1e-9)
        XCTAssertNil(OverlayGeometry.angle(a: v, vertex: v, b: b))
        let pts = [LandmarkPoint(x: 0, y: 0), LandmarkPoint(x: 10, y: 0), LandmarkPoint(x: 20, y: 0)]
        XCTAssertEqual(OverlayGeometry.nearestLandmark(to: 9, 1, in: pts, radius: 3), 1)
        XCTAssertNil(OverlayGeometry.nearestLandmark(to: 5, 5, in: pts, radius: 3))
        XCTAssertEqual(OverlayGeometry.nearestLandmark(to: 9, 1, in: pts, radius: 30, allowed: [2]), 2)
        var o = LandmarkOverrides()
        o.set(inputID: "img0", index: 1, x: 11, y: 2)
        XCTAssertEqual(OverlayGeometry.applying(o, to: pts, inputID: "img0")[1], LandmarkPoint(x: 11, y: 2))
        XCTAssertEqual(OverlayGeometry.applying(o, to: pts, inputID: "img1")[1], LandmarkPoint(x: 10, y: 0))
    }

    func testTopologyIsConsistent() {
        XCTAssertEqual(FaceMeshTopology.triangles.count % 3, 0)
        XCTAssertLessThan(Int(FaceMeshTopology.triangles.max()!), 468)
        for (_, edges) in FaceMeshTopology.contourGroups {
            for e in edges { XCTAssertEqual(e.count, 2); XCTAssertLessThan(e.max()!, FaceMeshTopology.landmarkCount) }
        }
    }
}

final class MeshTests: XCTestCase {
    func testOBJWithQuadsAndSlashes() throws {
        let obj = """
        # comment
        v 0 0 0
        v 1 0 0
        v 1 1 0
        v 0 1 0
        vn 0 0 1
        f 1/1/1 2/2/1 3/3/1 4/4/1
        f -4//1 -3//1 -2//1
        """
        let m = try MeshLoader.parseOBJ(obj)
        XCTAssertEqual(m.vertexCount, 4)
        XCTAssertEqual(m.triangles, [0, 1, 2, 0, 2, 3, 0, 1, 2])
    }

    func testPLYAscii() throws {
        let ply = """
        ply
        format ascii 1.0
        element vertex 3
        property float x
        property float y
        property float z
        property uchar observed
        element face 1
        property list uchar int vertex_indices
        end_header
        0 0 0 1
        1 0 0 0
        0 1 0 1
        3 0 1 2
        """
        let m = try MeshLoader.parsePLY(ply)
        XCTAssertEqual(m.vertexCount, 3)
        XCTAssertEqual(m.triangles, [0, 1, 2])
        XCTAssertEqual(m.observed, [true, false, true])
        XCTAssertEqual(m.observedFraction ?? 0, 2.0 / 3.0, accuracy: 1e-9)
    }

    func testJSONMeshAndTopologyFallback() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let verts = (0..<478).map { i in JSONValue.array([.double(Double(i)), 0, 0]) }
        let url = dir.appendingPathComponent("mesh.json")
        try JSONEncoder().encode(JSONValue.object(["vertices": .array(verts)])).write(to: url)
        let maskURL = dir.appendingPathComponent("mask.json")
        try JSONEncoder().encode(JSONValue.object(["indices": [0, 5], "count": 478])).write(to: maskURL)
        let m = try MeshLoader.load(url: url, observedMask: "mask.json") { dir.appendingPathComponent($0) }
        XCTAssertEqual(m.vertexCount, 478)
        XCTAssertEqual(m.triangleCount, FaceMeshTopology.triangles.count / 3)
        XCTAssertEqual(m.observed?.filter { $0 }.count, 2)
        XCTAssertNotNil(m.bounds)
    }

    func testValidationDropsBadTrianglesAndMasks() {
        let m = MeshData(positions: [0, 0, 0, 1, 0, 0, 0, 1, 0], triangles: [0, 1, 2, 0, 1, 9], observed: [true]).validated()
        XCTAssertEqual(m.triangles, [0, 1, 2])
        XCTAssertNil(m.observed)
    }

    func testUnsupportedAndMissing() {
        XCTAssertThrowsError(try MeshLoader.load(url: URL(fileURLWithPath: "/nonexistent.obj"), observedMask: nil) { URL(fileURLWithPath: $0) })
        XCTAssertThrowsError(try MeshLoader.parsePLY("ply\nformat binary_little_endian 1.0\nend_header\n"))
    }
}

final class PrivacyAndNormalsTests: XCTestCase {
    func testPrivacyFilterStripsPhotosEXIFAndLandmarks() throws {
        let raw = try Fixtures.data("sample_result.json")
        let filtered = try PrivacyFilter.filteredResultJSON(raw, privacy: ExportPrivacy(includePhotos: false, includeEXIF: false))
        let v = try JSONDecoder().decode(JSONValue.self, from: filtered)
        XCTAssertNil(v["inputs"]?[0]?["exif"])
        XCTAssertNil(v["inputs"]?[0]?["landmarks"])
        XCTAssertEqual(v["artifacts"]?["annotated"], .array([]))
        XCTAssertNil(v["reconstruction"]?["mesh_path"])
        XCTAssertEqual(v["export_privacy"]?["include_photos"], false)
        // Measurements survive and the filtered JSON is still a valid result.
        let r = try AnalysisResult.decode(from: filtered)
        XCTAssertEqual(r.measurements.count, 3)
        let keep = try PrivacyFilter.filteredResultJSON(raw, privacy: ExportPrivacy(includePhotos: true, includeEXIF: true, includeLandmarks: true, includeSourceNames: true))
        let k = try JSONDecoder().decode(JSONValue.self, from: keep)
        XCTAssertNotNil(k["inputs"]?[0]?["exif"])
        XCTAssertEqual(k["inputs"]?[0]?["landmarks"]?.arrayValue?.count, 478)
    }

    func testVertexNormals() {
        let m = MeshData(positions: [0, 0, 0, 1, 0, 0, 0, 1, 0], triangles: [0, 1, 2], observed: nil)
        let n = m.vertexNormals()
        XCTAssertEqual(n.count, 9)
        XCTAssertEqual(n[2], 1, accuracy: 1e-6)
        XCTAssertEqual(n[0], 0, accuracy: 1e-6)
    }
}

final class MeasurementRegistryTests: XCTestCase {
    private func load() throws -> (MeasurementRegistry, [LandmarkPoint]) {
        let dir = try makeTempDir()
        try FileManager.default.createDirectory(at: dir.appendingPathComponent("json"), withIntermediateDirectories: true)
        try Fixtures.data("registry_measurements.json").write(to: dir.appendingPathComponent("json/measurements.json"))
        try Fixtures.data("registry_landmark_map.json").write(to: dir.appendingPathComponent("json/landmark_map.json"))
        let reg = try XCTUnwrap(MeasurementRegistry.load(registryDirectory: dir))
        try? FileManager.default.removeItem(at: dir)
        let raw = try JSONDecoder().decode(JSONValue.self, from: Fixtures.data("real_landmarks.json"))
        let lm = (raw["landmarks"]?.arrayValue ?? []).compactMap { p -> LandmarkPoint? in
            guard let a = p.arrayValue, a.count >= 3, let x = a[0].doubleValue, let y = a[1].doubleValue else { return nil }
            return LandmarkPoint(x: x, y: y, z: a[2].doubleValue ?? 0)
        }
        XCTAssertEqual(lm.count, 478)
        return (reg, lm)
    }

    func testEntriesExposeDefinitionsAndFormulas() throws {
        let (reg, _) = try load()
        let e = try XCTUnwrap(reg.entry("facial_index"))
        XCTAssertNotNil(e.definition)
        XCTAssertNotNil(e.formula)
        XCTAssertEqual(e.anatomicalLandmarks, ["n", "me", "zy_r", "zy_l"])
        XCTAssertEqual(reg.landmarkName("n")?.lowercased().contains("nasion"), true)
    }

    func testMirrorPairsFromFaceOval() {
        let m = MeasurementRegistry.faceOvalMirrorPairs()
        XCTAssertEqual(m[127], 356)
        XCTAssertEqual(m[234], 454)
        XCTAssertEqual(m[93], 323)
        XCTAssertEqual(m[356], 127)
        XCTAssertNil(m[10])
        XCTAssertNil(m[152])
    }

    func testPointResolutionOnRealLandmarks() throws {
        let (reg, lm) = try load()
        // n is a single MediaPipe index; zy_r/zy_l are widest-pair constructions on either side.
        guard case .index? = reg.resolve("n", in: lm) else { return XCTFail("n should be an index") }
        let zr = try XCTUnwrap(reg.resolve("zy_r", in: lm)).asPoint(lm)
        let zl = try XCTUnwrap(reg.resolve("zy_l", in: lm)).asPoint(lm)
        XCTAssertLessThan(zr.x, zl.x, "subject's right zygion must be on the image left")
        let n = reg.position(reg.resolve("n", in: lm)!, lm)
        let me = reg.position(try XCTUnwrap(reg.resolve("me", in: lm)), lm)
        XCTAssertLessThan(n.y, me.y, "nasion above menton")
        // contour_at: lower brow margin above the pupil lies above the pupil.
        if let b = reg.resolve("brow_low_at_pupil_r", in: lm), let p = reg.resolve("p_r", in: lm) {
            XCTAssertLessThan(reg.position(b, lm).y, reg.position(p, lm).y)
        }
    }

    func testGeometriesForMeasurements() throws {
        let (reg, lm) = try load()
        let ids = Array(reg.entries.keys)
        let (geos, extras) = reg.geometries(for: ids + ["unknown_id"], landmarks: lm)
        let fi = try XCTUnwrap(geos["facial_index"])
        XCTAssertEqual(fi.segments.count, 2, "n–me and zy_r–zy_l")
        let fwhr = try XCTUnwrap(geos["fwhr"])
        XCTAssertEqual(fwhr.segments.count, 2)
        XCTAssertTrue(fwhr.segments.flatMap { $0 }.contains { $0 >= lm.count }, "mean-of-brows point is constructed")
        if let angleID = reg.entries.values.first(where: { $0.compute == "angle_at" })?.id {
            XCTAssertEqual(geos[angleID]?.angles.count, 1)
        }
        XCTAssertNil(geos["unknown_id"])
        // Every referenced index exists (real or constructed).
        let all = lm + extras
        for g in geos.values { for i in g.allIndices { XCTAssertLessThan(i, all.count) } }
        // Overriding a real landmark moves the derived geometry with it.
        var moved = lm
        let nIndex: Int
        if case .index(let i)? = reg.resolve("n", in: lm) { nIndex = i } else { return XCTFail() }
        moved[nIndex].y -= 50
        let (geos2, _) = reg.geometries(for: ["facial_index"], landmarks: moved)
        XCTAssertTrue(geos2["facial_index"]!.segments.flatMap { $0 }.contains(nIndex))
    }
}

final class FullRegistryTests: XCTestCase {
    /// Runs against an installed registry when `AESTHETICA_REGISTRY_DIR` is set (contains json/).
    func testFullRegistryGeometryCoverage() throws {
        guard let dir = ProcessInfo.processInfo.environment["AESTHETICA_REGISTRY_DIR"] else {
            throw XCTSkip("Set AESTHETICA_REGISTRY_DIR to an installed registry folder")
        }
        let reg = try XCTUnwrap(MeasurementRegistry.load(registryDirectory: URL(fileURLWithPath: dir)))
        let raw = try JSONDecoder().decode(JSONValue.self, from: Fixtures.data("real_landmarks.json"))
        let lm = (raw["landmarks"]?.arrayValue ?? []).compactMap { p -> LandmarkPoint? in
            guard let a = p.arrayValue, a.count >= 3, let x = a[0].doubleValue, let y = a[1].doubleValue else { return nil }
            return LandmarkPoint(x: x, y: y, z: a[2].doubleValue ?? 0)
        }
        let (geos, extras) = reg.geometries(for: Array(reg.entries.keys), landmarks: lm)
        let landmarkBased = reg.entries.values.filter { !$0.anatomicalLandmarks.isEmpty }.count
        print("registry: \(reg.entries.count) measurements, \(landmarkBased) landmark-based, \(geos.count) drawable, \(extras.count) constructed points")
        XCTAssertGreaterThan(geos.count, landmarkBased / 2, "most landmark-based measurements should be drawable")
        let all = lm + extras
        for g in geos.values { for i in g.allIndices { XCTAssertLessThan(i, all.count) } }
    }
}

extension MeasurementRegistry.PointRef {
    func asPoint(_ lm: [LandmarkPoint]) -> LandmarkPoint {
        switch self {
        case .index(let i): return lm[i]
        case .constructed(let p): return p
        }
    }
}

final class PrivacyAndPreferencesTests: XCTestCase {
    func testExportRequestCarriesEveryEnginePrivacyKey() async throws {
        let t = FakeTransport()
        t.onSend = { req, tr in
            guard let id = req["id"]?.intValue else { return }
            tr.emitJSON(#"{"jsonrpc":"2.0","id":\#(id),"result":"/tmp/out.json"}"#)
        }
        let client = EngineClient(transportFactory: { t })
        let photo = URL(fileURLWithPath: "/tmp/a.jpg")
        _ = try await client.export(analysisDirectory: URL(fileURLWithPath: "/tmp/x"), format: .json,
                                    privacy: ExportPrivacy(), photos: ["img0": photo])
        let req = try XCTUnwrap(t.sent.first { $0["method"] == "export" })
        let privacy = try XCTUnwrap(req["params"]?["privacy"]?.objectValue)
        XCTAssertEqual(Set(privacy.keys), Set(ExportPrivacy.engineKeys), "exactly the keys report/privacy.py accepts")
        XCTAssertEqual(privacy["include_landmarks"], false, "landmarks must be excluded explicitly (engine default is true)")
        XCTAssertEqual(privacy["include_source_names"], false)
        XCTAssertEqual(privacy["include_photos"], false)
        XCTAssertEqual(privacy["include_exif"], false)
        XCTAssertNil(req["params"]?["photos"], "photos are only sent when included")

        _ = try await client.export(analysisDirectory: URL(fileURLWithPath: "/tmp/x"), format: .pdf,
                                    privacy: ExportPrivacy(includePhotos: true, includeEXIF: false, includeLandmarks: true, includeSourceNames: true),
                                    photos: ["img0": photo])
        let req2 = try XCTUnwrap(t.sent.last { $0["method"] == "export" })
        XCTAssertEqual(req2["params"]?["privacy"]?["include_landmarks"], true)
        XCTAssertEqual(req2["params"]?["photos"]?["img0"], .string(photo.path))
        XCTAssertEqual(AppSettings().exportPrivacy, ExportPrivacy(), "privacy-protective defaults")
    }

    func testPrivacyFilterHonoursEachSwitch() throws {
        let raw = try Fixtures.data("real_two_female.json")
        let noLandmarks = try JSONDecoder().decode(JSONValue.self, from: PrivacyFilter.filteredResultJSON(
            raw, privacy: ExportPrivacy(includePhotos: true, includeEXIF: true, includeLandmarks: false, includeSourceNames: true)))
        XCTAssertNil(noLandmarks["inputs"]?[0]?["landmarks"])
        XCTAssertNotNil(noLandmarks["inputs"]?[0]?["exif"])
        XCTAssertEqual(noLandmarks["inputs"]?[0]?["source_name"], "tpdne_1.jpg")
        let noNames = try JSONDecoder().decode(JSONValue.self, from: PrivacyFilter.filteredResultJSON(
            raw, privacy: ExportPrivacy(includePhotos: true, includeEXIF: true, includeLandmarks: true, includeSourceNames: false)))
        XCTAssertEqual(noNames["inputs"]?[0]?["source_name"], "img0")
        XCTAssertEqual(noNames["fusion"]?["inputs"]?[0]?["label"], "img0")
        XCTAssertNotNil(noNames["inputs"]?[0]?["landmarks"])
        XCTAssertEqual(Set(noNames["export_privacy"]?.objectValue?.keys ?? [:].keys), Set(ExportPrivacy.engineKeys))
    }

    func testAnalyzeUserPrefsWireFormat() {
        var o = AnalyzeOptions(outputDirectory: URL(fileURLWithPath: "/tmp/x"))
        var prefs = UserPreferences()
        prefs.set("pref.makeup_interest", "curious")
        prefs.set("user.appearance_distress", "high")
        prefs.set("user.cultural_grooming_constraints", "present")
        prefs.set("user.age_band", "25_34")
        prefs.set("pref.goal", "not-a-value")
        prefs.toggle("user.skin_concern_reported", "dryness", on: true)
        prefs.toggle("user.skin_concern_reported", "oiliness", on: true)
        prefs.toggle("user.reported_practices", "none", on: true)
        prefs.showAllStylingOptions = true
        o.preferences = prefs
        let up = o.json["user_prefs"]?.objectValue ?? [:]
        XCTAssertNil(up["budget"], "\"any\" is not in the engine vocabulary and is not sent")
        XCTAssertNil(up["maintenance"])
        XCTAssertEqual(up["makeup_interest"], "curious")
        XCTAssertEqual(up["appearance_distress"], "high")
        XCTAssertEqual(up["cultural_grooming_constraints"], "present")
        XCTAssertEqual(up["age_band"], "25_34")
        XCTAssertNil(up["goal"], "values outside the vocabulary are dropped")
        XCTAssertEqual(up["skin_concern_reported"], ["dryness", "oiliness"])
        XCTAssertEqual(up["reported_practices"], ["none"])
        XCTAssertEqual(up["show_all_styling_options"], true)
        XCTAssertNil(o.json["frameworks"], "frameworks are not sent (the engine applies its documented framework)")
        o.budget = .low
        XCTAssertEqual(o.json["user_prefs"]?["budget"], "low")
        // "none" in a multi-select is exclusive.
        prefs.toggle("user.reported_practices", "dnp", on: true)
        XCTAssertEqual(prefs.values("user.reported_practices"), ["dnp"])
        prefs.toggle("user.reported_practices", "none", on: true)
        XCTAssertEqual(prefs.values("user.reported_practices"), ["none"])
    }

    func testCatalogMatchesRegistryVocabulary() throws {
        let fixture = try JSONDecoder().decode(JSONValue.self, from: Fixtures.data("registry_user_input_vocabulary.json"))
        let keys = try XCTUnwrap(fixture["keys"]?.objectValue)
        for q in PreferenceCatalog.questions {
            let spec = try XCTUnwrap(keys[q.key], "\(q.key) is not a user-input key in the registry")
            let aliases = (spec["aliases"]?.arrayValue ?? []).compactMap { $0.stringValue }
            XCTAssertEqual(q.wireName, aliases.first, q.key)
            let values = (spec["values"]?.arrayValue ?? []).compactMap { $0.stringValue }
            XCTAssertEqual(Set(q.values), Set(values), "\(q.key) values differ from the vocabulary")
            XCTAssertEqual(q.multi, spec["multi"]?.boolValue ?? false, q.key)
        }
        let covered = Set(PreferenceCatalog.questions.map { $0.key }).union(["pref.budget", "pref.maintenance"])
        XCTAssertEqual(Set(keys.keys).subtracting(covered), [], "every user-input key has a question")
    }

    func testLegacySettingsDecode() throws {
        let legacy = try JSONDecoder().decode(AppSettings.self, from: Data(#"{"performanceMode":"balanced","frameworks":["x"]}"#.utf8))
        XCTAssertEqual(legacy.performanceMode, .standard)
        XCTAssertEqual(legacy.performanceMode.ttaPasses, 8)
        XCTAssertTrue(legacy.excludeLibraryFromBackups)
        let fast = try JSONDecoder().decode(AppSettings.self, from: Data(#"{"performanceMode":"fast"}"#.utf8))
        XCTAssertEqual(fast.performanceMode, .faster)
        XCTAssertEqual(fast.performanceMode.ttaPasses, 4)
        var s = AppSettings()
        s.preferences.set("pref.goal", "both")
        let back = try JSONDecoder().decode(AppSettings.self, from: JSONEncoder().encode(s))
        XCTAssertEqual(back.preferences.value("pref.goal"), "both")
    }

    func testCustomCopierWarningsAreReturned() throws {
        let root = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: root) }
        let src = root.appendingPathComponent("p.jpg")
        try Data("x".utf8).write(to: src)
        let store = LibraryStore(paths: AppPaths(root: root.appendingPathComponent("home")))
        let r = try store.createEntry(title: "t", inputs: [src], sexPresentation: .female) { s, d in
            try FileManager.default.copyItem(at: s, to: d)
            return "could not strip GPS from \(s.lastPathComponent)"
        }
        XCTAssertEqual(r.warnings, ["could not strip GPS from p.jpg"])
        XCTAssertTrue(FileManager.default.fileExists(atPath: r.copied[0].path))
        XCTAssertNoThrow(try store.setExcludedFromBackup(true))
    }
}
