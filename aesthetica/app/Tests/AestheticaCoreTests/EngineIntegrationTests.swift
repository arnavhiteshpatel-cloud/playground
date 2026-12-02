import XCTest
@testable import AestheticaCore

/// Talks to the REAL engine (`python -m aesthetica serve`). Skipped unless
/// `AESTHETICA_ENGINE_PYTHON` points at the engine venv's python (CI sets it after
/// scripts/install_engine.sh). Optional: `AESTHETICA_TEST_IMAGE` = a face photo to analyse;
/// otherwise a synthetic grey image is generated, which must yield a graceful non-crash result.
final class EngineIntegrationTests: XCTestCase {
    private var env: [String: String] { ProcessInfo.processInfo.environment }

    private func makeClient() throws -> (EngineClient, URL) {
        guard let py = env["AESTHETICA_ENGINE_PYTHON"], !py.isEmpty else {
            throw XCTSkip("Set AESTHETICA_ENGINE_PYTHON to run the real-engine integration test")
        }
        let home = try makeTempDir("integration-home")
        let devRoot = env["AESTHETICA_DEV_ROOT"].map { URL(fileURLWithPath: $0, isDirectory: true) }
        let candidate = EngineLocator.Candidate(python: URL(fileURLWithPath: py), origin: "integration test", devRoot: devRoot)
        let launch = EngineLocator.configuration(for: candidate, paths: AppPaths(root: home), environment: env)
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

        let image: URL
        if let p = env["AESTHETICA_TEST_IMAGE"], !p.isEmpty {
            image = URL(fileURLWithPath: p)
        } else {
            image = home.appendingPathComponent("grey.png")
            let runner = ProcessRunner()
            let status = try await runner.run(
                executable: URL(fileURLWithPath: env["AESTHETICA_ENGINE_PYTHON"]!),
                arguments: ["-c", "import sys; from PIL import Image; Image.new('RGB', (320, 320), (128, 128, 128)).save(sys.argv[1])", image.path]
            ) { _ in }
            XCTAssertEqual(status, 0, "could not generate the synthetic test image")
        }

        let outDir = home.appendingPathComponent("library/integration", isDirectory: true)
        try FileManager.default.createDirectory(at: outDir, withIntermediateDirectories: true)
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
