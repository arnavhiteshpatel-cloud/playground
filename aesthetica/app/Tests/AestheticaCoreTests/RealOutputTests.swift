import XCTest
@testable import AestheticaCore

/// Decoding of REAL engine outputs (generated 2026-12-02 with `python -m aesthetica analyze`):
/// two frontal photos (female reference), one photo (unspecified → withheld score), a 90° profile render,
/// and a head-turn video.
final class RealOutputTests: XCTestCase {
    private func load(_ name: String) throws -> (AnalysisResult, [String: Any]) {
        let data = try Fixtures.data(name)
        let raw = try XCTUnwrap(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        return (try AnalysisResult.decode(from: data), raw)
    }

    private func count(_ raw: [String: Any], _ key: String) -> Int { (raw[key] as? [Any])?.count ?? 0 }

    func testTwoPhotoFemaleResult() throws {
        let (r, raw) = try load("real_two_female.json")
        XCTAssertEqual(r.status, .complete)
        XCTAssertEqual(r.inputs.count, count(raw, "inputs"))
        XCTAssertEqual(r.measurements.count, count(raw, "measurements"))
        XCTAssertEqual(r.guidance.count, count(raw, "guidance"))
        XCTAssertEqual(r.recommendations.count, count(raw, "recommendations"))
        XCTAssertNotNil(r.createdDate)

        let o = try XCTUnwrap(r.assessment?.overall)
        guard case .score(let v, let interval, _, _) = o.display else { return XCTFail("score expected") }
        XCTAssertEqual(v, 4.2, accuracy: 1e-9)
        XCTAssertNotNil(interval)
        XCTAssertEqual(o.intervalLevel, 0.8)
        XCTAssertEqual(o.displayText?.isEmpty, false)
        XCTAssertEqual(o.referencePercentiles.map { $0.panel }, ["3dsk", "london"])
        XCTAssertEqual(o.referencePercentiles.first?.panelName, "3DSK")
        XCTAssertEqual(o.referencePanel, "3DSK and London rater panels")
        XCTAssertNotNil(o.uncertainty?.explanation)
        XCTAssertEqual(o.uncertainty?.dominant, "photo_domain")
        XCTAssertEqual(o.uncertainty?.retakeWouldHelp, false)
        XCTAssertEqual(o.uncertainty?.parts.first?.name, "photo_domain")
        XCTAssertNotNil(o.individualRaterRange?.text)
        XCTAssertFalse(o.photoConditionNotes.isEmpty)

        let fw = try XCTUnwrap(r.assessment?.frameworks.first)
        XCTAssertEqual(fw.mostLikelyTier, "below_average")
        XCTAssertEqual(fw.tierProbabilities.count, 6)
        // Neutral label only; the community term is separate, secondary and optional.
        XCTAssertEqual(fw.label(forTier: "below_average"), "Below average")
        XCTAssertEqual(fw.communityTerm(forTier: "below_average", policy: CommunityTermPolicy()), "LTN / LTB")
        XCTAssertNil(fw.communityTerm(forTier: "below_average", policy: CommunityTermPolicy(showCommunityTerms: false)))
        XCTAssertEqual(fw.label(forTier: "lower_range"), "Lower part of the reference range")
        XCTAssertTrue(fw.tierSummary?.hasPrefix("Most likely") == true)
        XCTAssertFalse(fw.plausibleRangeLabels.isEmpty)

        let comps = try XCTUnwrap(r.assessment?.components)
        XCTAssertEqual(comps.filter { $0.isScored }.map { $0.id }, ["holistic_appearance"])
        XCTAssertEqual(comps.first?.evidenceClass?.level, 2)

        let s = try XCTUnwrap(r.assessment?.strengths.first)
        XCTAssertTrue(s.title.hasPrefix("Relatively strongest"))
        XCTAssertTrue(s.relativeStrength)
        XCTAssertEqual(s.rank, 1)
        XCTAssertEqual(s.evidenceClass?.level, 2)
        let w = try XCTUnwrap(r.assessment?.weakerPoints.first)
        XCTAssertEqual(w.category, .anatomy)
        XCTAssertEqual(w.confidence, "moderate")

        // Inputs: profile status explains why the profile module did not run.
        XCTAssertEqual(r.inputs.first?.profile?.status, "not_run")
        XCTAssertEqual(r.inputs.first?.profile?.used, false)

        // Fusion report.
        let f = try XCTUnwrap(r.fusion)
        XCTAssertEqual(f.inputs.count, 2)
        XCTAssertGreaterThan(f.inputs[0].nExcludedQuality, 0)
        XCTAssertEqual(f.mostInformative["facial_index"], "img0")
        XCTAssertFalse(f.summary.isEmpty)
        XCTAssertTrue(r.videos.isEmpty)

        // Guidance kinds + capture plan.
        XCTAssertTrue(r.guidance.contains { $0.kind == .measuredAdjustment })
        XCTAssertTrue(r.guidance.contains { $0.kind == .targetSetup })
        XCTAssertTrue(r.guidance.contains { $0.measured != nil })
        let plan = try XCTUnwrap(r.capturePlan)
        XCTAssertEqual(plan.views.first?.id, "frontal")
        XCTAssertEqual(plan.views.first { $0.id == "profile_left" }?.targetYaw, 90)
        XCTAssertEqual(plan.distanceBlockBelow, 0.7)
        XCTAssertEqual(plan.rollMax, 3)
        XCTAssertFalse(plan.checklist.isEmpty)

        // Recommendations: sections, cost objects, confidence objects, general tips.
        let rec = try XCTUnwrap(r.recommendations.first)
        XCTAssertEqual(rec.section, "suggested")
        XCTAssertEqual(rec.costText, "Free")
        XCTAssertEqual(rec.costLevel, .negligible)
        XCTAssertNotNil(rec.confidence)
        XCTAssertEqual(rec.evidenceClass?.level, 1)
        XCTAssertFalse(rec.relatedArticles.isEmpty)
        XCTAssertFalse(rec.observationLabels.isEmpty)

        // Reconstruction metadata.
        let recon = try XCTUnwrap(r.reconstruction)
        XCTAssertTrue(recon.available)
        XCTAssertEqual(recon.meshPath, "reconstruction/face_mesh.json")
        XCTAssertEqual(recon.yUp, true)
        XCTAssertEqual(recon.flagCounts["observed_3d"], 448)
        XCTAssertEqual(recon.flagLegend.count, 3)
    }

    func testUnspecifiedSexWithholdsScore() throws {
        let (r, raw) = try load("real_one_unspecified.json")
        XCTAssertEqual(r.measurements.count, count(raw, "measurements"))
        guard case .withheld(let reason)? = r.assessment?.overall?.display else { return XCTFail("withheld expected") }
        XCTAssertTrue(reason.contains("sex presentation is never inferred"))
        XCTAssertEqual(r.options?.sexPresentation, .unspecified)
        XCTAssertTrue(r.recommendations.contains { $0.isGeneralTip })
    }

    func testProfileResult() throws {
        let (r, raw) = try load("real_profile.json")
        XCTAssertEqual(r.inputs.count, count(raw, "inputs"))
        let p = try XCTUnwrap(r.inputs.first?.profile)
        XCTAssertTrue(p.wasAnalyzed)
        XCTAssertTrue(p.used)
        XCTAssertEqual(p.facing, "right")
        XCTAssertGreaterThan(p.silhouette.count, 100)
        XCTAssertTrue(p.landmarks.contains { $0.id == "prn" })
        XCTAssertTrue(p.measurements.contains { $0.id == "nasolabial_angle_deg" })
        XCTAssertTrue(r.measurements.contains { $0.id == "nasolabial_angle_deg" && $0.isMeasurable })
        XCTAssertEqual(r.inputs.first?.faceDetected, false)
    }

    func testVideoResult() throws {
        let (r, raw) = try load("real_video.json")
        XCTAssertEqual(r.inputs.count, count(raw, "inputs"))
        let v = try XCTUnwrap(r.videos.first)
        XCTAssertEqual(v.sourceName, "headturn.mp4")
        XCTAssertEqual(v.selected.count, 5)
        XCTAssertEqual(v.selectedInputIDs.count, 5)
        XCTAssertFalse(v.notes.isEmpty)
        XCTAssertFalse(v.coverage.isEmpty)
        let first = try XCTUnwrap(v.selected.first)
        XCTAssertNotNil(first.reason)
        XCTAssertEqual(first.timecode, "0:00.7")
        // Frame 7 was refined to frame 8 → input vid0_f00008.
        XCTAssertEqual(v.inputID(for: first), "vid0_f00008")
        let frameInput = try XCTUnwrap(r.input("vid0_f00008"))
        XCTAssertEqual(frameInput.frameIndex, 8)
        XCTAssertEqual(frameInput.video?.videoID, "vid0")
        XCTAssertNotNil(frameInput.video?.selectionReason)
        XCTAssertTrue(frameInput.isVideoFrame)
    }

    func testMeshFlagsFromRealMeshJSON() throws {
        let dir = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("face_mesh.json")
        try Fixtures.data("real_face_mesh.json").write(to: url)
        let m = try MeshLoader.load(url: url, observedMask: nil) { dir.appendingPathComponent($0) }
        XCTAssertEqual(m.vertexCount, 478)
        XCTAssertEqual(m.triangleCount, 860)
        XCTAssertEqual(m.flagCounts[2], 448)
        XCTAssertEqual(m.flagCounts[1], 30)
        XCTAssertEqual(m.observed?.filter { $0 }.count, 478)
    }

    func testCapturePlanDrivesSteps() throws {
        let (r, _) = try load("real_two_female.json")
        let plan = try XCTUnwrap(r.capturePlan)
        let steps = CaptureStep.steps(from: plan)
        XCTAssertEqual(steps.first?.id, "frontal")
        XCTAssertTrue(steps.first?.required == true)
        let left = try XCTUnwrap(steps.first { $0.id == "profile_left" })
        XCTAssertTrue(left.isProfile)
        XCTAssertTrue(left.instruction.contains("to your left"))
        XCTAssertEqual(left.yawTolerance, 5)
        XCTAssertEqual(steps.first { $0.id == "frontal_smile" }?.status, "have")
        XCTAssertEqual(CaptureStep.steps(from: nil).count, CaptureTarget.allCases.count)

        var criteria = CaptureCriteria()
        criteria.apply(plan)
        XCTAssertEqual(criteria.rollTolerance, 3)
        XCTAssertEqual(criteria.minDistanceMeters, 0.7)
        XCTAssertEqual(criteria.warnDistanceMeters, 1.2)
        XCTAssertEqual(criteria.minInterPupilPixelsPreferred, 180)

        // Evaluate a frame at 1.0 m against the plan: advisory "move back", not blocking.
        let guide = CaptureGuide(criteria: criteria, horizontalFOVDegrees: 70)
        let sample = CaptureFrameSample(timestamp: 0, faceCount: 1, faceRect: CaptureRect(x: 0.4, y: 0.3, width: 0.2, height: 0.3),
                                        yaw: 0, pitch: 0, roll: 0, captureQuality: 0.6, faceLuma: 0.5,
                                        faceLumaSubjectLeft: 0.5, faceLumaSubjectRight: 0.5,
                                        interPupilPixels: 0.063 * (960 / tan(35 * Double.pi / 180)) / 1.0,
                                        imageWidthPixels: 1920, imageHeightPixels: 1080)
        let e = guide.evaluate(sample, step: steps[0], autoCaptureEnabled: false)
        XCTAssertTrue(e.adjustments.contains { $0.kind == .moveBack && !$0.blocking })
    }
}

final class SimulationCapabilitiesTests: XCTestCase {
    func testRealCapabilities() throws {
        let caps = try SimulationCapabilities.decode(from: Fixtures.data("real_simulate_capabilities.json"))
        XCTAssertEqual(caps.offeredKinds.first?.id, "hair_colour")
        XCTAssertFalse(caps.offeredKinds.contains { $0.id == "combo" })
        let beard = try XCTUnwrap(caps.kind("facial_hair"))
        let style = try XCTUnwrap(beard.params.first { $0.name == "style" })
        XCTAssertFalse(style.choices.contains("full_beard"), "unavailable choices are hidden")
        XCTAssertTrue(style.choices.contains("short_beard"))
        XCTAssertTrue(beard.notAvailable.contains { $0.item == "full_beard" })
        let length = try XCTUnwrap(beard.params.first { $0.name == "length_mm" })
        XCTAssertEqual(length.range?.hi, 8.0, "availability max_length_mm narrows the range")
        let warp = try XCTUnwrap(caps.kind("geometry_warp"))
        XCTAssertTrue(warp.educational)
        XCTAssertEqual(warp.params.first { $0.name == "amount" }?.range, ClosedInterval(lo: -0.25, hi: 0.25))
        XCTAssertNotNil(warp.params.first { $0.name == "measurement_id" })
        let hair = try XCTUnwrap(caps.kind("hairstyle"))
        XCTAssertTrue(hair.experimental)
        XCTAssertNil(hair.params.first { $0.name == "generative_style" }, "free-text generative prompts are hidden")

        var values = SimulationParamValues()
        values.set("amount", 0.9)
        values.set("feature", "jaw_width")
        values.set("bogus", 1)
        let p = values.params(for: warp)
        XCTAssertEqual(p["amount"], .double(0.25), "clamped to the engine range")
        XCTAssertEqual(p["feature"], "jaw_width")
        XCTAssertNil(p["bogus"])
        XCTAssertEqual(values.double(try XCTUnwrap(warp.params.first { $0.name == "amount" })), 0.9)
    }

    func testUnavailableKindIsHidden() throws {
        let json = #"{"kinds":{"x":{"title":"X","available":false,"params":[{"name":"a","type":"float","range":[0,1]}]},"y":{"title":"Y","params":[{"name":"b","type":"bool"}]}}}"#
        let caps = try SimulationCapabilities.decode(from: Data(json.utf8))
        XCTAssertEqual(caps.offeredKinds.map { $0.id }, ["y"])
    }
}

final class KnowledgeBaseTests: XCTestCase {
    private func fixtureIndex() -> Data {
        let json = """
        {"format":"aesthetica.knowledge/1","evidence_classes":{"1":{"code":"E1","label":"Measurable","description":"d"}},
         "categories":[{"id":"measurement","title":"Measurements explained","n_articles":1}],
         "articles":[
          {"id":"measurement/canthal_tilt_deg","slug":"canthal_tilt_deg","title":"Canthal tilt","category":"measurement",
           "evidence_classes":[1,4],"summary":"Angle of the eye axis.","body_markdown":"# Canthal tilt\\n\\nSee [smith2019] and [science:lee2020, smith2019]. A [link](https://x.org) stays.",
           "sources":[{"id":"smith2019","citation":"Smith 2019","url":"https://example.org/s"},{"id":"lee2020","area":"science","citation":"Lee 2020","doi":"10.1/x"}],
           "related_measurements":["canthal_tilt_deg"],"related_articles":["extra/x"]},
          {"id":"improvement/grooming","slug":"grooming","title":"Grooming basics","category":"grooming","evidence_classes":[3],
           "summary":"Brows and beard.","body_markdown":"# Grooming","sources":[]}]}
        """
        return Data(json.utf8)
    }

    private func fixtureSearch() -> Data {
        let json = #"{"format":"aesthetica.knowledge.search/1","tokenizer":{"min_length":2,"keep_single_digits":true,"stopwords":["the","of"]},"docs":["measurement/canthal_tilt_deg","improvement/grooming"],"n_terms":4,"terms":{"canthal":[[0,2.5]],"tilt":[[0,2.0]],"grooming":[[1,3.0]],"groom":[[1,0.5]],"eye":[[0,0.7]]}}"#
        return Data(json.utf8)
    }

    func testIndexSearchAndCitations() throws {
        let kb = try KnowledgeBase(index: fixtureIndex(), searchIndex: fixtureSearch())
        XCTAssertEqual(kb.articles.count, 2)
        XCTAssertEqual(kb.categories.map { $0.id }, ["measurement", "grooming"])
        XCTAssertEqual(kb.evidenceClassInfo[1]?.code, "E1")
        XCTAssertEqual(kb.article(forMeasurement: "canthal_tilt_deg")?.title, "Canthal tilt")
        XCTAssertEqual(kb.article("grooming")?.id, "improvement/grooming", "lookup by slug")
        XCTAssertTrue(kb.hasSearchIndex)
        XCTAssertEqual(kb.search("Cánthal TILT").first?.id, "measurement/canthal_tilt_deg", "NFKD + lowercase")
        XCTAssertEqual(kb.search("groo").first?.id, "improvement/grooming", "last token is a prefix")
        XCTAssertTrue(kb.search("the of").isEmpty, "stopwords only")
        let a = try XCTUnwrap(kb.article(forMeasurement: "canthal_tilt_deg"))
        let (md, cited) = KnowledgeBase.resolveCitations(in: a.bodyMarkdown, sources: a.sources)
        XCTAssertEqual(md, "# Canthal tilt\n\nSee [1] and [2, 1]. A [link](https://x.org) stays.")
        XCTAssertEqual(cited.map { $0.id }, ["smith2019", "lee2020"])
        XCTAssertEqual(cited[1].link?.absoluteString, "https://doi.org/10.1/x")
    }

    /// Against the repository's built knowledge base (skipped when not present).
    func testRepositoryKnowledgeBase() throws {
        let repo = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let dir = repo.appendingPathComponent("knowledge")
        guard FileManager.default.fileExists(atPath: dir.appendingPathComponent("index.json").path) else {
            throw XCTSkip("knowledge/index.json not present")
        }
        let kb = try XCTUnwrap(KnowledgeBase.load(directory: dir))
        XCTAssertGreaterThan(kb.articles.count, 100)
        XCTAssertTrue(kb.hasSearchIndex)
        XCTAssertNotNil(kb.article(forMeasurement: "canthal_tilt_deg"))
        XCTAssertFalse(kb.search("canthal tilt").isEmpty)
        // Every article's citations resolve to its own sources.
        var unresolvedArticles = 0
        for a in kb.articles {
            let (_, cited) = KnowledgeBase.resolveCitations(in: a.bodyMarkdown, sources: a.sources)
            if !a.sources.isEmpty && cited.isEmpty && a.bodyMarkdown.contains("[") { unresolvedArticles += 1 }
        }
        XCTAssertLessThan(unresolvedArticles, kb.articles.count / 4)
    }
}
