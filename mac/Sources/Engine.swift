// Talks to the bundled payload-engine over pipes: one JSON object per line.
import Foundation

struct Device: Codable, Equatable {
    var name: String
    var next: Int
    var pattern: String
    var skip: String
    var keep_folders: Bool
    var recognise: String = ""
    var was: String?  // the name before it was edited, so what was learned moves along
}

struct Config: Codable {
    var destination: String
    var delete_after: Bool
    var devices: [Device]
    var marker: String
    var card_names: String
    var ignore_names: String
    var check_updates: Bool
}

struct UpdateInfo: Codable {
    var state: String
    var id: Int
    var manual: Bool
    var version: String?
    var notes: String?
    var message: String?
    var done: Double?
}

struct Volume: Codable, Equatable {
    var path: String
    var label: String
    var card: Bool
    var drive: Bool  // holds the folder being copied to
    var free: Double
}

struct Job: Codable {
    var state: String
    var phase: String?
    var done: Double?
    var total: Double?
    var file: String?
    var message: String?
    var note: String?
    var closing: String?
    var result: JobResult?
}

struct JobResult: Codable {
    var problems: [String]
    var open: String
}

struct EngineState: Codable {
    var version: String
    var config: Config
    var volumes: [Volume]
    var job: Job
    var templates: [Device]
    var update: UpdateInfo
}

struct FlowGroup: Codable, Equatable {
    var key: String
    var label: String
    var count: Int
    var bytes: Double
    var device: String?
    var how: String
    var why: String
}

struct FlowFolder: Codable, Equatable {
    var device: String
    var folder: String
    var count: Int
    var bytes: Double
    var skipped: Int
}

struct FlowInfo: Codable, Equatable {
    var groups: [FlowGroup]
    var folders: [FlowFolder]
    var left: Int
    var unassigned: Int
}

struct Fate: Codable {
    var fate: String
    var button: String
}

struct Question: Codable {
    var title: String
    var body: String
}

struct Added: Codable {
    var name: String
}

struct Preview: Codable {
    var text: String
    var warning: String
    var token: String
    var keep: Fate
    var delete: Fate
    var confirm: Question?
    var count: Int
    var ready: Bool
    var flow: FlowInfo
}

struct Found: Codable {
    var text: String
}

struct LearnRow: Codable {
    var label: String
    var types: String
    var count: Int
    var folders: String
    var keys: [String]
    var device: String
    var also: String
}

struct LearnScan: Codable {
    var rows: [LearnRow]
    var names: [String]
    var text: String
}

struct Learned: Codable {
    var message: String
}

struct Empty: Codable {}

struct EngineError: LocalizedError {
    var message: String
    var errorDescription: String? { message }
}

private struct Reply<T: Decodable>: Decodable {
    var ok: T?
    var error: String?
}

final class Engine: @unchecked Sendable {  // all I/O stays on `queue`
    private let process = Process()
    private let input = Pipe()
    private let output = Pipe()
    private let queue = DispatchQueue(label: "payload.engine")
    private var buffer = Data()
    private var count = 0

    func launch() throws {
        let override = ProcessInfo.processInfo.environment["PAYLOAD_ENGINE"]
        process.executableURL = override.map { URL(fileURLWithPath: $0) }
            ?? Bundle.main.resourceURL!.appendingPathComponent("engine/payload-engine")
        process.standardInput = input
        process.standardOutput = output
        try process.run()
    }

    /// Closing the pipe stops any copy safely; wait for the engine to finish.
    func shutdown() {
        try? input.fileHandleForWriting.close()
        if process.isRunning { process.waitUntilExit() }
    }

    func send<T: Decodable>(_ command: String, _ arguments: [String: Any] = [:],
                            as type: T.Type) async throws -> T {
        try await withCheckedThrowingContinuation { continuation in
            queue.async {
                continuation.resume(with: Result { try self.exchange(command, arguments) })
            }
        }
    }

    private func exchange<T: Decodable>(_ command: String, _ arguments: [String: Any]) throws -> T {
        guard process.isRunning else {
            throw EngineError(message: "The copy engine stopped. Reopen Payload.")
        }
        count += 1
        var request = arguments
        request["id"] = count
        request["cmd"] = command
        var line = try JSONSerialization.data(withJSONObject: request)
        line.append(0x0A)
        try input.fileHandleForWriting.write(contentsOf: line)
        while true {
            if let end = buffer.firstIndex(of: 0x0A) {
                let data = buffer.subdata(in: buffer.startIndex..<end)
                buffer.removeSubrange(buffer.startIndex...end)
                let reply = try JSONDecoder().decode(Reply<T>.self, from: data)
                if let ok = reply.ok { return ok }
                throw EngineError(message: reply.error ?? "Unknown engine error")
            }
            let chunk = output.fileHandleForReading.availableData
            if chunk.isEmpty { throw EngineError(message: "The copy engine stopped. Reopen Payload.") }
            buffer.append(chunk)
        }
    }
}
