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
                Section("SD card") {
                    volumePicker(model.volumes, selection: $model.source, empty: "No card detected yet") {
                        model.updatePreview()
                    }
                    location(model.source) {
                        if let path = model.chooseFolder("Choose the SD card") {
                            model.source = path
                            model.updatePreview()
                        }
                    }
                }
                Section("External drive") {
                    volumePicker(model.volumes.filter { !$0.card }, selection: $model.destination,
                                 empty: "No drive detected") { model.settingsChanged() }
                    location(model.destination) {
                        if let path = model.chooseFolder("Choose a folder on the external drive") {
                            model.destination = path
                            model.settingsChanged()
                        }
                    }
                    Toggle("Delete from card after verifying", isOn: Binding(
                        get: { model.deleteAfter },
                        set: { model.deleteAfter = $0; model.settingsChanged() }))
                }
            }
            .formStyle(.grouped)
            .disabled(model.running)

            footer
        }
        .frame(minWidth: 480, minHeight: 700)
        .sheet(isPresented: $model.editing) { DeviceEditor(model: model) }
    }

    private var footer: some View {
        VStack(spacing: 10) {
            HStack {
                Text("New folder name")
                TextField("New folder name", text: Binding(
                    get: { model.folder }, set: { if $0 != model.folder { model.folderTyped($0) } }),
                    prompt: Text("Automatic"))
                    .textFieldStyle(.roundedBorder)
                    .labelsHidden()
                    .disabled(model.running)
            }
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
                Button("Devices…") { model.editing = true }.disabled(model.running)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding([.horizontal, .bottom], 20)
    }

    private func volumePicker(_ list: [Volume], selection: Binding<String>, empty: String,
                              changed: @escaping () -> Void) -> some View {
        Picker("Detected", selection: Binding(
            get: { list.contains { $0.path == selection.wrappedValue } ? selection.wrappedValue : "" },
            set: { if !$0.isEmpty { selection.wrappedValue = $0; changed() } })
        ) {
            Text(list.isEmpty ? empty : "Choose a drive…").tag("")
            ForEach(list, id: \.path) { Text($0.label).tag($0.path) }
        }
    }

    private func location(_ path: String, choose: @escaping () -> Void) -> some View {
        LabeledContent {
            Button("Choose Folder…", action: choose)
        } label: {
            Text("Location")
            Text(path.isEmpty ? "Nothing chosen" : path)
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

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Devices and folder names").font(.headline)
            Text("Leave the pattern blank to follow how the drive is already organised. Or write your own with {device} {n} {n:03} {date} {year} {month} {day}; use / for folders inside folders.")
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(found).foregroundStyle(.secondary).textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
            ScrollView {
                VStack(alignment: .leading, spacing: 8) {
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
                }
                .padding(.trailing, 8)
            }
            .frame(height: 300)
            if !error.isEmpty { Text(error).foregroundStyle(.red) }
            HStack {
                Button("Add Device") {
                    rows.append(Row(device: Device(name: "", next: 1, pattern: "", skip: "", keep_folders: false), open: true))
                }
                Spacer()
                Button("Cancel") { model.editing = false }.keyboardShortcut(.cancelAction)
                Button("Save") { save() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 460)
        .onAppear { rows = model.devices.enumerated().map { Row(device: $0.element, open: $0.offset == 0) } }
        .task { found = (try? await model.engine.send("found", as: Found.self))?.text ?? "" }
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
                try await model.save(rows.map(\.device))
                model.editing = false
                model.updatePreview()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}
