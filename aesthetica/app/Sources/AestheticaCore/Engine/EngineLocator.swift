import Foundation
#if canImport(Darwin)
import Darwin
#elseif canImport(Glibc)
import Glibc
#elseif canImport(Musl)
import Musl
#endif

/// Finds the Python interpreter that has the `aesthetica` engine installed and builds the launch
/// configuration (`python -m aesthetica serve`) with an offline, unbuffered environment.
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
    public static func resolve(settings: AppSettings, paths: AppPaths,
                               environment: [String: String] = ProcessInfo.processInfo.environment) throws -> EngineLaunchConfiguration {
        let fm = FileManager.default
        let all = candidates(settings: settings, paths: paths, environment: environment)
        guard let c = all.first(where: { fm.isExecutableFile(atPath: $0.python.path) }) else {
            let tried = all.map { "• \($0.python.path)" }.joined(separator: "\n")
            throw EngineError.notInstalled("Looked for a Python interpreter at:\n\(tried)")
        }
        return configuration(for: c, paths: paths, environment: environment)
    }

    public static func configuration(for c: Candidate, paths: AppPaths,
                                     environment: [String: String]) -> EngineLaunchConfiguration {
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
        return EngineLaunchConfiguration(executable: c.python, arguments: ["-m", "aesthetica", "serve"],
                                         environment: env, workingDirectory: workingDirectory, origin: c.origin)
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
