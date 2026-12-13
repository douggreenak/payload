// Drives the app for automated tests and screenshots. Only runs when the
// PAYLOAD_UITEST environment variable names a folder for the results.
import AppKit

@MainActor
struct SelfTest {
    let model: Model
    let window: NSWindow
    let folder: URL

    func run() async {
        let device = ProcessInfo.processInfo.environment["PAYLOAD_UITEST_DEVICE"] ?? "DJI Mini 2"
        var report: [String: Any] = ["ok": false]
        if await wait({ !model.devices.isEmpty && !model.source.isEmpty }) {
            report["source"] = model.source
            model.device = device
            model.updatePreview()
            if await wait({ model.ready }) {
                report["summary"] = model.summary
                await snapshot("mac-ready.png")
                model.offload()
                if await wait({ !model.running && !model.message.isEmpty }) {
                    report["message"] = model.message
                    report["ok"] = model.messageIsGood
                    await snapshot("mac-done.png")
                    model.editing = true
                    await pause(1)
                    await snapshot("mac-devices.png", of: window.attachedSheet)
                    model.editing = false
                }
            }
        }
        report["last_summary"] = model.summary
        report["last_message"] = model.message
        let data = try? JSONSerialization.data(withJSONObject: report)
        try? data?.write(to: folder.appendingPathComponent("result.json"))
        NSApp.terminate(nil)
    }

    private func pause(_ seconds: Double) async {
        try? await Task.sleep(nanoseconds: UInt64(seconds * 1e9))
    }

    private func wait(_ condition: () -> Bool) async -> Bool {
        for _ in 0..<600 {
            if condition() { return true }
            await pause(0.2)
        }
        return false
    }

    private func snapshot(_ name: String, of target: NSWindow? = nil) async {
        await pause(1.5)
        guard let view = (target ?? window).contentView?.superview,
              let image = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: image)
        try? image.representation(using: .png, properties: [:])?
            .write(to: folder.appendingPathComponent(name))
    }
}
