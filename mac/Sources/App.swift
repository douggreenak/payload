import AppKit
import SwiftUI

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    let model = Model()
    var window: NSWindow!

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.mainMenu = makeMenu()
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 660, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Payload"
        window.contentView = NSHostingView(rootView: ContentView(model: model))
        window.setContentSize(NSSize(width: 660, height: 860))
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        model.start()
        if let folder = ProcessInfo.processInfo.environment["PAYLOAD_UITEST"] {
            Task { await SelfTest(model: model, window: window, folder: URL(fileURLWithPath: folder)).run() }
        }
    }

    /// True if it is fine to quit. Asks first when a copy is running.
    private func mayQuit() -> Bool {
        if !model.running { return true }
        let alert = NSAlert()
        alert.messageText = "Stop the copy?"
        alert.informativeText = "Nothing will be deleted from the card unless it has already been verified."
        alert.addButton(withTitle: "Keep Copying")
        alert.addButton(withTitle: "Stop and Quit")
        return alert.runModal() == .alertSecondButtonReturn
    }

    private var quitting = false

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if quitting || mayQuit() {
            quitting = true
            return .terminateNow
        }
        return .terminateCancel
    }

    func applicationWillTerminate(_ notification: Notification) {
        trace("quitting, stopping the engine")
        model.engine.shutdown()
        trace("engine stopped")
    }

    private func trace(_ text: String) {
        if ProcessInfo.processInfo.environment["PAYLOAD_UITEST"] != nil {
            FileHandle.standardError.write(Data("selftest: \(text)\n".utf8))
        }
    }

    private func makeMenu() -> NSMenu {
        let main = NSMenu()
        func submenu(_ title: String, _ items: [(String, Selector, String)]) {
            let menu = NSMenu(title: title)
            for (name, action, key) in items { menu.addItem(withTitle: name, action: action, keyEquivalent: key) }
            let holder = NSMenuItem()
            holder.submenu = menu
            main.addItem(holder)
        }
        submenu("Payload", [("Quit Payload", #selector(NSApplication.terminate(_:)), "q")])
        submenu("Edit", [("Cut", #selector(NSText.cut(_:)), "x"), ("Copy", #selector(NSText.copy(_:)), "c"),
                         ("Paste", #selector(NSText.paste(_:)), "v"),
                         ("Select All", #selector(NSText.selectAll(_:)), "a")])
        submenu("Window", [("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
                           ("Close", #selector(NSWindow.performClose(_:)), "w")])
        return main
    }
}

@main
struct Main {
    @MainActor static func main() {
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        app.run()
    }
}
