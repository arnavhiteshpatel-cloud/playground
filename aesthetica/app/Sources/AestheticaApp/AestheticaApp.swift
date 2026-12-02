import SwiftUI
import AppKit
import AestheticaCore

@main
struct AestheticaApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup("Aesthetica", id: "main") {
            RootView()
                .environment(model)
                .frame(minWidth: 1000, minHeight: 680)
                .onAppear { appDelegate.model = model }
        }
        .commands {
            AestheticaCommands(model: model)
        }

        Settings {
            SettingsView()
                .environment(model)
                .frame(minWidth: 620, minHeight: 520)
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    weak var model: AppModel?

    func applicationDidFinishLaunching(_ notification: Notification) {
        // When launched via `swift run` (no bundle) make sure the app gets a Dock icon and focus.
        NSApp.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        // The engine also exits on stdin EOF when the app process goes away.
        MainActor.assumeIsolated {
            model?.shutdownEngine()
        }
    }
}

struct AestheticaCommands: Commands {
    let model: AppModel

    var body: some Commands {
        CommandGroup(replacing: .newItem) {
            Button("New Analysis") { model.newAnalysis() }
                .keyboardShortcut("n", modifiers: .command)
            Button("Open Photos or Videos…") { model.isImporting = true }
                .keyboardShortcut("o", modifiers: .command)
        }
        CommandGroup(after: .saveItem) {
            Button("Export Report…") { model.requestExport() }
                .keyboardShortcut("e", modifiers: .command)
                .disabled(model.openDocument == nil)
        }
        CommandGroup(after: .pasteboard) {
            Button("Delete Analysis…") { model.requestDeleteSelected() }
                .keyboardShortcut(.delete, modifiers: .command)
                .disabled(model.selectedEntryID == nil)
        }
        CommandMenu("Analysis") {
            Button("Cancel Running Analysis") { model.cancelAnalysis() }
                .keyboardShortcut(".", modifiers: .command)
                .disabled(model.currentJob?.isRunning != true)
            Divider()
            Button("Show Library") { model.selection = .library }
                .keyboardShortcut("l", modifiers: [.command, .shift])
            Button("Guided Capture") { model.selection = .capture }
                .keyboardShortcut("k", modifiers: [.command, .shift])
        }
    }
}
