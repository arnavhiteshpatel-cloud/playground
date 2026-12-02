import Foundation

/// Simulation kinds and parameter specs as reported by the engine (`simulate {kind: "capabilities"}`,
/// engine/aesthetica/simulate/dispatch.py). The UI is built from this: real ranges and choices, and kinds,
/// choices or parameters the engine marks unavailable are hidden.
public struct SimulationCapabilities: Decodable, Equatable, Sendable {
    public struct Param: Equatable, Sendable, Identifiable {
        public enum Kind: String, Sendable { case float, int, bool, enumeration, color, string, list, unknown }
        public var name: String
        public var kind: Kind
        public var defaultValue: JSONValue?
        public var help: String?
        /// Choices the engine can actually render (unavailable ones removed).
        public var choices: [String]
        /// Valid numeric range (narrowed by availability limits such as `max_length_mm`).
        public var range: ClosedInterval?
        public var id: String { name }

        public var title: String { name.replacingOccurrences(of: "_", with: " ").capitalizedFirst }
    }

    public struct Kind: Equatable, Sendable, Identifiable {
        public var id: String
        public var title: String
        public var educational: Bool
        public var experimental: Bool
        public var available: Bool
        public var unavailableReason: String?
        public var params: [Param]
        /// Human-readable "not available" items (e.g. full_beard: fails the realism benchmark).
        public var notAvailable: [(item: String, reason: String)]

        public static func == (a: Kind, b: Kind) -> Bool {
            a.id == b.id && a.available == b.available && a.params == b.params && a.title == b.title
        }
    }

    public var kinds: [Kind]

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        let raw = c.json("kinds")?.objectValue ?? [:]
        kinds = raw.keys.sorted().compactMap { SimulationCapabilities.parseKind(id: $0, raw[$0]!) }
            .sorted { SimulationCapabilities.order($0.id) < SimulationCapabilities.order($1.id) }
    }

    public static func decode(from data: Data) throws -> SimulationCapabilities {
        try ContractDecoder.decode(SimulationCapabilities.self, from: data)
    }

    /// Kinds the Style Lab offers: available, and not the multi-step `combo`.
    public var offeredKinds: [Kind] { kinds.filter { $0.available && $0.id != "combo" && !$0.params.isEmpty } }

    public func kind(_ id: String) -> Kind? { kinds.first { $0.id == id } }

    static let preferredOrder = ["hair_colour", "glasses", "facial_hair", "brows", "makeup", "hairstyle", "geometry_warp"]
    static func order(_ id: String) -> Int { preferredOrder.firstIndex(of: id) ?? preferredOrder.count }

    static func parseKind(id: String, _ v: JSONValue) -> Kind? {
        guard v.objectValue != nil else { return nil }
        let availability = v["availability"]
        var available = v["available"]?.boolValue ?? true
        if availability?["available"]?.boolValue == false { available = false }
        var notAvailable: [(item: String, reason: String)] = []
        for (k, r) in availability?["not_available"]?.objectValue ?? [:] {
            notAvailable.append((item: k, reason: r.stringValue ?? r.displayString))
        }
        notAvailable.sort { $0.item < $1.item }
        let blocked = Set(notAvailable.map { $0.item })
        var params: [Param] = []
        for p in v["params"]?.arrayValue ?? [] {
            guard let name = p["name"]?.stringValue else { continue }
            let type = p["type"]?.stringValue ?? ""
            let kind: Param.Kind
            switch type {
            case "float": kind = .float
            case "int": kind = .int
            case "bool": kind = .bool
            case "enum": kind = .enumeration
            case "color": kind = .color
            case "str", "string": kind = .string
            case "list": kind = .list
            default: kind = .unknown
            }
            // Free-text and list parameters (generative prompts, combo steps) are not offered, except the
            // measurement picker of the educational geometry warp.
            if kind == .list || kind == .unknown { continue }
            if kind == .string && name != "measurement_id" { continue }
            var choices = (p["choices"]?.arrayValue ?? []).compactMap { $0.stringValue }
            if !blocked.isEmpty { choices.removeAll { blocked.contains($0) } }
            // An explicit "<name>s_available" / "styles_available" list wins when present.
            if let avail = (availability?["\(name)s_available"] ?? (name == "style" ? availability?["styles_available"] : nil))?.arrayValue {
                let allowed = Set(avail.compactMap { $0.stringValue?.split(separator: " ").first.map(String.init) })
                if !allowed.isEmpty { choices.removeAll { !allowed.contains($0) } }
            }
            var range = p["range"].flatMap(ClosedInterval.init(json:))
            if let r = range, let maxLimit = availability?["max_\(name)"]?.doubleValue, maxLimit < r.hi {
                range = ClosedInterval(lo: r.lo, hi: max(r.lo, maxLimit))
            }
            if kind == .enumeration && choices.isEmpty { continue }
            params.append(Param(name: name, kind: kind, defaultValue: p["default"].flatMap { $0.isNull ? nil : $0 },
                                help: p["help"]?.stringValue.flatMap { $0.isEmpty ? nil : $0 },
                                choices: choices, range: range))
        }
        return Kind(id: id, title: v["title"]?.stringValue ?? id.replacingOccurrences(of: "_", with: " ").capitalizedFirst,
                    educational: v["educational"]?.boolValue ?? false, experimental: v["experimental"]?.boolValue ?? false,
                    available: available, unavailableReason: (v["reason"] ?? v["unavailable_reason"])?.stringValue,
                    params: params, notAvailable: notAvailable)
    }
}

/// Parameter values chosen in the UI → `simulate` params (only values the user set are sent; the engine
/// applies its own defaults for the rest).
public struct SimulationParamValues: Equatable, Sendable {
    public var values: [String: JSONValue] = [:]
    public init() {}

    public mutating func set(_ name: String, _ v: JSONValue?) { values[name] = v }

    public func double(_ p: SimulationCapabilities.Param) -> Double {
        if let d = values[p.name]?.doubleValue { return d }
        if let d = p.defaultValue?.doubleValue { return d }
        if let r = p.range { return min(max(0, r.lo), r.hi) }
        return 0
    }

    public func bool(_ p: SimulationCapabilities.Param) -> Bool {
        values[p.name]?.boolValue ?? p.defaultValue?.boolValue ?? false
    }

    public func choice(_ p: SimulationCapabilities.Param) -> String {
        values[p.name]?.stringValue ?? p.defaultValue?.stringValue ?? p.choices.first ?? ""
    }

    /// Clamps numbers to their ranges and drops values for unknown parameters.
    public func params(for kind: SimulationCapabilities.Kind) -> JSONValue {
        var out: [String: JSONValue] = [:]
        for p in kind.params {
            guard let v = values[p.name], !v.isNull else { continue }
            switch p.kind {
            case .float, .int:
                guard var d = v.doubleValue else { continue }
                if let r = p.range { d = min(max(d, r.lo), r.hi) }
                out[p.name] = p.kind == .int ? .int(Int(d.rounded())) : .double(d)
            case .enumeration:
                if let s = v.stringValue, p.choices.contains(s) { out[p.name] = .string(s) }
            default:
                out[p.name] = v
            }
        }
        return .object(out)
    }
}
