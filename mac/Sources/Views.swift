import SwiftUI

struct ContentView: View {
    @ObservedObject var model: Model

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section("Which device recorded this card?") {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 110))], spacing: 8) {
                        ForEach([""] + model.devices.map(\.name), id: \.self) { name in
                            Toggle(isOn: Binding(
                                get: { model.device == name },
                                set: { _ in model.device = name; model.folder = ""; model.assign = [:]; model.updatePreview() })
                            ) {
                                Text(name.isEmpty ? "Auto-detect" : name).frame(maxWidth: .infinity)
                            }
                            .toggleStyle(.button)
                            .controlSize(.large)
                        }
                    }
                }
                Section {
                    volumePicker("SD card", model.volumes, selection: $model.source,
                                 empty: "No card detected yet") { model.updatePreview() }
                    volumePicker("External drive", model.volumes.filter { !$0.card },
                                 selection: $model.destination, empty: "No drive detected") {
                        model.settingsChanged()
                    }
                }
                if let flow = model.flow, !flow.groups.isEmpty {
                    Section("Where the files go") {
                        FlowView(model: model, flow: flow)
                    }
                }
            }
            .formStyle(.grouped)
            .disabled(model.running)

            footer
        }
        .frame(minWidth: 560, minHeight: 520)
        .sheet(isPresented: $model.editing) { DeviceEditor(model: model) }
        .sheet(item: $model.lesson) { LearnView(model: model, lesson: $0) }
    }

    private var footer: some View {
        VStack(spacing: 10) {
            Text(model.summary).multilineTextAlignment(.center).foregroundStyle(.secondary)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
            if model.running {
                Text(model.status).lineLimit(1).truncationMode(.middle)
                ProgressView(value: model.progress)
                Button("Cancel") { model.cancel() }
            } else {
                Button { model.offload() } label: { Text("Offload").frame(maxWidth: .infinity) }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .keyboardShortcut(.defaultAction)
                    .disabled(!model.ready)
            }
            if !model.message.isEmpty {
                Text(model.message)
                    .foregroundStyle(model.messageIsGood ? Color.green : Color.red)
                    .multilineTextAlignment(.center)
                    .textSelection(.enabled)
            }
            HStack {
                Text("Payload \(model.version)").font(.caption).foregroundStyle(.tertiary)
                Spacer()
                Button("Learn…") { model.learn() }.disabled(model.running)
                    .help("Set up devices from a folder of footage")
                Button("Settings…") { model.editing = true }.disabled(model.running)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding([.horizontal, .bottom], 20)
    }

    private func volumePicker(_ title: String, _ list: [Volume], selection: Binding<String>,
                              empty: String, changed: @escaping () -> Void) -> some View {
        let current = selection.wrappedValue
        let custom = !current.isEmpty && !list.contains { $0.path == current }
        return Picker(title, selection: Binding(
            get: { current },
            set: { if !$0.isEmpty { selection.wrappedValue = $0; changed() } })
        ) {
            if current.isEmpty { Text(list.isEmpty ? empty : "Choose one…").tag("") }
            ForEach(list, id: \.path) { Text($0.label).tag($0.path) }
            if custom { Text(current).tag(current) }
        }
    }
}

struct DeviceEditor: View {
    struct Row: Identifiable {
        let id = UUID()
        var device: Device
        var open = false
    }

    @ObservedObject var model: Model
    @State private var rows: [Row] = []
    @State private var error = ""
    @State private var found = ""
    @State private var source = ""
    @State private var destination = ""
    @State private var deleteAfter = true
    @State private var folder = ""
    @State private var marker = ""
    @State private var cardNames = ""
    @State private var ignoreNames = ""
    @State private var checkUpdates = true

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Settings").font(.title2.bold())
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    section("Locations",
                            "Cards and drives are found automatically. Pick a folder here to use somewhere else.") {
                        place("SD card folder", source) {
                            if let path = model.chooseFolder("Choose the SD card") { source = path }
                        }
                        place("External drive folder", destination) {
                            if let path = model.chooseFolder("Choose a folder on the external drive") { destination = path }
                        }
                    }
                    section("After copying", nil) {
                        Toggle("Delete from card after verifying", isOn: $deleteAfter)
                    }
                    section("Updates", "Payload only goes online to look for a new version, and never while copying. Nothing about you or your files is sent.") {
                        Toggle("Check for updates when Payload starts", isOn: $checkUpdates)
                        HStack {
                            Button("Check Now") { model.checkNow() }
                            Text(model.updateNote.isEmpty ? "You have \(model.version)" : model.updateNote)
                                .foregroundStyle(.secondary)
                        }
                    }
                    section("Next offload", "Name the folder yourself, just this once. Leave blank for automatic.") {
                        TextField("Folder name", text: $folder, prompt: Text("Automatic"))
                            .textFieldStyle(.roundedBorder)
                    }
                    section("Advanced", "Words are matched against the drive's name. Separate them with spaces.") {
                        TextField("Tag added to a folder while it is copying", text: $marker)
                            .textFieldStyle(.roundedBorder)
                        TextField("Always treat drives named like this as cards", text: $cardNames)
                            .textFieldStyle(.roundedBorder)
                        TextField("Never list drives named like this", text: $ignoreNames)
                            .textFieldStyle(.roundedBorder)
                    }
                    section("Devices and folder names",
                            "Leave the pattern blank to follow how the drive is already organised. Or write your own with {device} {n} {n:03} {date} {year} {month} {day}; use / for folders inside folders.") {
                        Text(found).foregroundStyle(.secondary).textSelection(.enabled)
                            .fixedSize(horizontal: false, vertical: true)
                        ForEach($rows) { $row in
                            DisclosureGroup(isExpanded: $row.open) {
                                Grid(alignment: .leading, verticalSpacing: 6) {
                                    field("Name") { TextField("Device name", text: $row.device.name) }
                                    field("Next number") {
                                        TextField("Next number", value: $row.device.next, format: .number.grouping(.never))
                                            .frame(width: 80)
                                    }
                                    field("Recognise") {
                                        TextField("Recognise", text: $row.device.recognise, prompt: Text("e.g. DJI_* *.CR3"))
                                    }
                                    field("Pattern") {
                                        TextField("Pattern", text: $row.device.pattern, prompt: Text("Follow the drive"))
                                    }
                                    field("Leave on card") {
                                        TextField("File types", text: $row.device.skip, prompt: Text("e.g. LRF THM"))
                                    }
                                    field("Keep card folders") {
                                        Toggle("Keep the card's folders", isOn: $row.device.keep_folders)
                                    }
                                }
                                .labelsHidden()
                                .toggleStyle(.switch)
                                Button("Remove Device") { rows.removeAll { $0.id == row.id } }
                            } label: {
                                Text(row.device.name.isEmpty ? "New device" : row.device.name)
                            }
                        }
                        HStack {
                            Button("Add Device") {
                                rows.append(Row(device: Device(name: "", next: 1, pattern: "", skip: "", keep_folders: false), open: true))
                            }
                            Button("Add Common Devices") {
                                for template in model.templates where !rows.contains(where: {
                                    $0.device.name.lowercased() == template.name.lowercased() }) {
                                    rows.append(Row(device: template))
                                }
                            }
                        }
                    }
                }
                .padding(.trailing, 8)
            }
            .frame(height: 480)
            if !error.isEmpty { Text(error).foregroundStyle(.red) }
            HStack {
                Spacer()
                Button("Cancel") { model.editing = false }.keyboardShortcut(.cancelAction)
                Button("Save") { save() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 480)
        .onAppear {
            rows = model.devices.map { Row(device: $0) }
            source = model.source
            destination = model.destination
            deleteAfter = model.deleteAfter
            folder = model.folder
            marker = model.marker.trimmingCharacters(in: .whitespaces)
            cardNames = model.cardNames
            ignoreNames = model.ignoreNames
            checkUpdates = model.checkUpdates
        }
        .task { found = (try? await model.engine.send("found", as: Found.self))?.text ?? "" }
    }

    private func section<Content: View>(_ title: String, _ note: String?,
                                        @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(title).font(.headline)
            if let note {
                Text(note).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            content()
        }
    }

    private func place(_ title: String, _ path: String, choose: @escaping () -> Void) -> some View {
        LabeledContent {
            Button("Choose…", action: choose)
        } label: {
            Text(title)
            Text(path.isEmpty ? "Not chosen" : path).textSelection(.enabled)
        }
    }

    private func field<Content: View>(_ label: String, @ViewBuilder content: () -> Content) -> some View {
        GridRow {
            Text(label)
            content()
        }
    }

    private func save() {
        Task {
            do {
                model.source = source
                model.destination = destination
                model.deleteAfter = deleteAfter
                model.marker = marker
                model.cardNames = cardNames
                model.ignoreNames = ignoreNames
                model.checkUpdates = checkUpdates
                try await model.save(rows.map(\.device))
                model.folderTyped(folder.trimmingCharacters(in: .whitespaces))
                model.editing = false
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}


/// One row for each kind of file name, with the device it seems to belong to.
struct LearnView: View {
    @ObservedObject var model: Model
    let lesson: Model.Lesson
    @State private var answers: [String]
    @State private var error = ""

    init(model: Model, lesson: Model.Lesson) {
        self.model = model
        self.lesson = lesson
        _answers = State(initialValue: lesson.scan.rows.map(\.device))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("What recorded these?").font(.title2.bold())
            Text(lesson.scan.text).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            ScrollView {
                VStack(spacing: 8) {
                    ForEach(lesson.scan.rows.indices, id: \.self) { row($0) }
                }
                .padding(.trailing, 8)
            }
            .frame(height: 420)
            if !error.isEmpty { Text(error).foregroundStyle(.red) }
            HStack {
                Spacer()
                Button("Cancel") { model.lesson = nil }.keyboardShortcut(.cancelAction)
                Button("Save") {
                    Task {
                        if let problem = await model.teach(lesson, answers) { error = problem }
                        else { model.lesson = nil }
                    }
                }
                .keyboardShortcut(.defaultAction)
                .disabled(lesson.scan.rows.isEmpty)
            }
        }
        .padding(20)
        .frame(width: 540)
    }

    private func row(_ i: Int) -> some View {
        let found = lesson.scan.rows[i]
        return HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text(found.label).font(.headline).lineLimit(1).truncationMode(.middle)
                Text("\(found.count.formatted()) \(found.count == 1 ? "file" : "files") · \(found.types) · in \(found.folders)")
                    .font(.caption).foregroundStyle(.secondary).lineLimit(2)
                if !found.also.isEmpty {
                    Text("Also used by \(found.also), so Payload will ask when both are possible.")
                        .font(.caption).foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 0)
            TextField("Device", text: $answers[i], prompt: Text("Ignore"))
                .labelsHidden()
                .textFieldStyle(.roundedBorder)
                .frame(width: 130)
            Menu("") {
                Button("Ignore") { answers[i] = "" }
                ForEach(lesson.scan.names, id: \.self) { name in Button(name) { answers[i] = name } }
            }
            .frame(width: 30)
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.primary.opacity(0.06)))
    }
}

private let palette: [Color] = [
    Color(red: 0.21, green: 0.52, blue: 0.89), Color(red: 0.90, green: 0.38, blue: 0.0),
    Color(red: 0.15, green: 0.64, blue: 0.41), Color(red: 0.57, green: 0.25, blue: 0.67),
    Color(red: 0.75, green: 0.11, blue: 0.16), Color(red: 0.11, green: 0.44, blue: 0.85),
    Color(red: 0.53, green: 0.37, blue: 0.24), Color(red: 0.38, green: 0.21, blue: 0.51),
]

/// Which files go to which device, and which new folder each device gets.
struct FlowView: View {
    @ObservedObject var model: Model
    let flow: FlowInfo
    private var row: CGFloat { flow.groups.count > 6 ? 46 : 64 }  // shorter rows when there are many
    private var compact: Bool { flow.groups.count > 6 }
    private let gap: CGFloat = 10

    private func colour(_ device: String?) -> Color {
        guard let device, let i = model.devices.firstIndex(where: { $0.name == device }) else { return .gray }
        return palette[i % palette.count]
    }

    private func sizeText(_ bytes: Double) -> String {
        bytes >= 1e12 ? String(format: "%.2f TB", bytes / 1e12)
            : bytes >= 1e9 ? String(format: "%.1f GB", bytes / 1e9) : String(format: "%.1f MB", bytes / 1e6)
    }

    private func files(_ n: Int) -> String { n == 1 ? "1 file" : "\(n.formatted()) files" }

    /// One curve per group of files that goes somewhere (or is deliberately left behind).
    private var links: [(from: Int, to: Int, colour: Color, dashed: Bool)] {
        flow.groups.enumerated().compactMap { i, g in
            if let d = g.device, let j = flow.folders.firstIndex(where: { $0.device == d }) {
                return (i, j, colour(d), false)
            }
            return g.device == nil && g.how == "skipped" ? (i, flow.folders.count, .gray, true) : nil
        }
    }

    private var showsStay: Bool { flow.groups.contains { $0.device == nil && $0.how == "skipped" } }

    var body: some View {
        let rows = max(flow.groups.count, flow.folders.count + (showsStay ? 1 : 0))
        VStack(alignment: .leading, spacing: 8) {
            if flow.groups.count > 1 {
                Text("\(flow.groups.count) groups · \(files(flow.groups.reduce(0) { $0 + $1.count }))")
                    .font(.caption).foregroundStyle(.secondary)
            }
            // A card can have dozens of groups: the map scrolls rather than pushing Offload away.
            ScrollView {
        HStack(alignment: .top, spacing: 0) {
            VStack(spacing: gap) { ForEach(flow.groups, id: \.key) { group($0) } }
                .frame(maxWidth: .infinity)
            GeometryReader { geo in
                ZStack(alignment: .topLeading) {
                    ForEach(Array(links.enumerated()), id: \.offset) { _, link in
                        Path { path in
                            let y1 = CGFloat(link.from) * (row + gap) + row / 2
                            let y2 = CGFloat(link.to) * (row + gap) + row / 2
                            path.move(to: CGPoint(x: 0, y: y1))
                            path.addCurve(to: CGPoint(x: geo.size.width, y: y2),
                                          control1: CGPoint(x: geo.size.width * 0.55, y: y1),
                                          control2: CGPoint(x: geo.size.width * 0.45, y: y2))
                        }
                        .stroke(link.colour, style: StrokeStyle(lineWidth: 3, dash: link.dashed ? [6, 5] : []))
                    }
                }
            }
            .frame(width: 44, height: CGFloat(rows) * (row + gap))
            VStack(spacing: gap) {
                ForEach(flow.folders, id: \.device) { f in
                    node(colour(f.device), f.device, [
                        "New folder: \(f.folder)",
                        "\(files(f.count)) · \(sizeText(f.bytes))" + (f.skipped > 0 ? " · \(files(f.skipped)) stay on the card" : "")])
                }
                if showsStay { node(.gray, "Stays on the card", [files(flow.left)]) }
            }
            .frame(maxWidth: .infinity)
        }
            }
            .frame(height: min(CGFloat(rows) * (row + gap), 380))
        }
        .disabled(model.running)
    }

    private func group(_ g: FlowGroup) -> some View {
        let unassigned = g.device == nil && g.how != "skipped"
        return node(unassigned ? .yellow : colour(g.device), g.label,
                    ["\(files(g.count)) · \(sizeText(g.bytes))", g.why]) {
            Picker("", selection: Binding(
                get: { g.device ?? (g.how == "skipped" ? "\u{1}skip" : "") },
                set: { if !$0.isEmpty { model.send(g.key, to: $0 == "\u{1}skip" ? "" : $0) } })
            ) {
                if unassigned { Text("Choose a device…").tag("") }
                Text("Leave on card").tag("\u{1}skip")
                ForEach(model.devices, id: \.name) { Text($0.name).tag($0.name) }
            }
            .labelsHidden()
            .fixedSize()
        }
    }

    private func node<Extra: View>(_ colour: Color, _ title: String, _ lines: [String],
                                   @ViewBuilder extra: () -> Extra) -> some View {
        HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.headline).lineLimit(1).truncationMode(.middle)
                ForEach(compact ? [lines.filter { !$0.isEmpty }.joined(separator: " · ")] : lines, id: \.self) {
                    Text($0).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
            }
            Spacer(minLength: 0)
            extra()
        }
        .padding(.horizontal, 10)
        .frame(height: row)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.primary.opacity(0.06)))
        .overlay(alignment: .leading) { colour.frame(width: 6) }
        .clipShape(RoundedRectangle(cornerRadius: 8))
    }

    private func node(_ colour: Color, _ title: String, _ lines: [String]) -> some View {
        node(colour, title, lines) { EmptyView() }
    }
}
