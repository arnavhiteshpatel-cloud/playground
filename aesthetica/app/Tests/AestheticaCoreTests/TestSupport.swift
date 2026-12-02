import Foundation
import XCTest
@testable import AestheticaCore

enum Fixtures {
    static var directory: URL {
        // `.copy("Fixtures")` keeps the folder name inside the resource bundle.
        Bundle.module.resourceURL!.appendingPathComponent("Fixtures", isDirectory: true)
    }

    static func url(_ name: String) -> URL { directory.appendingPathComponent(name) }

    static func data(_ name: String) throws -> Data { try Data(contentsOf: url(name)) }

    static func sampleResult() throws -> AnalysisResult { try AnalysisResult.decode(from: data("sample_result.json")) }
}

/// Creates a fresh temporary directory, removed in tearDown by the caller.
func makeTempDir(_ name: String = #function) throws -> URL {
    let safe = name.filter { $0.isLetter || $0.isNumber }
    let url = FileManager.default.temporaryDirectory
        .appendingPathComponent("aesthetica-tests-\(safe)-\(UUID().uuidString)", isDirectory: true)
    try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
    return url
}

/// Locates a python3 interpreter for the subprocess tests (nil → tests are skipped).
func findPython3() -> URL? {
    let env = ProcessInfo.processInfo.environment
    var candidates: [String] = []
    if let p = env["AESTHETICA_TEST_PYTHON"] { candidates.append(p) }
    // Prefer a real interpreter on PATH; /usr/bin/python3 on macOS is an xcrun shim (last resort).
    for dir in (env["PATH"] ?? "").split(separator: ":") where dir != "/usr/bin" { candidates.append(String(dir) + "/python3") }
    candidates += ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
    return candidates.map { URL(fileURLWithPath: $0) }.first { FileManager.default.isExecutableFile(atPath: $0.path) }
}

/// Thread-safe collector for callbacks.
final class Collector<T>: @unchecked Sendable {
    private let lock = NSLock()
    private var items: [T] = []
    func append(_ t: T) { lock.lock(); items.append(t); lock.unlock() }
    var values: [T] { lock.lock(); defer { lock.unlock() }; return items }
}

/// In-memory transport: records sent requests and lets the test script engine responses.
final class FakeTransport: EngineTransport, @unchecked Sendable {
    private let lock = NSLock()
    private var emit: (@Sendable (TransportEvent) -> Void)?
    private(set) var sent: [JSONValue] = []
    var onSend: ((JSONValue, FakeTransport) -> Void)?
    var failStart = false
    private(set) var terminated = false
    let pid: Int32

    init(pid: Int32 = 4242) { self.pid = pid }

    var processIdentifier: Int32 { pid }

    func start(events: @escaping @Sendable (TransportEvent) -> Void) throws {
        if failStart { throw EngineError.launchFailed("fake start failure") }
        lock.lock(); emit = events; lock.unlock()
    }

    func send(_ data: Data) throws {
        let v = try JSONDecoder().decode(JSONValue.self, from: data)
        lock.lock(); sent.append(v); let handler = onSend; lock.unlock()
        handler?(v, self)
    }

    func terminate(grace: TimeInterval) {
        lock.lock(); terminated = true; lock.unlock()
        emitEvent(.exited(status: 15))
    }

    func emitEvent(_ e: TransportEvent) {
        lock.lock(); let f = emit; lock.unlock()
        f?(e)
    }

    func emitJSON(_ s: String) { emitEvent(.line(Data(s.utf8))) }

    var sentMethods: [String] {
        lock.lock(); defer { lock.unlock() }
        return sent.compactMap { $0["method"]?.stringValue }
    }
}

extension XCTestCase {
    /// Polls `condition` until true or the timeout elapses.
    func waitUntil(timeout: TimeInterval = 5, _ condition: @escaping () async -> Bool) async -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            if await condition() { return true }
            try? await Task.sleep(nanoseconds: 20_000_000)
        }
        return await condition()
    }
}
