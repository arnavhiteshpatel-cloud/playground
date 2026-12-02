#if DEBUG
import SwiftUI
import AestheticaCore

/// PREVIEW MOCK DATA — for Xcode canvas previews only. Never shown as a real result: it is
/// compiled only in DEBUG builds, is not reachable from any app code path, and every value is
/// labelled "PREVIEW MOCK".
enum PreviewMock {
    static let resultJSON = """
    {
      "schema_version": "1.0", "engine_version": "PREVIEW MOCK", "methodology_version": "PREVIEW MOCK",
      "created_at": "2026-01-01T12:00:00Z", "analysis_id": "preview-mock", "status": "partial",
      "options": {"sex_presentation": "unspecified", "user_prefs": {"budget": "any", "maintenance": "any"}},
      "inputs": [{"input_id": "img0", "kind": "image", "source_name": "PREVIEW MOCK.jpg", "width": 1000, "height": 1000,
                  "face_detected": true, "pose": {"yaw": 3, "pitch": -2, "roll": 1, "view_class": "frontal"},
                  "quality": {"overall_label": "PREVIEW MOCK", "issues": [
                      {"id": "q1", "type": "light.harsh_side", "severity": "minor", "detection": "suspected",
                       "affected_regions": ["skin"], "impact": "PREVIEW MOCK impact text"}]}}],
      "measurements": [
        {"id": "mock_ratio", "name": "PREVIEW MOCK ratio", "region": "nose", "value": 1.0, "unit": "ratio", "sd": 0.05,
         "ci95": [0.9, 1.1], "status": "measured", "reliability": "moderate",
         "interpretation": {"text": "PREVIEW MOCK interpretation", "evidence_class": 1}},
        {"id": "mock_angle", "name": "PREVIEW MOCK angle", "region": "jaw", "value": null, "status": "not_measurable",
         "reliability": "unavailable", "reasons": ["PREVIEW MOCK: needs a profile photo"]}
      ],
      "regions": [{"id": "nose", "name": "Nose", "summary": "PREVIEW MOCK summary",
                   "observations": [{"text": "PREVIEW MOCK observation", "evidence_class": 1, "certainty": "moderate"}]}],
      "assessment": {"overall": {"score": null, "withheld_reason": "PREVIEW MOCK — no real score"},
                     "strengths": [{"title": "PREVIEW MOCK strength"}],
                     "weaker_points": [{"title": "PREVIEW MOCK opportunity", "category": "photography"}]},
      "guidance": [{"priority": 1, "title": "PREVIEW MOCK guidance", "instruction": "PREVIEW MOCK instruction"}],
      "recommendations": [{"rule_id": "mock", "title": "PREVIEW MOCK recommendation", "category": "grooming",
                           "priority_tier": "high", "cost": "low", "maintenance": "low"}],
      "limitations": ["PREVIEW MOCK data — not an analysis"]
    }
    """

    @MainActor
    static func document() -> AnalysisDocument {
        let result = try! AnalysisResult.decode(from: Data(resultJSON.utf8))
        let entry = LibraryEntry(id: "preview-mock", title: "PREVIEW MOCK", inputNames: ["PREVIEW MOCK.jpg"], sexPresentation: .unspecified)
        return AnalysisDocument(entry: entry, directory: FileManager.default.temporaryDirectory, original: result,
                                corrected: nil, overrides: LandmarkOverrides())
    }
}

@MainActor
struct ReportView_Previews: PreviewProvider {
    static var previews: some View {
        ReportView(document: PreviewMock.document())
            .environment(AppModel())
            .frame(width: 1000, height: 760)
    }
}

@MainActor
struct ScoreSummary_Previews: PreviewProvider {
    static var previews: some View {
        VStack(alignment: .leading, spacing: 20) {
            ScoreSummaryView(overall: PreviewMock.document().result.assessment?.overall)
        }
        .padding()
        .frame(width: 420)
    }
}
#endif
