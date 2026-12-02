import XCTest
@testable import AestheticaCore

final class ResultDecodingTests: XCTestCase {
    func testSampleResultDecodesAllSections() throws {
        let r = try Fixtures.sampleResult()
        XCTAssertEqual(r.schemaVersion, "1.0")
        XCTAssertTrue(r.isSchemaSupported)
        XCTAssertEqual(r.status, .partial)
        XCTAssertEqual(r.analysisID, "11111111-2222-3333-4444-555555555555")
        XCTAssertNotNil(r.createdDate)
        XCTAssertEqual(r.options?.sexPresentation, .unspecified)
        XCTAssertEqual(r.options?.budget, "low")

        XCTAssertEqual(r.inputs.count, 2)
        let i0 = r.inputs[0]
        XCTAssertEqual(i0.landmarks.count, 478)
        XCTAssertEqual(i0.landmarkSD.count, 478)
        XCTAssertEqual(i0.pose?.viewClass, .frontal)
        XCTAssertEqual(i0.camera?.distance?.estimate ?? 0, 0.45, accuracy: 1e-9)
        XCTAssertEqual(i0.camera?.noseMagnificationPct ?? 0, 9.5, accuracy: 1e-9)
        XCTAssertEqual(i0.quality?.issues.count, 2)
        XCTAssertEqual(i0.quality?.issues.first?.correction?.performed, true)
        XCTAssertEqual(i0.quality?.issues.first?.severity, .major)
        XCTAssertEqual(i0.quality?.issues.last?.detection, .suspected)
        XCTAssertEqual(i0.regionReliability["nose"]?.label, .moderate)
        XCTAssertNotNil(i0.landmarkRadiusSD(0))
        XCTAssertEqual(r.inputs[1].faceDetected, false)
        let withError = try AnalysisResult.decode(from: Data(#"{"inputs":[{"input_id":"img0","error":{"code":"corrupted","message":"bad marker"},"reasons":["corrupted: bad marker"]}]}"#.utf8))
        XCTAssertEqual(withError.inputs.first?.errorText, "corrupted: bad marker")
        XCTAssertEqual(withError.inputs.first?.reasons, ["corrupted: bad marker"])
        XCTAssertTrue(r.inputs[1].landmarks.isEmpty)

        XCTAssertEqual(r.measurements.count, 3)
        let nasal = try XCTUnwrap(r.measurement("nasal_width_ratio"))
        XCTAssertEqual(nasal.status, .corrected)
        XCTAssertEqual(nasal.ci95, ClosedInterval(lo: 1.0, hi: 1.16))
        XCTAssertEqual(nasal.reference?.range, ClosedInterval(lo: 0.9, hi: 1.1))
        XCTAssertEqual(nasal.evidenceClass?.level, 1)
        XCTAssertEqual(nasal.geometry?.segments.count, 2)
        XCTAssertEqual(nasal.perInput.first?.method, "normalized")

        let gonial = try XCTUnwrap(r.measurement("gonial_angle"))
        XCTAssertFalse(gonial.isMeasurable)
        XCTAssertEqual(gonial.formattedValue, "Not measurable")
        XCTAssertNil(gonial.formattedUncertainty)
        XCTAssertEqual(r.measurement("canthal_tilt")?.evidenceClass?.level, 4)
        XCTAssertEqual(r.measurement("canthal_tilt")?.formattedValue, "4.20°")

        XCTAssertEqual(r.regions.first?.observations.first?.evidenceClass?.level, 1)
        let a = try XCTUnwrap(r.assessment)
        XCTAssertEqual(a.frameworks.first?.tierProbabilities.first?.tier, "MTN")
        XCTAssertEqual(a.frameworks.first?.notes, ["Community convention (evidence class 4)."])
        XCTAssertEqual(a.weakerPoints.first?.category, .photography)
        XCTAssertEqual(a.interactions.first?.regions, ["nose", "midface"])
        XCTAssertEqual(a.explanationTrace.count, 1)
        if case .score(let v, let interval, let conf, _) = a.overall?.display {
            XCTAssertEqual(v, 6.1)
            XCTAssertEqual(interval, ClosedInterval(lo: 5.2, hi: 7.0))
            XCTAssertEqual(conf, "low")
        } else {
            XCTFail("expected a score")
        }

        XCTAssertEqual(r.guidance.count, 2)
        XCTAssertEqual(r.recommendations.count, 3)
        let brow = r.recommendations[0]
        XCTAssertEqual(brow.costLevel, .low)
        XCTAssertEqual(brow.maintenanceLevel, .medium)
        XCTAssertEqual(brow.evidenceClass?.level, 3)
        XCTAssertEqual(brow.evidenceText, "Preference-dependent.")
        XCTAssertEqual(brow.limitations, ["Individual preference varies."])
        XCTAssertEqual(r.recommendations[1].costLevel, .negligible)
        XCTAssertEqual(r.recommendations[1].evidenceClass?.level, 1)
        XCTAssertEqual(r.recommendations[2].costLevel, .high)
        XCTAssertEqual(r.recommendations[2].priorityTier, .lowConfidence)

        XCTAssertEqual(r.reconstruction?.available, true)
        XCTAssertEqual(r.artifacts.annotated.first?.path, "artifacts/img0_annotated.jpg")
        XCTAssertEqual(r.artifacts.normalized.first?.inputID, "img0")
        XCTAssertEqual(r.provenance?.models.first?.sha256, "abc123")
        XCTAssertEqual(r.provenance?.other["python"], .string("3.12"))
        XCTAssertEqual(r.allQualityIssues.first?.issue.severity, .major)
    }

    func testWithheldScoreIsNeverShownAsNumber() throws {
        let r = try AnalysisResult.decode(from: Fixtures.data("withheld_result.json"))
        XCTAssertEqual(r.status, .qualitativeOnly)
        XCTAssertFalse(r.status.allowsQuantitativeContent)
        // A numeric score is present in the JSON but withheld_reason must win.
        guard case .withheld(let reason)? = r.assessment?.overall?.display else { return XCTFail("expected withheld") }
        XCTAssertTrue(reason.contains("Head pose"))
    }

    func testD011PanelFramingFields() throws {
        let json = #"{"status":"complete","assessment":{"overall":{"score":8.6,"interval":[7.9,9.2],"reference_panel":{"name":"SCUT-FBP5500 raters"},"display":{"value":8.5,"beyond":"above","text":"8.5+ (above the reference panel's measurable range, top ~2%)"},"percentile":{"value":98,"beyond":"above","n":5500},"tier":"T6","tier_probabilities":{"T5":0.3,"T6":0.7}}}}"#
        let o = try XCTUnwrap(AnalysisResult.decode(from: Data(json.utf8)).assessment?.overall)
        XCTAssertEqual(o.referencePanel, "SCUT-FBP5500 raters")
        XCTAssertEqual(o.displayText, "8.5+ (above the reference panel's measurable range, top ~2%)")
        XCTAssertEqual(o.percentile, 98)
        XCTAssertEqual(o.percentileBeyond, "above")
        XCTAssertEqual(o.tierProbabilities.map { $0.tier }, ["T6", "T5"])
        XCTAssertEqual(try AnalysisResult.decode(from: Data(#"{"assessment":{"overall":{"panel":"Panel A"}}}"#.utf8)).assessment?.overall?.referencePanel, "Panel A")
    }

    func testMissingScoreIsWithheld() throws {
        let json = #"{"status":"complete","assessment":{"overall":{"interval":[1,2]}}}"#
        let r = try AnalysisResult.decode(from: Data(json.utf8))
        guard case .withheld? = r.assessment?.overall?.display else { return XCTFail("expected withheld") }
    }

    func testMessyResultDecodesTolerantly() throws {
        let r = try AnalysisResult.decode(from: Fixtures.data("messy_result.json"))
        XCTAssertEqual(r.schemaVersion, "1.3")
        XCTAssertTrue(r.isSchemaSupported)
        XCTAssertEqual(r.engineVersion, "2")
        XCTAssertEqual(r.status.rawValue, "something_new")
        XCTAssertFalse(r.status.allowsQuantitativeContent)
        XCTAssertEqual(r.inputs.count, 1)                  // "not-an-object" skipped
        let i = r.inputs[0]
        XCTAssertEqual(i.width, 1024)
        XCTAssertEqual(i.landmarks.count, 2)                // "bad" and NaN point dropped
        XCTAssertEqual(i.landmarks[1], LandmarkPoint(x: 3, y: 4, z: 5))
        XCTAssertEqual(i.pose?.yaw, 12.5)
        XCTAssertNil(i.pose?.pitch)
        XCTAssertEqual(i.pose?.viewClass, .oblique)         // case-normalised
        XCTAssertEqual(i.quality?.issues.count, 1)
        XCTAssertEqual(i.quality?.issues.first?.severity.rawValue, "catastrophic")
        XCTAssertEqual(i.quality?.issues.first?.id, "pose.yaw")
        XCTAssertEqual(i.regionReliability["nose"]?.label, .low)
        XCTAssertEqual(i.regionReliability["eyes"]?.label, .high)
        XCTAssertEqual(i.regionReliability["lips"]?.label, .unusable)

        XCTAssertEqual(r.measurements.count, 3)             // 17 skipped
        let m1 = r.measurements[0]
        XCTAssertEqual(m1.value, 3.5)
        XCTAssertNil(m1.sd)                                 // NaN → nil
        XCTAssertEqual(m1.ci95, ClosedInterval(lo: 3, hi: 4))
        XCTAssertEqual(m1.status, .measured)
        XCTAssertEqual(m1.reliability, .high)
        XCTAssertNil(r.measurements[1].value)               // Infinity → nil
        XCTAssertNil(r.measurements[1].ci95)                // [1] is not an interval
        XCTAssertFalse(r.measurements[1].isMeasurable)
        XCTAssertEqual(r.measurements[2].evidenceClass?.level, 2)
        XCTAssertEqual(r.measurements[2].perInput.count, 1)

        XCTAssertEqual(r.regions.first?.observations.count, 2)
        XCTAssertEqual(r.regions.first?.observations[1].evidenceClass?.level, 3)
        XCTAssertEqual(r.regions.first?.observations[1].certainty, "0.700")
        XCTAssertEqual(r.regions.first?.name, "Jaw")
        if case .score(let v, _, _, _)? = r.assessment?.overall?.display { XCTAssertEqual(v, 7.5) } else { XCTFail() }
        XCTAssertEqual(r.assessment?.frameworks.first?.tierProbabilities.first?.tier, "B")
        XCTAssertEqual(r.guidance.count, 1)                 // single object accepted
        XCTAssertEqual(r.guidance.first?.priority, 2)
        XCTAssertTrue(r.recommendations.isEmpty)
        XCTAssertEqual(r.artifacts.annotated.count, 1)
        XCTAssertEqual(r.limitations, ["one string"])
    }

    func testUnsupportedSchemaMajorIsDetected() throws {
        let r = try AnalysisResult.decode(from: Data(#"{"schema_version":"2.0","status":"complete"}"#.utf8))
        XCTAssertFalse(r.isSchemaSupported)
    }

    func testEmptyObjectDecodes() throws {
        let r = try AnalysisResult.decode(from: Data("{}".utf8))
        XCTAssertEqual(r.status.rawValue, "unknown")
        XCTAssertTrue(r.inputs.isEmpty)
        XCTAssertNil(r.assessment)
    }

    func testSanitizerOnlyTouchesBareLiterals() throws {
        let raw = #"{"a": NaN, "b": "NaN inside string", "c": [Infinity, -Infinity], "d": "esc \" NaN"}"#
        let cleaned = try XCTUnwrap(JSONSanitizer.replacingNonFiniteLiterals(in: Data(raw.utf8)))
        let v = try JSONDecoder().decode(JSONValue.self, from: cleaned)
        XCTAssertEqual(v["a"], .null)
        XCTAssertEqual(v["b"], .string("NaN inside string"))
        XCTAssertEqual(v["c"], .array([.null, .null]))
        XCTAssertEqual(v["d"], .string("esc \" NaN"))
        XCTAssertNil(JSONSanitizer.replacingNonFiniteLiterals(in: Data(#"{"x":1}"#.utf8)))
    }

    func testEvidenceClassParsing() {
        XCTAssertEqual(EvidenceClass(json: 2)?.level, 2)
        XCTAssertEqual(EvidenceClass(json: "class 4")?.level, 4)
        XCTAssertEqual(EvidenceClass(json: "E5")?.level, 5)
        XCTAssertEqual(EvidenceClass(json: ["class": 1])?.level, 1)
        XCTAssertNil(EvidenceClass(json: "strong")?.level)
        XCTAssertEqual(EvidenceClass(json: "strong")?.raw, "strong")
        XCTAssertNil(EvidenceClass(json: nil))
        // Out-of-range values are preserved as "unclassified" rather than dropped.
        XCTAssertNil(EvidenceClass(json: 9)?.level)
        XCTAssertEqual(EvidenceClass(json: 9)?.title, "Unclassified evidence (9)")
        XCTAssertEqual(EvidenceClass(level: 3).shortLabel, "E3")
    }

    func testOrdinalLevelParsing() {
        XCTAssertEqual(OrdinalLevel.parse(string: "Low"), .low)
        XCTAssertEqual(OrdinalLevel.parse(string: "very high"), .high)
        XCTAssertEqual(OrdinalLevel.parse(string: "$$"), .medium)
        XCTAssertEqual(OrdinalLevel.parse(string: "none"), .negligible)
        XCTAssertEqual(OrdinalLevel.parse(string: "moderate (monthly)"), .medium)
        XCTAssertNil(OrdinalLevel.parse(string: "depends"))
        XCTAssertEqual(OrdinalLevel.parse(.int(3)), .high)
        XCTAssertEqual(OrdinalLevel.parse(["level": "low"]), .low)
    }

    func testOpenEnumRoundTrip() throws {
        let data = try JSONEncoder().encode([Severity.major, Severity(rawValue: "new")])
        XCTAssertEqual(String(decoding: data, as: UTF8.self), #"["major","new"]"#)
        let back = try JSONDecoder().decode([Severity].self, from: data)
        XCTAssertEqual(back, [.major, Severity(rawValue: "new")])
        XCTAssertEqual(ViewClass.nearFrontal.label, "Near frontal")
        XCTAssertTrue(Severity.critical > .minor)
        XCTAssertTrue(Reliability.high > .low)
    }

    func testMeasurementFormatting() {
        XCTAssertEqual(ValueFormatter.format(1.08, unit: "ratio"), "1.08")
        XCTAssertEqual(ValueFormatter.format(123.45, unit: "deg"), "123.5°")
        XCTAssertEqual(ValueFormatter.format(0.1234, unit: "mm"), "0.123 mm")
    }

    func testISO8601Variants() {
        XCTAssertNotNil(ISO8601.parse("2026-12-02T10:15:30Z"))
        XCTAssertNotNil(ISO8601.parse("2026-12-02T10:15:30.123Z"))
        XCTAssertNotNil(ISO8601.parse("2026-12-02T10:15:30.123456"))
        XCTAssertNotNil(ISO8601.parse("2026-12-02T10:15:30"))
        XCTAssertNil(ISO8601.parse("yesterday"))
        let micro = ISO8601.parse("2026-12-02T10:15:30.123456+00:00")
        let milli = ISO8601.parse("2026-12-02T10:15:30.123Z")
        XCTAssertNotNil(micro)
        XCTAssertEqual(micro?.timeIntervalSince1970 ?? 0, milli?.timeIntervalSince1970 ?? 1, accuracy: 0.002)
        XCTAssertNotNil(ISO8601.parse("2026-12-02T10:15:30+01:00"))
    }
}
