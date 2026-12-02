import XCTest
@testable import AestheticaCore

/// EngineClient against an in-memory transport (deterministic, no subprocess).
final class EngineClientTests: XCTestCase {
    private func makeClient(_ transport: FakeTransport, configure: ((inout EngineClient.Configuration) -> Void)? = nil) -> EngineClient {
        var config = EngineClient.Configuration()
        config.defaultTimeout = 2
        config.cancelGracePeriod = 0.3
        configure?(&config)
        return EngineClient(configuration: config, transportFactory: { transport })
    }

    func testPingRoundTrip() async throws {
        let t = FakeTransport()
        t.onSend = { req, tr in
            guard req["method"] == "ping", let id = req["id"]?.intValue else { return }
            tr.emitJSON(#"{"jsonrpc":"2.0","id":\#(id),"result":{"version":"0.1.0","models_ok":true,"registry_ok":false,"extra":1}}"#)
        }
        let client = makeClient(t)
        let info = try await client.ping()
        XCTAssertEqual(info.version, "0.1.0")
        XCTAssertEqual(info.modelsOK, true)
        XCTAssertEqual(info.registryOK, false)
        XCTAssertFalse(info.isHealthy)
        XCTAssertEqual(info.details["extra"], .int(1))
        let state = await client.state
        XCTAssertEqual(state, .running(pid: 4242))
        XCTAssertEqual(t.sent.first?["jsonrpc"], "2.0")
    }

    func testRequestFramingIsOneLine() throws {
        let line = try JSONRPC.encodeLine(id: 7, method: "analyze", params: ["text": "a\nb"])
        XCTAssertEqual(line.last, 0x0A)
        XCTAssertEqual(line.filter { $0 == 0x0A }.count, 1)
        let v = try JSONDecoder().decode(JSONValue.self, from: line.dropLast())
        XCTAssertEqual(v["params"]?["text"], "a\nb")
        XCTAssertEqual(v["id"], 7)
    }

    func testProgressStreamingAndResult() async throws {
        let t = FakeTransport()
        t.onSend = { req, tr in
            guard req["method"] == "analyze", let id = req["id"]?.intValue else { return }
            XCTAssertEqual(req["params"]?["options"]?["sex_presentation"], "unspecified")
            XCTAssertEqual(req["params"]?["options"]?["tta"], 8, "validated default: 8 TTA passes")
            XCTAssertEqual(req["params"]?["options"]?["user_prefs"]?["budget"], "low")
            DispatchQueue.global().async {
                tr.emitJSON(#"{"jsonrpc":"2.0","method":"progress","params":{"request_id":\#(id),"stage":"detect_faces","fraction":0.25}}"#)
                tr.emitJSON(#"{"jsonrpc":"2.0","method":"progress","params":{"stage":"measure","fraction":1.7,"message":"m"}}"#)
                tr.emitJSON(#"{"jsonrpc":"2.0","id":\#(id),"result":{"schema_version":"1.0","status":"complete","measurements":[{"id":"a","value":NaN}]}}"#)
            }
        }
        let client = makeClient(t)
        let progress = Collector<EngineProgress>()
        var options = AnalyzeOptions(outputDirectory: URL(fileURLWithPath: "/tmp/x"))
        options.budget = .low
        let response = try await client.analyze(inputs: [URL(fileURLWithPath: "/tmp/a.jpg")], options: options) { progress.append($0) }
        XCTAssertEqual(response.result.status, .complete)
        XCTAssertNil(response.result.measurements.first?.value)
        XCTAssertEqual(progress.values.map { $0.stage }, ["detect_faces", "measure"])
        XCTAssertEqual(progress.values.last?.fraction, 1.0)          // clamped
        XCTAssertEqual(progress.values.first?.stageTitle, "Detect faces")
        XCTAssertFalse(response.rawResult.isEmpty)
    }

    func testMethodNotFoundMapsToFeatureUnavailable() async throws {
        let t = FakeTransport()
        t.onSend = { req, tr in
            guard let id = req["id"]?.intValue else { return }
            tr.emitJSON(#"{"jsonrpc":"2.0","id":\#(id),"error":{"code":-32601,"message":"Method not found"}}"#)
        }
        let client = makeClient(t)
        do {
            _ = try await client.photoLab(paths: [])
            XCTFail("expected error")
        } catch let e as EngineError {
            XCTAssertTrue(e.isFeatureUnavailable)
        }
    }

    func testNotImplementedErrorMapsToFeatureUnavailable() {
        let e = EngineError.fromRPC(RPCErrorObject(code: -32000, message: "boom", data: ["type": "NotImplementedError"]), method: "simulate")
        XCTAssertTrue(e.isFeatureUnavailable)
        let e2 = EngineError.fromRPC(RPCErrorObject(code: -32000, message: "corrupted image", data: ["kind": "corrupted"]), method: "analyze")
        XCTAssertEqual(e2, .rpc(code: -32000, message: "corrupted image", data: ["kind": "corrupted"]))
        XCTAssertEqual(e2.errorDescription, "corrupted image (corrupted)")
    }

    func testTimeout() async throws {
        let t = FakeTransport()   // never answers
        let client = makeClient(t) { $0.defaultTimeout = 0.2 }
        let start = Date()
        do {
            _ = try await client.callRaw("export", params: nil)
            XCTFail("expected timeout")
        } catch let e as EngineError {
            guard case .timeout(let m, _) = e else { return XCTFail("\(e)") }
            XCTAssertEqual(m, "export")
        }
        XCTAssertLessThan(Date().timeIntervalSince(start), 2)
        let pending = await client.pendingCount
        XCTAssertEqual(pending, 0)
    }

    func testProgressExtendsInactivityTimeout() async throws {
        let t = FakeTransport()
        t.onSend = { req, tr in
            guard req["method"] == "analyze", let id = req["id"]?.intValue else { return }
            DispatchQueue.global().async {
                // 6 progress messages 0.1 s apart = 0.6 s total, beyond the 0.25 s inactivity limit.
                for i in 0..<6 {
                    Thread.sleep(forTimeInterval: 0.1)
                    tr.emitJSON(#"{"jsonrpc":"2.0","method":"progress","params":{"request_id":\#(id),"stage":"s\#(i)","fraction":0.1}}"#)
                }
                tr.emitJSON(#"{"jsonrpc":"2.0","id":\#(id),"result":{"status":"complete"}}"#)
            }
        }
        let client = makeClient(t) { $0.analyzeInactivityTimeout = 0.25 }
        let r = try await client.analyze(inputs: [], options: AnalyzeOptions(outputDirectory: URL(fileURLWithPath: "/tmp"))) { _ in }
        XCTAssertEqual(r.result.status, .complete)
    }

    func testCrashFailsPendingAndNextCallRestarts() async throws {
        let made = Collector<Int>()
        let transports = [FakeTransport(pid: 1), FakeTransport(pid: 2)]
        transports[0].onSend = { req, tr in
            tr.emitEvent(.stderr("Traceback: boom"))
            tr.emitEvent(.exited(status: 1))
        }
        transports[1].onSend = { req, tr in
            guard let id = req["id"]?.intValue else { return }
            tr.emitJSON(#"{"jsonrpc":"2.0","id":\#(id),"result":{"version":"2"}}"#)
        }
        var config = EngineClient.Configuration()
        config.defaultTimeout = 2
        let client = EngineClient(configuration: config) {
            let t = transports[min(made.values.count, 1)]
            made.append(1)
            return t
        }
        do {
            _ = try await client.ping()
            XCTFail("expected crash error")
        } catch let e as EngineError {
            guard case .terminated(let status, let tail) = e else { return XCTFail("\(e)") }
            XCTAssertEqual(status, 1)
            XCTAssertTrue(tail.contains("boom"))
            XCTAssertNotNil(e.recoverySuggestion)
        }
        let crashedState = await client.state
        XCTAssertEqual(crashedState, .crashed(status: 1))
        let info = try await client.ping()
        XCTAssertEqual(info.version, "2")
        let log = await client.recentLog()
        XCTAssertEqual(log, ["Traceback: boom"])
    }

    func testRestartLimit() async throws {
        let client = EngineClient(configuration: {
            var c = EngineClient.Configuration(); c.maxRestarts = 2; c.restartWindow = 60; return c
        }()) {
            let t = FakeTransport()
            t.onSend = { _, tr in tr.emitEvent(.exited(status: 9)) }
            return t
        }
        for _ in 0..<2 { _ = try? await client.ping() }
        do {
            _ = try await client.ping()
            XCTFail("expected restart limit")
        } catch let e as EngineError {
            guard case .restartLimitReached = e else { return XCTFail("\(e)") }
        }
        // A user-initiated restart clears the guard.
        try await client.restart()
        let s = await client.state
        if case .running = s {} else { XCTFail("expected running, got \(s)") }
    }

    func testCancellationSendsCancelAndReleasesCaller() async throws {
        let t = FakeTransport()   // analyze never answers; cancel is never acknowledged
        let client = makeClient(t)
        let task = Task {
            try await client.analyze(inputs: [], options: AnalyzeOptions(outputDirectory: URL(fileURLWithPath: "/tmp"))) { _ in }
        }
        let sent = await waitUntil { t.sentMethods.contains("analyze") }
        XCTAssertTrue(sent)
        task.cancel()
        do {
            _ = try await task.value
            XCTFail("expected cancellation")
        } catch is CancellationError {
        } catch {
            XCTFail("unexpected \(error)")
        }
        let cancelSent = await waitUntil { t.sentMethods.contains("cancel") }
        XCTAssertTrue(cancelSent)
        let cancelReq = t.sent.first { $0["method"] == "cancel" }
        XCTAssertEqual(cancelReq?["params"]?["request_id"], t.sent.first?["id"])
        // Not acknowledged within the grace period → engine is recycled.
        let recycled = await waitUntil(timeout: 3) { t.terminated }
        XCTAssertTrue(recycled)
    }

    func testLateAndUnknownLinesAreIgnored() async throws {
        let t = FakeTransport()
        t.onSend = { req, tr in
            guard let id = req["id"]?.intValue else { return }
            tr.emitJSON("not json at all")
            tr.emitJSON(#"{"jsonrpc":"2.0","id":99999,"result":1}"#)
            tr.emitJSON(#"{"jsonrpc":"2.0","method":"log","params":{"message":"hello"}}"#)
            tr.emitJSON(#"{"jsonrpc":"2.0","id":\#(id),"result":"/tmp/out.pdf"}"#)
        }
        let client = makeClient(t)
        let logs = Collector<String>()
        await client.setLogHandler { logs.append($0) }
        let path = try await client.export(analysisDirectory: URL(fileURLWithPath: "/tmp"), format: .pdf, privacy: ExportPrivacy())
        XCTAssertEqual(path, "/tmp/out.pdf")
        let unparsable = await client.unparsableStdoutLines
        XCTAssertEqual(unparsable, 1)
        XCTAssertEqual(logs.values, ["hello"])
    }

    func testLaunchFailureReportsUnavailable() async {
        let t = FakeTransport()
        t.failStart = true
        let client = makeClient(t)
        do {
            _ = try await client.ping()
            XCTFail("expected failure")
        } catch let e as EngineError {
            guard case .launchFailed = e else { return XCTFail("\(e)") }
        } catch { XCTFail("\(error)") }
        let s = await client.state
        if case .unavailable = s {} else { XCTFail("\(s)") }
    }

    func testResultExtractorScalarsAndObjects() throws {
        let s = try RPCResultExtractor.resultData(fromResponseLine: Data(#"{"jsonrpc":"2.0","id":1,"result":"a/b.pdf"}"#.utf8))
        XCTAssertEqual(try JSONDecoder().decode(String.self, from: s), "a/b.pdf")
        let n = try RPCResultExtractor.resultData(fromResponseLine: Data(#"{"jsonrpc":"2.0","id":1,"result":null}"#.utf8))
        XCTAssertEqual(String(decoding: n, as: UTF8.self), "null")
        let o = try RPCResultExtractor.resultData(fromResponseLine: Data(#"{"jsonrpc":"2.0","id":1,"result":{"x":[1,2]}}"#.utf8))
        XCTAssertEqual(try JSONDecoder().decode(JSONValue.self, from: o), ["x": [1, 2]])
    }

    func testLineBufferHandlesChunksAndCRLF() {
        var b = LineBuffer()
        XCTAssertEqual(b.append(Data("{\"a\":".utf8)), [])
        XCTAssertEqual(b.append(Data("1}\r\n\n  \n{\"b\"".utf8)).map { String(decoding: $0, as: UTF8.self) }, ["{\"a\":1}"])
        XCTAssertEqual(b.append(Data(":2}\n{\"c\":3}".utf8)).map { String(decoding: $0, as: UTF8.self) }, ["{\"b\":2}"])
        XCTAssertEqual(b.flush().map { String(decoding: $0, as: UTF8.self) }, "{\"c\":3}")
        XCTAssertNil(b.flush())
    }

    func testLandmarkOverridesWireShape() throws {
        var o = LandmarkOverrides()
        o.set(inputID: "img0", index: 33, x: 10.5, y: 20)
        o.set(inputID: "img0", index: 263, x: 1, y: 2)
        o.remove(inputID: "img0", index: 263)
        XCTAssertEqual(o.json, ["img0": ["33": [10.5, 20.0]]])
        XCTAssertEqual(o.count, 1)
        let data = try JSONEncoder().encode(o)
        let back = try JSONDecoder().decode(LandmarkOverrides.self, from: data)
        XCTAssertEqual(back, o)
        XCTAssertEqual(back.point(inputID: "img0", index: 33)?.x, 10.5)
        o.remove(inputID: "img0", index: 33)
        XCTAssertTrue(o.isEmpty)
    }

    func testRecomputePatchIsAppliedOnTopOfOriginal() throws {
        let original = try Fixtures.sampleResult()
        let patch = #"{"measurements":[{"id":"canthal_tilt","name":"Canthal tilt","value":5.0,"manual_override":true,"status":"measured","reliability":"high"}],"changed_measurements":["canthal_tilt"]}"#
        let resp = try RecomputeResponse(raw: Data(patch.utf8))
        XCTAssertNil(resp.fullResult)
        let corrected = resp.applied(to: original)
        XCTAssertEqual(corrected.measurement("canthal_tilt")?.value, 5.0)
        XCTAssertEqual(corrected.measurement("nasal_width_ratio")?.value, 1.08)
        XCTAssertEqual(corrected.measurements.count, original.measurements.count)
        XCTAssertEqual(OverlayGeometry.modifiedMeasurementIDs(original: original, corrected: corrected), ["canthal_tilt"])
        // A full result replaces the original entirely.
        let full = try RecomputeResponse(raw: Fixtures.data("withheld_result.json"))
        XCTAssertNotNil(full.fullResult)
        XCTAssertEqual(full.applied(to: original).status, .qualitativeOnly)
    }
}

final class EngineErrorMappingTests: XCTestCase {
    func testEngineSpecificCodes() {
        XCTAssertEqual(EngineError.fromRPC(RPCErrorObject(code: -32800, message: "request cancelled"), method: "analyze"), .cancelled)
        XCTAssertTrue(EngineError.fromRPC(RPCErrorObject(code: -32004, message: "export not implemented"), method: "export").isFeatureUnavailable)
        let input = EngineError.fromRPC(RPCErrorObject(code: -32001, message: "bad jpeg",
                                                      data: ["type": "InputError", "code": "corrupted", "message": "bad jpeg"]), method: "analyze")
        XCTAssertEqual(input.errorDescription, "A photo appears to be damaged and could not be decoded. (bad jpeg)")
        let model = EngineError.fromRPC(RPCErrorObject(code: -32002, message: "face_landmarker.task missing"), method: "analyze")
        XCTAssertTrue(model.errorDescription?.contains("Install / Repair") == true)
    }
}
