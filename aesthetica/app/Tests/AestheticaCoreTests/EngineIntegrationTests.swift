import XCTest
@testable import AestheticaCore

/// Talks to the REAL engine (`python -m aesthetica serve`). Skipped unless
/// `AESTHETICA_ENGINE_PYTHON` points at the engine venv's python (CI sets it after
/// scripts/install_engine.sh). Optional: `AESTHETICA_TEST_IMAGE` = a face photo to analyse;
/// otherwise a synthetic grey image is generated, which must yield a graceful non-crash result.
final class EngineIntegrationTests: XCTestCase {
    private var env: [String: String] { ProcessInfo.processInfo.environment }

    /// The app's own launch configuration (on macOS: wrapped in the deny-network sandbox).
    private func launchConfiguration(home: URL) throws -> EngineLaunchConfiguration {
        guard let py = env["AESTHETICA_ENGINE_PYTHON"], !py.isEmpty else {
            throw XCTSkip("Set AESTHETICA_ENGINE_PYTHON to run the real-engine integration test")
        }
        let devRoot = env["AESTHETICA_DEV_ROOT"].map { URL(fileURLWithPath: $0, isDirectory: true) }
        let candidate = EngineLocator.Candidate(python: URL(fileURLWithPath: py), origin: "integration test", devRoot: devRoot)
        return EngineLocator.configuration(for: candidate, paths: AppPaths(root: home), environment: env)
    }

    func testEngineRunsWithNetworkDenied() async throws {
        let home = try makeTempDir("integration-sandbox")
        defer { try? FileManager.default.removeItem(at: home) }
        let launch = try launchConfiguration(home: home)
        XCTAssertEqual(launch.environment["HTTPS_PROXY"], EngineSandbox.deadProxy)
        XCTAssertEqual(launch.environment["NO_PROXY"], "")
        #if os(macOS)
        XCTAssertTrue(launch.sandboxed, "the engine must be launched under sandbox-exec on macOS")
        let verdict = await EngineSandbox.verifyNetworkDenied(launch)
        XCTAssertEqual(verdict, .denied, "the deny-network profile must refuse outbound connections")
        #else
        let verdict = await EngineSandbox.verifyNetworkDenied(launch)
        print("integration: network isolation on this platform: \(verdict)")
        #endif
    }

    private func makeClient() throws -> (EngineClient, URL) {
        guard env["AESTHETICA_ENGINE_PYTHON"]?.isEmpty == false else {
            throw XCTSkip("Set AESTHETICA_ENGINE_PYTHON to run the real-engine integration test")
        }
        let home = try makeTempDir("integration-home")
        let launch = try launchConfiguration(home: home)
        #if os(macOS)
        XCTAssertTrue(launch.sandboxed, "integration runs through the same deny-network sandbox as the app")
        #endif
        var config = EngineClient.Configuration()
        config.startupTimeout = 300
        config.analyzeInactivityTimeout = 600
        return (EngineClient(launch: launch, configuration: config), home)
    }

    func testPingAnalyzeAndContractRules() async throws {
        let (client, home) = try makeClient()
        defer { try? FileManager.default.removeItem(at: home) }

        let info = try await client.ping()
        XCTAssertNotNil(info.version, "ping must report a version")

        // Library layout, as the app does it: the photo is copied into <analysis>/inputs/ before analysis
        // (recompute reads it back from there).
        let outDir = home.appendingPathComponent("library/integration", isDirectory: true)
        try FileManager.default.createDirectory(at: outDir.appendingPathComponent("inputs"), withIntermediateDirectories: true)
        let image: URL
        if let p = env["AESTHETICA_TEST_IMAGE"], !p.isEmpty {
            image = outDir.appendingPathComponent("inputs/" + URL(fileURLWithPath: p).lastPathComponent)
            try FileManager.default.copyItem(at: URL(fileURLWithPath: p), to: image)
        } else {
            // The engine's bundled self-test face (synthetic StyleGAN2 image, not a real person); grey fallback.
            image = outDir.appendingPathComponent("inputs/selftest_face.jpg")
            let runner = ProcessRunner()
            let script = "import sys\ntry:\n    from aesthetica.detect._selftest_image import jpeg_bytes\n    open(sys.argv[1], 'wb').write(jpeg_bytes())\n"
                + "except Exception:\n    from PIL import Image\n    Image.new('RGB', (320, 320), (128, 128, 128)).save(sys.argv[1], 'JPEG')\n"
            var penv = env
            if let dev = env["AESTHETICA_DEV_ROOT"] { penv["PYTHONPATH"] = dev + "/engine" }
            let status = try await runner.run(executable: URL(fileURLWithPath: env["AESTHETICA_ENGINE_PYTHON"]!),
                                              arguments: ["-c", script, image.path],
                                              environment: penv) { _ in }
            XCTAssertEqual(status, 0, "could not write the synthetic test image")
        }

        var options = AnalyzeOptions(outputDirectory: outDir)
        options.performance = .faster
        options.preferences.set("pref.makeup_interest", "curious")
        options.preferences.set("user.age_band", "25_34")
        options.preferences.set("user.appearance_distress", "low")
        let progress = Collector<EngineProgress>()
        let response = try await client.analyze(inputs: [image], options: options) { progress.append($0) }
        let r = response.result

        let known: Set<String> = ["complete", "partial", "qualitative_only", "insufficient", "failed"]
        XCTAssertTrue(known.contains(r.status.rawValue), "unknown status \(r.status.rawValue)")
        XCTAssertTrue(r.isSchemaSupported, "schema_version \(r.schemaVersion ?? "nil") not supported by the app")
        XCTAssertEqual(r.options?.sexPresentation ?? .unspecified, .unspecified, "sex presentation must echo the user's choice")
        // Contract: a withheld score is never numeric in the UI; no score without an assessment.
        if let overall = r.assessment?.overall, let reason = overall.withheldReason, !reason.isEmpty {
            guard case .withheld = overall.display else { return XCTFail("withheld_reason set but score displayed") }
        }
        // Contract: missing measurements are not_measurable with no value.
        for m in r.measurements where m.status == .notMeasurable {
            XCTAssertFalse(m.isMeasurable, "\(m.id) is not_measurable but has a value")
        }
        // Every interpretation carries an evidence class.
        for m in r.measurements { if m.interpretation?.text != nil { XCTAssertNotNil(m.evidenceClass, "\(m.id) interpretation lacks evidence class") } }
        XCTAssertFalse(progress.values.isEmpty, "analyze should stream progress notifications")

        // Tolerant decoding must not silently drop anything the real engine emits.
        let raw = try XCTUnwrap(try JSONSerialization.jsonObject(with: response.rawResult) as? [String: Any])
        func rawCount(_ key: String) -> Int { (raw[key] as? [Any])?.count ?? 0 }
        XCTAssertEqual(r.inputs.count, rawCount("inputs"), "inputs dropped while decoding")
        XCTAssertEqual(r.measurements.count, rawCount("measurements"), "measurements dropped while decoding")
        XCTAssertEqual(r.regions.count, rawCount("regions"), "regions dropped while decoding")
        XCTAssertEqual(r.guidance.count, rawCount("guidance"), "guidance dropped while decoding")
        XCTAssertEqual(r.recommendations.count, rawCount("recommendations"), "recommendations dropped while decoding")
        let rawIssues = ((raw["inputs"] as? [[String: Any]]) ?? []).reduce(0) { n, i in
            n + (((i["quality"] as? [String: Any])?["issues"] as? [Any])?.count ?? 0)
        }
        XCTAssertEqual(r.inputs.reduce(0) { $0 + ($1.quality?.issues.count ?? 0) }, rawIssues, "quality issues dropped")
        if env["AESTHETICA_TEST_IMAGE"] != nil, r.inputs.first?.faceDetected == true {
            XCTAssertEqual(r.inputs.first?.landmarks.count, FaceMeshTopology.landmarkCount)
            XCTAssertFalse(r.measurements.isEmpty, "a detected face should yield measurements")
        }
        // Manual landmark correction end to end: move one landmark, recompute, read result_manual.json back.
        if let first = r.inputs.first, first.allowsLandmarkCorrection, first.landmarks.count > 33 {
            var overrides = LandmarkOverrides()
            let c = first.clampedToImage(x: first.landmarks[33].x - 2, y: first.landmarks[33].y + 1)
            overrides.set(inputID: first.inputID, index: 33, x: c.x, y: c.y)
            do {
                let rec = try await client.recompute(analysisDirectory: outDir, overrides: overrides)
                let corrected = try XCTUnwrap(rec.fullResult, "recompute must return the full corrected result")
                XCTAssertTrue(corrected.manualOverrides?.overrides.matches(overrides) == true)
                XCTAssertFalse(rec.changedMeasurementIDs.isEmpty, "moving landmark 33 must change dependent measurements")
                XCTAssertTrue(FileManager.default.fileExists(atPath: outDir.appendingPathComponent("result_manual.json").path))
                for id in rec.changedMeasurementIDs {
                    XCTAssertNotNil(corrected.measurement(id)?.original, "\(id) lacks its pre-correction values")
                }
                let geo = r.measurements.filter { $0.geometry?.isExact == true }
                XCTAssertTrue(geo.allSatisfy { $0.geometry?.exact?.inputID == nil || r.input($0.geometry!.exact!.inputID!) != nil })
                print("integration: recompute changed \(rec.changedMeasurementIDs.count); exact geometry on \(geo.count) measurements")
            } catch let e as EngineError where e.isFeatureUnavailable {
                print("integration: recompute not available in this engine")
            }
            // Overrides on a profile input or outside the image are rejected with OverrideError (-32001).
            var bad = LandmarkOverrides()
            bad.set(inputID: first.inputID, index: 33, x: -50, y: -50)
            do {
                _ = try await client.recompute(analysisDirectory: outDir, overrides: bad)
                XCTFail("an override outside the image must be rejected")
            } catch let e as EngineError {
                XCTAssertTrue(e.isInvalidLandmarkOverride || e.isFeatureUnavailable, "\(e)")
            }
        }
        // Style Lab capabilities over RPC, and export of the analysis folder the engine just wrote.
        do {
            let caps = try await client.simulationCapabilities()
            XCTAssertFalse(caps.offeredKinds.isEmpty, "engine reports no simulation kinds")
        } catch let e as EngineError where e.isFeatureUnavailable {
            print("integration: simulate capabilities not available in this engine")
        }
        do {
            let path = try await client.export(analysisDirectory: outDir, format: .json, privacy: ExportPrivacy())
            XCTAssertTrue(FileManager.default.fileExists(atPath: path), "export did not write \(path)")
            // Privacy: with every switch off the export must not contain landmark coordinates or EXIF.
            let exported = try String(contentsOfFile: path, encoding: .utf8)
            XCTAssertFalse(exported.contains("\"landmarks\": [[") || exported.contains("\"landmarks\":[["),
                           "landmark coordinates leaked into a privacy-restricted export")
            XCTAssertFalse(exported.contains("\"landmark_sd\": [[") || exported.contains("\"landmark_sd\":[["))
            // The app re-filters engine JSON exports: exact geometry (landmark positions) must go too.
            let refiltered = try PrivacyFilter.filteredResultJSON(Data(contentsOf: URL(fileURLWithPath: path)), privacy: ExportPrivacy())
            let text = String(decoding: refiltered, as: UTF8.self)
            XCTAssertFalse(text.contains("\"point_ids\""), "measurement geometry leaked into a landmark-free export")
        } catch let e as EngineError where e.isFeatureUnavailable {
            print("integration: export not available in this engine")
        }
        print("integration: status=\(r.status.rawValue) inputs=\(r.inputs.count) measurements=\(r.measurements.count) "
              + "measurable=\(r.measurements.filter { $0.isMeasurable }.count) regions=\(r.regions.count) "
              + "guidance=\(r.guidance.count) recommendations=\(r.recommendations.count) stages=\(Set(progress.values.map { $0.stage }).sorted())")
        await client.stop()
    }

    func testUnknownMethodIsReportedAsUnavailable() async throws {
        let (client, home) = try makeClient()
        defer { try? FileManager.default.removeItem(at: home) }
        do {
            _ = try await client.callRaw("definitely_not_a_method", params: nil, timeout: 60)
            XCTFail("expected an error")
        } catch let e as EngineError {
            XCTAssertTrue(e.isFeatureUnavailable, "unknown methods must answer JSON-RPC -32601, got \(e)")
        }
        await client.stop()
    }
}
