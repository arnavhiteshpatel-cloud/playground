import Foundation

/// Progress notification from the engine: `{"method":"progress","params":{stage,fraction,message,request_id?}}`.
public struct EngineProgress: Equatable, Sendable {
    public var stage: String
    public var fraction: Double?
    public var message: String?
    public var requestID: Int?

    public init(stage: String, fraction: Double?, message: String?, requestID: Int? = nil) {
        self.stage = stage; self.fraction = fraction; self.message = message; self.requestID = requestID
    }

    init(params: JSONValue?) {
        let p = params?.objectValue ?? [:]
        stage = p["stage"]?.stringValue ?? "working"
        if let f = p["fraction"]?.doubleValue, f.isFinite { fraction = min(max(f, 0), 1) } else { fraction = nil }
        message = p["message"]?.stringValue
        requestID = (p["request_id"] ?? p["id"])?.intValue
    }

    /// `detect_faces` → `Detect faces`.
    public var stageTitle: String { stage.replacingOccurrences(of: "_", with: " ").replacingOccurrences(of: ".", with: " · ").capitalizedFirst }
}

public enum EngineState: Equatable, Sendable {
    case stopped
    case running(pid: Int32)
    case crashed(status: Int32)
    case unavailable(String)
}

/// JSON-RPC client for the local engine process. All public methods are safe to call concurrently;
/// requests are multiplexed by id. The engine is started lazily and restarted after a crash
/// (bounded by `maxRestarts` within `restartWindow`).
public actor EngineClient {
    public struct Configuration: Sendable {
        /// Default timeout for short calls (ping, export, ...).
        public var defaultTimeout: TimeInterval = 60
        /// Timeout for the first ping after launch (model loading can be slow on first run).
        public var startupTimeout: TimeInterval = 120
        /// For streaming calls (`analyze`): maximum time without any progress notification.
        public var analyzeInactivityTimeout: TimeInterval = 600
        /// After a user cancel, how long the engine may keep working before it is restarted.
        public var cancelGracePeriod: TimeInterval = 10
        public var maxRestarts = 3
        public var restartWindow: TimeInterval = 120
        public var stderrTailLines = 200
        public init() {}
    }

    public typealias TransportFactory = @Sendable () throws -> EngineTransport
    public typealias ProgressHandler = @Sendable (EngineProgress) -> Void
    public typealias LogHandler = @Sendable (String) -> Void

    private struct Pending {
        let method: String
        let continuation: CheckedContinuation<Data, Error>
        let onProgress: ProgressHandler?
        var deadline: Date
        let timeout: TimeInterval
        let resetsOnProgress: Bool
        let hardCancel: Bool
    }

    public let configuration: Configuration
    private let makeTransport: TransportFactory
    private var transport: EngineTransport?
    private var generation = 0
    private var nextID = 1
    private var pending: [Int: Pending] = [:]
    private var ignoredResponseIDs: Set<Int> = []
    private var awaitingCancelAck: Set<Int> = []
    /// Engine processes that were told to stop but have not exited yet, by generation. Holding the transport
    /// also keeps it alive for its graceful shutdown (stdin EOF → SIGTERM → SIGKILL) and its exit report.
    private var draining: [Int: EngineTransport] = [:]
    private var restartTimes: [Date] = []
    private var stderrTail: [String] = []
    private var logHandler: LogHandler?
    private var stateObservers: [UUID: @Sendable (EngineState) -> Void] = [:]
    public private(set) var state: EngineState = .stopped
    public private(set) var unparsableStdoutLines = 0

    public init(configuration: Configuration = Configuration(), transportFactory: @escaping TransportFactory) {
        self.configuration = configuration
        self.makeTransport = transportFactory
    }

    /// Convenience: launch a real process with the given configuration.
    public init(launch: EngineLaunchConfiguration, configuration: Configuration = Configuration()) {
        self.init(configuration: configuration, transportFactory: { ProcessTransport(configuration: launch) })
    }

    public func setLogHandler(_ handler: LogHandler?) { logHandler = handler }

    @discardableResult
    public func observeState(_ observer: @escaping @Sendable (EngineState) -> Void) -> UUID {
        let id = UUID()
        stateObservers[id] = observer
        observer(state)
        return id
    }

    public func removeObserver(_ id: UUID) { stateObservers[id] = nil }

    /// Last engine stderr lines (diagnostics only; kept in memory, never written to disk).
    public func recentLog() -> [String] { stderrTail }

    // MARK: Lifecycle

    public func startIfNeeded() throws {
        if transport != nil { return }
        let now = Date()
        restartTimes = restartTimes.filter { now.timeIntervalSince($0) < configuration.restartWindow }
        if restartTimes.count >= configuration.maxRestarts {
            let tail = stderrTail.suffix(15).joined(separator: "\n")
            setState(.unavailable("restart limit reached"))
            throw EngineError.restartLimitReached(tail)
        }
        let t: EngineTransport
        do {
            t = try makeTransport()
        } catch let e as EngineError {
            setState(.unavailable(e.localizedDescription))
            throw e
        } catch {
            setState(.unavailable(error.localizedDescription))
            throw EngineError.launchFailed(error.localizedDescription)
        }
        generation += 1
        let gen = generation
        // Single ordered consumer: transport callbacks enqueue, one task processes in order.
        var continuation: AsyncStream<TransportEvent>.Continuation!
        let stream = AsyncStream<TransportEvent>(bufferingPolicy: .unbounded) { continuation = $0 }
        let cont = continuation!
        Task { [weak self] in
            for await event in stream {
                guard let self else { return }
                await self.handle(event, generation: gen)
            }
        }
        do {
            try t.start { event in
                cont.yield(event)
                if case .exited = event { cont.finish() }
            }
        } catch let e as EngineError {
            cont.finish()
            setState(.unavailable(e.localizedDescription))
            throw e
        } catch {
            cont.finish()
            setState(.unavailable(error.localizedDescription))
            throw EngineError.launchFailed(error.localizedDescription)
        }
        restartTimes.append(now)
        transport = t
        setState(.running(pid: t.processIdentifier))
    }

    /// Stops the engine (pending requests fail with `.cancelled`).
    public func stop() {
        guard let t = transport else { return }
        transport = nil
        draining[generation] = t
        generation += 1   // ignore further events from the old process
        failAll(EngineError.cancelled)
        t.terminate(grace: 3)
        setState(.stopped)
    }

    /// User-initiated restart: clears the crash-loop guard.
    public func restart() throws {
        stop()
        restartTimes.removeAll()
        try startIfNeeded()
    }

    // MARK: Generic call

    /// Sends a request and returns the raw response line. Throws `EngineError` or `CancellationError`.
    public func callRaw(_ method: String, params: JSONValue?, timeout: TimeInterval? = nil,
                        resetsOnProgress: Bool = false, hardCancel: Bool = false,
                        onProgress: ProgressHandler? = nil) async throws -> Data {
        try Task.checkCancellation()
        try startIfNeeded()
        guard let t = transport else { throw EngineError.launchFailed("engine not running") }
        let id = nextID
        nextID += 1
        let line = try JSONRPC.encodeLine(id: id, method: method, params: params)
        let limit = timeout ?? configuration.defaultTimeout

        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Data, Error>) in
                pending[id] = Pending(method: method, continuation: cont, onProgress: onProgress,
                                      deadline: Date().addingTimeInterval(limit), timeout: limit,
                                      resetsOnProgress: resetsOnProgress, hardCancel: hardCancel)
                do {
                    try t.send(line)
                } catch {
                    pending[id] = nil
                    cont.resume(throwing: (error as? EngineError) ?? EngineError.writeFailed(error.localizedDescription))
                    return
                }
                scheduleTimeoutCheck(id: id)
            }
        } onCancel: {
            Task { await self.cancelRequest(id) }
        }
    }

    /// Calls `method` and decodes `result` as `T`.
    public func call<T: Decodable>(_ method: String, params: JSONValue?, as type: T.Type,
                                   timeout: TimeInterval? = nil) async throws -> T {
        let line = try await callRaw(method, params: params, timeout: timeout)
        let data = try RPCResultExtractor.resultData(fromResponseLine: line)
        do {
            return try ContractDecoder.decode(T.self, from: data)
        } catch {
            throw EngineError.invalidResponse("\(method): \(error)")
        }
    }

    // MARK: Event handling

    private func handle(_ event: TransportEvent, generation gen: Int) {
        if case .exited = event { draining[gen] = nil }
        guard gen == generation else { return }
        switch event {
        case .line(let data):
            handleLine(data)
        case .stderr(let s):
            stderrTail.append(s)
            if stderrTail.count > configuration.stderrTailLines { stderrTail.removeFirst(stderrTail.count - configuration.stderrTailLines) }
            logHandler?(s)
        case .exited(let status):
            transport = nil
            let tail = stderrTail.suffix(15).joined(separator: "\n")
            failAll(EngineError.terminated(status: status, stderrTail: tail))
            awaitingCancelAck.removeAll()
            setState(status == 0 ? .stopped : .crashed(status: status))
        }
    }

    private func handleLine(_ data: Data) {
        guard let msg = IncomingMessage.parse(data) else {
            // Something printed a non-JSON line to stdout (should go to stderr). Never log its content.
            unparsableStdoutLines += 1
            return
        }
        switch msg.kind {
        case .notification(let method, let params):
            if method == "progress" {
                let progress = EngineProgress(params: params)
                routeProgress(progress)
            } else if method == "log", let m = params?["message"]?.stringValue {
                logHandler?(m)
            }
        case .response(let rid, let error):
            guard let id = rid.intValue else { return }
            awaitingCancelAck.remove(id)
            if ignoredResponseIDs.remove(id) != nil { return }
            guard let p = pending.removeValue(forKey: id) else { return }   // late response after timeout/cancel
            if let error {
                p.continuation.resume(throwing: EngineError.fromRPC(error, method: p.method))
            } else {
                p.continuation.resume(returning: data)
            }
        case .request(let id, let method):
            // The engine must not call the app; answer with method-not-found so it doesn't hang.
            if let t = transport, let i = id.intValue {
                let err = "{\"jsonrpc\":\"2.0\",\"id\":\(i),\"error\":{\"code\":-32601,\"message\":\"app does not handle \(method.filter { $0.isLetter || $0 == "_" })\"}}\n"
                try? t.send(Data(err.utf8))
            }
        }
    }

    private func routeProgress(_ progress: EngineProgress) {
        var targetID: Int?
        if let rid = progress.requestID, pending[rid] != nil {
            targetID = rid
        } else {
            // Without an explicit request id, attribute to the single streaming request in flight.
            let streaming = pending.filter { $0.value.onProgress != nil }
            if streaming.count == 1 { targetID = streaming.first?.key }
            else if let newest = streaming.keys.max() { targetID = newest }
        }
        guard let id = targetID, var p = pending[id] else { return }
        if p.resetsOnProgress {
            p.deadline = Date().addingTimeInterval(p.timeout)
            pending[id] = p
        }
        p.onProgress?(progress)
    }

    private func failAll(_ error: Error) {
        let all = pending
        pending.removeAll()
        ignoredResponseIDs.removeAll()
        for (_, p) in all { p.continuation.resume(throwing: error) }
    }

    // MARK: Timeouts

    private func scheduleTimeoutCheck(id: Int) {
        Task { [weak self] in
            while true {
                guard let self else { return }
                guard let deadline = await self.deadline(for: id) else { return }
                let remaining = deadline.timeIntervalSinceNow
                if remaining <= 0 {
                    await self.expire(id)
                    return
                }
                let ns = UInt64(min(remaining, 3600) * 1_000_000_000) + 1_000_000
                try? await Task.sleep(nanoseconds: ns)
            }
        }
    }

    private func deadline(for id: Int) -> Date? { pending[id]?.deadline }

    private func expire(_ id: Int) {
        guard let p = pending[id], p.deadline <= Date() else { return }
        pending[id] = nil
        ignoredResponseIDs.insert(id)
        p.continuation.resume(throwing: EngineError.timeout(method: p.method, seconds: p.timeout))
        if p.hardCancel {
            // A streaming job that went silent is presumed stuck: ask it to stop, then recycle the process.
            sendCancel(for: id)
            scheduleHardCancel(id: id)
        }
    }

    // MARK: Cancellation

    /// Cancels an in-flight request: the caller is released immediately, the engine is asked to
    /// stop (`cancel {request_id}`), and if it keeps working past the grace period the process
    /// is restarted so the next request is not blocked behind abandoned work.
    public func cancelRequest(_ id: Int) {
        guard let p = pending.removeValue(forKey: id) else { return }
        ignoredResponseIDs.insert(id)
        p.continuation.resume(throwing: CancellationError())
        sendCancel(for: id)
        if p.hardCancel { scheduleHardCancel(id: id) }
    }

    private func sendCancel(for id: Int) {
        guard let t = transport else { return }
        let cancelID = nextID
        nextID += 1
        ignoredResponseIDs.insert(cancelID)
        if let line = try? JSONRPC.encodeLine(id: cancelID, method: "cancel", params: ["request_id": .int(id)]) {
            try? t.send(line)
        }
    }

    private func scheduleHardCancel(id: Int) {
        awaitingCancelAck.insert(id)
        let gen = generation
        let grace = configuration.cancelGracePeriod
        Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(grace * 1_000_000_000))
            await self?.enforceCancel(id: id, generation: gen)
        }
    }

    private func enforceCancel(id: Int, generation gen: Int) {
        guard gen == generation, awaitingCancelAck.contains(id) else { return }
        awaitingCancelAck.remove(id)
        logHandler?("engine did not acknowledge cancel of request \(id) within \(configuration.cancelGracePeriod)s; restarting engine")
        // Restart without counting against the crash-loop budget (this is user-initiated).
        if let t = transport {
            transport = nil
            draining[generation] = t
            generation += 1
            failAll(EngineError.cancelled)
            t.terminate(grace: 0.5)   // unresponsive: don't wait long
            setState(.stopped)
        }
        // The process we just recycled must not count against the crash-loop budget.
        if !restartTimes.isEmpty { restartTimes.removeLast() }
    }

    /// Waits until every request cancelled so far has been acknowledged by the engine (its final `-32800`
    /// response arrived) and every engine process stopped or recycled because of an unacknowledged cancel has
    /// exited — i.e. nothing is still writing into an analysis folder. Returns false on timeout.
    public func waitUntilCancellationsSettled(timeout: TimeInterval) async -> Bool {
        let deadline = Date().addingTimeInterval(timeout)
        while !(awaitingCancelAck.isEmpty && draining.isEmpty) {
            if Date() >= deadline { return false }
            try? await Task.sleep(nanoseconds: 50_000_000)
        }
        return true
    }

    /// True while a cancelled request has not been acknowledged or a stopped process has not exited.
    public var hasUnsettledCancellations: Bool { !(awaitingCancelAck.isEmpty && draining.isEmpty) }

    /// Number of requests awaiting a response (for tests/diagnostics).
    public var pendingCount: Int { pending.count }

    private func setState(_ s: EngineState) {
        state = s
        for o in stateObservers.values { o(s) }
    }
}
