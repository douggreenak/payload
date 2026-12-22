import SwiftUI

struct ContentView: View {
    @ObservedObject var model: Model

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section("Where did this card come from?") {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 110))], spacing: 8) {
                        ForEach(model.devices, id: \.name) { device in
                            Toggle(isOn: Binding(
                                get: { model.device == device.name },
                                set: { _ in model.device = device.name; model.folder = ""; model.updatePreview() })
                            ) {
                                Text(device.name).frame(maxWidth: .infinity)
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
            }
            .formStyle(.grouped)
            .disabled(model.running)

            footer
        }
        .frame(minWidth: 480, minHeight: 480)
        .sheet(isPresented: $model.editing) { DeviceEditor(model: model) }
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
