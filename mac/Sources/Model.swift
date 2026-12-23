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
    @Published var deleteAfter = true
    @Published var summary = "Choose the device, the card and the drive."
    @Published var ready = false
    @Published var running = false
    @Published var progress = 0.0
    @Published var status = ""
    @Published var message = ""
    @Published var messageIsGood = false
    @Published var editing = false
    @Published var lesson: Lesson?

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
                let replugged = state.volumes.map(\.path) != volumes.map(\.path)
                volumes = state.volumes
                if replugged {
                    let cards = volumes.filter(\.card)
                    if !running && cards.count == 1 { source = cards[0].path; folder = ""; assign = [:] }
                    updatePreview()
                }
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
            summary = "Do not unplug the card or the drive."
            status = "\(job.phase ?? "") \(job.file ?? "")"
            progress = (job.done ?? 0) / max(job.total ?? 1, 1)
            say("")
        } else if was {
            say(job.message ?? "", good: job.state == "done" && (job.result?.problems ?? []).isEmpty)
            Task {
                if let state = try? await engine.send("state", as: EngineState.self) { take(state.config) }
                if job.state == "done" { folder = ""; assign = [:] }
                updatePreview()
            }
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
                 "keep_folders": $0.keep_folders, "recognise": $0.recognise] as [String: Any]
            },
        ], as: Empty.self)
        take(try await engine.send("state", as: EngineState.self).config)
    }

    func settingsChanged() {
        guard loaded else { return }
        Task {
            do { try await save(); say("") } catch { say(error.localizedDescription) }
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

    func learn() {
        guard let folder = chooseFolder("Choose a folder that holds footage you have sorted before") else { return }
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
        if devices.isEmpty {
            summary = "No devices yet. Press Learn and pick the folder your footage is in, or add one in Settings."
            return
        }
        if source.isEmpty || destination.isEmpty {
            flow = nil
            summary = "Choose the card and the drive."
            return
        }
        summary = "Reading the card…"
        Task {
            do {
                let preview = try await engine.send("preview", ["source": source, "device": device, "folder": folder, "assign": assign], as: Preview.self)
                if mine != sequence { return }
                summary = preview.text
                flow = preview.flow
                ready = preview.ready
            } catch {
                if mine == sequence { summary = error.localizedDescription; flow = nil }
            }
        }
    }

    func offload() {
        guard ready else { return }
        ready = false
        Task {
            do {
                _ = try await engine.send("start", ["source": source, "device": device, "folder": folder, "assign": assign], as: Empty.self)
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
