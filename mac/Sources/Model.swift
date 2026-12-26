import AppKit
import SwiftUI

@MainActor
final class Model: ObservableObject {
    let engine = Engine()

    @Published var version = ""
    @Published var devices: [Device] = []
    @Published var volumes: [Volume] = []
    @Published var device = ""  // "" means: recognise each file
    @Published var assign: [String: String] = [:]
    @Published var flow: FlowInfo?
    @Published var source = ""
    @Published var destination = ""
    @Published var folder = ""
    @Published var deleteAfter = false
    @Published var summary = ""
    @Published var info: Preview?
    @Published var finished = false  // showing what the last copy did, until the user moves on
    @Published var asking = false    // the question before a copy that deletes
    @Published var naming: Naming?   // files waiting for the name of a new device
    @Published var note = ""
    var closing = ""
    private var resultFolder = ""
    @Published var ready = false
    @Published var running = false
    @Published var progress = 0.0
    @Published var status = ""
    @Published var message = ""
    @Published var messageIsGood = false
    @Published var editing = false
    @Published var lesson: Lesson?

    struct Naming: Identifiable {
        var id: String { key }
        var key: String
    }

    struct Lesson: Identifiable {
        let id = UUID()
        var folder: String
        var scan: LearnScan
    }
    @Published var marker = " (INCOMPLETE)"
    @Published var cardNames = ""
    @Published var ignoreNames = ""
    @Published var templates: [Device] = []
    @Published var checkUpdates = true
    @Published var updateNote = ""
    private var updateSeen = 0

    private var sequence = 0
    private var loaded = false
    private var typing: Task<Void, Never>?

    func start() {
        do { try engine.launch() } catch {
            say("Could not start the copy engine: \(error.localizedDescription)")
            return
        }
        Task {
            try? await Task.sleep(nanoseconds: 3_000_000_000)
            _ = try? await engine.send("update_check", as: Empty.self)
        }
        Task {
            while true {
                await refresh()
                try? await Task.sleep(nanoseconds: running ? 300_000_000 : 2_000_000_000)
            }
        }
    }

    func checkNow() {
        updateNote = "Checking…"
        Task { _ = try? await engine.send("update_check", ["manual": true], as: Empty.self) }
    }

    private func offerUpdate(_ update: UpdateInfo) {
        switch update.state {
        case "downloading":
            say("Downloading the update… \(Int((update.done ?? 0) * 100))%", good: true)
        case "installing":
            say("Installing the update…", good: true)
        case "ready":
            NSApp.terminate(nil)
        default:
            guard update.id != updateSeen, !running else { return }
            updateSeen = update.id
            if let note = update.message, update.manual { updateNote = note }
            if update.state == "available" {
                updateNote = "Payload \(update.version ?? "") is available"
                let alert = NSAlert()
                alert.messageText = "Payload \(update.version ?? "") is available"
                alert.informativeText = "You have \(version). Download and install it now? Payload will restart."
                    + ((update.notes ?? "").isEmpty ? "" : "\n\n" + String((update.notes ?? "").prefix(600)))
                alert.addButton(withTitle: "Update")
                alert.addButton(withTitle: "Not Now")
                if alert.runModal() == .alertFirstButtonReturn {
                    Task {
                        do { _ = try await engine.send("update_install", as: Empty.self) }
                        catch { say(error.localizedDescription) }
                    }
                }
            } else if update.manual && update.state == "error" {
                say(update.message ?? "")
            }
        }
    }

    func say(_ text: String, good: Bool = false) {
        message = text
        messageIsGood = good
    }

    func refresh() async {
        do {
            let state = try await engine.send("state", as: EngineState.self)
            version = state.version
            templates = state.templates
            if !loaded {
                loaded = true
                take(state.config)
                destination = state.config.destination
                deleteAfter = state.config.delete_after
                updatePreview()
            }
            if state.volumes != volumes {
                let old = volumes
                let replugged = state.volumes.map(\.path) != old.map(\.path)
                volumes = state.volumes
                var path = source
                if replugged && !running {
                    let gone = old.contains { $0.path == path } && !volumes.contains { $0.path == path }
                    if gone { path = "" }  // the card was taken out
                    let cards = volumes.filter(\.card)
                    if cards.count == 1 { path = cards[0].path }
                }
                if path != source {
                    source = path
                    folder = ""
                    assign = [:]
                    if !path.isEmpty { finished = false; say("") }  // the result was the last card's
                }
                // A different card can turn up under the same name.
                let free = { (list: [Volume]) in list.first { $0.path == path }?.free }
                if replugged || free(old) != free(volumes) { updatePreview() }
            }
            show(state.job)
            offerUpdate(state.update)
        } catch {
            say(error.localizedDescription)
        }
    }

    private func take(_ config: Config) {
        devices = config.devices
        marker = config.marker
        cardNames = config.card_names
        ignoreNames = config.ignore_names
        checkUpdates = config.check_updates
        if !devices.contains(where: { $0.name == device }) { device = "" }
    }

    private func show(_ job: Job) {
        let was = running
        running = job.state == "running"
        if running {
            note = job.note ?? ""
            closing = job.closing ?? ""
            status = "\(job.phase ?? "") \(job.file ?? "")"
            progress = (job.done ?? 0) / max(job.total ?? 1, 1)
            say("")
        } else if was {
            say(job.message ?? "", good: job.state == "done" && (job.result?.problems ?? []).isEmpty)
            finished = job.state == "done"
            resultFolder = job.result?.open ?? ""
            Task {
                if let state = try? await engine.send("state", as: EngineState.self) { take(state.config) }
                if job.state == "done" { folder = ""; assign = [:] }
                updatePreview()
            }
        }
    }

    /// Something else is being worked on now, so what the last copy did can go.
    func moveOn(keepName: Bool = false) {
        assign = [:]
        if !keepName { folder = "" }
        finished = false
        say("")
        updatePreview()
    }

    func openResult() { NSWorkspace.shared.open(URL(fileURLWithPath: resultFolder)) }

    func setDelete(_ delete: Bool) {
        deleteAfter = delete
        Task {
            do { try await save() } catch { say(error.localizedDescription) }
        }
    }

    /// Add a device that is not listed yet, and give it these files. Returns what went wrong, or nil.
    func addDevice(_ name: String, for key: String) async -> String? {
        do {
            let added = try await engine.send("add_device", ["name": name], as: Added.self)
            take(try await engine.send("state", as: EngineState.self).config)
            assign[key] = added.name
            updatePreview()
            return nil
        } catch {
            return error.localizedDescription
        }
    }

    func save(_ list: [Device]? = nil) async throws {
        _ = try await engine.send("save", [
            "destination": destination,
            "delete_after": deleteAfter,
            "marker": marker,
            "card_names": cardNames,
            "ignore_names": ignoreNames,
            "check_updates": checkUpdates,
            "devices": (list ?? devices).map {
                ["name": $0.name, "next": $0.next, "pattern": $0.pattern, "skip": $0.skip,
                 "keep_folders": $0.keep_folders, "recognise": $0.recognise,
                 "was": $0.was ?? ""] as [String: Any]
            },
        ], as: Empty.self)
        take(try await engine.send("state", as: EngineState.self).config)
    }

    /// Put back what is really saved, after a save that failed.
    func reload() async {
        guard let config = try? await engine.send("state", as: EngineState.self).config else { return }
        take(config)
        destination = config.destination
        deleteAfter = config.delete_after
    }

    func settingsChanged() {
        guard loaded else { return }
        finished = false
        Task {
            do { try await save(); say("") } catch {
                await reload()
                say(error.localizedDescription)
            }
            updatePreview()
        }
    }

    /// Wait for a pause in typing before reading the card again.
    func folderTyped(_ text: String) {
        folder = text
        sequence += 1
        ready = false
        typing?.cancel()
        typing = Task {
            try? await Task.sleep(nanoseconds: 400_000_000)
            if !Task.isCancelled { updatePreview() }
        }
    }

    /// Say what Learn does before a bare folder picker appears.
    func learn() {
        let intro = NSAlert()
        intro.messageText = "Learn from your footage"
        intro.informativeText = "Choose a folder of footage you have already sorted, such as your whole external drive. Payload looks at the file names to learn which device each kind came from, then shows you what it found.\n\nIt only looks. Nothing is copied, moved or deleted."
        intro.addButton(withTitle: "Choose Folder…")
        intro.addButton(withTitle: "Cancel")
        guard intro.runModal() == .alertFirstButtonReturn else { return }
        guard let folder = chooseFolder("Choose a folder of footage you have already sorted") else { return }
        learn(from: folder)
    }

    func learn(from folder: String) {
        say("Looking through the folder…", good: true)
        Task {
            do {
                let scan = try await engine.send("learn_scan", ["folder": folder], as: LearnScan.self)
                say("")
                lesson = Lesson(folder: folder, scan: scan)
            } catch {
                say(error.localizedDescription)
            }
        }
    }

    /// Returns what went wrong, or nil.
    func teach(_ lesson: Lesson, _ answers: [String]) async -> String? {
        do {
            let rows = zip(lesson.scan.rows, answers).map {
                ["keys": $0.keys, "device": $1, "suggested": $0.device] as [String: Any]
            }
            let reply = try await engine.send("learn_apply", ["folder": lesson.folder, "rows": rows], as: Learned.self)
            let config = try await engine.send("state", as: EngineState.self).config
            take(config)
            destination = config.destination
            assign = [:]
            finished = false
            say(reply.message, good: true)
            updatePreview()
            return nil
        } catch {
            return error.localizedDescription
        }
    }

    func updatePreview() {
        sequence += 1
        let mine = sequence
        ready = false
        if running { return }
        if finished {  // do not offer the same card again right beside "Done"
            flow = nil
            info = nil
            summary = ""
            return
        }
        summary = source.isEmpty ? "" : "Reading the card…"
        Task {
            do {
                let preview = try await engine.send("preview", ["source": source, "device": device, "folder": folder, "assign": assign], as: Preview.self)
                if mine != sequence || running { return }
                info = preview
                summary = preview.text
                flow = preview.flow
                ready = preview.ready
            } catch {
                if mine == sequence { summary = error.localizedDescription; flow = nil; info = nil }
            }
        }
    }

    /// Start the copy. If files would be deleted, ask first and offer to keep them.
    func offload() {
        guard ready else { return }
        if deleteAfter { asking = true } else { begin(delete: false) }
    }

    func begin(delete: Bool) {
        guard ready, let token = info?.token else { return }
        ready = false
        Task {
            do {
                _ = try await engine.send("start", ["source": source, "device": device, "folder": folder, "assign": assign,
                                                       "delete": delete, "token": token], as: Empty.self)
                running = true  // so a very quick job still reports its result
                await refresh()
            } catch {
                say(error.localizedDescription)
                updatePreview()
            }
        }
    }

    func cancel() {
        Task { _ = try? await engine.send("cancel", as: Empty.self) }
    }

    func send(_ key: String, to name: String) {
        if assign[key] == name { return }
        assign[key] = name
        updatePreview()
    }

    func chooseFolder(_ title: String) -> String? {
        let panel = NSOpenPanel()
        panel.message = title
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.directoryURL = URL(fileURLWithPath: "/Volumes")
        return panel.runModal() == .OK ? panel.url?.path : nil
    }
}
