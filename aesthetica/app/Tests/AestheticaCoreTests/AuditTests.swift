import XCTest
@testable import AestheticaCore

/// Adversarial-audit items: exact engine geometry, attenuation flags, manual landmark correction
/// (`recompute` → result_manual.json), community-term policy, landmark-free exports, cancel-before-delete.
/// Fixtures are real engine output (Dec 2026): `real_geometry_result.json` (result.json of a synthetic face),
/// `real_geometry_manual.json` (result_manual.json after moving landmark 33) and the engine's overrides.json.
final class ExactGeometryTests: XCTestCase {
    private func load(_ name: String) throws -> AnalysisResult {
        try AnalysisResult.decode(from: Fixtures.data(name))
    }

    func testRealGeometryDecodes() throws {
        let r = try load("real_geometry_result.json")
        let withGeometry = r.measurements.filter { $0.geometry?.isExact == true }
        XCTAssertEqual(withGeometry.count, 51, "every engine geometry must decode as exact geometry")
        XCTAssertTrue(r.measurements.allSatisfy { $0.geometry == nil || $0.geometry?.isExact == true })
        let kinds = Set(withGeometry.compactMap { $0.geometry?.exact?.type })
        XCTAssertEqual(kinds, ["ratio", "angle", "symmetry", "distance"])

        let fi = try XCTUnwrap(r.measurement("facial_index")?.geometry?.exact)
        XCTAssertEqual(fi.inputID, "img0")
        XCTAssertEqual(fi.frame, "image_px")
        XCTAssertEqual(fi.points.count, 4)
        XCTAssertEqual(fi.pointIDs, ["n", "me", "zy_r", "zy_l"])
        XCTAssertEqual(fi.segments, [[0, 1], [2, 3]])
        XCTAssertEqual(fi.segmentLabel(0), "numerator")
        XCTAssertNil(fi.reference)

        let brow = try XCTUnwrap(r.measurement("brow_slope_deg")?.geometry?.exact)
        XCTAssertEqual(brow.reference?.kind, "transverse_axis")
        XCTAssertEqual(brow.reference?.points.count, 2)
        XCTAssertEqual(brow.reference?.title, "facial transverse axis")

        let eme = try XCTUnwrap(r.measurement("eme_angle_deg")?.geometry?.exact)
        XCTAssertEqual(eme.angleVertices, [0])
        XCTAssertEqual(eme.vertexArms.count, 1)
        XCTAssertEqual(eme.vertexArms.first?.vertex, 0)

        // `mp:<index>` points are exactly the stored landmarks.
        let sym = try XCTUnwrap(r.measurement("facial_asymmetry_index")?.geometry?.exact)
        let k = try XCTUnwrap(sym.pointIDs.firstIndex(of: "mp:33"))
        let lm33 = r.inputs[0].landmarks[33]
        XCTAssertEqual(sym.points[k].x, lm33.x, accuracy: 1e-6)
        XCTAssertEqual(sym.points[k].y, lm33.y, accuracy: 1e-6)
        XCTAssertTrue(sym.landmarkIndices.contains(33))
        XCTAssertTrue(r.measurement("facial_asymmetry_index")!.geometry!.allIndices.contains(33))
    }

    func testIndexGeometryStillDecodes() throws {
        let json = #"{"points":[1,2],"segments":[[1,2]],"angles":[[1,2,3]],"polylines":[[1,2,3]]}"#
        let g = try ContractDecoder.decode(MeasurementGeometry.self, from: Data(json.utf8))
        XCTAssertFalse(g.isExact)
        XCTAssertEqual(g.segments, [[1, 2]])
        XCTAssertEqual(g.allIndices, [1, 2, 3])
    }

    func testMalformedExactGeometryIsTolerated() throws {
        let json = #"{"type":"distance","input_id":"img0","points":[[1,2],[null,3],[5,6]],"point_ids":["a","b","c"],"segments":[[0,1],[0,2],[0,9]],"angle_vertex":[7],"reference":{"kind":"facial_midline","points":[[0,0]]}}"#
        let g = try XCTUnwrap(try ContractDecoder.decode(MeasurementGeometry.self, from: Data(json.utf8)).exact)
        XCTAssertEqual(g.points.count, 3, "indices stay aligned")
        XCTAssertFalse(g.isValid(1))
        XCTAssertEqual(g.segments, [[0, 2]], "segments to invalid or missing points are dropped")
        XCTAssertEqual(g.angleVertices, [])
        XCTAssertNil(g.reference, "a reference line needs two points")
    }

    func testLivePreviewFollowsCorrectedLandmarks() throws {
        let r = try load("real_geometry_result.json")
        let input = r.inputs[0]
        var overrides = LandmarkOverrides()
        overrides.set(inputID: "img0", index: 33, x: input.landmarks[33].x - 6, y: input.landmarks[33].y + 3)
        let corrected = OverlayGeometry.applying(overrides, to: input.landmarks, inputID: "img0")
        let resolver = OverlayGeometry.displacementResolver(original: input.landmarks, corrected: corrected)
        let sym = try XCTUnwrap(r.measurement("facial_asymmetry_index")?.geometry?.exact)
        let moved = sym.adjusted(displacement: resolver)
        let k = try XCTUnwrap(sym.pointIDs.firstIndex(of: "mp:33"))
        XCTAssertEqual(moved.points[k].x, sym.points[k].x - 6, accuracy: 1e-9)
        XCTAssertEqual(moved.points[k].y, sym.points[k].y + 3, accuracy: 1e-9)
        let other = try XCTUnwrap(sym.pointIDs.firstIndex(of: "mp:263"))
        XCTAssertEqual(moved.points[other], sym.points[other])
        // mean(a,b) ids move by the mean displacement of their parts.
        let g = ExactGeometry(type: "distance", inputID: "img0", points: [GeometryPoint(x: 10, y: 10)],
                              pointIDs: ["mean(mp:33,mp:263)"])
        let m = g.adjusted(displacement: resolver)
        XCTAssertEqual(m.points[0].x, 7, accuracy: 1e-9)
        XCTAssertEqual(m.points[0].y, 11.5, accuracy: 1e-9)
        // Named anatomical points use the registry construction when given.
        let named = OverlayGeometry.displacementResolver(original: input.landmarks, corrected: corrected) { id, lm in
            id == "ex_r" ? lm[33] : nil
        }
        XCTAssertEqual(named("ex_r")?.x ?? 0, -6, accuracy: 1e-9)
        XCTAssertNil(named("zy_l"))
    }
}

final class AttenuationTests: XCTestCase {
    func testAttenuationFlagsDecode() throws {
        let r = try AnalysisResult.decode(from: Fixtures.data("real_geometry_result.json"))
        let att = r.measurements.filter { $0.attenuated }
        XCTAssertEqual(att.count, 23)
        XCTAssertEqual(att.filter { $0.attenuation?.isNotGraded == true }.count, 11)
        let fi = try XCTUnwrap(r.measurement("facial_index"))
        XCTAssertTrue(fi.attenuated)
        XCTAssertEqual(fi.attenuation?.policy, "widen")
        XCTAssertEqual(fi.attenuation?.gain ?? 0, 0.6052, accuracy: 1e-4)
        XCTAssertNotNil(fi.attenuation?.interpretationCI95)
        XCTAssertNotNil(fi.attenuation?.gainText)
        XCTAssertTrue(fi.attenuation?.note?.contains("Attenuated") == true)
        XCTAssertEqual(FaceMeasurement.attenuatedBadgeText,
                       "attenuated (MediaPipe under-represents individual differences for this feature)")
        // not_graded measurements are descriptive only (no comparison with norms).
        for m in att where m.attenuation?.isNotGraded == true {
            XCTAssertEqual(m.role, .descriptive, m.id)
        }
        XCTAssertFalse(r.measurements.filter { !$0.attenuated }.contains { $0.attenuation != nil })
    }
}

final class ManualCorrectionTests: XCTestCase {
    func testEngineOverridesFileDecodes() throws {
        let o = try JSONDecoder().decode(LandmarkOverrides.self, from: Fixtures.data("real_engine_overrides.json"))
        XCTAssertEqual(o.count, 1)
        let p = try XCTUnwrap(o.point(inputID: "img0", index: 33))
        XCTAssertEqual(p.x, 326.5028990633708, accuracy: 1e-9)
        // The app writes the same layout and reads it back.
        let data = try JSONEncoder().encode(o.fileJSON(analysisID: "abc"))
        let v = try JSONDecoder().decode(JSONValue.self, from: data)
        XCTAssertEqual(v["coordinates"]?.stringValue, "original-image pixels")
        XCTAssertEqual(v["analysis_id"]?.stringValue, "abc")
        XCTAssertNotNil(v["landmark_overrides"]?["img0"]?["33"])
        let back = try JSONDecoder().decode(LandmarkOverrides.self, from: data)
        XCTAssertTrue(back.matches(o))
        // Legacy bare / wrapped forms still decode.
        let bare = try JSONDecoder().decode(LandmarkOverrides.self, from: Data(#"{"img0":{"33":[1,2]}}"#.utf8))
        let wrapped = try JSONDecoder().decode(LandmarkOverrides.self, from: Data(#"{"by_input":{"img0":{"33":[1,2]}}}"#.utf8))
        XCTAssertTrue(bare.matches(wrapped))
        XCTAssertFalse(bare.matches(o))
    }

    func testManualResultAndModifiedMeasurements() throws {
        let original = try AnalysisResult.decode(from: Fixtures.data("real_geometry_result.json"))
        let manual = try AnalysisResult.decode(from: Fixtures.data("real_geometry_manual.json"))
        let mo = try XCTUnwrap(manual.manualOverrides)
        XCTAssertEqual(mo.changedMeasurements.count, 44)
        XCTAssertEqual(mo.overrides.indices(for: "img0"), [33])
        XCTAssertNotNil(mo.manualSDModel)
        let modified = OverlayGeometry.modifiedMeasurementIDs(original: original, corrected: manual)
        XCTAssertEqual(modified, Set(mo.changedMeasurements))
        let changed = manual.measurements.filter { $0.manualOverride }
        XCTAssertEqual(changed.count, 44)
        XCTAssertTrue(changed.allSatisfy { $0.original != nil })
        // `original` carries the pre-correction value and geometry.
        let sym = try XCTUnwrap(manual.measurement("facial_asymmetry_index"))
        XCTAssertEqual(sym.original?.value, original.measurement("facial_asymmetry_index")?.value)
        XCTAssertEqual(sym.original?.geometry?.exact, original.measurement("facial_asymmetry_index")?.geometry?.exact)
        XCTAssertNotEqual(sym.geometry?.exact, sym.original?.geometry?.exact)
        // Corrected landmarks are in the manual result.
        XCTAssertEqual(manual.inputs[0].landmarks[33].x, 326.5029, accuracy: 1e-3)
        // The recompute response (full result) applies as is and lists the changed ids.
        let response = try RecomputeResponse(raw: Fixtures.data("real_geometry_manual.json"))
        XCTAssertNotNil(response.fullResult)
        XCTAssertEqual(response.changedMeasurementIDs.count, 44)
        XCTAssertEqual(response.applied(to: original).manualOverrides?.changedMeasurements.count, 44)
    }

    func testProfileInputsCannotBeCorrected() throws {
        let r = try AnalysisResult.decode(from: Fixtures.data("real_geometry_result.json"))
        XCTAssertTrue(r.inputs[0].allowsLandmarkCorrection)
        XCTAssertNil(r.inputs[0].landmarkCorrectionUnavailableReason)
        let profile = try AnalysisResult.decode(from: Fixtures.data("real_profile.json"))
        let lateral = profile.inputs.filter { $0.isProfileView }
        XCTAssertFalse(lateral.isEmpty, "fixture has a profile input")
        for i in lateral {
            XCTAssertFalse(i.allowsLandmarkCorrection)
            XCTAssertNotNil(i.landmarkCorrectionUnavailableReason)
        }
        let c = r.inputs[0].clampedToImage(x: -5, y: 1e9)
        XCTAssertEqual(c.x, 0)
        XCTAssertEqual(c.y, r.inputs[0].height)
    }

    func testOverrideErrorIsRecognised() {
        let e = EngineError.fromRPC(RPCErrorObject(code: -32001, message: "input 'img0' is a lateral/profile view",
                                                   data: ["code": "invalid_landmark_override"]), method: "recompute")
        XCTAssertTrue(e.isInvalidLandmarkOverride)
        XCTAssertTrue(e.localizedDescription.contains("rejected"))
        XCTAssertTrue(e.localizedDescription.contains("lateral"))
        XCTAssertFalse(EngineError.rpc(code: -32001, message: "x", data: ["code": "corrupted"]).isInvalidLandmarkOverride)
    }

    func testLibraryCorrectionFiles() throws {
        let home = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: home) }
        let paths = AppPaths(root: home)
        try paths.ensureDirectories()
        let store = LibraryStore(paths: paths)
        let photo = home.appendingPathComponent("face.jpg")
        try Data([0xFF, 0xD8, 0xFF]).write(to: photo)
        let e = try store.createEntry(title: "t", inputs: [photo], sexPresentation: .unspecified).0
        let dir = store.directoryURL(for: e.id)
        // The engine keeps recompute state next to the photos: never treat it as an input.
        try Data([1]).write(to: dir.appendingPathComponent("inputs/img0_geometry.npz"))
        try Data([1]).write(to: dir.appendingPathComponent("inputs/notes.txt"))
        XCTAssertEqual(store.inputFiles(for: e.id).map { $0.lastPathComponent }, ["face.jpg"])

        let original = try AnalysisResult.decode(from: Fixtures.data("real_geometry_result.json"))
        XCTAssertNil(store.loadCorrected(e.id, original: original))
        try Fixtures.data("real_geometry_manual.json").write(to: dir.appendingPathComponent("result_manual.json"))
        XCTAssertTrue(store.hasManualResult(e.id))
        XCTAssertEqual(store.loadCorrected(e.id, original: original)?.manualOverrides?.changedMeasurements.count, 44)

        // Saving overrides writes the engine layout; clearing them removes every corrected result.
        var o = LandmarkOverrides()
        o.set(inputID: "img0", index: 33, x: 1, y: 2)
        try store.saveOverrides(o, for: e.id, analysisID: original.analysisID)
        let saved = try JSONDecoder().decode(JSONValue.self, from: Data(contentsOf: dir.appendingPathComponent("overrides.json")))
        XCTAssertNotNil(saved["landmark_overrides"])
        XCTAssertEqual(store.loadOverrides(e.id)?.count, 1)
        try store.saveOverrides(LandmarkOverrides(), for: e.id)
        XCTAssertFalse(store.hasManualResult(e.id))
        XCTAssertNil(store.loadCorrected(e.id, original: original))
        XCTAssertNil(store.loadOverrides(e.id))
    }
}

final class CommunityTermPolicyTests: XCTestCase {
    func testEmbeddedBlocklist() {
        let p = CommunityTermPolicy()
        for bad in ["Truecel", "subhuman", "Sub5", "Sub 3", "PSL God", "True Adam / True Eve", "incel", "volcel", "Adamlite",
                    "\"Truecel\" (do not use)", "mogger", "foid"] {
            XCTAssertTrue(p.containsBlockedTerm(bad), bad)
            XCTAssertNil(p.displayableCommunityTerm(bad), bad)
        }
        for ok in ["LTN / LTB", "MTN / MTB", "HTN / HTB", "Chadlite / Stacylite", "Below average", "Average",
                   "Lower part of the reference range", "cancel", "Excel"] {
            XCTAssertFalse(p.containsBlockedTerm(ok), ok)
        }
        XCTAssertEqual(p.displayableCommunityTerm("LTN / LTB"), "LTN / LTB")
        XCTAssertNil(p.displayableCommunityTerm("  "))
        XCTAssertNil(CommunityTermPolicy(showCommunityTerms: false).displayableCommunityTerm("LTN / LTB"))
        XCTAssertEqual(p.sanitizedLabel("PSL 2 (\"truecel\" range)"), CommunityTermPolicy.hiddenTermPlaceholder)
        XCTAssertEqual(p.sanitizedLabel("Average"), "Average")
    }

    func testRegistryTerminologyExtendsBlocklist() throws {
        let t: JSONValue = ["terms": [
            ["term": "Brad / Tanner / Melvin / Gertrude", "app_usage": "do_not_use", "offensive": true],
            ["term": "long midface (\"horseface\")", "app_usage": "display_with_neutral_alternative", "offensive": true],
            ["term": "zorbmaxxing (tier label)", "app_usage": "internal_only", "offensive": false],
            ["term": "-cel (suffix)", "app_usage": "do_not_use", "offensive": true],
            ["term": "HTN", "app_usage": "display", "offensive": false],
        ]]
        let extracted = CommunityTermPolicy.blockedPhrases(fromTerminology: t)
        XCTAssertTrue(extracted.celSuffix)
        XCTAssertTrue(extracted.phrases.isSuperset(of: ["brad", "tanner", "melvin", "gertrude", "horseface", "long midface", "zorbmaxxing"]))
        XCTAssertFalse(extracted.phrases.contains("htn"))
        let p = CommunityTermPolicy(terminology: t)
        XCTAssertTrue(p.containsBlockedTerm("Zorbmaxxing"))
        XCTAssertFalse(p.containsBlockedTerm("HTN / HTB"))
    }

    func testRealFrameworkLabels() throws {
        let r = try AnalysisResult.decode(from: Fixtures.data("real_geometry_result.json"))
        let fw = try XCTUnwrap(r.assessment?.frameworks.first)
        let on = CommunityTermPolicy()
        let off = CommunityTermPolicy(showCommunityTerms: false)
        let summary = try XCTUnwrap(fw.displayedTierSummary(policy: on))
        XCTAssertTrue(summary.hasPrefix("Most likely"))
        XCTAssertFalse(summary.contains("LTN"), "the primary label is neutral")
        XCTAssertEqual(fw.displayedCommunityLabel(policy: on), "LTN / LTB")
        XCTAssertNil(fw.displayedCommunityLabel(policy: off))
        for tp in fw.tierProbabilities {
            XCTAssertFalse(on.containsBlockedTerm(fw.neutralLabel(forTier: tp.tier, policy: on)))
        }
        XCTAssertNil(fw.communityTerm(forTier: "lower_range", policy: on))
    }

    func testSettingDefaultsOnAndPersists() throws {
        XCTAssertTrue(AppSettings().showCommunityTierTerms)
        var s = AppSettings()
        s.showCommunityTierTerms = false
        let back = try JSONDecoder().decode(AppSettings.self, from: JSONEncoder().encode(s))
        XCTAssertFalse(back.showCommunityTierTerms)
        XCTAssertTrue(try JSONDecoder().decode(AppSettings.self, from: Data("{}".utf8)).showCommunityTierTerms)
    }
}

final class LandmarkFreeExportTests: XCTestCase {
    func testGeometryRemovedWithLandmarks() throws {
        let raw = try Fixtures.data("real_geometry_manual.json")
        let filtered = try JSONDecoder().decode(JSONValue.self, from: PrivacyFilter.filteredResultJSON(raw, privacy: ExportPrivacy()))
        let ms = filtered["measurements"]?.arrayValue ?? []
        XCTAssertEqual(ms.count, 108)
        XCTAssertFalse(ms.contains { $0["geometry"] != nil }, "exact geometry is landmark data")
        XCTAssertFalse(ms.contains { $0["original"]?["geometry"] != nil })
        XCTAssertNil(filtered["manual_overrides"]?["overrides"])
        XCTAssertNotNil(filtered["manual_overrides"]?["changed_measurements"])
        XCTAssertNil(filtered["inputs"]?[0]?["landmarks"])
        // Kept when landmarks are included.
        let kept = try JSONDecoder().decode(JSONValue.self, from: PrivacyFilter.filteredResultJSON(
            raw, privacy: ExportPrivacy(includeLandmarks: true)))
        XCTAssertTrue((kept["measurements"]?.arrayValue ?? []).contains { $0["geometry"] != nil })
    }

    func testEngineExportWrapperIsFiltered() throws {
        let analysis = try ContractDecoder.decode(JSONValue.self, from: Fixtures.data("real_geometry_result.json"))
        var inputs = analysis["inputs"]?.arrayValue ?? []
        if var i0 = inputs.first?.objectValue {
            i0["landmarks"] = nil
            i0["source_name"] = "Photo 1"
            inputs[0] = .object(i0)
        }
        var a = analysis.objectValue ?? [:]
        a["inputs"] = .array(inputs)
        let wrapper: JSONValue = ["export_schema": "1", "privacy": ["include_landmarks": false], "analysis": .object(a)]
        let data = try JSONEncoder().encode(wrapper)
        let out = try JSONDecoder().decode(JSONValue.self, from: PrivacyFilter.filteredResultJSON(data, privacy: ExportPrivacy()))
        XCTAssertNotNil(out["export_schema"])
        XCTAssertNil(out["export_privacy"], "the engine wrapper keeps its own privacy block")
        XCTAssertFalse((out["analysis"]?["measurements"]?.arrayValue ?? []).contains { $0["geometry"] != nil })
        XCTAssertEqual(out["analysis"]?["inputs"]?[0]?["source_name"]?.stringValue, "Photo 1",
                       "the engine's neutral file names are kept")
    }
}

/// Deleting a running analysis: the app cancels, then waits for the engine's acknowledgement (or for the
/// recycled process to exit) before removing files.
final class CancelBeforeDeleteTests: XCTestCase {
    private func makeClient(_ configure: (inout EngineClient.Configuration) -> Void = { _ in }) throws -> EngineClient {
        guard let python = findPython3() else { throw XCTSkip("python3 not available") }
        let launch = EngineLaunchConfiguration(
            executable: python, arguments: ["-u", Fixtures.url("fake_engine.py").path],
            environment: ProcessInfo.processInfo.environment.merging(["PYTHONUNBUFFERED": "1"]) { _, new in new },
            origin: "test")
        var config = EngineClient.Configuration()
        config.defaultTimeout = 10
        config.startupTimeout = 10
        config.cancelGracePeriod = 1
        configure(&config)
        return EngineClient(launch: launch, configuration: config)
    }

    func testCancelledAnalysisSettlesBeforeDeletion() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        _ = try await client.ping()
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        var o = AnalyzeOptions(outputDirectory: dir)
        o.extra = ["fake_steps": .int(200), "fake_delay": .double(0.1)]
        let task = Task { try await client.analyze(inputs: [URL(fileURLWithPath: "/tmp/x.jpg")], options: o) { _ in } }
        try await Task.sleep(nanoseconds: 400_000_000)
        task.cancel()
        _ = await task.result
        // Released immediately, but the engine has not necessarily stopped yet.
        let settled = await client.waitUntilCancellationsSettled(timeout: 15)
        XCTAssertTrue(settled, "the engine must acknowledge the cancel before files are removed")
        let unsettled = await client.hasUnsettledCancellations
        XCTAssertFalse(unsettled)
        let info = try await client.ping()
        XCTAssertEqual(info.version, "fake-0.0", "a cooperative cancel keeps the engine")
    }

    func testUnacknowledgedCancelWaitsForRecycledProcess() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        _ = try await client.ping()
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        var o = AnalyzeOptions(outputDirectory: dir)
        o.extra = ["fake_mode": "ignore_cancel", "fake_steps": .int(1)]
        let task = Task { try await client.analyze(inputs: [URL(fileURLWithPath: "/tmp/x.jpg")], options: o) { _ in } }
        try await Task.sleep(nanoseconds: 300_000_000)
        task.cancel()
        _ = await task.result
        let early = await client.hasUnsettledCancellations
        XCTAssertTrue(early, "an unacknowledged cancel is not settled")
        let settled = await client.waitUntilCancellationsSettled(timeout: 20)
        XCTAssertTrue(settled, "after the grace period the engine is recycled and its process must have exited")
    }

    func testStopWaitsForProcessExit() async throws {
        let client = try makeClient()
        _ = try await client.ping()
        await client.stop()
        let settled = await client.waitUntilCancellationsSettled(timeout: 10)
        XCTAssertTrue(settled, "a stopped engine process must exit")
    }
}
