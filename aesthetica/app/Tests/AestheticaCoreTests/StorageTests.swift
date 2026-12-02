import XCTest
@testable import AestheticaCore

final class LibraryStoreTests: XCTestCase {
    private var root: URL!
    private var store: LibraryStore!
    private var sourceDir: URL!

    override func setUpWithError() throws {
        root = try makeTempDir()
        store = LibraryStore(paths: AppPaths(root: root))
        try store.paths.ensureDirectories()
        sourceDir = try makeTempDir("sources")
        try Data("jpeg-bytes".utf8).write(to: sourceDir.appendingPathComponent("front.jpg"))
        try Data("png-bytes".utf8).write(to: sourceDir.appendingPathComponent("side.jpg"))
    }

    override func tearDownWithError() throws {
        try? FileManager.default.removeItem(at: root)
        try? FileManager.default.removeItem(at: sourceDir)
    }

    private func createSample() throws -> LibraryEntry {
        let (entry, copied) = try store.createEntry(
            title: "Test", inputs: [sourceDir.appendingPathComponent("front.jpg"), sourceDir.appendingPathComponent("side.jpg")],
            sexPresentation: .female)
        XCTAssertEqual(copied.count, 2)
        try store.storeResultIfMissing(try Fixtures.data("sample_result.json"), for: entry.id)
        return entry
    }

    func testCreateCopiesInputsAndIndexes() throws {
        let e = try createSample()
        XCTAssertEqual(store.entries().map { $0.id }, [e.id])
        XCTAssertEqual(store.inputFiles(for: e.id).map { $0.lastPathComponent }, ["front.jpg", "side.jpg"])
        XCTAssertEqual(e.state, .pending)
        let reloaded = LibraryStore(paths: store.paths)       // fresh instance reads index.json
        XCTAssertEqual(reloaded.entries().first?.sexPresentation, .female)
    }

    func testDuplicateInputNamesAreDisambiguated() throws {
        let (_, copied) = try store.createEntry(title: "d", inputs: [sourceDir.appendingPathComponent("front.jpg"),
                                                                    sourceDir.appendingPathComponent("front.jpg")],
                                                sexPresentation: .unspecified)
        XCTAssertEqual(Set(copied.map { $0.lastPathComponent }).count, 2)
    }

    func testResultLoadingAndAbsorb() throws {
        let e = try createSample()
        let result = try store.loadResult(e.id)
        try store.update(id: e.id) { $0.absorb(result) }
        let updated = try XCTUnwrap(store.entry(e.id))
        XCTAssertEqual(updated.state, .complete)
        XCTAssertEqual(updated.overallScore, 6.1)
        XCTAssertFalse(updated.scoreWithheld)
        XCTAssertEqual(updated.resultStatus, "partial")

        var withheld = updated
        withheld.absorb(try AnalysisResult.decode(from: Fixtures.data("withheld_result.json")))
        XCTAssertNil(withheld.overallScore)
        XCTAssertTrue(withheld.scoreWithheld)
    }

    func testStoreResultDoesNotOverwriteEngineFile() throws {
        let e = try createSample()
        try store.storeResultIfMissing(Data("{}".utf8), for: e.id)
        XCTAssertEqual(try store.loadResult(e.id).analysisID, "11111111-2222-3333-4444-555555555555")
    }

    func testImageURLMatching() throws {
        let e = try createSample()
        let r = try store.loadResult(e.id)
        XCTAssertEqual(store.imageURL(for: r.inputs[0], in: e.id)?.lastPathComponent, "front.jpg")
        XCTAssertEqual(store.imageURL(for: r.inputs[1], in: e.id)?.lastPathComponent, "side.jpg")
        XCTAssertEqual(store.resolve("artifacts/x.png", in: e.id).path, store.directoryURL(for: e.id).appendingPathComponent("artifacts/x.png").path)
        XCTAssertEqual(store.resolve("/abs/y.png", in: e.id).path, "/abs/y.png")
    }

    func testOverridesPersistAndClear() throws {
        let e = try createSample()
        var o = LandmarkOverrides()
        o.set(inputID: "img0", index: 1, x: 5, y: 6)
        try store.saveOverrides(o, for: e.id)
        XCTAssertEqual(store.loadOverrides(e.id), o)
        XCTAssertTrue(store.entry(e.id)?.hasOverrides == true)
        try store.saveRecomputed(rawFullResult: Data("{}".utf8), for: e.id)
        XCTAssertNotNil(store.loadRecomputed(e.id))
        try store.saveOverrides(LandmarkOverrides(), for: e.id)
        XCTAssertNil(store.loadOverrides(e.id))
        XCTAssertNil(store.loadRecomputed(e.id), "reset removes the corrected result")
        XCTAssertTrue(store.entry(e.id)?.hasOverrides == false)
        // The original is untouched.
        XCTAssertEqual(try store.loadResult(e.id).measurements.count, 3)
    }

    func testDeleteRemovesFolderAndEntry() throws {
        let e = try createSample()
        let e2 = try createSample()
        try store.delete(e.id)
        XCTAssertFalse(FileManager.default.fileExists(atPath: store.directoryURL(for: e.id).path))
        XCTAssertEqual(store.entries().map { $0.id }, [e2.id])
        XCTAssertThrowsError(try store.delete("../etc"))
        XCTAssertThrowsError(try store.delete(""))
    }

    func testDeleteAll() throws {
        _ = try createSample()
        try FileManager.default.createDirectory(at: store.paths.capturesDir, withIntermediateDirectories: true)
        try Data("x".utf8).write(to: store.paths.capturesDir.appendingPathComponent("c.jpg"))
        try SettingsStore.save(AppSettings(), to: store.paths.settingsFile)
        XCTAssertGreaterThan(store.diskUsage(), 0)
        try store.deleteAll()
        XCTAssertTrue(store.entries().isEmpty)
        XCTAssertFalse(FileManager.default.fileExists(atPath: store.paths.capturesDir.path))
        XCTAssertTrue(FileManager.default.fileExists(atPath: store.paths.settingsFile.path), "settings kept by default")
        try store.deleteAll(includeSettings: true)
        XCTAssertFalse(FileManager.default.fileExists(atPath: store.paths.settingsFile.path))
    }

    func testCorruptIndexIsRebuiltFromFolders() throws {
        let e = try createSample()
        try Data("garbage".utf8).write(to: store.paths.indexFile)
        let fresh = LibraryStore(paths: store.paths)
        let entries = fresh.entries()
        XCTAssertEqual(entries.map { $0.id }, [e.id])
        XCTAssertEqual(entries.first?.overallScore, 6.1)
        XCTAssertEqual(entries.first?.analysisID, "11111111-2222-3333-4444-555555555555")
        XCTAssertEqual(try fresh.rebuildIndex().count, 1)
    }

    func testFolderDeletedOutsideAppIsDropped() throws {
        let e = try createSample()
        try FileManager.default.removeItem(at: store.directoryURL(for: e.id))
        XCTAssertTrue(LibraryStore(paths: store.paths).entries().isEmpty)
    }

    func testExportFilesUniqueNaming() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let src = dir.appendingPathComponent("src.pdf")
        try Data("pdf".utf8).write(to: src)
        let dst = dir.appendingPathComponent("out/report.pdf")
        let a = try ExportFiles.copy(src, to: dst, overwrite: false)
        let b = try ExportFiles.copy(src, to: dst, overwrite: false)
        XCTAssertEqual(a.lastPathComponent, "report.pdf")
        XCTAssertEqual(b.lastPathComponent, "report (2).pdf")
        let c = try ExportFiles.copy(src, to: dst, overwrite: true)
        XCTAssertEqual(c.lastPathComponent, "report.pdf")
    }
}

final class SettingsAndLocatorTests: XCTestCase {
    func testSettingsDefaultsForMissingKeys() throws {
        let s = try JSONDecoder().decode(AppSettings.self, from: Data(#"{"performanceMode":"thorough","unknownKey":1,"budget":"LOW"}"#.utf8))
        XCTAssertEqual(s.performanceMode, .standard, "legacy \"thorough\" maps to the validated default")
        XCTAssertEqual(s.performanceMode.ttaPasses, 8)
        XCTAssertEqual(s.budget, .low)
        XCTAssertEqual(s.defaultSexPresentation, .unspecified)
        XCTAssertFalse(s.exportIncludePhotos)
        XCTAssertFalse(s.autoCaptureEnabled)
    }

    func testSettingsRoundTripAndCorruptBackup() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("settings.json")
        var s = AppSettings()
        s.performanceMode = .faster
        s.preferences.set("pref.makeup_interest", "curious")
        s.preferences.toggle("user.skin_concern_reported", "dryness", on: true)
        s.enginePythonPath = "/x/python3"
        try SettingsStore.save(s, to: url)
        XCTAssertEqual(SettingsStore.load(from: url), s)
        try Data("{not json".utf8).write(to: url)
        XCTAssertEqual(SettingsStore.load(from: url), AppSettings())
        let backups = try FileManager.default.contentsOfDirectory(atPath: dir.path).filter { $0.hasPrefix("settings.corrupt") }
        XCTAssertEqual(backups.count, 1)
    }

    func testSexPresentationIsNeverInferredFromGarbage() throws {
        let s = try JSONDecoder().decode([SexPresentation].self, from: Data(#"["male","FEMALE","robot",""]"#.utf8))
        XCTAssertEqual(s, [.male, .female, .unspecified, .unspecified])
    }

    func testAppPathsLayoutAndOverride() {
        let p = AppPaths.standard(settings: nil, environment: ["AESTHETICA_HOME": "/tmp/aes-home"])
        XCTAssertEqual(p.root.path, "/tmp/aes-home")
        XCTAssertEqual(p.venvDir.path, "/tmp/aes-home/engine/venv")
        XCTAssertEqual(p.libraryDir.path, "/tmp/aes-home/library")
        XCTAssertEqual(p.indexFile.path, "/tmp/aes-home/index.json")
        var s = AppSettings()
        s.dataLocation = "/tmp/custom-data"
        let p2 = AppPaths.standard(settings: s, environment: ["AESTHETICA_HOME": "/tmp/aes-home"])
        XCTAssertEqual(p2.libraryDir.path, "/tmp/custom-data/library")
        XCTAssertEqual(p2.settingsFile.path, "/tmp/aes-home/settings.json")
    }

    func testLocatorOrderAndEnvironment() throws {
        let home = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: home) }
        let paths = AppPaths(root: home)
        var settings = AppSettings()
        XCTAssertThrowsError(try EngineLocator.resolve(settings: settings, paths: paths, environment: [:])) { e in
            guard case EngineError.notInstalled(let msg)? = e as? EngineError else { return XCTFail("\(e)") }
            XCTAssertTrue(msg.contains("venv/bin/python3"))
        }
        // Installed venv.
        let venvBin = paths.venvDir.appendingPathComponent("bin")
        try FileManager.default.createDirectory(at: venvBin, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: paths.registryDir, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(at: paths.modelsDir, withIntermediateDirectories: true)
        let py = venvBin.appendingPathComponent("python3")
        try Data("#!/bin/sh\n".utf8).write(to: py)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: py.path)
        let cfg = try EngineLocator.resolve(settings: settings, paths: paths,
                                            environment: ["HOME": "/h", "SECRET_TOKEN": "x", "PATH": "/usr/bin",
                                                          "NO_PROXY": "*", "AESTHETICA_ALLOW_NETWORK": "1"],
                                            sandbox: nil)
        XCTAssertEqual(cfg.executable.path, py.path)
        XCTAssertEqual(cfg.python.path, py.path)
        XCTAssertFalse(cfg.sandboxed)
        XCTAssertEqual(cfg.arguments, ["-m", "aesthetica", "serve"])
        // Proxy block (second layer behind the sandbox): closed port, nothing may bypass it.
        for k in ["HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "https_proxy", "http_proxy", "all_proxy"] {
            XCTAssertEqual(cfg.environment[k], "http://127.0.0.1:9", k)
        }
        XCTAssertEqual(cfg.environment["NO_PROXY"], "")
        XCTAssertEqual(cfg.environment["no_proxy"], "")
        XCTAssertNil(cfg.environment["AESTHETICA_ALLOW_NETWORK"])
        XCTAssertEqual(cfg.environment["AESTHETICA_ROOT"], paths.engineDir.path)
        XCTAssertEqual(cfg.environment["AESTHETICA_REGISTRY"], paths.registryDir.path)
        XCTAssertEqual(cfg.environment["AESTHETICA_MODELS"], paths.modelsDir.path)
        XCTAssertEqual(cfg.environment["PYTHONUNBUFFERED"], "1")
        XCTAssertEqual(cfg.environment["HOME"], "/h")
        XCTAssertNil(cfg.environment["SECRET_TOKEN"], "unrelated environment must not leak into the engine")
        // Settings override wins.
        settings.enginePythonPath = "/bin/sh"
        let cfg2 = try EngineLocator.resolve(settings: settings, paths: paths, environment: [:], sandbox: nil)
        XCTAssertEqual(cfg2.executable.path, "/bin/sh")
        XCTAssertEqual(cfg2.origin, "Settings override")
    }

    func testLocatorWrapsEngineInDenyNetworkSandbox() throws {
        let home = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: home) }
        var settings = AppSettings()
        settings.enginePythonPath = "/bin/sh"
        let fakeSandbox = URL(fileURLWithPath: "/opt/fake/sandbox-exec")
        let cfg = try EngineLocator.resolve(settings: settings, paths: AppPaths(root: home), environment: ["PATH": "/usr/bin"],
                                            sandbox: fakeSandbox)
        XCTAssertTrue(cfg.sandboxed)
        XCTAssertEqual(cfg.executable, fakeSandbox)
        XCTAssertEqual(cfg.python.path, "/bin/sh")
        XCTAssertEqual(cfg.arguments, ["-p", "(version 1)(allow default)(deny network*)", "/bin/sh", "-m", "aesthetica", "serve"])
        XCTAssertEqual(cfg.environment["HTTPS_PROXY"], EngineSandbox.deadProxy)
        XCTAssertEqual(cfg.environment["NO_PROXY"], "")
        // The default is the real sandbox-exec exactly when it exists (macOS).
        let exists = FileManager.default.isExecutableFile(atPath: "/usr/bin/sandbox-exec")
        XCTAssertEqual(EngineSandbox.availableExecutable() != nil, exists)
        let defaultCfg = try EngineLocator.resolve(settings: settings, paths: AppPaths(root: home), environment: [:])
        XCTAssertEqual(defaultCfg.sandboxed, exists)
        #if os(macOS)
        XCTAssertTrue(defaultCfg.sandboxed, "on macOS the engine must run under sandbox-exec")
        XCTAssertEqual(defaultCfg.executable.path, "/usr/bin/sandbox-exec")
        #endif
    }

    func testSandboxProbeInterpretation() {
        XCTAssertEqual(EngineSandbox.interpretProbe(output: "noise\nAESTHETICA_PROBE denied denied", exitStatus: 0), .denied)
        guard case .notConfirmed = EngineSandbox.interpretProbe(output: "AESTHETICA_PROBE denied errno111", exitStatus: 0) else {
            return XCTFail("a refused (not denied) loopback connection must not count as sandboxed")
        }
        guard case .notConfirmed = EngineSandbox.interpretProbe(output: "AESTHETICA_PROBE errnoNone connected", exitStatus: 0) else {
            return XCTFail("expected notConfirmed")
        }
        guard case .notConfirmed = EngineSandbox.interpretProbe(output: "sandbox-exec: invalid profile", exitStatus: 65) else {
            return XCTFail("expected notConfirmed")
        }
        XCTAssertTrue(EngineSandbox.Verification.denied.isDenied)
        XCTAssertFalse(EngineSandbox.Verification.unavailable.isDenied)
    }

    /// The probe runs the interpreter through the same wrapper and reports "not confirmed" when nothing denies
    /// the network (here: a pass-through stand-in for sandbox-exec), and "unavailable" without a sandbox.
    func testSandboxProbeRunsThroughWrapper() async throws {
        guard let python = findPython3() else { throw XCTSkip("python3 not available") }
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let wrapper = dir.appendingPathComponent("sandbox-exec")
        try Data("#!/bin/sh\n[ \"$1\" = \"-p\" ] || exit 64\nshift 2\nexec \"$@\"\n".utf8).write(to: wrapper)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: wrapper.path)
        let candidate = EngineLocator.Candidate(python: python, origin: "test", devRoot: nil)
        let launch = EngineLocator.configuration(for: candidate, paths: AppPaths(root: dir),
                                                 environment: ProcessInfo.processInfo.environment, sandbox: wrapper)
        let verdict = await EngineSandbox.verifyNetworkDenied(launch)
        guard case .notConfirmed(let why) = verdict else { return XCTFail("pass-through wrapper must not verify: \(verdict)") }
        XCTAssertTrue(why.contains("not refused"), why)
        let plain = EngineLocator.configuration(for: candidate, paths: AppPaths(root: dir), environment: [:], sandbox: nil)
        let none = await EngineSandbox.verifyNetworkDenied(plain)
        XCTAssertEqual(none, .unavailable)
        #if os(macOS)
        if let real = EngineSandbox.availableExecutable() {
            let sandboxed = EngineLocator.configuration(for: candidate, paths: AppPaths(root: dir),
                                                        environment: ProcessInfo.processInfo.environment, sandbox: real)
            let v = await EngineSandbox.verifyNetworkDenied(sandboxed)
            XCTAssertEqual(v, .denied, "sandbox-exec deny-network profile must refuse outbound connections")
        }
        #endif
    }

    func testLocatorDevCheckout() throws {
        let repo = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: repo) }
        let bin = repo.appendingPathComponent(".venv/bin")
        try FileManager.default.createDirectory(at: bin, withIntermediateDirectories: true)
        let py = bin.appendingPathComponent("python3")
        try Data("#!/bin/sh\n".utf8).write(to: py)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: py.path)
        let cfg = try EngineLocator.resolve(settings: AppSettings(), paths: AppPaths(root: repo.appendingPathComponent("nohome")),
                                            environment: ["AESTHETICA_DEV_ROOT": repo.path])
        XCTAssertEqual(cfg.environment["PYTHONPATH"], repo.appendingPathComponent("engine").path)
        XCTAssertEqual(cfg.environment["AESTHETICA_ROOT"], repo.path)
    }
}
