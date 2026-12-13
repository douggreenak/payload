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
                                set: { _ in model.device = device.name; model.updatePreview() })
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
            Text(model.summary).multilineTextAlignment(.center).foregroundStyle(.secondary)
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
        var name: String
        var next: Int
    }

    @ObservedObject var model: Model
    @State private var rows: [Row] = []
    @State private var error = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Devices and folder names").font(.headline)
            Text("Folders are named after the device plus a number. To continue from an existing count, set the next number.")
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach($rows) { $row in
                HStack {
                    TextField("Device name", text: $row.name)
                    TextField("Next number", value: $row.next, format: .number.grouping(.never))
                        .frame(width: 70)
                    Button { rows.removeAll { $0.id == row.id } } label: { Image(systemName: "trash") }
                        .help("Remove device")
                }
                .labelsHidden()
            }
            if !error.isEmpty { Text(error).foregroundStyle(.red) }
            HStack {
                Button("Add Device") { rows.append(Row(name: "", next: 1)) }
                Spacer()
                Button("Cancel") { model.editing = false }.keyboardShortcut(.cancelAction)
                Button("Save") { save() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(20)
        .frame(width: 420)
        .onAppear { rows = model.devices.map { Row(name: $0.name, next: $0.next) } }
    }

    private func save() {
        Task {
            do {
                try await model.save(rows.map { Device(name: $0.name, next: $0.next) })
                model.editing = false
                model.updatePreview()
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}
