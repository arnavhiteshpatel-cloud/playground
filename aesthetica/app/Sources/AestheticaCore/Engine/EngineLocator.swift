import Foundation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#elseif canImport(Musl)
import Musl
#endif

/// Finds the Python interpreter that has the `aesthetica` engine installed and builds the launch
/// configuration (`python -m aesthetica serve`) with an offline, unbuffered environment — on macOS wrapped
/// in a deny-network `sandbox-exec` profile (see `EngineSandbox`).
///
/// Search order:
///  1. Settings override (`enginePythonPath`)
///  2. `AESTHETICA_ENGINE_PYTHON` environment variable (CI / development)
///  3. Installed venv: `~/Library/Application Support/Aesthetica/engine/venv/bin/python3`
///  4. Development checkout: `AESTHETICA_DEV_ROOT` (repo root) with `.venv/bin/python` and
///     `PYTHONPATH=<root>/engine`
public enum EngineLocator {
    public struct Candidate: Equatable, Sendable {
        public var python: URL
        public var origin: String
        public var devRoot: URL?
    }

    public static func candidates(settings: AppSettings, paths: AppPaths,
                                  environment: [String: String] = ProcessInfo.processInfo.environment) -> [Candidate] {
        var out: [Candidate] = []
        if let p = settings.enginePythonPath, !p.isEmpty {
            out.append(Candidate(python: URL(fileURLWithPath: (p as NSString).expandingTildeInPath), origin: "Settings override", devRoot: nil))
        }
        if let p = environment["AESTHETICA_ENGINE_PYTHON"], !p.isEmpty {
            out.append(Candidate(python: URL(fileURLWithPath: p), origin: "AESTHETICA_ENGINE_PYTHON", devRoot: nil))
        }
        for p in paths.venvPythonCandidates {
            out.append(Candidate(python: p, origin: "Installed engine (\(paths.venvDir.path))", devRoot: nil))
        }
        if let root = environment["AESTHETICA_DEV_ROOT"], !root.isEmpty {
            let r = URL(fileURLWithPath: root, isDirectory: true)
            for p in [".venv/bin/python3", ".venv/bin/python"] {
                out.append(Candidate(python: r.appendingPathComponent(p), origin: "Development checkout (\(root))", devRoot: r))
            }
        }
        return out
    }

    /// Resolves the first executable candidate into a launch configuration.
    /// `sandbox`: the `sandbox-exec` binary to wrap the engine in (default: `/usr/bin/sandbox-exec` when it
    /// exists, i.e. on macOS); nil launches without the sandbox (proxy block only).
    public static func resolve(settings: AppSettings, paths: AppPaths,
                               environment: [String: String] = ProcessInfo.processInfo.environment,
                               sandbox: URL? = EngineSandbox.availableExecutable()) throws -> EngineLaunchConfiguration {
        let fm = FileManager.default
        let all = candidates(settings: settings, paths: paths, environment: environment)
        guard let c = all.first(where: { fm.isExecutableFile(atPath: $0.python.path) }) else {
            let tried = all.map { "• \($0.python.path)" }.joined(separator: "\n")
            throw EngineError.notInstalled("Looked for a Python interpreter at:\n\(tried)")
        }
        return configuration(for: c, paths: paths, environment: environment, sandbox: sandbox)
    }

    public static func configuration(for c: Candidate, paths: AppPaths,
                                     environment: [String: String],
                                     sandbox: URL? = EngineSandbox.availableExecutable()) -> EngineLaunchConfiguration {
        let fm = FileManager.default
        var env: [String: String] = [:]
        // Inherit only what Python needs; never forward unrelated secrets.
        for key in ["HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "PATH"] {
            if let v = environment[key] { env[key] = v }
        }
        if env["PATH"] == nil { env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin" }
        if env["LANG"] == nil { env["LANG"] = "en_US.UTF-8" }
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONNOUSERSITE"] = "1"
        // Offline by design: hint libraries never to reach the network.
        env["AESTHETICA_OFFLINE"] = "1"
        // Second layer behind the sandbox (A-11): every proxy-aware client (incl. MediaPipe's native usage
        // logger and ffmpeg children) is pointed at a closed local port; no host may bypass it.
        EngineSandbox.applyProxyBlock(to: &env)
        env["HF_HUB_OFFLINE"] = "1"
        env["NO_ALBUMENTATIONS_UPDATE"] = "1"
        env["GLOG_minloglevel"] = "2"
        env["TF_CPP_MIN_LOG_LEVEL"] = "2"
        var workingDirectory: URL? = nil

        if let dev = c.devRoot {
            env["AESTHETICA_ROOT"] = dev.path
            env["PYTHONPATH"] = dev.appendingPathComponent("engine").path
            workingDirectory = dev
        } else if fm.fileExists(atPath: paths.engineDir.path) {
            env["AESTHETICA_ROOT"] = paths.engineDir.path
            workingDirectory = paths.engineDir
        }
        if fm.fileExists(atPath: paths.modelsDir.path), c.devRoot == nil { env["AESTHETICA_MODELS"] = paths.modelsDir.path }
        if fm.fileExists(atPath: paths.registryDir.path), c.devRoot == nil { env["AESTHETICA_REGISTRY"] = paths.registryDir.path }
        // Explicit overrides from the environment win (CI, development).
        for key in ["AESTHETICA_ROOT", "AESTHETICA_MODELS", "AESTHETICA_REGISTRY"] {
            if let v = environment[key], !v.isEmpty { env[key] = v }
        }
        let engineArgs = ["-m", "aesthetica", "serve"]
        if let sandbox {
            // A-11: the engine needs only its stdio pipes and local files, so it runs with all network access
            // denied by the kernel (children such as ffmpeg inherit the profile).
            let wrapped = EngineSandbox.wrap(python: c.python, arguments: engineArgs, sandboxExecutable: sandbox)
            return EngineLaunchConfiguration(executable: wrapped.executable, arguments: wrapped.arguments,
                                             environment: env, workingDirectory: workingDirectory, origin: c.origin,
                                             python: c.python, sandboxed: true)
        }
        return EngineLaunchConfiguration(executable: c.python, arguments: engineArgs,
                                         environment: env, workingDirectory: workingDirectory, origin: c.origin,
                                         python: c.python, sandboxed: false)
    }

    /// Path of the bundled installer script, if the app bundle (or a dev checkout) provides one.
    public static func installerScript(bundleResources: URL?, environment: [String: String] = ProcessInfo.processInfo.environment) -> URL? {
        let fm = FileManager.default
        var candidates: [URL] = []
        if let r = bundleResources { candidates.append(r.appendingPathComponent("scripts/install_engine.sh")) }
        if let root = environment["AESTHETICA_DEV_ROOT"] {
            candidates.append(URL(fileURLWithPath: root).appendingPathComponent("scripts/install_engine.sh"))
        }
        return candidates.first { fm.fileExists(atPath: $0.path) }
    }
}

/// Network isolation of the engine process (adversarial audit A-11: MediaPipe Tasks sends usage logging to
/// play.googleapis.com when a task is created). Two layers:
///  1. macOS: the engine runs under `/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)'`, so
///     the kernel refuses every socket connection/bind of the engine and its children. Pipes, files, POSIX
///     semaphores/shared memory (multiprocessing) are not network operations and stay allowed.
///  2. Everywhere: every proxy variable points at a closed loopback port and `NO_PROXY` is empty (the engine's
///     own `offline.enforce_offline()` does the same at start-up).
/// The app claims "network access denied" only after `verifyNetworkDenied` confirmed it for the running setup.
public enum EngineSandbox {
    public static let profile = "(version 1)(allow default)(deny network*)"
    public static let defaultExecutablePath = "/usr/bin/sandbox-exec"
    /// Same value as the engine's `offline.DEAD_PROXY` (discard port; nothing listens there).
    public static let deadProxy = "http://127.0.0.1:9"
    public static let proxyVariables = ["HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
                                        "ALL_PROXY", "all_proxy", "GRPC_PROXY", "grpc_proxy"]
    public static let noProxyVariables = ["NO_PROXY", "no_proxy", "no_grpc_proxy"]

    /// `sandbox-exec` when it exists and is executable (macOS), else nil.
    public static func availableExecutable(path: String = defaultExecutablePath) -> URL? {
        FileManager.default.isExecutableFile(atPath: path) ? URL(fileURLWithPath: path) : nil
    }

    public static func applyProxyBlock(to env: inout [String: String]) {
        for k in proxyVariables { env[k] = deadProxy }
        for k in noProxyVariables { env[k] = "" }
        // Never let a development opt-out leak into the app-launched engine.
        env["AESTHETICA_ALLOW_NETWORK"] = nil
    }

    /// `sandbox-exec -p <profile> <python> <arguments...>`
    public static func wrap(python: URL, arguments: [String], sandboxExecutable: URL) -> (executable: URL, arguments: [String]) {
        (sandboxExecutable, ["-p", profile, python.path] + arguments)
    }

    public enum Verification: Equatable, Sendable {
        /// Not checked yet.
        case unknown
        /// Verified: inside the sandbox an outbound connection attempt was refused by the OS (EPERM).
        case denied
        /// `sandbox-exec` is not available: only the proxy block applies.
        case unavailable
        /// The sandbox is present but did not demonstrably deny network access (detail for the log/Settings).
        case notConfirmed(String)

        public var isDenied: Bool { self == .denied }
    }

    /// Python run inside the same sandbox + environment as the engine: tries to open an outbound TCP connection
    /// to a reserved documentation address (TEST-NET-1, never routed) and to loopback. The sandbox refuses
    /// both immediately with EPERM; without it the attempt times out or is refused normally.
    public static let probeScript = """
    import socket
    res = []
    for host in ("192.0.2.1", "127.0.0.1"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(1.5)
            s.connect((host, 9))
            res.append("connected")
        except PermissionError:
            res.append("denied")
        except OSError as e:
            res.append("errno%s" % (e.errno,))
        except Exception as e:
            res.append(type(e).__name__)
    print("AESTHETICA_PROBE " + " ".join(res), flush=True)
    """

    /// Interprets the probe's output: denied only when every attempt failed with EPERM.
    public static func interpretProbe(output: String, exitStatus: Int32) -> Verification {
        guard let line = output.split(whereSeparator: \.isNewline).last(where: { $0.hasPrefix("AESTHETICA_PROBE ") }) else {
            let tail = output.trimmingCharacters(in: .whitespacesAndNewlines).suffix(300)
            return .notConfirmed("probe produced no result (exit \(exitStatus)): \(tail)")
        }
        let parts = line.dropFirst("AESTHETICA_PROBE ".count).split(separator: " ").map(String.init)
        if !parts.isEmpty, parts.allSatisfy({ $0 == "denied" }) { return .denied }
        return .notConfirmed("outbound connection attempts were not refused by the sandbox (\(parts.joined(separator: ", ")))")
    }

    /// Runs the probe with the engine's own launch configuration (same wrapper, environment and interpreter).
    public static func verifyNetworkDenied(_ launch: EngineLaunchConfiguration) async -> Verification {
        guard launch.sandboxed else { return .unavailable }
        guard launch.executable.path != launch.python.path else { return .unavailable }
        let args = ["-p", profile, launch.python.path, "-I", "-c", probeScript]
        let output = LineCollector()
        do {
            let status = try await ProcessRunner().run(executable: launch.executable, arguments: args,
                                                       environment: launch.environment,
                                                       currentDirectory: launch.workingDirectory) { output.append($0) }
            return interpretProbe(output: output.text, exitStatus: status)
        } catch {
            return .notConfirmed("probe could not run: \(error.localizedDescription)")
        }
    }
}

final class LineCollector: @unchecked Sendable {
    private let lock = NSLock()
    private var lines: [String] = []
    func append(_ l: String) { lock.lock(); lines.append(l); lock.unlock() }
    var text: String { lock.lock(); defer { lock.unlock() }; return lines.joined(separator: "\n") }
}

/// Runs a helper process (e.g. the engine installer) and streams its output line by line.
public final class ProcessRunner: @unchecked Sendable {
    public typealias LineHandler = @Sendable (String) -> Void
    private let process = Process()
    private let lock = NSLock()

    public init() {}

    /// Runs `executable` with `arguments`; returns the exit status. Output (stdout+stderr) is
    /// delivered line by line. Cancelling the Task terminates the process.
    public func run(executable: URL, arguments: [String], environment: [String: String]? = nil,
                    currentDirectory: URL? = nil, onLine: @escaping LineHandler) async throws -> Int32 {
        let pipe = Pipe()
        process.executableURL = executable
        process.arguments = arguments
        if let environment { process.environment = environment }
        if let currentDirectory { process.currentDirectoryURL = currentDirectory }
        process.standardOutput = pipe
        process.standardError = pipe
        process.standardInput = FileHandle.nullDevice

        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Int32, Error>) in
                let fd = pipe.fileHandleForReading.fileDescriptor
                let reader = Thread {
                    var buffer = LineBuffer()
                    let cap = 16 * 1024
                    let raw = UnsafeMutableRawPointer.allocate(byteCount: cap, alignment: 1)
                    defer { raw.deallocate() }
                    while true {
                        let n = read(fd, raw, cap)
                        if n > 0 {
                            for l in buffer.append(Data(bytes: raw, count: n)) { onLine(String(decoding: l, as: UTF8.self)) }
                        } else if n < 0 && errno == EINTR {
                            continue
                        } else {
                            break
                        }
                    }
                    if let rest = buffer.flush() { onLine(String(decoding: rest, as: UTF8.self)) }
                }
                process.terminationHandler = { p in
                    // Give the reader a moment to drain buffered output.
                    DispatchQueue.global().asyncAfter(deadline: .now() + 0.2) {
                        cont.resume(returning: p.terminationStatus)
                    }
                }
                do {
                    try process.run()
                    reader.start()
                } catch {
                    process.terminationHandler = nil
                    cont.resume(throwing: error)
                }
            }
        } onCancel: { [process] in
            if process.isRunning { process.terminate() }
        }
    }
}
