#!/usr/bin/env bash
# Linux-only verification aid: type-checks Sources/AestheticaApp/AppModel.swift (the app's logic hub)
# against the real AestheticaCore module and the real Observation/@Observable macro, with tiny
# stand-ins for the few AppKit/UniformTypeIdentifiers symbols it touches. SwiftUI views cannot be
# type-checked without the macOS SDK; this covers model logic, Core API usage and actor isolation.
#
#   PATH=/opt/swift/usr/bin:$PATH app/Tools/linux_typecheck_appmodel.sh
set -euo pipefail
APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Every app source file uses Core types: a missing `import AestheticaCore` only shows up in the macOS build
# (each file is type-checked separately there), so check it here.
missing=0
while IFS= read -r f; do
  if ! grep -q '^import AestheticaCore' "$f"; then echo "missing 'import AestheticaCore': ${f#$APP/}" >&2; missing=1; fi
done < <(find "$APP/Sources/AestheticaApp" -name '*.swift')
[[ $missing -eq 0 ]] || exit 1
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
(cd "$APP" && swift build --target AestheticaCore >/dev/null)
MODULES="$(cd "$APP" && swift build --show-bin-path)/Modules"
[[ -d "$MODULES" ]] || MODULES="$(cd "$APP" && swift build --show-bin-path)"

cat > "$WORK/Stubs.swift" <<'EOF'
// Stand-ins (NOT app code) for AppKit / UniformTypeIdentifiers / ImageIO symbols used by AppModel.swift.
import Foundation
import AestheticaCore
struct UTType: Hashable { let identifier: String
    static let image = UTType(identifier: "public.image"); static let movie = UTType(identifier: "public.movie")
    static let mpeg4Movie = UTType(identifier: "public.mpeg-4"); static let quickTimeMovie = UTType(identifier: "com.apple.quicktime-movie")
    static let pdf = UTType(identifier: "com.adobe.pdf"); static let json = UTType(identifier: "public.json"); static let html = UTType(identifier: "public.html") }
enum NSApplication { struct ModalResponse: Equatable { static let OK = ModalResponse() } }
@MainActor final class NSSavePanel { var title = ""; var nameFieldStringValue = ""; var allowedContentTypes: [UTType] = []
    var canCreateDirectories = false; var url: URL?; func runModal() -> NSApplication.ModalResponse { .OK } }
final class NSWorkspace: @unchecked Sendable { static let shared = NSWorkspace(); func activateFileViewerSelecting(_ urls: [URL]) {} }
enum ImageLoader { static func writeThumbnail(from: URL, to: URL, maxPixel: Int = 320) -> Bool { true } }
enum LibraryImport { static let copyStrippingLocation: LibraryStore.FileCopier = { _, _ in nil } }
EOF
sed -e 's/^import SwiftUI$/import Foundation/' -e 's/^import AppKit$//' -e 's/^import UniformTypeIdentifiers$//' \
    "$APP/Sources/AestheticaApp/AppModel.swift" > "$WORK/AppModel.swift"
swiftc -typecheck -swift-version 5 -strict-concurrency=complete -I "$MODULES" "$WORK/Stubs.swift" "$WORK/AppModel.swift"
echo "AppModel.swift type-checks against AestheticaCore (strict concurrency: complete)."
