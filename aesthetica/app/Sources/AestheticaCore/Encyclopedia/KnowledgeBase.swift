import Foundation

/// The prebuilt offline knowledge base (`knowledge/index.json` + `knowledge/search_index.json`, produced by
/// scripts/build_knowledge.py; format in knowledge/README.md).
public struct KnowledgeSource: Equatable, Sendable, Identifiable {
    public var id: String
    public var area: String?
    public var citation: String
    public var url: String?
    public var doi: String?
    public var year: Int?

    /// Link to open: URL, else the DOI resolver.
    public var link: URL? {
        if let u = url, let url = URL(string: u), url.scheme?.hasPrefix("http") == true { return url }
        if let d = doi, !d.isEmpty { return URL(string: "https://doi.org/\(d)") }
        return nil
    }
}

public struct KnowledgeArticle: Equatable, Sendable, Identifiable {
    public var id: String
    public var slug: String
    public var title: String
    public var category: String
    public var evidenceClasses: [Int]
    public var summary: String?
    public var bodyMarkdown: String
    public var sources: [KnowledgeSource]
    public var relatedMeasurements: [String]
    public var relatedArticles: [String]
    public var keywords: [String]
    public var lastReviewed: String?
    public var generated: Bool
}

public struct KnowledgeCategory: Equatable, Sendable, Identifiable {
    public var id: String
    public var title: String
    public var count: Int

    public init(id: String, title: String, count: Int) {
        self.id = id
        self.title = title
        self.count = count
    }
}

public struct KnowledgeBase: Sendable {
    public let articles: [KnowledgeArticle]
    public let categories: [KnowledgeCategory]
    /// E-class → (code, label, description) from the index.
    public let evidenceClassInfo: [Int: (code: String, label: String, description: String)]
    private let byID: [String: Int]
    private let bySlug: [String: Int]
    private let search: SearchIndex?

    public init(index: Data, searchIndex: Data?) throws {
        let v = try ContractDecoder.decode(JSONValue.self, from: index)
        guard let list = v["articles"]?.arrayValue else {
            throw DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "index.json has no articles"))
        }
        var arts: [KnowledgeArticle] = []
        arts.reserveCapacity(list.count)
        for a in list {
            guard let id = a["id"]?.stringValue else { continue }
            func strings(_ k: String) -> [String] { (a[k]?.arrayValue ?? []).compactMap { $0.stringValue } }
            let sources: [KnowledgeSource] = (a["sources"]?.arrayValue ?? []).compactMap { s in
                guard let sid = s["id"]?.stringValue else { return nil }
                return KnowledgeSource(id: sid, area: s["area"]?.stringValue,
                                       citation: s["citation"]?.stringValue ?? sid,
                                       url: s["url"]?.stringValue, doi: s["doi"]?.stringValue, year: s["year"]?.intValue)
            }
            arts.append(KnowledgeArticle(
                id: id, slug: a["slug"]?.stringValue ?? id.split(separator: "/").last.map(String.init) ?? id,
                title: a["title"]?.stringValue ?? id, category: a["category"]?.stringValue ?? "other",
                evidenceClasses: (a["evidence_classes"]?.arrayValue ?? []).compactMap { $0.intValue }.filter { (1...5).contains($0) },
                summary: a["summary"]?.stringValue, bodyMarkdown: a["body_markdown"]?.stringValue ?? "",
                sources: sources, relatedMeasurements: strings("related_measurements"),
                relatedArticles: strings("related_articles"), keywords: strings("keywords"),
                lastReviewed: a["last_reviewed"]?.stringValue, generated: a["generated"]?.boolValue ?? false))
        }
        articles = arts
        var ids: [String: Int] = [:], slugs: [String: Int] = [:]
        for (i, a) in arts.enumerated() { ids[a.id] = i; if slugs[a.slug] == nil { slugs[a.slug] = i } }
        byID = ids
        bySlug = slugs
        var cats: [KnowledgeCategory] = (v["categories"]?.arrayValue ?? []).compactMap { c in
            guard let id = c["id"]?.stringValue else { return nil }
            return KnowledgeCategory(id: id, title: c["title"]?.stringValue ?? id, count: c["n_articles"]?.intValue ?? 0)
        }
        let known = Set(cats.map { $0.id })
        for cat in Set(arts.map { $0.category }).subtracting(known).sorted() {
            cats.append(KnowledgeCategory(id: cat, title: cat.replacingOccurrences(of: "_", with: " ").capitalizedFirst,
                                          count: arts.filter { $0.category == cat }.count))
        }
        categories = cats
        var info: [Int: (code: String, label: String, description: String)] = [:]
        for (k, e) in v["evidence_classes"]?.objectValue ?? [:] {
            if let n = Int(k) {
                info[n] = (code: e["code"]?.stringValue ?? "E\(n)", label: e["label"]?.stringValue ?? "",
                           description: e["description"]?.stringValue ?? "")
            }
        }
        evidenceClassInfo = info
        search = searchIndex.flatMap { try? SearchIndex(data: $0) }
    }

    /// Loads `<dir>/index.json` (+ `search_index.json`).
    public static func load(directory dir: URL) -> KnowledgeBase? {
        guard let index = try? Data(contentsOf: dir.appendingPathComponent("index.json")) else { return nil }
        let search = try? Data(contentsOf: dir.appendingPathComponent("search_index.json"))
        return try? KnowledgeBase(index: index, searchIndex: search)
    }

    /// Candidate folders: app bundle `Resources/knowledge`, installed engine `knowledge/`, dev checkout.
    public static func defaultDirectories(bundleResources: URL?, paths: AppPaths,
                                          environment: [String: String] = ProcessInfo.processInfo.environment) -> [URL] {
        var out: [URL] = []
        if let r = bundleResources { out.append(r.appendingPathComponent("knowledge", isDirectory: true)) }
        out.append(paths.knowledgeDir)
        if let dev = environment["AESTHETICA_DEV_ROOT"] { out.append(URL(fileURLWithPath: dev).appendingPathComponent("knowledge")) }
        return out
    }

    public func article(_ idOrSlug: String) -> KnowledgeArticle? {
        if let i = byID[idOrSlug] { return articles[i] }
        if let i = bySlug[idOrSlug] { return articles[i] }
        return nil
    }

    /// The generated article for a result measurement (`measurement/<id>`).
    public func article(forMeasurement id: String) -> KnowledgeArticle? { article("measurement/\(id)") }

    public var hasSearchIndex: Bool { search != nil }

    /// Ranked search. Uses the precomputed BM25 postings; falls back to a substring match without them.
    public func search(_ query: String, limit: Int = 60) -> [KnowledgeArticle] {
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return articles }
        if let search {
            let ids = search.rank(q, limit: limit)
            return ids.compactMap { byID[$0].map { articles[$0] } }
        }
        let lower = q.lowercased()
        return articles.filter { $0.title.lowercased().contains(lower) || ($0.summary ?? "").lowercased().contains(lower) }
    }

    // MARK: Citations

    /// Replaces inline citations `[id]` / `[id1, id2]` (ids of the article's sources, optionally
    /// `area:id`) by reference numbers `[1]`, `[1, 2]` in order of first appearance. Markdown links
    /// `[text](url)` and unknown bracket groups are left untouched.
    public static func resolveCitations(in markdown: String, sources: [KnowledgeSource]) -> (markdown: String, cited: [KnowledgeSource]) {
        var lookup: [String: KnowledgeSource] = [:]
        for s in sources {
            lookup[s.id] = s
            if let a = s.area { lookup["\(a):\(s.id)"] = s }
        }
        guard !lookup.isEmpty, let re = try? NSRegularExpression(pattern: #"\[([^\[\]\n]{1,400})\](?!\()"#) else {
            return (markdown, [])
        }
        let ns = markdown as NSString
        var order: [String] = []
        var number: [String: Int] = [:]
        var out = ""
        var last = 0
        for m in re.matches(in: markdown, range: NSRange(location: 0, length: ns.length)) {
            let inner = ns.substring(with: m.range(at: 1))
            let ids = inner.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }
            guard !ids.isEmpty, ids.allSatisfy({ lookup[$0] != nil }) else { continue }
            var nums: [Int] = []
            for id in ids {
                let key = lookup[id]!.id
                if number[key] == nil { order.append(key); number[key] = order.count }
                nums.append(number[key]!)
            }
            out += ns.substring(with: NSRange(location: last, length: m.range.location - last))
            out += "[" + nums.map(String.init).joined(separator: ", ") + "]"
            last = m.range.location + m.range.length
        }
        out += ns.substring(from: last)
        let byID = Dictionary(sources.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        return (out, order.compactMap { byID[$0] })
    }
}

/// Precomputed inverted index (`aesthetica.knowledge.search/1`).
struct SearchIndex: Sendable {
    let docs: [String]
    let terms: [String: [(doc: Int, weight: Double)]]
    let sortedTerms: [String]
    let stopwords: Set<String>
    let minLength: Int
    let keepSingleDigits: Bool

    private struct File: Decodable {
        struct Tokenizer: Decodable {
            var min_length: Int?
            var keep_single_digits: Bool?
            var stopwords: [String]?
        }
        var docs: [String]
        var terms: [String: [[Double]]]
        var tokenizer: Tokenizer?
    }

    init(data: Data) throws {
        let f = try JSONDecoder().decode(File.self, from: data)
        docs = f.docs
        var t: [String: [(doc: Int, weight: Double)]] = [:]
        t.reserveCapacity(f.terms.count)
        for (k, postings) in f.terms {
            t[k] = postings.compactMap { p in p.count >= 2 ? (doc: Int(p[0]), weight: p[1]) : nil }
        }
        terms = t
        sortedTerms = t.keys.sorted()
        stopwords = Set(f.tokenizer?.stopwords ?? [])
        minLength = f.tokenizer?.min_length ?? 2
        keepSingleDigits = f.tokenizer?.keep_single_digits ?? true
    }

    /// NFKD → drop combining marks → lowercase → split on [^a-z0-9]+ → length / digit / stopword filters.
    func tokenize(_ text: String) -> [String] {
        let decomposed = text.decomposedStringWithCompatibilityMapping
        var cleaned = String.UnicodeScalarView()
        for u in decomposed.unicodeScalars {
            switch u.properties.generalCategory {
            case .nonspacingMark, .spacingMark, .enclosingMark: continue
            default: cleaned.append(u)
            }
        }
        let lower = String(cleaned).lowercased()
        var tokens: [String] = []
        var current = ""
        func flush() {
            defer { current = "" }
            guard !current.isEmpty else { return }
            if current.count < minLength && !(keepSingleDigits && current.allSatisfy { $0.isASCII && $0.isNumber }) { return }
            if stopwords.contains(current) { return }
            tokens.append(current)
        }
        for ch in lower {
            if ch.isASCII && (ch.isLetter || ch.isNumber) { current.append(ch) } else { flush() }
        }
        flush()
        return tokens
    }

    /// Article ids ranked by summed posting weights; the last token also matches as a prefix (type-ahead).
    func rank(_ query: String, limit: Int) -> [String] {
        let tokens = tokenize(query)
        guard !tokens.isEmpty else { return [] }
        var score: [Int: Double] = [:]
        for t in tokens {
            for p in terms[t] ?? [] { score[p.doc, default: 0] += p.weight }
        }
        if let lastToken = tokens.last, !query.hasSuffix(" ") {
            // Prefix expansion over the sorted vocabulary (binary search for the first candidate).
            var lo = 0, hi = sortedTerms.count
            while lo < hi { let mid = (lo + hi) / 2; if sortedTerms[mid] < lastToken { lo = mid + 1 } else { hi = mid } }
            var i = lo, expanded = 0
            while i < sortedTerms.count, sortedTerms[i].hasPrefix(lastToken), expanded < 30 {
                if sortedTerms[i] != lastToken {
                    for p in terms[sortedTerms[i]] ?? [] { score[p.doc, default: 0] += 0.5 * p.weight }
                    expanded += 1
                }
                i += 1
            }
        }
        return score.sorted { $0.value != $1.value ? $0.value > $1.value : $0.key < $1.key }
            .prefix(limit).compactMap { docs.indices.contains($0.key) ? docs[$0.key] : nil }
    }
}
