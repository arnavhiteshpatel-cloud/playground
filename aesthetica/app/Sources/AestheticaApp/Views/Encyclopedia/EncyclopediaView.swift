import SwiftUI
import AestheticaCore

struct EncyclopediaView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Group {
            if let kb = model.knowledge {
                KnowledgeBrowser(knowledge: kb)
            } else {
                MarkdownEncyclopediaView()
            }
        }
        .navigationTitle("Encyclopedia")
        .onAppear { model.loadEncyclopediaIfNeeded() }
    }
}

/// Browser for the prebuilt knowledge base (knowledge/index.json + search_index.json).
struct KnowledgeBrowser: View {
    @Environment(AppModel.self) private var model
    let knowledge: KnowledgeBase
    @State private var search = ""

    private var results: [KnowledgeArticle] { knowledge.search(search) }

    private var grouped: [(category: KnowledgeCategory, articles: [KnowledgeArticle])] {
        let byCat = Dictionary(grouping: results, by: { $0.category })
        if !search.trimmingCharacters(in: .whitespaces).isEmpty {
            // Search: one ranked list.
            return [(category: KnowledgeCategory(id: "results", title: "Results", count: results.count), articles: results)]
        }
        return knowledge.categories.compactMap { c in
            guard let arts = byCat[c.id], !arts.isEmpty else { return nil }
            return (category: c, articles: arts.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending })
        }
    }

    var body: some View {
        @Bindable var model = model
        HSplitView {
            VStack(spacing: 0) {
                TextField("Search \(knowledge.articles.count) articles", text: $search)
                    .textFieldStyle(.roundedBorder)
                    .padding(8)
                List(selection: $model.encyclopediaSelection) {
                    ForEach(grouped, id: \.category.id) { group in
                        Section(group.category.title) {
                            ForEach(group.articles) { a in
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(a.title).lineLimit(2)
                                    if !a.evidenceClasses.isEmpty {
                                        HStack(spacing: 3) {
                                            ForEach(a.evidenceClasses, id: \.self) { e in EvidenceBadge(evidence: EvidenceClass(level: e)) }
                                        }
                                    }
                                }
                                .tag(a.id)
                            }
                        }
                    }
                }
                .listStyle(.sidebar)
                .overlay {
                    if !search.isEmpty && results.isEmpty {
                        EmptyStateView(title: "No matches", systemImage: "magnifyingglass", message: "Try a different search term.")
                    }
                }
            }
            .frame(minWidth: 240, idealWidth: 300, maxWidth: 400)

            Group {
                if let id = model.encyclopediaSelection, let article = knowledge.article(id) {
                    KnowledgeArticleView(article: article, knowledge: knowledge)
                } else {
                    EmptyStateView(title: "Encyclopedia", systemImage: "book",
                                   message: "\(knowledge.articles.count) evidence-graded articles on measurements, research, grooming, styling and photography. Badges show the evidence class (E1 measurable … E5 speculative).")
                }
            }
            .frame(minWidth: 460, maxWidth: .infinity, maxHeight: .infinity)
        }
    }
}

struct KnowledgeArticleView: View {
    @Environment(AppModel.self) private var model
    let article: KnowledgeArticle
    let knowledge: KnowledgeBase

    var body: some View {
        let resolved = KnowledgeBase.resolveCitations(in: article.bodyMarkdown, sources: article.sources)
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text(knowledge.categories.first { $0.id == article.category }?.title ?? article.category.humanized)
                    .font(.caption).foregroundStyle(.secondary)
                if !article.evidenceClasses.isEmpty {
                    HStack(spacing: 6) {
                        ForEach(article.evidenceClasses, id: \.self) { e in
                            EvidenceBadge(evidence: EvidenceClass(level: e))
                                .help(knowledge.evidenceClassInfo[e].map { "\($0.code) \($0.label): \($0.description)" } ?? "")
                        }
                    }
                }
                MarkdownBlocksView(blocks: MarkdownParser.blocks(resolved.markdown), fallbackTitle: article.title)
                if !article.relatedMeasurements.isEmpty {
                    Text("Related measurements: " + article.relatedMeasurements.map { $0.humanized }.joined(separator: ", "))
                        .font(.caption).foregroundStyle(.secondary)
                }
                if !resolved.cited.isEmpty {
                    Divider()
                    Text("References").font(.headline)
                    ForEach(Array(resolved.cited.enumerated()), id: \.offset) { i, src in
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Text("[\(i + 1)]").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(src.citation).font(.caption).textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                                if let link = src.link {
                                    Link(link.absoluteString, destination: link).font(.caption2)
                                }
                            }
                        }
                    }
                }
                if !article.relatedArticles.isEmpty {
                    Divider()
                    Text("Related articles").font(.headline)
                    ForEach(article.relatedArticles.prefix(8), id: \.self) { rid in
                        Button(knowledge.article(rid)?.title ?? rid) { model.openArticle(rid) }
                            .buttonStyle(.link)
                            .font(.callout)
                    }
                }
                if let reviewed = article.lastReviewed {
                    Text("Last reviewed \(reviewed)").font(.caption2).foregroundStyle(.tertiary)
                }
            }
            .padding(24)
            .frame(maxWidth: 760, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
    }
}

/// Fallback when no prebuilt knowledge base is installed: Markdown files parsed directly.
struct MarkdownEncyclopediaView: View {
    @Environment(AppModel.self) private var model
    @State private var search = ""
    @State private var selectedID: String?

    private var results: [EncyclopediaArticle] { EncyclopediaIndex.search(search, in: model.encyclopedia) }
    private var grouped: [(category: String, articles: [EncyclopediaArticle])] {
        let groups = Dictionary(grouping: results, by: { $0.category })
        return groups.keys.sorted().map { (category: $0, articles: groups[$0] ?? []) }
    }

    var body: some View {
        HSplitView {
            VStack(spacing: 0) {
                TextField("Search the encyclopedia", text: $search)
                    .textFieldStyle(.roundedBorder)
                    .padding(8)
                List(selection: $selectedID) {
                    ForEach(grouped, id: \.category) { group in
                        Section(group.category) {
                            ForEach(group.articles) { a in
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(a.title).lineLimit(2)
                                    if !a.evidenceClasses.isEmpty {
                                        HStack(spacing: 3) { ForEach(a.evidenceClasses, id: \.self) { e in EvidenceBadge(evidence: e) } }
                                    }
                                }
                                .tag(a.id)
                            }
                        }
                    }
                }
                .listStyle(.sidebar)
                .overlay {
                    if model.encyclopediaLoaded && model.encyclopedia.isEmpty {
                        EmptyStateView(title: "No articles found", systemImage: "book.closed",
                                       message: "The knowledge base is bundled with the app (Resources/Knowledge) or installed with the engine.")
                    } else if !search.isEmpty && results.isEmpty {
                        EmptyStateView(title: "No matches", systemImage: "magnifyingglass", message: "Try a different search term.")
                    }
                }
            }
            .frame(minWidth: 240, idealWidth: 290, maxWidth: 380)

            Group {
                if let id = selectedID, let article = model.encyclopedia.first(where: { $0.id == id }) {
                    ArticleView(article: article)
                } else {
                    EmptyStateView(title: "Encyclopedia", systemImage: "book",
                                   message: "Evidence-graded articles on facial features, grooming, styling and photography. Badges show the evidence class (E1 measurable … E5 speculative).")
                }
            }
            .frame(minWidth: 460, maxWidth: .infinity, maxHeight: .infinity)
        }
    }
}

struct ArticleView: View {
    let article: EncyclopediaArticle

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text(article.category).font(.caption).foregroundStyle(.secondary)
                if !article.evidenceClasses.isEmpty || !article.tags.isEmpty {
                    HStack(spacing: 6) {
                        ForEach(article.evidenceClasses, id: \.self) { e in EvidenceBadge(evidence: e) }
                        ForEach(article.tags.prefix(6), id: \.self) { t in Badge(text: t.humanized) }
                    }
                }
                MarkdownBlocksView(blocks: MarkdownParser.blocks(article.body), fallbackTitle: article.title)
                if !article.sources.isEmpty {
                    Divider()
                    Text("Sources").font(.headline)
                    ForEach(article.sources, id: \.self) { s in Text(s).font(.caption).textSelection(.enabled) }
                }
                Text(article.url.lastPathComponent).font(.caption2).foregroundStyle(.tertiary)
            }
            .padding(24)
            .frame(maxWidth: 760, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
    }
}

/// Renders block-level Markdown; inline syntax (bold, italics, links, code) via AttributedString.
struct MarkdownBlocksView: View {
    let blocks: [MarkdownBlock]
    var fallbackTitle: String? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let t = fallbackTitle, !blocks.contains(where: { if case .heading(1, _) = $0 { return true }; return false }) {
                Text(t).font(.largeTitle.bold())
            }
            ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                view(for: block)
            }
        }
        .textSelection(.enabled)
    }

    @ViewBuilder private func view(for block: MarkdownBlock) -> some View {
        switch block {
        case .heading(let level, let text):
            Text(inline(text)).font(headingFont(level)).padding(.top, level <= 2 ? 6 : 2)
                .accessibilityAddTraits(.isHeader)
        case .paragraph(let text):
            Text(inline(text)).fixedSize(horizontal: false, vertical: true)
        case .bullet(let items, let ordered):
            VStack(alignment: .leading, spacing: 4) {
                ForEach(Array(items.enumerated()), id: \.offset) { i, item in
                    HStack(alignment: .firstTextBaseline, spacing: 6) {
                        Text(ordered ? "\(i + 1)." : "•").monospacedDigit()
                        Text(inline(item)).fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        case .quote(let text):
            HStack(spacing: 8) {
                Rectangle().fill(Color.secondary.opacity(0.4)).frame(width: 3)
                Text(inline(text)).italic().foregroundStyle(.secondary)
            }
        case .code(_, let text):
            Text(text).font(.callout.monospaced())
                .padding(8)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Color.secondary.opacity(0.1), in: RoundedRectangle(cornerRadius: 6))
        case .table(let header, let rows):
            ScrollView(.horizontal) {
                Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 6) {
                    GridRow {
                        ForEach(Array(header.enumerated()), id: \.offset) { _, h in Text(inline(h)).bold() }
                    }
                    Divider()
                    ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                        GridRow {
                            ForEach(Array(row.enumerated()), id: \.offset) { _, cell in Text(inline(cell)) }
                        }
                    }
                }
                .font(.callout)
            }
        case .rule:
            Divider()
        }
    }

    private func headingFont(_ level: Int) -> Font {
        switch level {
        case 1: return .largeTitle.bold()
        case 2: return .title2.bold()
        case 3: return .title3.bold()
        default: return .headline
        }
    }

    private func inline(_ s: String) -> AttributedString {
        let options = AttributedString.MarkdownParsingOptions(interpretedSyntax: .inlineOnlyPreservingWhitespace)
        return (try? AttributedString(markdown: s, options: options)) ?? AttributedString(s)
    }
}
