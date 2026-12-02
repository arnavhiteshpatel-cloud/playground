import Foundation

/// JSON-RPC 2.0 message framing used between the app and the engine (`python -m aesthetica serve`).
/// Transport: one JSON object per line on stdin/stdout (UTF-8, `\n`-terminated); engine logs on stderr.
public enum JSONRPC {
    public static let version = "2.0"

    // Standard error codes.
    public static let parseError = -32700
    public static let invalidRequest = -32600
    public static let methodNotFound = -32601
    public static let invalidParams = -32602
    public static let internalError = -32603

    struct Request: Encodable {
        let jsonrpc = JSONRPC.version
        let id: Int
        let method: String
        let params: JSONValue?

        enum CodingKeys: String, CodingKey { case jsonrpc, id, method, params }
        func encode(to encoder: Encoder) throws {
            var c = encoder.container(keyedBy: CodingKeys.self)
            try c.encode(jsonrpc, forKey: .jsonrpc)
            try c.encode(id, forKey: .id)
            try c.encode(method, forKey: .method)
            if let params { try c.encode(params, forKey: .params) }
        }
    }

    /// Encodes a request as a single newline-terminated line.
    static func encodeLine(id: Int, method: String, params: JSONValue?) throws -> Data {
        let encoder = JSONEncoder()
        // No pretty printing: the framing requires one object per line. JSONEncoder escapes
        // control characters inside strings, so the payload never contains a raw newline.
        var data = try encoder.encode(Request(id: id, method: method, params: params))
        data.append(0x0A)
        return data
    }
}

/// A JSON-RPC id. The app always sends integers but accepts string ids in responses.
public enum RPCID: Hashable, Sendable, Decodable {
    case int(Int)
    case string(String)
    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let i = try? c.decode(Int.self) { self = .int(i); return }
        if let s = try? c.decode(String.self) { self = Int(s).map(RPCID.int) ?? .string(s); return }
        if let d = try? c.decode(Double.self), d.rounded() == d { self = .int(Int(d)); return }
        throw DecodingError.dataCorruptedError(in: c, debugDescription: "invalid id")
    }
    public var intValue: Int? { if case .int(let i) = self { return i }; return nil }
}

public struct RPCErrorObject: Decodable, Equatable, Sendable {
    public var code: Int
    public var message: String
    public var data: JSONValue?
    public init(code: Int, message: String, data: JSONValue? = nil) {
        self.code = code; self.message = message; self.data = data
    }
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        code = c.int("code") ?? JSONRPC.internalError
        message = c.string("message") ?? "Unknown engine error"
        data = c.json("data")
    }
}

/// Lightweight classification of an incoming line (does not decode `result`).
struct IncomingMessage {
    enum Kind {
        case response(id: RPCID, error: RPCErrorObject?)
        case notification(method: String, params: JSONValue?)
        case request(id: RPCID, method: String)   // engine → app requests are not supported
    }
    let kind: Kind

    static func parse(_ line: Data) -> IncomingMessage? {
        guard let header = try? ContractDecoder.decode(Header.self, from: line) else { return nil }
        if let method = header.method {
            if let id = header.id { return IncomingMessage(kind: .request(id: id, method: method)) }
            return IncomingMessage(kind: .notification(method: method, params: header.params))
        }
        if let id = header.id {
            return IncomingMessage(kind: .response(id: id, error: header.error))
        }
        if let err = header.error {
            // Error response with id=null (e.g. parse error on the engine side).
            return IncomingMessage(kind: .response(id: .string("null"), error: err))
        }
        return nil
    }

    private struct Header: Decodable {
        var id: RPCID?
        var method: String?
        var params: JSONValue?
        var error: RPCErrorObject?
        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: AnyKey.self)
            id = c.value(RPCID.self, "id")
            method = c.string("method")
            // Only notifications need their params here; avoid decoding large results twice.
            params = method != nil ? c.json("params") : nil
            error = c.object(RPCErrorObject.self, "error")
        }
    }
}

/// Extracts the raw `result` member of a response line as standalone JSON bytes.
enum RPCResultExtractor {
    static func resultData(fromResponseLine line: Data) throws -> Data {
        let cleaned = JSONSanitizer.replacingNonFiniteLiterals(in: line) ?? line
        guard let obj = try JSONSerialization.jsonObject(with: cleaned, options: [.fragmentsAllowed]) as? [String: Any] else {
            throw EngineError.invalidResponse("response is not a JSON object")
        }
        guard let result = obj["result"] else { return Data("null".utf8) }
        if result is NSNull { return Data("null".utf8) }
        if JSONSerialization.isValidJSONObject(result) {
            return try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys])
        }
        // Scalar result (string/number/bool): wrap and unwrap to stay portable across Foundation versions.
        let wrapped = try JSONSerialization.data(withJSONObject: ["r": result], options: [])
        let s = String(decoding: wrapped, as: UTF8.self)
        guard s.hasPrefix("{\"r\":"), s.hasSuffix("}") else { throw EngineError.invalidResponse("unexpected scalar encoding") }
        return Data(s.dropFirst(5).dropLast().utf8)
    }
}

/// Splits a byte stream into newline-delimited lines (handles partial chunks and CRLF).
public struct LineBuffer: Sendable {
    private var buffer = Data()
    /// Lines longer than this are dropped (protects against a runaway process). 256 MiB.
    public var maxLineLength = 256 * 1024 * 1024
    public private(set) var droppedOversizedLines = 0

    public init() {}

    public mutating func append(_ chunk: Data) -> [Data] {
        buffer.append(chunk)
        var lines: [Data] = []
        while let nl = buffer.firstIndex(of: 0x0A) {
            var line = buffer[buffer.startIndex..<nl]
            if line.last == 0x0D { line = line.dropLast() }
            buffer.removeSubrange(buffer.startIndex...nl)
            if !line.allSatisfy({ $0 == 0x20 || $0 == 0x09 }) { lines.append(Data(line)) }
        }
        if buffer.count > maxLineLength {
            buffer.removeAll(keepingCapacity: false)
            droppedOversizedLines += 1
        }
        return lines
    }

    /// Returns any trailing bytes not terminated by a newline (called at EOF).
    public mutating func flush() -> Data? {
        defer { buffer.removeAll() }
        let trimmed = buffer.filter { $0 != 0x0D }
        return trimmed.allSatisfy({ $0 == 0x20 || $0 == 0x09 || $0 == 0x0A }) ? nil : Data(trimmed)
    }
}
