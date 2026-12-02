import XCTest
@testable import AestheticaCore

/// End-to-end tests of the real `Process` + `Pipe` transport against a Python test double
/// (`Fixtures/fake_engine.py`). Skipped when no python3 is available.
final class ProcessEngineTests: XCTestCase {
    private var tempDirs: [URL] = []

    override func tearDown() {
        for d in tempDirs { try? FileManager.default.removeItem(at: d) }
        super.tearDown()
    }

    private func makeClient(configure: ((inout EngineClient.Configuration) -> Void)? = nil) throws -> EngineClient {
        guard let python = findPython3() else { throw XCTSkip("python3 not available") }
        let launch = EngineLaunchConfiguration(
            executable: python, arguments: ["-u", Fixtures.url("fake_engine.py").path],
            environment: ProcessInfo.processInfo.environment.merging(["PYTHONUNBUFFERED": "1"]) { _, new in new },
            origin: "test")
        var config = EngineClient.Configuration()
        config.defaultTimeout = 10
        config.startupTimeout = 10
        config.cancelGracePeriod = 0.5
        configure?(&config)
        return EngineClient(launch: launch, configuration: config)
    }

    private func options(_ extra: [String: JSONValue] = [:]) throws -> AnalyzeOptions {
        let dir = try makeTempDir()
        tempDirs.append(dir)
        var o = AnalyzeOptions(outputDirectory: dir)
        o.extra = extra
        return o
    }

    func testPingAndAnalyzeWithProgress() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        let info = try await client.ping()
        XCTAssertEqual(info.version, "fake-0.0")
        let opts = try options(["fake_steps": 4])
        let progress = Collector<EngineProgress>()
        let response = try await client.analyze(inputs: [URL(fileURLWithPath: "/tmp/face.jpg")], options: opts) { progress.append($0) }
        XCTAssertEqual(response.result.status, .complete)
        XCTAssertEqual(response.result.inputs.first?.sourceName, "face.jpg")
        XCTAssertNil(response.result.measurements.first?.sd, "NaN must decode as nil")
        XCTAssertEqual(progress.values.count, 4)
        XCTAssertEqual(progress.values.last?.fraction, 1.0)
        // The engine wrote result.json itself.
        XCTAssertTrue(FileManager.default.fileExists(atPath: opts.outputDirectory.appendingPathComponent("result.json").path))
        let stderr = await client.recentLog()
        XCTAssertTrue(stderr.contains("fake engine ready"))
    }

    func testConcurrentRequestsAreMultiplexed() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        async let slow = client.callRaw("slow", params: ["seconds": 0.5])
        async let ping = client.ping()
        let p = try await ping
        XCTAssertEqual(p.version, "fake-0.0")
        _ = try await slow
    }

    func testStrayStdoutIsTolerated() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        _ = try await client.callRaw("noise", params: nil)
        let n = await client.unparsableStdoutLines
        XCTAssertEqual(n, 1)
    }

    func testUnknownMethodIsFeatureUnavailable() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        do {
            _ = try await client.photoLab(paths: [])
            XCTFail("expected error")
        } catch let e as EngineError {
            XCTAssertTrue(e.isFeatureUnavailable, "\(e)")
        }
    }

    func testCrashRecovery() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        let first = try await client.ping()
        do {
            _ = try await client.analyze(inputs: [], options: try options(["fake_mode": "crash", "fake_steps": 5])) { _ in }
            XCTFail("expected crash")
        } catch let e as EngineError {
            guard case .terminated(let status, let tail) = e else { return XCTFail("\(e)") }
            XCTAssertEqual(status, 3)
            XCTAssertTrue(tail.contains("simulated engine crash"), tail)
        }
        // The next call transparently starts a new engine process.
        let second = try await client.ping()
        XCTAssertNotEqual(first.details["pid"], second.details["pid"])
    }

    func testCooperativeCancel() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        let pid1 = try await client.ping().details["pid"]
        let opts = try options(["fake_steps": 200, "fake_delay": 0.05])
        let started = Collector<Bool>()
        let task = Task { try await client.analyze(inputs: [], options: opts) { _ in started.append(true) } }
        _ = await waitUntil { !started.values.isEmpty }
        task.cancel()
        do { _ = try await task.value; XCTFail("expected cancel") } catch is CancellationError {} catch { XCTFail("\(error)") }
        // The engine honoured the cancel, so after the grace period it is still the same process.
        try await Task.sleep(nanoseconds: 800_000_000)
        let pid2 = try await client.ping().details["pid"]
        XCTAssertEqual(pid1, pid2)
    }

    func testHardCancelRestartsUnresponsiveEngine() async throws {
        let client = try makeClient()
        defer { Task { await client.stop() } }
        let pid1 = try await client.ping().details["pid"]
        let opts = try options(["fake_mode": "ignore_cancel", "fake_steps": 1])
        let started = Collector<Bool>()
        let task = Task { try await client.analyze(inputs: [], options: opts) { _ in started.append(true) } }
        _ = await waitUntil { !started.values.isEmpty }
        try await Task.sleep(nanoseconds: 100_000_000)
        task.cancel()
        _ = try? await task.value
        // Engine ignores cancel → recycled after the grace period.
        let recycled = await waitUntil(timeout: 5) {
            if case .stopped = await client.state { return true }
            return false
        }
        XCTAssertTrue(recycled)
        let pid2 = try await client.ping().details["pid"]
        XCTAssertNotEqual(pid1, pid2)
    }

    func testInactivityTimeoutOnHang() async throws {
        let client = try makeClient { $0.analyzeInactivityTimeout = 0.5 }
        defer { Task { await client.stop() } }
        _ = try await client.ping()
        do {
            _ = try await client.analyze(inputs: [], options: try options(["fake_mode": "hang"])) { _ in }
            XCTFail("expected timeout")
        } catch let e as EngineError {
            guard case .timeout(let m, _) = e else { return XCTFail("\(e)") }
            XCTAssertEqual(m, "analyze")
        }
    }

    func testMissingExecutable() async {
        let launch = EngineLaunchConfiguration(executable: URL(fileURLWithPath: "/nonexistent/python3"),
                                               arguments: [], environment: [:])
        let client = EngineClient(launch: launch)
        do {
            _ = try await client.ping()
            XCTFail("expected error")
        } catch let e as EngineError {
            guard case .notInstalled = e else { return XCTFail("\(e)") }
        } catch { XCTFail("\(error)") }
    }

    func testProcessRunnerStreamsOutput() async throws {
        let runner = ProcessRunner()
        let lines = Collector<String>()
        let status = try await runner.run(executable: URL(fileURLWithPath: "/bin/sh"),
                                          arguments: ["-c", "echo one; echo two 1>&2; exit 4"]) { lines.append($0) }
        XCTAssertEqual(status, 4)
        XCTAssertEqual(Set(lines.values), ["one", "two"])
    }
}
