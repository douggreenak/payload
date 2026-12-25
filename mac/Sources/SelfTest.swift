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
        log("started")
        if await wait({ !model.devices.isEmpty && !model.source.isEmpty }) {
            report["source"] = model.source
            log("card detected")
            if let examples = ProcessInfo.processInfo.environment["PAYLOAD_UITEST_LEARN"] {
                model.learn(from: examples)
                if await wait({ model.lesson != nil && window.attachedSheet != nil }), let lesson = model.lesson {
                    report["learn_rows"] = lesson.scan.rows.map { "\($0.label)=\($0.device)" }
                    await snapshot("mac-learn.png", of: window.attachedSheet)
                    report["learn_error"] = await model.teach(lesson, lesson.scan.rows.map(\.device)) ?? ""
                    model.lesson = nil
                    _ = await wait({ window.attachedSheet == nil })
                    report["learned"] = model.message
                    model.say("")  // the next message waited for is the copy's
                    _ = await wait({ model.ready })
                }
            }
            model.device = device
            model.updatePreview()
            if await wait({ model.ready }) {
                report["summary"] = model.summary
                log("preview ready")
                await snapshot("mac-ready.png")
                model.offload()  // the card is set to be cleared, so this has to ask first
                if await wait({ model.asking && window.attachedSheet != nil }) {
                    report["question"] = model.info?.confirm?.body ?? ""
                    await snapshot("mac-confirm.png", of: window.attachedSheet)
                    model.asking = false
                    _ = await wait({ window.attachedSheet == nil })
                    model.begin(delete: true)
                }
                if await wait({ !model.running && !model.message.isEmpty }) {
                    report["message"] = model.message
                    log("copy finished")
                    report["ok"] = model.messageIsGood
                    await snapshot("mac-done.png")
                    model.moveOn()
                    await pause(1)
                    report["after"] = model.summary
                    model.editing = true
                    await pause(1)
                    await snapshot("mac-settings.png", of: window.attachedSheet)
                    model.editing = false
                }
            }
        }
        report["last_summary"] = model.summary
        report["last_message"] = model.message
        let data = try? JSONSerialization.data(withJSONObject: report)
        try? data?.write(to: folder.appendingPathComponent("result.json"))
        // macOS will not quit while a sheet is still closing.
        _ = await wait({ window.attachedSheet == nil })
        log("finished: \(report)")
        NSApp.terminate(nil)
    }

    private func log(_ text: String) {
        FileHandle.standardError.write(Data("selftest \(Date()): \(text) | devices=\(model.devices.count) source=\(model.source) volumes=\(model.volumes.map(\.path))\n".utf8))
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
