import XCTest
import Foundation
@testable import AestheticaCore

/// Exercises the Core API exactly as the SwiftUI views call it (same labels, optional chains and
/// types). The UI target cannot be compiled on Linux; this keeps its Core-facing surface verified.
/// If a view changes how it calls Core, mirror the change here.
final class AppFacingAPITests: XCTestCase {
    func testReportViewsAPISurface() throws {
        let result = try Fixtures.sampleResult()

        // ReportHeader / Overview
        _ = result.createdDate
        _ = result.isSchemaSupported
        _ = result.status.label
        _ = result.status.allowsQuantitativeContent
        _ = result.options?.sexPresentation.label
        let overall = result.assessment?.overall
        switch overall?.display ?? .withheld(reason: "x") {
        case .withheld(let reason): _ = reason
        case .score(let value, let interval, let confidence, let scale): _ = (value, interval?.lo, interval?.hi, interval?.width, confidence, scale)
        }
        _ = overall?.basis
        for c in result.assessment?.components ?? [] { _ = (c.id, c.name, c.score, c.weight, c.interval) }
        for fw in result.assessment?.frameworks ?? [] {
            _ = (fw.id, fw.name, fw.tier, fw.score, fw.interval, fw.notes, fw.evidenceClass?.level)
            for tp in fw.tierProbabilities { _ = (tp.tier, tp.probability) }
        }
        for r in result.regions { _ = (r.id, r.name, r.summary, r.reliability?.label, r.reliability?.reasons) }
        for s in result.assessment?.strengths ?? [] { _ = (s.title, s.explanation, s.basis, s.confidence) }
        for w in result.assessment?.weakerPoints ?? [] { _ = (w.title, w.explanation, w.category?.label, w.basis, w.confidence) }
        _ = result.recommendations.filter { $0.priorityTier == .high }.prefix(4).map { ($0.id, $0.title, $0.proposedChange, $0.category) }
        _ = result.limitations + (result.assessment?.limitations ?? [])

        // ReliabilitySummary
        let primary = result.inputs.first { $0.selected == true } ?? result.inputs.first
        _ = result.inputs.filter { !$0.usedFor.isEmpty || $0.selected == true }.count
        _ = (primary?.quality?.overallLabel, primary?.pose?.viewClass?.label, primary?.camera?.distance?.estimate)
        for (k, v) in primary?.regionReliability.sorted(by: { $0.key < $1.key }) ?? [] { _ = (k, v.label.label, v.reasons) }

        // Regions / RegionDetail / MeasurementRow
        for m in result.measurements {
            _ = (m.id, m.name, m.region, m.isMeasurable, m.formattedValue, m.formattedUncertainty, m.reasons)
            _ = (m.manualOverride, m.role == .community, m.interpretation?.text, m.evidenceClass, m.reliability.label)
            _ = (m.displayCategory, m.geometry?.isEmpty, m.geometry?.allIndices, m.definition, m.formula, m.inclusionNote)
            _ = (m.reference?.description, m.reference?.range, m.reference?.rangeText, m.reference?.sourceIDs, m.percentileClaim?.isNull)
            _ = (m.status.label, m.role.label, m.reliability.rank, m.relativeUncertainty, m.unit)
            for p in m.perInput { _ = (p.inputID, p.value, p.sd, p.method, p.weight, p.excludedReason) }
        }
        for o in result.regions.first?.observations ?? [] { _ = (o.text, o.evidenceClass, o.certainty, o.basisMeasurements) }
        for i in result.assessment?.interactions ?? [] { _ = (i.title, i.explanation, i.regions, i.basis) }
        _ = ReportLinks.names(for: ["nasal_width_ratio"], in: result)
        _ = result.inputs.compactMap { $0.regionReliability["nose"] }.flatMap { $0.reasons }

        // Photo section
        for input in result.inputs {
            _ = (input.displayName, input.isVideoFrame, input.faceDetected, input.selectionReason, input.selected, input.errorText, input.reasons)
            _ = (input.width, input.height, input.pose?.yaw, input.pose?.pitch, input.camera?.f35, input.camera?.f35Source)
            _ = (input.camera?.noseMagnificationPct, input.expression?.state)
            for issue in (input.quality?.issues ?? []).sorted(by: { $0.severity > $1.severity }) {
                _ = (issue.id, issue.title, issue.detection == .suspected, issue.severity.label, issue.impact, issue.evidence)
                _ = (issue.affectedRegions, issue.affectedMeasurements, issue.correction?.performed, issue.correction?.method)
                _ = (issue.correction?.validated, issue.correction?.residualNote, issue.remainingUncertainty, issue.instruction)
                _ = ReportLinks.affectedMeasurements(for: issue, in: result).map { $0.name }
                _ = ReportLinks.guidance(for: issue, in: result).first?.instruction
                _ = issue.evidence.keys.sorted().map { k in (k, issue.evidence[k]?.displayString) }
            }
        }
        for g in ReportLinks.sortedGuidance(result.guidance) {
            _ = (g.title, g.kind == .measuredAdjustment, g.instruction, g.rationale, g.expectedBenefit, g.affectedMeasurements)
        }

        // Recommendations
        var filter = RecommendationFilter()
        filter.budget = PreferenceLevel(rawValue: result.options?.budget ?? "") ?? .any
        filter.maintenance = PreferenceLevel(rawValue: result.options?.maintenance ?? "") ?? .any
        filter.categories.insert(ImprovementCategory.grooming.rawValue)
        filter.includeUnknownLevels = true
        for group in filter.grouped(result.recommendations) {
            _ = RecommendationFilter.tierTitle(group.tier)
            for r in group.items {
                _ = (r.id, r.title, r.category, r.domain, r.evidenceClass, r.confidence, r.proposedChange, r.rationale, r.evidenceText)
                _ = (r.cost?.stringValue, r.cost?.displayString, r.costLevel?.label, r.effortLevel, r.maintenanceLevel, r.reversibility)
                _ = (r.risks, r.limitations, r.observationBasis, r.steps)
            }
        }

        // Technical appendix
        var query = MeasurementQuery()
        query.search = "n"; query.region = "nose"; query.minimumReliability = .low
        query.includeNotMeasurable = true; query.onlyManualOverrides = false
        _ = query.apply(result.measurements)
        _ = (result.schemaVersion, result.engineVersion, result.methodologyVersion, result.analysisID, result.options?.frameworks)
        for model in result.provenance?.models ?? [] { _ = (model.id, model.version, model.sha256.map { String($0.prefix(12)) }) }
        _ = result.provenance?.registryVersions.keys.sorted()
        _ = result.provenance?.other.isEmpty
        _ = result.assessment?.explanationTrace.isEmpty
        _ = result.assessment?.sensitivity
        _ = result.measurement("x")
        _ = result.input("img0")
        _ = ValueFormatter.format(1.0, unit: "mm")
    }

    func testExplorerAndMeshAPISurface() throws {
        let result = try Fixtures.sampleResult()
        let input = try XCTUnwrap(result.inputs.first)
        var overrides = LandmarkOverrides()
        overrides.set(inputID: input.inputID, index: 1, x: 1, y: 2)
        let landmarks = OverlayGeometry.applying(overrides, to: input.landmarks, inputID: input.inputID)
        _ = Set(overrides.indices(for: input.inputID))
        _ = OverlayGeometry.nearestLandmark(to: Double(10), Double(10), in: landmarks, radius: Double(5))
        _ = OverlayGeometry.angle(a: landmarks[0], vertex: landmarks[1], b: landmarks[2])
        _ = OverlayGeometry.modifiedMeasurementIDs(original: result, corrected: result)
        _ = input.landmarkRadiusSD(0)
        for (_, edges) in FaceMeshTopology.contourGroups { for e in edges { _ = (e[0], e[1]) } }
        let g = try XCTUnwrap(result.measurement("nasal_width_ratio")?.geometry)
        _ = (g.segments, g.polylines, g.angles, g.points, (g.segments.first ?? g.angles.first)?.first)
        _ = result.artifacts.normalized.first { $0.inputID == input.inputID }?.path
        _ = (landmarks[0].x, landmarks[0].y)

        let rec = try XCTUnwrap(result.reconstruction)
        _ = (rec.available, rec.meshPath, rec.observedVertexMask, rec.method, rec.caveats)
        let mesh = MeshData(positions: [0, 0, 0, 1, 0, 0, 0, 1, 0], triangles: [0, 1, 2], observed: [true, false, true])
        _ = (mesh.vertexCount, mesh.triangleCount, mesh.observed, mesh.observedFraction, mesh.positions, mesh.triangles)
        if let b = mesh.bounds { _ = (b.min.0, b.max.2) }
        _ = mesh.vertexNormals()
        _ = try? MeshLoader.load(url: URL(fileURLWithPath: "/nonexistent.obj"), observedMask: nil) { URL(fileURLWithPath: $0) }
    }

    func testCaptureAPISurface() {
        let guide = CaptureGuide()
        guide.horizontalFOVDegrees = 70
        guide.reset()
        var sample = CaptureFrameSample(timestamp: 0, faceCount: 1, faceRect: nil, yaw: nil, pitch: nil, roll: nil,
                                        imageWidthPixels: 1280, imageHeightPixels: 720)
        sample.faceRect = CaptureRect(x: Double(0.3), y: Double(1 - 0.7), width: Double(0.3), height: Double(0.4))
        sample.pitch = Optional(3.0).map { $0 * 1 }
        sample.interPupilPixels = hypot(10.0, 2.0)
        let r = (x: 100.0, y: 100.0), l = (x: 160.0, y: 101.0)
        sample.roll = FaceGeometryCues.roll(subjectRightEye: r, subjectLeftEye: l)
        let off = FaceGeometryCues.noseOffset(subjectRightEye: r, subjectLeftEye: l, noseTip: (x: 135.0, y: 130.0))
        sample.yaw = FaceGeometryCues.signedYaw(detectorYawDegrees: 4, noseOffset: off)
        sample.captureQuality = 0.5
        sample.faceLuma = 0.5; sample.faceLumaSubjectRight = 0.5; sample.faceLumaSubjectLeft = 0.5
        let eval = guide.evaluate(sample, target: .frontal, autoCaptureEnabled: false)
        _ = (eval.isReady, eval.score, eval.primaryMessage, eval.estimatedDistanceMeters, eval.shouldAutoCapture, eval.readyDuration)
        for a in eval.adjustments.prefix(4) { _ = (a.id, a.message, a.symbolName, a.blocking) }
        for t in CaptureTarget.allCases { _ = (t.id, t.title, t.instruction, t.isProfile, t.fileStem) }
        _ = sample.faceRect.map { ($0.x, $0.y, $0.width, $0.height) }
        _ = ISO8601.string(Date())
    }

    func testLibraryAndSettingsAPISurface() throws {
        let root = try makeTempDir()
        defer { try? FileManager.default.removeItem(at: root) }
        let settings = AppSettings()
        let paths = AppPaths.standard(settings: settings, environment: ["AESTHETICA_HOME": root.path])
        let lib = LibraryStore(paths: paths)
        _ = (paths.engineDir, paths.capturesDir, paths.libraryDir, paths.dataRoot, paths.settingsFile, paths.root)
        _ = lib.entries()
        _ = lib.diskUsage()
        _ = LibraryStore.exportsFolder
        _ = (settings.performanceMode.label, settings.performanceMode.ttaPasses, settings.defaultSexPresentation.label)
        _ = (settings.budget.label, settings.maintenance, settings.preferences.answeredCount, settings.showCommunityFrameworks)
        _ = (settings.exportIncludeLandmarks, settings.exportIncludeSourceNames, settings.excludeLibraryFromBackups)
        _ = (settings.autoCaptureEnabled, settings.captureIncludeHeadTurnVideo, settings.showCaptureDiagnostics)
        _ = (settings.cameraHorizontalFOVDegrees, settings.analyzeInactivityTimeoutSeconds, settings.exportIncludePhotos)
        _ = (settings.exportIncludeEXIF, settings.enginePythonPath, settings.dataLocation)
        let entry = LibraryEntry(id: "x", title: "t", inputNames: [], sexPresentation: .unspecified)
        _ = (entry.state == .complete, entry.resultStatus, entry.hasOverrides, entry.thumbnailPath, entry.createdAt, entry.errorMessage)
        _ = ExportFiles.suggestedName(for: entry, format: .pdf)
        _ = ExportFormat.allCases.map { ($0.id, $0.label) }
        _ = EngineLocator.installerScript(bundleResources: nil)
        _ = EncyclopediaIndex.defaultRoots(bundleResources: nil, paths: paths)
        let articles = EncyclopediaIndex.load(roots: [])
        for a in EncyclopediaIndex.search("x", in: articles) {
            _ = (a.id, a.title, a.category, a.evidenceClasses, a.tags, a.sources, a.url, a.body)
        }
        for b in MarkdownParser.blocks("# T\n\ntext") {
            switch b {
            case .heading(let level, let text): _ = (level, text)
            case .paragraph(let t), .quote(let t): _ = t
            case .bullet(let items, let ordered): _ = (items, ordered)
            case .code(_, let text): _ = text
            case .table(let header, let rows): _ = (header, rows)
            case .rule: break
            }
        }
        let e = EvidenceClass(level: 2)
        _ = (e.shortLabel, e.title, e.level, e.raw)
        let state = EngineState.running(pid: 1)
        switch state {
        case .running(let pid): _ = pid
        case .crashed(let status): _ = status
        case .unavailable(let why): _ = why
        case .stopped: break
        }
        _ = (PingInfo.self, QuickCheckResult.self, SimulationOutput.self)
        _ = ResultComparison.generalCaveat
    }
}

/// Core API used by the views added for the 2026-12-02 engine outputs (same call shapes as the UI).
final class AppFacingAPIv2Tests: XCTestCase {
    func testNewResultSurface() throws {
        let r = try AnalysisResult.decode(from: Fixtures.data("real_two_female.json"))
        let o = try XCTUnwrap(r.assessment?.overall)
        _ = (o.displayText, o.beyondReferenceRange, o.intervalLevel, o.percentile, o.percentileBeyond, o.tier, o.referencePanel)
        for p in o.referencePercentiles { _ = (p.id, p.text, p.panelName, p.value) }
        _ = o.individualRaterRange?.text
        if let u = o.uncertainty {
            for part in u.parts.filter({ ($0.share ?? 0) > 0.005 }) { _ = (part.id, part.name, part.share, part.name == u.dominant) }
            _ = (u.explanation, u.retakeWouldHelp)
        }
        for n in o.photoConditionNotes { _ = n }
        for fw in r.assessment?.frameworks ?? [] {
            _ = (fw.tierSummary, fw.communityLabel, fw.score, fw.interval, fw.notes, fw.evidenceClass)
            _ = fw.tierProbabilities.map { TierProbability(tier: fw.label(forTier: $0.tier), probability: $0.probability) }
            _ = (fw.mostLikelyTier ?? fw.tierID).map { fw.label(forTier: $0) }
        }
        for c in r.assessment?.components ?? [] { _ = (c.isScored, c.evidenceClass, c.unit, c.positionNote ?? c.intervalNote, c.interval, c.score) }
        for s in r.assessment?.strengths ?? [] { _ = (s.rank, s.relativeStrength, s.evidenceClass, s.contributionPoints, s.title) }
        for w in r.assessment?.weakerPoints ?? [] { _ = (w.category, w.evidenceClass, w.contributionPoints) }
        for input in r.inputs {
            _ = (input.timestamp, input.frameIndex, input.video?.selectionReason)
            if let p = input.profile {
                _ = (p.wasAnalyzed, p.facing, p.used, p.note, p.measurements.filter { $0.isMeasurable }.map { $0.name })
                for lm in p.landmarks { _ = (lm.id, lm.x, lm.y, lm.fidelity == "good") }
                if let first = p.silhouette.first { _ = (first.x, first.y) }
            }
        }
        if let f = r.fusion {
            _ = (f.summary, f.vary, f.outliers, f.identityWarnings, f.note, f.inputs.count)
            for i in f.inputs { _ = (i.id, i.label ?? i.inputID, i.viewClass, i.nUsed, i.nExcludedView, i.nExcludedQuality, i.nOutlier) }
        }
        for v in r.videos {
            _ = (v.id, v.sourceName ?? v.videoID, v.duration, v.fps, v.notes)
            for fr in v.selected { _ = (fr.id, fr.timecode, fr.bin, fr.reason, v.inputID(for: fr)) }
        }
        for g in r.guidance {
            _ = (g.kind == .measuredAdjustment, g.informational, g.priorityClass, g.blocking, g.measured, g.target)
            if let plan = g.capturePlan { _ = (plan.checklist, plan.views.map { v in v.title + (v.status ?? "") }) }
        }
        let plan = try XCTUnwrap(r.capturePlan)
        _ = (plan.videoRecommended, plan.videoProtocol)
        var crit = CaptureCriteria()
        crit.apply(plan)
        for step in CaptureStep.steps(from: plan) { _ = (step.id, step.title, step.instruction, step.status, step.reason, step.required, step.isProfile, step.fileStem) }
        _ = CaptureStep(target: .frontal)
        for rec in r.recommendations {
            _ = (rec.isEducationalOnly, rec.isSafetyCard, rec.visible, rec.section, rec.isGeneralTip, rec.riskLevel)
            _ = (rec.costText ?? rec.costLevel?.label, rec.caveats, rec.preferenceNotes, rec.stylistScript, rec.relatedArticles)
            _ = (rec.category?.rawValue ?? rec.domain, rec.effort?.stringValue, rec.effort?["label"]?.stringValue)
        }
        if let rec = r.reconstruction { _ = (rec.yUp, rec.nViews, rec.medianVertexSD, rec.scaleSource, rec.flagLegend, rec.flagCounts) }
        let mesh = MeshData(positions: [], triangles: [], observed: nil, flags: [2, 1, 0])
        _ = (mesh.flagCounts[2], mesh.flags != nil)
    }

    func testStyleLabAndKnowledgeSurface() throws {
        let caps = try SimulationCapabilities.decode(from: Fixtures.data("real_simulate_capabilities.json"))
        var values = SimulationParamValues()
        for k in caps.offeredKinds {
            _ = (k.id, k.title, k.educational, k.experimental, k.notAvailable.map { "\($0.item) \($0.reason)" })
            for p in k.params {
                switch p.kind {
                case .float, .int: if let r = p.range, r.hi > r.lo { values.set(p.name, .double(values.double(p))) }
                case .bool: values.set(p.name, .bool(values.bool(p)))
                case .enumeration: values.set(p.name, .string(values.choice(p)))
                case .color: _ = values.values[p.name]?.stringValue
                case .string: values.set(p.name, nil)
                default: break
                }
                _ = (p.id, p.title, p.help, p.choices)
            }
            _ = values.params(for: k)
        }
        let paths = AppPaths(root: URL(fileURLWithPath: "/tmp/none"))
        _ = KnowledgeBase.defaultDirectories(bundleResources: nil, paths: paths)
        let index = ##"{"articles":[{"id":"a/b","title":"T","category":"c","body_markdown":"# T","sources":[]}],"categories":[]}"##
        let kb = try KnowledgeBase(index: Data(index.utf8), searchIndex: nil)
        for a in kb.search("t") { _ = (a.id, a.title, a.evidenceClasses, a.category, a.relatedArticles, a.relatedMeasurements, a.lastReviewed) }
        _ = (kb.articles.count, kb.categories.first { $0.id == "c" }?.title, kb.evidenceClassInfo[1].map { "\($0.code) \($0.label) \($0.description)" })
        let resolved = KnowledgeBase.resolveCitations(in: "x", sources: [])
        for src in resolved.cited { _ = (src.citation, src.link?.absoluteString) }
        _ = kb.article(forMeasurement: "x")?.title
    }
}

/// Core API used by the preference / privacy / re-analysis UI (same call shapes as the views).
final class AppFacingAPIv3Tests: XCTestCase {
    func testPreferencesPrivacySurface() {
        var prefs = UserPreferences()
        for section in PreferenceQuestion.Section.allCases {
            _ = (section.id, section.title, section.footer)
            for q in PreferenceCatalog.questions.filter({ $0.section == section }) {
                _ = (q.id, q.title, q.help, q.multi, q.key)
                if q.multi {
                    for o in q.options { prefs.toggle(q.key, o.value, on: !prefs.values(q.key).contains(o.value)) }
                } else {
                    let current = prefs.value(q.key) ?? ""
                    prefs.set(q.key, current.isEmpty ? q.options.first?.value : nil)
                    for o in q.options { _ = (o.value, o.label) }
                }
            }
        }
        prefs.showAllStylingOptions = true
        _ = (prefs.answeredCount, PreferenceCatalog.questions.count)
        var settings = AppSettings()
        settings.preferences = prefs
        _ = ExportPrivacy(includePhotos: settings.exportIncludePhotos, includeEXIF: settings.exportIncludeEXIF,
                          includeLandmarks: settings.exportIncludeLandmarks, includeSourceNames: settings.exportIncludeSourceNames)
        _ = (settings.excludeLibraryFromBackups, PerformanceMode.allCases.map { ($0.id, $0.label, $0.ttaPasses) })
        var options = AnalyzeOptions(outputDirectory: URL(fileURLWithPath: "/tmp"))
        options.preferences = prefs
        _ = options.userPrefs
        if case .score? = Optional(OverallScore.Display.withheld(reason: "x")) { XCTFail() }
    }
}
