import Foundation

/// User answers the recommendation engine reads from `options.user_prefs`
/// (registry/observation_mapping.yaml entries with `status: user_input, method: user_pref`; values from
/// registry/observation_vocabulary.yaml; opt-in / well-being / cultural rules in
/// engine/aesthetica/recommend/policy.yaml). Keys are sent under their documented alias names.
/// Nothing here is inferred from photos; unanswered questions are not sent.
public struct PreferenceQuestion: Identifiable, Equatable, Sendable {
    public enum Section: String, CaseIterable, Sendable, Identifiable {
        case goals, style, habits, sensitive
        public var id: String { rawValue }
        public var title: String {
            switch self {
            case .goals: return "Goals & context"
            case .style: return "Style openness"
            case .habits: return "Habits & self-reported concerns (optional)"
            case .sensitive: return "Sensitive topics (opt-in)"
            }
        }
        public var footer: String {
            switch self {
            case .goals: return "Used to rank suggestions. Age is self-reported; Aesthetica never estimates it."
            case .style: return "Makeup and facial-hair suggestions appear only if you opt in here."
            case .habits: return "Only what you report is used; nothing is diagnosed or estimated from photos."
            case .sensitive: return "Procedure topics are educational only. If appearance worries you a lot, suggestions are limited to a few gentle photo tips and support information comes first."
            }
        }
    }

    /// Canonical engine key (e.g. `pref.makeup_interest`).
    public var key: String
    /// Name sent in `user_prefs` (the documented alias, e.g. `makeup_interest`).
    public var wireName: String
    public var title: String
    public var help: String?
    public var section: Section
    /// (engine value, display label) in engine order.
    public var options: [(value: String, label: String)]
    public var multi: Bool
    public var id: String { key }

    public static func == (a: PreferenceQuestion, b: PreferenceQuestion) -> Bool {
        a.key == b.key && a.wireName == b.wireName && a.multi == b.multi && a.options.map { $0.value } == b.options.map { $0.value }
    }

    public var values: [String] { options.map { $0.value } }
    public func label(for value: String) -> String { options.first { $0.value == value }?.label ?? value }
}

public enum PreferenceCatalog {
    private static func q(_ key: String, _ wire: String, _ title: String, _ section: PreferenceQuestion.Section,
                          _ options: [(String, String)], multi: Bool = false, help: String? = nil) -> PreferenceQuestion {
        PreferenceQuestion(key: key, wireName: wire, title: title, help: help, section: section,
                           options: options.map { (value: $0.0, label: $0.1) }, multi: multi)
    }

    /// Every user-input key the engine reads, except budget/maintenance (asked separately) .
    public static let questions: [PreferenceQuestion] = [
        // Goals & context
        q("pref.goal", "goal", "What do you want help with?", .goals,
          [("photo_presentation", "Better photos"), ("everyday", "Everyday appearance"), ("both", "Both")],
          help: "Face-shape styling ideas are only offered for everyday appearance."),
        q("user.photo_purpose", "photo_purpose", "What are the photos for?", .goals,
          [("analysis_capture", "Analysis only"), ("profile_dating", "Dating profile"), ("professional_headshot", "Professional headshot"),
           ("social", "Social media"), ("id_document", "ID document")]),
        q("user.age_band", "age_band", "Age band (self-reported)", .goals,
          [("18_24", "18–24"), ("25_34", "25–34"), ("35_44", "35–44"), ("45_54", "45–54"), ("55_plus", "55+")]),
        // Style openness
        q("pref.makeup_interest", "makeup_interest", "Makeup suggestions", .style,
          [("none", "No, thanks"), ("curious", "Curious"), ("regular", "I wear makeup regularly")]),
        q("pref.facial_hair_openness", "facial_hair_openness", "Open to growing or changing facial hair?", .style,
          [("yes", "Yes"), ("no", "No"), ("undecided", "Undecided")]),
        q("user.facial_hair_growth", "facial_hair_growth", "How does your facial hair grow?", .style,
          [("full", "Full"), ("patchy", "Patchy"), ("minimal", "Minimal"), ("unknown", "Don't know")]),
        q("pref.hair_length_openness", "hair_length_openness", "Hair lengths you would consider", .style,
          [("short_only", "Short only"), ("short_or_medium", "Short or medium"), ("any", "Any length"), ("keep_current_length", "Keep my current length")]),
        q("hair.texture", "hair_texture", "Natural hair texture", .style,
          [("straight", "Straight"), ("wavy", "Wavy"), ("curly", "Curly"), ("coily", "Coily")]),
        q("pref.jawline_emphasis", "jawline_emphasis", "Styling around the jaw and chin", .style,
          [("accentuate", "Accentuate"), ("soften", "Soften"), ("no_preference", "No preference")]),
        q("pref.hair_colour_change_interest", "hair_colour_change_interest", "Considering dyeing hair or brows, or covering grey?", .style,
          [("yes", "Yes"), ("no", "No")]),
        q("pref.wants_tan_look", "wants_tan_look", "Want a tanned look?", .style, [("yes", "Yes"), ("no", "No")],
          help: "Answers point to sunless options; tanning beds are never suggested."),
        q("pref.colour_analysis_interest", "colour_analysis_interest", "Interested in “personal colour analysis”?", .style,
          [("yes", "Yes"), ("no", "No")]),
        q("eyes.upper_lid_show", "upper_lid_show", "Visible upper eyelid (self-described)", .style,
          [("low", "Little / hooded or monolid"), ("medium", "Medium"), ("high", "A lot")],
          help: "Used only for makeup technique; never measured from your photo."),
        q("user.wears_glasses", "wears_glasses", "Do you wear glasses?", .style, [("yes", "Yes"), ("no", "No"), ("considering", "Considering")]),
        q("user.rx_strength", "rx_strength", "Prescription strength", .style,
          [("none", "None"), ("mild", "Mild"), ("strong_minus", "Strong (short-sighted)"), ("strong_plus", "Strong (long-sighted)"), ("unknown", "Don't know")]),
        // Habits & self-reported concerns
        q("user.sunscreen_use", "sunscreen_use", "Sunscreen on the face", .habits, [("daily", "Daily"), ("sometimes", "Sometimes"), ("never", "Never")]),
        q("user.sun_exposure", "sun_exposure", "Typical sun exposure", .habits, [("low", "Low"), ("moderate", "Moderate"), ("high", "High")]),
        q("user.sleep_hours", "sleep_hours", "Typical sleep", .habits, [("lt_6", "Under 6 h"), ("6_to_7", "6–7 h"), ("ge_7", "7 h or more")]),
        q("user.smoking", "smoking", "Do you smoke?", .habits, [("yes", "Yes"), ("no", "No")]),
        q("user.fruit_veg_intake", "fruit_veg_intake", "Fruit and vegetables per day", .habits, [("low", "Few"), ("adequate", "Enough")]),
        q("user.skin_concern_reported", "skin_concern_reported", "Skin concerns you have", .habits,
          [("acne_or_breakouts", "Acne or breakouts"), ("dryness", "Dryness"), ("oiliness", "Oiliness"), ("redness_or_sensitivity", "Redness or sensitivity"),
           ("dark_spots", "Dark spots"), ("fine_lines", "Fine lines"), ("razor_irritation", "Razor irritation"), ("none", "None")],
          multi: true, help: "The app does not diagnose skin conditions."),
        q("user.hair_loss_concern", "hair_loss_concern", "Concerned about hair thinning or loss?", .habits, [("yes", "Yes"), ("no", "No")]),
        q("user.tight_hairstyles", "tight_hairstyles", "Often wear tightly pulled styles?", .habits, [("yes", "Yes"), ("no", "No")]),
        q("user.weeks_since_haircut", "weeks_since_haircut", "Time since last haircut", .habits,
          [("lt_4", "Under 4 weeks"), ("4_to_8", "4–8 weeks"), ("gt_8", "Over 8 weeks")]),
        q("user.dental_concern_reported", "dental_concern_reported", "Dental appearance concerns", .habits,
          [("none", "None"), ("shade", "Shade"), ("alignment", "Alignment"), ("both", "Both")]),
        q("user.weight_goal_opt_in", "weight_goal_opt_in", "Show general weight-management information?", .habits,
          [("no", "No"), ("yes", "Yes")], help: "Opt-in only. Facial adiposity is never estimated from photos."),
        // Sensitive topics
        q("pref.interest_in_procedures", "interest_in_procedures", "Educational material about procedures", .sensitive,
          [("none", "No"), ("educational", "Yes, educational only")]),
        q("user.procedure_topic_requested", "procedure_topic_requested", "Procedure topic of interest", .sensitive,
          [("none", "None"), ("hair_restoration", "Hair restoration"), ("orthodontics", "Orthodontics"), ("teeth_whitening", "Teeth whitening"),
           ("neuromodulators", "Neuromodulators"), ("fillers", "Fillers"), ("rhinoplasty", "Rhinoplasty"), ("eyelid_surgery", "Eyelid surgery"),
           ("chin_jaw", "Chin / jaw"), ("facelift", "Facelift"), ("skin_resurfacing", "Skin resurfacing"), ("microblading", "Microblading")],
          help: "Only used when educational material is requested above."),
        q("user.reported_practices", "reported_practices", "Practices you do or are considering", .sensitive,
          [("bone_smashing", "“Bone smashing”"), ("mewing_for_bone_change", "Mewing to change bone structure"), ("jaw_trainer_devices", "Jaw-trainer devices"),
           ("dnp", "DNP"), ("extreme_diet", "Extreme dieting"), ("sarms_or_steroids", "SARMs or steroids"), ("unregulated_peptides", "Unregulated peptides"),
           ("melanotan", "Melanotan"), ("diy_injections_or_fillers", "DIY injections or fillers"), ("skin_bleaching_products", "Skin-bleaching products"),
           ("tanning_beds", "Tanning beds"), ("unsupervised_prescription_drugs", "Prescription drugs without supervision"), ("none", "None")],
          multi: true, help: "Non-judgemental: selecting one shows safety information about it."),
        q("user.appearance_distress", "appearance_distress", "How much does your appearance worry you?", .sensitive,
          [("low", "A little"), ("moderate", "Moderately"), ("high", "A lot")],
          help: "Not a diagnosis. “A lot” shows support information first and limits suggestions."),
        q("user.cultural_grooming_constraints", "cultural_grooming_constraints",
          "Religious or cultural practices govern my hair, facial hair, head covering, brows or makeup", .sensitive,
          [("none", "No"), ("present", "Yes")], help: "Suggestions in those areas are then suppressed."),
    ]

    /// Boolean preference: show styling options scoped to other sex presentations too.
    public static let showAllStylingOptionsKey = "show_all_styling_options"

    public static func question(_ key: String) -> PreferenceQuestion? { questions.first { $0.key == key } }
}

/// The user's answers (persisted in settings; editable per analysis).
public struct UserPreferences: Codable, Equatable, Sendable {
    /// Canonical key → value(s). Multi-select answers are stored as arrays.
    public var answers: [String: [String]] = [:]
    public var showAllStylingOptions: Bool = false

    public init() {}

    public func value(_ key: String) -> String? { answers[key]?.first }
    public func values(_ key: String) -> Set<String> { Set(answers[key] ?? []) }

    public mutating func set(_ key: String, _ value: String?) {
        if let value, !value.isEmpty { answers[key] = [value] } else { answers[key] = nil }
    }

    public mutating func toggle(_ key: String, _ value: String, on: Bool) {
        var current = values(key)
        if on {
            // "none" is exclusive.
            if value == "none" { current = [] } else { current.remove("none") }
            current.insert(value)
        } else {
            current.remove(value)
        }
        answers[key] = current.isEmpty ? nil : current.sorted()
    }

    public var answeredCount: Int { answers.values.filter { !$0.isEmpty }.count }

    /// `user_prefs` entries (without budget/maintenance), using the engine's alias names and only
    /// answered keys with values in the engine vocabulary.
    public var wireValues: [String: JSONValue] {
        var out: [String: JSONValue] = [:]
        for q in PreferenceCatalog.questions {
            guard let vals = answers[q.key], !vals.isEmpty else { continue }
            let valid = vals.filter { q.values.contains($0) }
            guard !valid.isEmpty else { continue }
            out[q.wireName] = q.multi ? .array(valid.map { .string($0) }) : .string(valid[0])
        }
        if showAllStylingOptions { out[PreferenceCatalog.showAllStylingOptionsKey] = .bool(true) }
        return out
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: AnyKey.self)
        var a: [String: [String]] = [:]
        for (k, v) in c.json("answers")?.objectValue ?? [:] {
            if let arr = v.arrayValue { a[k] = arr.compactMap { $0.stringValue } } else if let s = v.stringValue { a[k] = [s] }
        }
        answers = a
        showAllStylingOptions = c.bool("showAllStylingOptions") ?? false
    }
}
