// swift-tools-version: 5.9
//
// Aesthetica — native macOS app (SwiftUI) + Foundation-only core library.
//
// * AestheticaCore      — Foundation-only: result-contract models (tolerant decoding), JSON-RPC
//                          engine client (Process + Pipe, async/await), library storage, settings,
//                          capture-guidance logic, Markdown/front-matter parsing. Builds and is
//                          unit-tested on Linux and macOS.
// * AestheticaApp       — SwiftUI/AppKit/AVFoundation/Vision/SceneKit/Charts executable.
//                          Declared only when the manifest is evaluated on macOS, so that
//                          `swift build` / `swift test` work on Linux CI and dev containers.
// * AestheticaCoreTests — XCTest suite for the core (includes a subprocess fake-engine test).
//
// Tools version 5.9 keeps the Swift 5 language mode on every toolchain (5.9 … 6.x), which avoids
// toolchain-dependent strict-concurrency diagnostics between the Linux and Xcode compilers.

import PackageDescription

var products: [Product] = [
    .library(name: "AestheticaCore", targets: ["AestheticaCore"]),
]

var targets: [Target] = [
    .target(
        name: "AestheticaCore",
        path: "Sources/AestheticaCore"
    ),
    .testTarget(
        name: "AestheticaCoreTests",
        dependencies: ["AestheticaCore"],
        path: "Tests/AestheticaCoreTests",
        resources: [.copy("Fixtures")]
    ),
]

#if os(macOS)
products.append(.executable(name: "Aesthetica", targets: ["AestheticaApp"]))
targets.append(
    .executableTarget(
        name: "AestheticaApp",
        dependencies: ["AestheticaCore"],
        path: "Sources/AestheticaApp",
        exclude: ["Info.plist"]
    )
)
#endif

let package = Package(
    name: "Aesthetica",
    platforms: [.macOS(.v14)],
    products: products,
    targets: targets
)
