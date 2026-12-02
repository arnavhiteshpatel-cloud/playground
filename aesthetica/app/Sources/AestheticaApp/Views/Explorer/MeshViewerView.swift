import SwiftUI
import SceneKit
import AppKit
import AestheticaCore

/// 3-D viewer of the engine's reconstructed face mesh. Observed regions are coloured differently
/// from regions inferred from the statistical prior; a caveat banner is always shown.
struct MeshViewerView: View {
    @Environment(AppModel.self) private var model
    let document: AnalysisDocument

    @State private var mesh: MeshData?
    @State private var scene: SCNScene?
    @State private var cameraNode: SCNNode?
    @State private var error: String?
    @State private var flipY = true
    @State private var wireframe = false
    @State private var colourByObservation = true

    private var reconstruction: Reconstruction? { document.result.reconstruction }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            CaveatBanner(
                title: "Reconstruction — not a 3-D scan",
                message: "This model is fitted to your photos with a statistical face model. Green areas were triangulated from several views, yellow areas were seen but their depth comes from an average-face prior, grey areas were never seen and are inferred. Not a medical-grade scan; for orientation only."
                    + (reconstruction?.caveats.isEmpty == false ? " " + (reconstruction?.caveats.joined(separator: " ") ?? "") : ""),
                systemImage: "cube.transparent", tint: .orange)
            .padding(12)
            Divider()
            content
        }
        .task(id: reconstruction?.meshPath) { await loadMesh() }
        .onChange(of: flipY) { rebuildScene() }
        .onChange(of: wireframe) { rebuildScene() }
        .onChange(of: colourByObservation) { rebuildScene() }
    }

    @ViewBuilder private var content: some View {
        if reconstruction?.available != true || reconstruction?.meshPath == nil {
            EmptyStateView(title: "No 3-D reconstruction", systemImage: "cube",
                           message: "The engine did not produce a mesh for this analysis. Multiple views (frontal, ¾, profile) are needed for a useful reconstruction.")
        } else if let error {
            EmptyStateView(title: "Cannot show the 3-D model", systemImage: "exclamationmark.triangle", message: error)
        } else if let scene {
            ZStack(alignment: .bottomLeading) {
                SceneView(scene: scene, pointOfView: cameraNode, options: [.allowsCameraControl, .autoenablesDefaultLighting])
                    .accessibilityLabel("Interactive 3-D face reconstruction. Drag to rotate, scroll or pinch to zoom.")
                VStack(alignment: .leading, spacing: 6) {
                    legend
                    HStack {
                        Toggle("Colour by observation", isOn: $colourByObservation)
                        Toggle("Wireframe", isOn: $wireframe)
                        Toggle("Flip vertical", isOn: $flipY)
                    }
                    .toggleStyle(.checkbox)
                    .font(.caption)
                    if let mesh {
                        Text(detailsLine(mesh)).font(.caption2).foregroundStyle(.secondary)
                    }
                }
                .padding(10)
                .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 8))
                .padding(12)
            }
        } else {
            ProgressView("Loading 3-D model…").frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }

    private func detailsLine(_ mesh: MeshData) -> String {
        var parts = ["\(mesh.vertexCount) vertices", "\(mesh.triangleCount) triangles"]
        if let n = reconstruction?.nViews { parts.append("\(n) view(s)") }
        if let sd = reconstruction?.medianVertexSD { parts.append(String(format: "median vertex SD %.1f mm", sd)) }
        if let scale = reconstruction?.scaleSource { parts.append("scale: " + scale) }
        return parts.joined(separator: " · ")
    }

    private var legend: some View {
        HStack(spacing: 12) {
            if let counts = mesh?.flagCounts, mesh?.flags != nil {
                legendItem(color: MeshSceneBuilder.flagColor(2), text: "Triangulated (\(counts[2] ?? 0))")
                legendItem(color: MeshSceneBuilder.flagColor(1), text: "Seen, depth from prior (\(counts[1] ?? 0))")
                legendItem(color: MeshSceneBuilder.flagColor(0), text: "Inferred (\(counts[0] ?? 0))")
            } else if mesh?.observed != nil {
                legendItem(color: Palette.observed, text: "Observed" + (mesh?.observedFraction.map { String(format: " (%.0f%%)", $0 * 100) } ?? ""))
                legendItem(color: Palette.inferred, text: "Inferred from prior")
            } else {
                legendItem(color: .gray, text: "No observation mask provided — coverage unknown")
            }
        }
        .font(.caption)
        .accessibilityElement(children: .combine)
    }

    private func legendItem(color: Color, text: String) -> some View {
        HStack(spacing: 4) {
            RoundedRectangle(cornerRadius: 2).fill(color).frame(width: 12, height: 12)
            Text(text)
        }
    }

    private func loadMesh() async {
        guard let rec = reconstruction, rec.available, let path = rec.meshPath else { return }
        let lib = model.library
        let id = document.id
        let url = lib.resolve(path, in: id)
        let mask = rec.observedVertexMask
        do {
            let loaded = try await Task.detached(priority: .userInitiated) {
                try MeshLoader.load(url: url, observedMask: mask) { lib.resolve($0, in: id) }
            }.value
            // Engine meshes are y-up (frame.y == "up"); older/unknown meshes were y-down image coordinates.
            flipY = !(rec.yUp ?? false)
            mesh = loaded
            error = nil
            rebuildScene()
        } catch {
            self.error = AppModel.describe(error)
        }
    }

    private func rebuildScene() {
        guard let mesh else { return }
        let built = MeshSceneBuilder.makeScene(mesh: mesh, flipY: flipY, colourByObservation: colourByObservation, wireframe: wireframe)
        scene = built.scene
        cameraNode = built.camera
    }
}

enum MeshSceneBuilder {
    /// Engine palette (`flag_colors_rgb`): 0 inferred grey, 1 observed-2D yellow, 2 observed-3D green.
    static func flagRGBA(_ flag: Int) -> [Float] {
        switch flag {
        case 2: return [0.30, 0.72, 0.45, 1]
        case 1: return [0.93, 0.76, 0.30, 1]
        default: return [0.62, 0.62, 0.66, 1]
        }
    }

    static func flagColor(_ flag: Int) -> Color {
        let c = flagRGBA(flag)
        return Color(red: Double(c[0]), green: Double(c[1]), blue: Double(c[2]))
    }

    static func makeScene(mesh: MeshData, flipY: Bool, colourByObservation: Bool, wireframe: Bool) -> (scene: SCNScene, camera: SCNNode) {
        let scene = SCNScene()
        let n = mesh.vertexCount
        var cx: Float = 0, cy: Float = 0, cz: Float = 0, extent: Float = 1
        if let b = mesh.bounds {
            cx = (b.min.0 + b.max.0) / 2
            cy = (b.min.1 + b.max.1) / 2
            cz = (b.min.2 + b.max.2) / 2
            extent = max(b.max.0 - b.min.0, b.max.1 - b.min.1, b.max.2 - b.min.2, 1e-6)
        }
        let ySign: Float = flipY ? -1 : 1
        let normalsFlat = mesh.vertexNormals()
        var vertices: [SCNVector3] = []
        var normals: [SCNVector3] = []
        vertices.reserveCapacity(n)
        normals.reserveCapacity(n)
        var colours: [Float] = []
        colours.reserveCapacity(n * 4)
        for i in 0..<n {
            let x = mesh.positions[3 * i] - cx
            let y = (mesh.positions[3 * i + 1] - cy) * ySign
            let z = (mesh.positions[3 * i + 2] - cz)
            // Flipping y mirrors the mesh, so flip z too to keep the face pointing at the camera.
            vertices.append(SCNVector3(x: CGFloat(x), y: CGFloat(y), z: CGFloat(flipY ? -z : z)))
            normals.append(SCNVector3(x: CGFloat(normalsFlat[3 * i]),
                                      y: CGFloat(normalsFlat[3 * i + 1] * ySign),
                                      z: CGFloat(flipY ? -normalsFlat[3 * i + 2] : normalsFlat[3 * i + 2])))
            if colourByObservation, let flags = mesh.flags, i < flags.count {
                colours += flagRGBA(flags[i])
            } else if colourByObservation, let observed = mesh.observed, i < observed.count {
                colours += observed[i] ? [0.18, 0.66, 0.66, 1] : [0.96, 0.58, 0.20, 1]
            } else {
                colours += [0.82, 0.82, 0.84, 1]
            }
        }
        let colourData = colours.withUnsafeBufferPointer { Data(buffer: $0) }
        let colourSource = SCNGeometrySource(data: colourData, semantic: .color, vectorCount: n,
                                             usesFloatComponents: true, componentsPerVector: 4,
                                             bytesPerComponent: MemoryLayout<Float>.size, dataOffset: 0,
                                             dataStride: MemoryLayout<Float>.size * 4)
        let element = SCNGeometryElement(indices: mesh.triangles, primitiveType: .triangles)
        let geometry = SCNGeometry(sources: [SCNGeometrySource(vertices: vertices), SCNGeometrySource(normals: normals), colourSource],
                                   elements: [element])
        let material = SCNMaterial()
        material.lightingModel = .blinn
        material.isDoubleSided = true
        material.diffuse.contents = NSColor.white
        material.fillMode = wireframe ? .lines : .fill
        geometry.materials = [material]
        let node = SCNNode(geometry: geometry)
        node.name = "face"
        scene.rootNode.addChildNode(node)

        let camera = SCNCamera()
        camera.zNear = Double(extent) * 0.01
        camera.zFar = Double(extent) * 50
        camera.fieldOfView = 35
        let cameraNode = SCNNode()
        cameraNode.camera = camera
        cameraNode.position = SCNVector3(x: 0, y: 0, z: CGFloat(extent) * 2.4)
        scene.rootNode.addChildNode(cameraNode)
        scene.background.contents = NSColor.windowBackgroundColor
        return (scene, cameraNode)
    }
}
