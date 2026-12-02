import Foundation

/// Minimal YAML front matter reader for knowledge-base articles:
///
///     ---
///     title: Beard styling and jawline perception
///     evidence_class: 3
///     tags: [grooming, jaw]
///     sources:
///       - smith2019
///     ---
///
/// Supports `key: value`, inline lists `[a, b]`, block lists (`- item`), quoted strings, and
/// nested maps one level deep (flattened as `parent.child`). Anything else is kept as raw text.
public struct FrontMatter: Equatable, Sendable {
    public var values: [String: JSONValue]
    public init(values: [String: JSONValue] = [:]) { self.values = values }

    public subscript(key: String) -> JSONValue? { values[key] }

    public func string(_ keys: String...) -> String? {
        for k in keys { if let s = values[k]?.stringValue, !s.isEmpty { return s } }
        return nil
    }

    public func strings(_ keys: String...) -> [String] {
        for k in keys {
            if let a = values[k]?.arrayValue { return a.compactMap { $0.stringValue } }
            if let s = values[k]?.stringValue, !s.isEmpty {
                return s.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
            }
        }
        return []
    }

    /// Splits a document into (front matter, body). Documents without front matter return empty values.
    public static func split(_ text: String) -> (FrontMatter, String) {
        let normalized = text.replacingOccurrences(of: "\r\n", with: "\n")
        var lines = normalized.components(separatedBy: "\n")
        if lines.first?.hasPrefix("\u{FEFF}") == true { lines[0] = String(lines[0].dropFirst()) }
        guard lines.first?.trimmingCharacters(in: .whitespaces) == "---" else { return (FrontMatter(), normalized) }
        guard let end = lines.dropFirst().firstIndex(where: {
            let t = $0.trimmingCharacters(in: .whitespaces); return t == "---" || t == "..."
        }) else { return (FrontMatter(), normalized) }
        let fm = parse(lines: Array(lines[1..<end]))
        let body = lines[(end + 1)...].joined(separator: "\n")
        return (fm, body)
    }

    static func parse(lines: [String]) -> FrontMatter {
        var values: [String: JSONValue] = [:]
        var currentKey: String?
        var currentList: [JSONValue]?
        var parentKey: String?

        func flushList() {
            if let k = currentKey, let l = currentList { values[k] = .array(l) }
            currentList = nil
        }

        for rawLine in lines {
            if rawLine.trimmingCharacters(in: .whitespaces).isEmpty || rawLine.trimmingCharacters(in: .whitespaces).hasPrefix("#") { continue }
            let indent = rawLine.prefix { $0 == " " }.count
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            if line.hasPrefix("- ") || line == "-" {
                let item = String(line.dropFirst(1)).trimmingCharacters(in: .whitespaces)
                if currentList == nil { currentList = [] }
                currentList?.append(scalar(item))
                continue
            }
            guard let colon = line.firstIndex(of: ":") else { continue }
            let key = String(line[..<colon]).trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "\"'"))
            let rest = String(line[line.index(after: colon)...]).trimmingCharacters(in: .whitespaces)
            if indent == 0 {
                flushList()
                parentKey = nil
                if rest.isEmpty {
                    currentKey = key
                    parentKey = key
                    continue
                }
                currentKey = key
                values[key] = value(rest)
            } else if let parent = parentKey {
                flushList()
                let full = parent + "." + key
                currentKey = full
                if !rest.isEmpty { values[full] = value(rest) }
            }
        }
        flushList()
        return FrontMatter(values: values)
    }

    static func value(_ s: String) -> JSONValue {
        if s.hasPrefix("[") && s.hasSuffix("]") {
            let inner = s.dropFirst().dropLast()
            if inner.trimmingCharacters(in: .whitespaces).isEmpty { return .array([]) }
            return .array(splitInlineList(String(inner)).map { scalar($0) })
        }
        return scalar(s)
    }

    static func splitInlineList(_ s: String) -> [String] {
        var parts: [String] = []
        var current = ""
        var quote: Character?
        for ch in s {
            if let q = quote {
                if ch == q { quote = nil } else { current.append(ch) }
            } else if ch == "\"" || ch == "'" {
                quote = ch
            } else if ch == "," {
                parts.append(current.trimmingCharacters(in: .whitespaces)); current = ""
            } else {
                current.append(ch)
            }
        }
        let last = current.trimmingCharacters(in: .whitespaces)
        if !last.isEmpty { parts.append(last) }
        return parts
    }

    static func scalar(_ raw: String) -> JSONValue {
        var s = raw
        // Strip trailing comments (` # ...`) outside quotes.
        if !(s.hasPrefix("\"") || s.hasPrefix("'")), let r = s.range(of: " #") { s = String(s[..<r.lowerBound]) }
        s = s.trimmingCharacters(in: .whitespaces)
        if s.count >= 2, (s.hasPrefix("\"") && s.hasSuffix("\"")) || (s.hasPrefix("'") && s.hasSuffix("'")) {
            return .string(String(s.dropFirst().dropLast()))
        }
        switch s.lowercased() {
        case "true", "yes": return .bool(true)
        case "false", "no": return .bool(false)
        case "null", "~", "": return .null
        default: break
        }
        if let i = Int(s) { return .int(i) }
        if let d = Double(s), s.contains(".") { return .double(d) }
        return .string(s)
    }
}

/// Block-level Markdown structure. Inline formatting (bold, links, code) is left in `text` and
/// rendered by the UI with `AttributedString(markdown:)`, which handles inline syntax well but
/// ignores block structure — hence this splitter.
public enum MarkdownBlock: Equatable, Sendable {
    case heading(level: Int, text: String)
    case paragraph(String)
    case bullet(items: [String], ordered: Bool)
    case quote(String)
    case code(language: String?, text: String)
    case table(header: [String], rows: [[String]])
    case rule
}

public enum MarkdownParser {
    public static func blocks(_ markdown: String) -> [MarkdownBlock] {
        let lines = markdown.replacingOccurrences(of: "\r\n", with: "\n").components(separatedBy: "\n")
        var out: [MarkdownBlock] = []
        var paragraph: [String] = []
        var listItems: [String] = []
        var listOrdered = false
        var quoteLines: [String] = []
        var i = 0

        func flushParagraph() {
            if !paragraph.isEmpty { out.append(.paragraph(paragraph.joined(separator: " "))); paragraph = [] }
        }
        func flushList() {
            if !listItems.isEmpty { out.append(.bullet(items: listItems, ordered: listOrdered)); listItems = [] }
        }
        func flushQuote() {
            if !quoteLines.isEmpty { out.append(.quote(quoteLines.joined(separator: " "))); quoteLines = [] }
        }
        func flushAll() { flushParagraph(); flushList(); flushQuote() }

        while i < lines.count {
            let line = lines[i]
            let t = line.trimmingCharacters(in: .whitespaces)

            if t.hasPrefix("```") || t.hasPrefix("~~~") {
                flushAll()
                let fence = String(t.prefix(3))
                let lang = String(t.dropFirst(3)).trimmingCharacters(in: .whitespaces)
                var code: [String] = []
                i += 1
                while i < lines.count, !lines[i].trimmingCharacters(in: .whitespaces).hasPrefix(fence) {
                    code.append(lines[i]); i += 1
                }
                out.append(.code(language: lang.isEmpty ? nil : lang, text: code.joined(separator: "\n")))
                i += 1
                continue
            }
            if t.isEmpty { flushAll(); i += 1; continue }
            if let h = heading(t) { flushAll(); out.append(h); i += 1; continue }
            if t == "---" || t == "***" || t == "___" { flushAll(); out.append(.rule); i += 1; continue }
            if t.hasPrefix(">") {
                flushParagraph(); flushList()
                quoteLines.append(String(t.dropFirst()).trimmingCharacters(in: .whitespaces))
                i += 1; continue
            }
            if t.hasPrefix("|"), i + 1 < lines.count, isTableSeparator(lines[i + 1]) {
                flushAll()
                let header = tableCells(t)
                var rows: [[String]] = []
                i += 2
                while i < lines.count, lines[i].trimmingCharacters(in: .whitespaces).hasPrefix("|") {
                    rows.append(tableCells(lines[i].trimmingCharacters(in: .whitespaces))); i += 1
                }
                out.append(.table(header: header, rows: rows))
                continue
            }
            if let (item, ordered) = listItem(t) {
                flushParagraph(); flushQuote()
                if !listItems.isEmpty && ordered != listOrdered { flushList() }
                listOrdered = ordered
                listItems.append(item)
                i += 1; continue
            }
            if !listItems.isEmpty && (line.hasPrefix("  ") || line.hasPrefix("\t")) {
                // Continuation of the previous list item.
                listItems[listItems.count - 1] += " " + t
                i += 1; continue
            }
            flushList(); flushQuote()
            paragraph.append(t)
            i += 1
        }
        flushAll()
        return out
    }

    static func heading(_ t: String) -> MarkdownBlock? {
        let hashes = t.prefix { $0 == "#" }.count
        guard (1...6).contains(hashes), t.count > hashes, t[t.index(t.startIndex, offsetBy: hashes)] == " " else { return nil }
        let text = t.dropFirst(hashes).trimmingCharacters(in: .whitespaces).trimmingCharacters(in: CharacterSet(charactersIn: "#")).trimmingCharacters(in: .whitespaces)
        return .heading(level: hashes, text: text)
    }

    static func listItem(_ t: String) -> (String, Bool)? {
        for marker in ["- ", "* ", "+ "] where t.hasPrefix(marker) {
            return (String(t.dropFirst(2)), false)
        }
        let digits = t.prefix { $0.isNumber }
        if !digits.isEmpty, digits.count <= 3 {
            let rest = t.dropFirst(digits.count)
            if rest.hasPrefix(". ") || rest.hasPrefix(") ") { return (String(rest.dropFirst(2)), true) }
        }
        return nil
    }

    static func isTableSeparator(_ line: String) -> Bool {
        let t = line.trimmingCharacters(in: .whitespaces)
        guard t.hasPrefix("|") || t.hasPrefix(":") || t.hasPrefix("-") else { return false }
        let allowed = Set("|:- ")
        return t.contains("-") && t.allSatisfy { allowed.contains($0) }
    }

    static func tableCells(_ line: String) -> [String] {
        var t = line
        if t.hasPrefix("|") { t.removeFirst() }
        if t.hasSuffix("|") { t.removeLast() }
        return t.components(separatedBy: "|").map { $0.trimmingCharacters(in: .whitespaces) }
    }

    /// Plain text (for search indexing): strips the most common inline markup.
    public static func plainText(_ markdown: String) -> String {
        var s = markdown
        for token in ["**", "__", "`", "*", "_", "#", ">"] { s = s.replacingOccurrences(of: token, with: "") }
        return s
    }
}

/// An article of the bundled knowledge base.
public struct EncyclopediaArticle: Identifiable, Hashable, Sendable {
    public var id: String           // relative path
    public var title: String
    public var category: String
    public var summary: String?
    public var evidenceClasses: [EvidenceClass]
    public var tags: [String]
    public var sources: [String]
    public var url: URL
    public var body: String
    public var frontMatter: FrontMatter

    public static func == (a: EncyclopediaArticle, b: EncyclopediaArticle) -> Bool { a.id == b.id && a.url == b.url }
    public func hash(into h: inout Hasher) { h.combine(id); h.combine(url) }
}

extension FrontMatter: Hashable {
    public func hash(into hasher: inout Hasher) { hasher.combine(values.count) }
}

public enum EncyclopediaIndex {
    /// Folder names / files never shown (raw caches, agent progress logs, notes).
    /// Internal coordination files and raw research notes are not user-facing articles.
    static let excludedNames: Set<String> = ["_cache", "raw", "notes", "PROGRESS.md", "progress.md", "_notes.md",
                                             "PROJECT_STATE.md", "TESTING_LOG.md", "DECISIONS.md", "00_access_log.md"]

    /// Loads all `.md` files under the given roots. `roots` maps a category label to a folder.
    public static func load(roots: [(category: String, url: URL)]) -> [EncyclopediaArticle] {
        let fm = FileManager.default
        var out: [EncyclopediaArticle] = []
        var seen = Set<String>()
        // Resolve symlinks on both sides: on macOS the enumerator may report /private/var/… for /var/….
        let rootPaths = Set(roots.map { canonicalPath($0.url) })
        for root in roots {
            guard let en = fm.enumerator(at: root.url, includingPropertiesForKeys: [.isRegularFileKey], options: [.skipsHiddenFiles]) else { continue }
            let ownPath = canonicalPath(root.url)
            for case let url as URL in en {
                let name = url.lastPathComponent
                // A nested folder that is itself a root is loaded under its own category.
                let path = canonicalPath(url)
                if path != ownPath && rootPaths.contains(path) { en.skipDescendants(); continue }
                if excludedNames.contains(name) || name.hasPrefix("_") {
                    if (try? url.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) != true { en.skipDescendants() }
                    continue
                }
                guard url.pathExtension.lowercased() == "md" else { continue }
                let rel = relativePath(of: url, under: root.url)
                let key = root.category + "/" + rel
                guard !seen.contains(key), let text = try? String(contentsOf: url, encoding: .utf8) else { continue }
                seen.insert(key)
                out.append(article(from: text, url: url, id: key, category: root.category, relativePath: rel))
            }
        }
        return out.sorted { ($0.category, $0.title.lowercased()) < ($1.category, $1.title.lowercased()) }
    }

    public static func article(from text: String, url: URL, id: String, category: String, relativePath: String) -> EncyclopediaArticle {
        let (fm, body) = FrontMatter.split(text)
        let blocks = MarkdownParser.blocks(body)
        let firstHeading: String? = blocks.compactMap { if case .heading(_, let t) = $0 { return t }; return nil }.first
        let firstParagraph: String? = blocks.compactMap { if case .paragraph(let p) = $0 { return p }; return nil }.first
        let fileTitle = (url.deletingPathExtension().lastPathComponent).replacingOccurrences(of: "_", with: " ")
            .replacingOccurrences(of: "-", with: " ").capitalizedFirst
        var evidence: [EvidenceClass] = []
        for key in ["evidence_class", "evidence_classes", "evidence", "evidence_level"] {
            guard let v = fm[key] else { continue }
            if let a = v.arrayValue { evidence += a.compactMap { EvidenceClass(json: $0) }.filter { $0.level != nil } }
            else if let e = EvidenceClass(json: v), e.level != nil { evidence.append(e) }
        }
        // Subfolder (if any) refines the category: "Encyclopedia › Grooming".
        let comps = relativePath.split(separator: "/")
        let sub = comps.count > 1 ? String(comps[comps.count - 2]).replacingOccurrences(of: "_", with: " ").capitalizedFirst : nil
        return EncyclopediaArticle(
            id: id,
            title: fm.string("title", "name") ?? firstHeading ?? fileTitle,
            category: sub.map { "\(category) › \($0)" } ?? category,
            summary: fm.string("summary", "description", "abstract") ?? firstParagraph.map { String($0.prefix(240)) },
            evidenceClasses: Array(Set(evidence)).sorted(),
            tags: fm.strings("tags", "keywords", "regions"),
            sources: fm.strings("sources", "source_ids", "references"),
            url: url, body: body, frontMatter: fm)
    }

    /// Case-insensitive search over title, tags, summary and body; title matches rank first.
    public static func search(_ query: String, in articles: [EncyclopediaArticle]) -> [EncyclopediaArticle] {
        let terms = query.lowercased().split(whereSeparator: { $0 == " " }).map(String.init).filter { !$0.isEmpty }
        guard !terms.isEmpty else { return articles }
        var scored: [(EncyclopediaArticle, Int)] = []
        for a in articles {
            let title = a.title.lowercased()
            let meta = (a.tags + [a.summary ?? "", a.category]).joined(separator: " ").lowercased()
            let body = a.body.lowercased()
            var score = 0
            var all = true
            for t in terms {
                var s = 0
                if title.contains(t) { s += 10 }
                if meta.contains(t) { s += 4 }
                if body.contains(t) { s += 1 }
                if s == 0 { all = false; break }
                score += s
            }
            if all { scored.append((a, score)) }
        }
        return scored.sorted { $0.1 != $1.1 ? $0.1 > $1.1 : $0.0.title < $1.0.title }.map { $0.0 }
    }

    static func canonicalPath(_ url: URL) -> String {
        url.standardizedFileURL.resolvingSymlinksInPath().path
    }

    static func relativePath(of url: URL, under root: URL) -> String {
        let r = canonicalPath(root)
        let p = canonicalPath(url)
        if p.hasPrefix(r + "/") { return String(p.dropFirst(r.count + 1)) }
        return url.lastPathComponent
    }

    /// Default knowledge-base locations: app bundle resources, installed engine knowledge folder,
    /// and (for development) the repository checkout.
    public static func defaultRoots(bundleResources: URL?, paths: AppPaths,
                                    environment: [String: String] = ProcessInfo.processInfo.environment) -> [(category: String, url: URL)] {
        let fm = FileManager.default
        var bases: [URL] = []
        if let r = bundleResources {
            bases.append(r.appendingPathComponent("KnowledgeMarkdown"))
            bases.append(r.appendingPathComponent("Knowledge"))
        }
        bases.append(paths.knowledgeDir)
        if let dev = environment["AESTHETICA_DEV_ROOT"] { bases.append(URL(fileURLWithPath: dev)) }
        let layout: [(String, String)] = [
            ("Encyclopedia", "research/improvement/encyclopedia"),
            ("Improvement research", "research/improvement"),
            ("Photography", "research/photography"),
            ("Science", "research/science"),
            ("Methodology", "docs"),
        ]
        for base in bases {
            let roots = layout.map { (category: $0.0, url: base.appendingPathComponent($0.1)) }
                .filter { fm.fileExists(atPath: $0.url.path) }
            if !roots.isEmpty { return roots }
        }
        return []
    }
}
