import Foundation

/// String-backed coding key so contract models can read snake_case keys without declaring
/// exhaustive `CodingKeys` enums (unknown keys are simply never asked for → ignored).
public struct AnyKey: CodingKey, Hashable, Sendable {
    public var stringValue: String
    public var intValue: Int?
    public init(_ string: String) { self.stringValue = string; self.intValue = nil }
    public init?(stringValue: String) { self.stringValue = stringValue; self.intValue = nil }
    public init?(intValue: Int) { self.stringValue = String(intValue); self.intValue = intValue }
}

/// Tolerant accessors. None of these throw: a missing key, `null`, or a value of the wrong type
/// yields `nil` / an empty collection. This is what lets the app keep working while the engine's
/// output evolves (fields added, renamed later, temporarily absent, or emitted with loose types).
public extension KeyedDecodingContainer where K == AnyKey {
    func value<T: Decodable>(_ type: T.Type, _ key: String) -> T? {
        let k = AnyKey(key)
        guard contains(k) else { return nil }
        if (try? decodeNil(forKey: k)) == true { return nil }
        return try? decode(T.self, forKey: k)
    }

    func json(_ key: String) -> JSONValue? {
        value(JSONValue.self, key).flatMap { $0.isNull ? nil : $0 }
    }

    /// Accepts JSON strings, numbers and booleans.
    func string(_ key: String) -> String? {
        json(key)?.stringValue
    }

    /// Accepts numbers and numeric strings; non-finite values become `nil`.
    func double(_ key: String) -> Double? {
        guard let d = json(key)?.doubleValue, d.isFinite else { return nil }
        return d
    }

    func int(_ key: String) -> Int? { json(key)?.intValue }

    func bool(_ key: String) -> Bool? { json(key)?.boolValue }

    /// Decodes an array, silently skipping elements that fail to decode. A single non-array value
    /// is treated as a one-element array when it decodes as `T`.
    func array<T: Decodable>(_ type: T.Type, _ key: String) -> [T] {
        let k = AnyKey(key)
        guard contains(k) else { return [] }
        if let wrapped = try? decode(LossyArray<T>.self, forKey: k) { return wrapped.elements }
        if let single = try? decode(T.self, forKey: k) { return [single] }
        return []
    }

    /// Array of strings; numbers are stringified, a bare string becomes a one-element array.
    func strings(_ key: String) -> [String] {
        guard let v = json(key) else { return [] }
        if let a = v.arrayValue { return a.compactMap { $0.stringValue } }
        if let s = v.stringValue { return [s] }
        return []
    }

    func doubles(_ key: String) -> [Double] {
        guard let a = json(key)?.arrayValue else { return [] }
        return a.compactMap { $0.doubleValue }.filter { $0.isFinite }
    }

    /// `[lo, hi]` pair (also accepts `{"lo":..,"hi":..}`).
    func interval(_ key: String) -> ClosedInterval? {
        guard let v = json(key) else { return nil }
        return ClosedInterval(json: v)
    }

    func object<T: Decodable>(_ type: T.Type, _ key: String) -> T? { value(T.self, key) }

    /// Dictionary with tolerant values: entries whose values fail to decode are dropped.
    func dictionary<T: Decodable>(_ type: T.Type, _ key: String) -> [String: T] {
        guard let o = json(key)?.objectValue else { return [:] }
        var out: [String: T] = [:]
        for (k, v) in o { if let t = try? v.decode(T.self) { out[k] = t } }
        return out
    }

    /// First present key among alternatives (for fields whose name is not yet settled).
    func string(_ keys: [String]) -> String? {
        for k in keys { if let s = string(k) { return s } }
        return nil
    }
}

/// Array wrapper that skips elements failing to decode instead of failing the whole array.
public struct LossyArray<T: Decodable>: Decodable {
    public var elements: [T]
    public init(from decoder: Decoder) throws {
        var c = try decoder.unkeyedContainer()
        var out: [T] = []
        if let n = c.count { out.reserveCapacity(n) }
        while !c.isAtEnd {
            let before = c.currentIndex
            if let v = try? c.decode(T.self) {
                out.append(v)
            } else {
                // Skip the offending element. If even that fails, stop (never loop forever).
                _ = try? c.decode(JSONValue.self)
                if c.currentIndex == before { break }
            }
        }
        elements = out
    }
}

/// Numeric interval `[lo, hi]` (confidence / prediction interval).
public struct ClosedInterval: Hashable, Sendable, Codable {
    public var lo: Double
    public var hi: Double
    public init(lo: Double, hi: Double) { self.lo = min(lo, hi); self.hi = max(lo, hi) }

    public init?(json: JSONValue) {
        if let a = json.arrayValue, a.count >= 2, let lo = a[0].doubleValue, let hi = a[1].doubleValue,
           lo.isFinite, hi.isFinite {
            self.init(lo: lo, hi: hi); return
        }
        if let o = json.objectValue, let lo = (o["lo"] ?? o["low"] ?? o["lower"])?.doubleValue,
           let hi = (o["hi"] ?? o["high"] ?? o["upper"])?.doubleValue, lo.isFinite, hi.isFinite {
            self.init(lo: lo, hi: hi); return
        }
        return nil
    }

    public init(from decoder: Decoder) throws {
        let v = try JSONValue(from: decoder)
        guard let i = ClosedInterval(json: v) else {
            throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "Not an interval"))
        }
        self = i
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.unkeyedContainer()
        try c.encode(lo); try c.encode(hi)
    }

    public var width: Double { hi - lo }
    public func contains(_ x: Double) -> Bool { x >= lo && x <= hi }
}

/// A string-backed "open enum": known cases are matched case-insensitively, anything else is
/// preserved verbatim so the UI can still show it (never crash on a new engine value).
/// Implemented by small structs with `static let` known values, so `switch x { case .known: … }`
/// works through `~=`/Equatable while unknown values survive decoding.
public protocol OpenEnum: Hashable, Sendable, Codable, CustomStringConvertible {
    var rawValue: String { get }
    init(rawValue: String)
}

public extension OpenEnum {
    init(from decoder: Decoder) throws {
        let v = try JSONValue(from: decoder)
        self.init(rawValue: OpenEnumNormalizer.normalize(v.stringValue ?? ""))
    }
    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        try c.encode(rawValue)
    }
    var description: String { rawValue }
    /// Human-readable label: `near_frontal` → `Near frontal`.
    var label: String {
        let s = rawValue.replacingOccurrences(of: "_", with: " ").replacingOccurrences(of: "-", with: " ")
        guard let first = s.first else { return "Unknown" }
        return first.uppercased() + s.dropFirst()
    }
}

public enum OpenEnumNormalizer {
    public static func normalize(_ s: String) -> String {
        s.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    }
}

enum JSONSanitizer {
    /// Python's `json.dumps` emits bare `NaN`, `Infinity`, `-Infinity` by default, which are not
    /// valid JSON. Replace such tokens (outside string literals) with `null`. Returns `nil` when
    /// nothing was changed.
    static func replacingNonFiniteLiterals(in data: Data) -> Data? {
        let bytes = [UInt8](data)
        var out: [UInt8] = []
        out.reserveCapacity(bytes.count)
        var inString = false
        var escaped = false
        var changed = false
        var i = 0
        let nan = Array("NaN".utf8), inf = Array("Infinity".utf8), minusInf = Array("-Infinity".utf8)
        let null = Array("null".utf8)
        func matches(_ token: [UInt8], at idx: Int) -> Bool {
            guard idx + token.count <= bytes.count else { return false }
            for j in 0..<token.count where bytes[idx + j] != token[j] { return false }
            return true
        }
        while i < bytes.count {
            let b = bytes[i]
            if inString {
                out.append(b)
                if escaped { escaped = false } else if b == UInt8(ascii: "\\") { escaped = true } else if b == UInt8(ascii: "\"") { inString = false }
                i += 1
                continue
            }
            if b == UInt8(ascii: "\"") { inString = true; out.append(b); i += 1; continue }
            if matches(minusInf, at: i) { out += null; i += minusInf.count; changed = true; continue }
            if matches(inf, at: i) { out += null; i += inf.count; changed = true; continue }
            if matches(nan, at: i) { out += null; i += nan.count; changed = true; continue }
            out.append(b)
            i += 1
        }
        return changed ? Data(out) : nil
    }
}

public enum ContractDecoder {
    /// Decodes `T` from engine JSON, retrying once with non-finite literals replaced by `null`.
    public static func decode<T: Decodable>(_ type: T.Type, from data: Data) throws -> T {
        do {
            return try JSONDecoder().decode(T.self, from: data)
        } catch {
            if let cleaned = JSONSanitizer.replacingNonFiniteLiterals(in: data) {
                return try JSONDecoder().decode(T.self, from: cleaned)
            }
            throw error
        }
    }
}
