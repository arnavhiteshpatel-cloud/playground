import Foundation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#elseif canImport(Musl)
import Musl
#endif

/// Events delivered by a transport, in order. `exited` is always the last event and is only
/// delivered after stdout reached EOF, so no response line can be lost behind a crash report.
public enum TransportEvent: Sendable {
    case line(Data)
    case stderr(String)
    case exited(status: Int32)
}

/// Abstracts the engine process so the client can be unit-tested with fake transports.
public protocol EngineTransport: AnyObject, Sendable {
    /// Starts the transport. Events must be delivered in order through `events`.
    func start(events: @escaping @Sendable (TransportEvent) -> Void) throws
    func send(_ data: Data) throws
    /// Closes stdin, then terminates (SIGTERM, then SIGKILL after `grace` seconds).
    func terminate(grace: TimeInterval)
    var processIdentifier: Int32 { get }
}

/// How to launch the engine.
public struct EngineLaunchConfiguration: Equatable, Sendable {
    public var executable: URL
    public var arguments: [String]
    public var environment: [String: String]
    public var workingDirectory: URL?
    /// Short human description of where the engine was found (shown in Settings).
    public var origin: String
    /// The Python interpreter itself (equal to `executable` unless the launch is wrapped in `sandbox-exec`).
    public var python: URL
    /// True when the engine is launched inside the deny-network `sandbox-exec` profile (see `EngineSandbox`).
    public var sandboxed: Bool

    public init(executable: URL, arguments: [String], environment: [String: String],
                workingDirectory: URL? = nil, origin: String = "", python: URL? = nil, sandboxed: Bool = false) {
        self.executable = executable; self.arguments = arguments; self.environment = environment
        self.workingDirectory = workingDirectory; self.origin = origin
        self.python = python ?? executable
        self.sandboxed = sandboxed
    }
}

enum SignalSetup {
    /// Writing to a pipe whose reader died must produce EPIPE, not kill the app.
    static let ignoreSIGPIPE: Void = {
        _ = signal(SIGPIPE, SIG_IGN)
    }()
}

/// `Process` + `Pipe` transport. Uses blocking POSIX reads on dedicated threads (portable across
/// Darwin and Linux Foundation, no run-loop dependency).
public final class ProcessTransport: EngineTransport, @unchecked Sendable {
    private let config: EngineLaunchConfiguration
    private let process = Process()
    private let stdinPipe = Pipe()
    private let stdoutPipe = Pipe()
    private let stderrPipe = Pipe()
    private let lock = NSLock()
    private var stdinClosed = false
    private var emit: (@Sendable (TransportEvent) -> Void)?
    // Exit is reported after both: process terminated AND stdout EOF.
    private var exitStatus: Int32?
    private var stdoutEOF = false
    private var stderrEOF = false
    private var exitReported = false

    public init(configuration: EngineLaunchConfiguration) {
        self.config = configuration
    }

    public var processIdentifier: Int32 { process.processIdentifier }

    public func start(events: @escaping @Sendable (TransportEvent) -> Void) throws {
        _ = SignalSetup.ignoreSIGPIPE
        lock.lock(); emit = events; lock.unlock()

        guard FileManager.default.isExecutableFile(atPath: config.executable.path) else {
            throw EngineError.notInstalled("No executable at \(config.executable.path).")
        }
        process.executableURL = config.executable
        process.arguments = config.arguments
        process.environment = config.environment
        if let wd = config.workingDirectory { process.currentDirectoryURL = wd }
        process.standardInput = stdinPipe
        process.standardOutput = stdoutPipe
        process.standardError = stderrPipe
        process.terminationHandler = { [weak self] p in
            self?.markExited(p.terminationStatus)
        }
        do {
            try process.run()
        } catch {
            throw EngineError.launchFailed(error.localizedDescription)
        }
        startReader(fd: stdoutPipe.fileHandleForReading.fileDescriptor, name: "aesthetica.engine.stdout") { [weak self] chunkLines in
            for l in chunkLines { self?.deliver(.line(l)) }
        } onEOF: { [weak self] in self?.markStdoutEOF() }
        startStderrReader()
    }

    private func deliver(_ e: TransportEvent) {
        lock.lock(); let f = emit; lock.unlock()
        f?(e)
    }

    private func startReader(fd: Int32, name: String, onLines: @escaping ([Data]) -> Void, onEOF: @escaping () -> Void) {
        let t = Thread {
            var buffer = LineBuffer()
            let capacity = 64 * 1024
            let raw = UnsafeMutableRawPointer.allocate(byteCount: capacity, alignment: 1)
            defer { raw.deallocate() }
            while true {
                let n = read(fd, raw, capacity)
                if n > 0 {
                    let lines = buffer.append(Data(bytes: raw, count: n))
                    if !lines.isEmpty { onLines(lines) }
                } else if n == 0 {
                    break
                } else if errno == EINTR {
                    continue
                } else {
                    break
                }
            }
            if let rest = buffer.flush() { onLines([rest]) }
            onEOF()
        }
        t.name = name
        t.start()
    }

    private func startStderrReader() {
        let fd = stderrPipe.fileHandleForReading.fileDescriptor
        startReader(fd: fd, name: "aesthetica.engine.stderr") { [weak self] lines in
            for l in lines { self?.deliver(.stderr(String(decoding: l, as: UTF8.self))) }
        } onEOF: { [weak self] in
            guard let self else { return }
            self.lock.lock(); self.stderrEOF = true; self.lock.unlock()
        }
    }

    private func markExited(_ status: Int32) {
        lock.lock(); exitStatus = status; lock.unlock()
        // stdout normally reaches EOF when the process exits, unless a grandchild inherited the
        // pipe. Don't wait forever: report the exit after a short grace period regardless.
        DispatchQueue.global().asyncAfter(deadline: .now() + 2.0) { [weak self] in self?.reportExitIfReady(force: true) }
        reportExitIfReady(force: false)
    }

    private func markStdoutEOF() {
        lock.lock(); stdoutEOF = true; lock.unlock()
        reportExitIfReady(force: false)
    }

    private func reportExitIfReady(force: Bool) {
        lock.lock()
        guard !exitReported, let status = exitStatus, stdoutEOF || force else { lock.unlock(); return }
        exitReported = true
        let f = emit
        lock.unlock()
        f?(.exited(status: status))
    }

    public func send(_ data: Data) throws {
        lock.lock()
        let closed = stdinClosed
        lock.unlock()
        if closed { throw EngineError.writeFailed("engine input is closed") }
        let fd = stdinPipe.fileHandleForWriting.fileDescriptor
        try data.withUnsafeBytes { (buf: UnsafeRawBufferPointer) in
            guard let base = buf.baseAddress else { return }
            var offset = 0
            while offset < buf.count {
                let n = write(fd, base + offset, buf.count - offset)
                if n > 0 { offset += n; continue }
                if n < 0 && errno == EINTR { continue }
                let code = errno
                throw EngineError.writeFailed(String(cString: strerror(code)))
            }
        }
    }

    /// Graceful stop: close stdin (the engine finishes/cancels its job and exits on EOF), then
    /// SIGTERM after `grace` seconds, then SIGKILL two seconds later if it is still alive.
    public func terminate(grace: TimeInterval) {
        lock.lock()
        let alreadyClosed = stdinClosed
        stdinClosed = true
        lock.unlock()
        if !alreadyClosed { try? stdinPipe.fileHandleForWriting.close() }
        guard process.isRunning else { return }
        let pid = process.processIdentifier
        let process = self.process
        DispatchQueue.global().asyncAfter(deadline: .now() + max(grace, 0)) {
            guard process.isRunning else { return }
            process.terminate()   // SIGTERM
            DispatchQueue.global().asyncAfter(deadline: .now() + 2) {
                if process.isRunning { _ = kill(pid, SIGKILL) }
            }
        }
    }

    deinit {
        if process.isRunning { process.terminate() }
    }
}
