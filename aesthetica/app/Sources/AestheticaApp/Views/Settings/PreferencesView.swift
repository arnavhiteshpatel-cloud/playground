import SwiftUI
import AestheticaCore

/// Questions the recommendation engine can use (PreferenceCatalog). Everything is optional; nothing is
/// inferred from photos. Unanswered questions are not sent.
struct PreferencesForm: View {
    @Binding var preferences: UserPreferences

    var body: some View {
        ForEach(PreferenceQuestion.Section.allCases) { section in
            Section {
                ForEach(PreferenceCatalog.questions.filter { $0.section == section }) { q in
                    if q.multi {
                        multiRow(q)
                    } else {
                        singleRow(q)
                    }
                }
                if section == .style {
                    Toggle("Show styling ideas meant for other sex presentations too", isOn: $preferences.showAllStylingOptions)
                }
            } header: {
                Text(section.title)
            } footer: {
                Text(section.footer).font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    private func singleRow(_ q: PreferenceQuestion) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Picker(q.title, selection: Binding(
                get: { preferences.value(q.key) ?? "" },
                set: { preferences.set(q.key, $0.isEmpty ? nil : $0) }
            )) {
                Text("Not answered").tag("")
                ForEach(q.options, id: \.value) { o in Text(o.label).tag(o.value) }
            }
            if let help = q.help {
                Text(help).font(.caption2).foregroundStyle(.secondary)
            }
        }
    }

    private func multiRow(_ q: PreferenceQuestion) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(q.title)
            ForEach(q.options, id: \.value) { o in
                Toggle(o.label, isOn: Binding(
                    get: { preferences.values(q.key).contains(o.value) },
                    set: { preferences.toggle(q.key, o.value, on: $0) }
                ))
                .toggleStyle(.checkbox)
            }
            if let help = q.help {
                Text(help).font(.caption2).foregroundStyle(.secondary)
            }
        }
    }
}

/// Sheet for editing preferences (Settings defaults or the next analysis).
struct PreferencesSheet: View {
    @Environment(\.dismiss) private var dismiss
    let title: String
    @Binding var preferences: UserPreferences
    /// Optional extra action (e.g. "Save as my defaults").
    var secondaryActionTitle: String? = nil
    var secondaryAction: (() -> Void)? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text(title).font(.title2.bold())
                Spacer()
                Text("\(preferences.answeredCount) answered").font(.caption).foregroundStyle(.secondary)
            }
            .padding(16)
            Form {
                PreferencesForm(preferences: $preferences)
            }
            .formStyle(.grouped)
            HStack {
                Button("Clear All") { preferences = UserPreferences() }
                Spacer()
                if let t = secondaryActionTitle, let action = secondaryAction {
                    Button(t, action: action)
                }
                Button("Done") { dismiss() }
                    .keyboardShortcut(.defaultAction)
            }
            .padding(16)
        }
        .frame(width: 620, height: 680)
    }
}
