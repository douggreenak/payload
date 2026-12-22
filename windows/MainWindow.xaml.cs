using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using Microsoft.UI;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Controls.Primitives;
using Microsoft.UI.Xaml.Media;
using Windows.Storage.Pickers;

namespace Payload;

public sealed partial class MainWindow : Window
{
    private readonly Engine engine = new();
    private Config config = new("", true, new List<Device>());
    private List<Device> templates = new();
    private int updateSeen;
    private bool asking;
    private string updateNote = "";
    private List<Volume> volumes = new();
    private List<Volume> drives = new();
    private string device = "", source = "";
    private bool loading = true, filling, running, ready, closing;
    private int sequence;
    private string folder = ""; // typed in Settings, for the next offload only
    private readonly List<string> cardPaths = new(), drivePaths = new();

    [DllImport("user32.dll")]
    private static extern uint GetDpiForWindow(IntPtr hwnd);

    private IntPtr Handle => WinRT.Interop.WindowNative.GetWindowHandle(this);

    public MainWindow()
    {
        InitializeComponent();
        Title = "Payload";
        double scale = GetDpiForWindow(Handle) / 96.0;
        var area = DisplayArea.GetFromWindowId(AppWindow.Id, DisplayAreaFallback.Primary).WorkArea;
        AppWindow.Resize(new Windows.Graphics.SizeInt32(
            (int)Math.Min(640 * scale, area.Width), (int)Math.Min(720 * scale, area.Height)));
        AppWindow.Move(new Windows.Graphics.PointInt32(area.X + 40, area.Y));
        AppWindow.SetIcon(Path.Combine(AppContext.BaseDirectory, "icon.ico"));
        AppWindow.Closing += OnClosing;
        _ = Poll();
        _ = CheckSoon();
    }

    private async Task CheckSoon()
    {
        await Task.Delay(3000);
        try { await engine.Send("update_check"); } catch (EngineException) { }
    }

    private async Task Poll()
    {
        while (!closing)
        {
            try { Apply(await engine.Send<EngineState>("state")); }
            catch (EngineException e) { Say(e.Message, false); }
            await Task.Delay(running ? 300 : 2000);
        }
    }

    private void Apply(EngineState state)
    {
        Version.Text = "Payload " + state.version;
        templates = state.templates ?? new();
        if (loading)
        {
            config = state.config;
            DrawDevices();
            loading = false;
            _ = UpdatePreview();
        }
        if (!state.volumes.Select(v => v.label).SequenceEqual(volumes.Select(v => v.label)))
        {
            bool replugged = !state.volumes.Select(v => v.path).SequenceEqual(volumes.Select(v => v.path));
            volumes = state.volumes;
            drives = volumes.Where(v => !v.card).ToList();
            var cards = volumes.Where(v => v.card).ToList();
            if (replugged && !running && cards.Count == 1)
            {
                SetSource(cards[0].path);
                ClearFolder();
            }
            FillBoxes();
            if (replugged) _ = UpdatePreview();
        }
        ShowJob(state.job);
        if (state.update is { } update) OfferUpdate(update);
    }

    private async void OfferUpdate(UpdateInfo update)
    {
        switch (update.state)
        {
            case "downloading": Say($"Downloading the update… {(int)((update.done ?? 0) * 100)}%", true); return;
            case "installing": Say("Installing the update…", true); return;
            case "ready": closing = true; engine.Shutdown(); Close(); return;
        }
        if (update.id == updateSeen || running || asking || update.state is "idle" or "checking") return;
        updateSeen = update.id;
        if (update.message is { } note && update.manual) updateNote = note;
        if (update.state == "available")
        {
            updateNote = $"Payload {update.version} is available";
            asking = true;
            var notes = update.notes ?? "";
            var ask = new ContentDialog
            {
                XamlRoot = Root.XamlRoot,
                Title = $"Payload {update.version} is available",
                Content = new TextBlock
                {
                    Text = $"You have {Version.Text.Replace("Payload ", "")}. Download and install it now? Payload will restart."
                           + (notes == "" ? "" : "\n\n" + (notes.Length > 600 ? notes[..600] : notes)),
                    TextWrapping = TextWrapping.Wrap,
                },
                PrimaryButtonText = "Update",
                CloseButtonText = "Not now",
                DefaultButton = ContentDialogButton.Primary,
            };
            try
            {
                if (await ask.ShowAsync() == ContentDialogResult.Primary)
                {
                    try { await engine.Send("update_install"); }
                    catch (EngineException e) { Say(e.Message, false); }
                }
            }
            catch (COMException) { updateSeen = 0; } // another dialog is open: ask again soon
            asking = false;
        }
        else if (update.manual && update.state == "error") Say(update.message ?? "", false);
    }

    private void Fill(ComboBox box, List<string> paths, List<Volume> list, string selected, string empty)
    {
        filling = true;
        var labels = list.Select(v => v.label).ToList();
        paths.Clear();
        paths.AddRange(list.Select(v => v.path));
        if (selected != "" && !paths.Contains(selected))
        {
            paths.Add(selected); // a folder chosen in Settings
            labels.Add(selected);
        }
        box.ItemsSource = labels;
        box.PlaceholderText = list.Count > 0 ? "Choose one…" : empty;
        box.SelectedIndex = paths.IndexOf(selected);
        filling = false;
    }

    private void FillBoxes()
    {
        Fill(CardBox, cardPaths, volumes, source, "No card detected yet");
        Fill(DriveBox, drivePaths, drives, config.destination, "No drive detected");
    }

    private void DrawDevices()
    {
        if (!config.devices.Any(d => d.name == device)) device = "";
        DeviceGrid.Children.Clear();
        DeviceGrid.ColumnDefinitions.Clear();
        DeviceGrid.RowDefinitions.Clear();
        for (int i = 0; i < 4; i++) DeviceGrid.ColumnDefinitions.Add(new ColumnDefinition());
        for (int i = 0; i < config.devices.Count; i++)
        {
            if (i % 4 == 0) DeviceGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var name = config.devices[i].name;
            var button = new ToggleButton
            {
                Content = name,
                IsChecked = name == device,
                HorizontalAlignment = HorizontalAlignment.Stretch,
                Height = 40,
            };
            AutomationProperties.SetAutomationId(button, "Device" + i);
            button.Checked += (sender, e) =>
            {
                device = name;
                ClearFolder();
                foreach (var other in DeviceGrid.Children.OfType<ToggleButton>())
                    if (other != sender) other.IsChecked = false;
                _ = UpdatePreview();
            };
            // Clicking the chosen device again keeps it chosen.
            button.Click += (sender, _) => ((ToggleButton)sender).IsChecked = true;
            Grid.SetRow(button, i / 4);
            Grid.SetColumn(button, i % 4);
            DeviceGrid.Children.Add(button);
        }
    }

    private void ClearFolder() => folder = "";

    private void SetSource(string path) => source = path;

    private void CardPicked(object sender, SelectionChangedEventArgs e)
    {
        if (filling || CardBox.SelectedIndex < 0) return;
        SetSource(cardPaths[CardBox.SelectedIndex]);
        _ = UpdatePreview();
    }

    private void DrivePicked(object sender, SelectionChangedEventArgs e)
    {
        if (filling || DriveBox.SelectedIndex < 0) return;
        SetDestination(drivePaths[DriveBox.SelectedIndex]);
    }

    private async Task<string?> ChooseFolder()
    {
        var picker = new FolderPicker { SuggestedStartLocation = PickerLocationId.ComputerFolder };
        picker.FileTypeFilter.Add("*");
        WinRT.Interop.InitializeWithWindow.Initialize(picker, Handle);
        try { return (await picker.PickSingleFolderAsync())?.Path; }
        catch (COMException)
        {
            Say("Could not open the folder picker. Choose a detected drive instead.", false);
            return null;
        }
    }

    private void SetDestination(string path)
    {
        config = config with { destination = path };
        _ = SaveSettings();
    }

    private async Task Save(List<Device> devices)
    {
        await engine.Send("save", new()
        {
            ["destination"] = config.destination,
            ["delete_after"] = config.delete_after,
            ["marker"] = config.marker,
            ["card_names"] = config.card_names,
            ["ignore_names"] = config.ignore_names,
            ["check_updates"] = config.check_updates,
            ["devices"] = devices,
        });
        config = (await engine.Send<EngineState>("state")).config;
    }

    private async Task SaveSettings()
    {
        try { await Save(config.devices); Say("", true); }
        catch (EngineException e) { Say(e.Message, false); }
        await UpdatePreview();
    }

    private async Task UpdatePreview()
    {
        int mine = ++sequence;
        ready = false;
        OffloadButton.IsEnabled = false;
        if (running) return;
        if (config.devices.Count == 0)
        {
            Summary.Text = "No devices yet. Open Settings and add one.";
            return;
        }
        if (device == "" || source == "" || config.destination == "")
        {
            Summary.Text = "Choose the device, the card and the drive.";
            return;
        }
        Summary.Text = "Reading the card…";
        try
        {
            var preview = await engine.Send<Preview>("preview",
                new() { ["source"] = source, ["device"] = device, ["folder"] = folder });
            if (mine != sequence) return;
            Summary.Text = preview.text;
            ready = preview.count > 0;
            OffloadButton.IsEnabled = ready;
        }
        catch (EngineException e)
        {
            if (mine == sequence) Summary.Text = e.Message;
        }
    }

    private void Say(string text, bool good)
    {
        Message.Text = text;
        Message.Foreground = new SolidColorBrush(good ? Colors.SeaGreen : Colors.IndianRed);
    }

    private void ShowJob(Job job)
    {
        bool was = running;
        running = job.state == "running";
        JobPanel.Visibility = running ? Visibility.Visible : Visibility.Collapsed;
        OffloadButton.Visibility = running ? Visibility.Collapsed : Visibility.Visible;
        foreach (var control in new Control[] { CardBox, DriveBox, SettingsButton }
                     .Concat(DeviceGrid.Children.OfType<Control>()))
            control.IsEnabled = !running;
        if (running)
        {
            Summary.Text = "Do not unplug the card or the drive.";
            Status.Text = $"{job.phase} {job.file}";
            Progress.Value = (job.done ?? 0) / Math.Max(job.total ?? 1, 1);
            Say("", true);
        }
        else if (was)
        {
            Say(job.message ?? "", job.state == "done" && (job.result?.problems.Count ?? 0) == 0);
            if (job.state == "done") ClearFolder();
            _ = Reload();
        }
    }

    private async Task Reload()
    {
        config = (await engine.Send<EngineState>("state")).config;
        await UpdatePreview();
    }

    private async void Offload(object sender, RoutedEventArgs e)
    {
        if (!ready) return;
        OffloadButton.IsEnabled = false;
        try
        {
            await engine.Send("start", new() { ["source"] = source, ["device"] = device, ["folder"] = folder });
            running = true; // so a very quick job still reports its result
            ShowJob((await engine.Send<EngineState>("state")).job);
        }
        catch (EngineException error)
        {
            Say(error.Message, false);
            await UpdatePreview();
        }
    }

    private async void CancelCopy(object sender, RoutedEventArgs e)
    {
        try { await engine.Send("cancel"); }
        catch (EngineException error) { Say(error.Message, false); }
    }

    private async void OpenSettings(object sender, RoutedEventArgs e)
    {
        var rows = new StackPanel { Spacing = 8 };
        var error = new TextBlock { TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Colors.IndianRed) };
        var entries = new List<Func<Device>>();
        string card = source, drive = config.destination;

        TextBlock Heading(string text) => new() { Text = text, Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"], Margin = new Thickness(0, 8, 0, 0) };
        TextBlock Note(string text) => new() { Text = text, TextWrapping = TextWrapping.Wrap, Opacity = 0.7 };

        FrameworkElement Place(string title, string path, Action<string> chosen)
        {
            var grid = new Grid { ColumnSpacing = 12 };
            grid.ColumnDefinitions.Add(new ColumnDefinition());
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var text = new TextBlock { Text = title + "\n" + (path == "" ? "Not chosen" : path), TextWrapping = TextWrapping.Wrap, VerticalAlignment = VerticalAlignment.Center, IsTextSelectionEnabled = true };
            var button = new Button { Content = "Choose…" };
            button.Click += async (_, _) =>
            {
                if (await ChooseFolder() is not { } picked) return;
                chosen(picked);
                text.Text = title + "\n" + picked;
            };
            Grid.SetColumn(button, 1);
            grid.Children.Add(text);
            grid.Children.Add(button);
            return grid;
        }

        void Add(Device d, bool open)
        {
            var name = new TextBox { Header = "Device name", Text = d.name };
            var next = new NumberBox { Header = "Next folder number (at least)", Value = d.next, Minimum = 1 };
            var pattern = new TextBox { Header = "Folder pattern", Text = d.pattern, PlaceholderText = "Follow the drive" };
            var skip = new TextBox { Header = "File types to leave on the card", Text = d.skip, PlaceholderText = "e.g. LRF THM" };
            var keep = new ToggleSwitch { Header = "Keep the card's folder layout", IsOn = d.keep_folders };
            var remove = new Button { Content = "Remove device" };
            var fields = new StackPanel { Spacing = 8 };
            foreach (var field in new FrameworkElement[] { name, next, pattern, skip, keep, remove })
                fields.Children.Add(field);
            var row = new Expander
            {
                Header = d.name == "" ? "New device" : d.name,
                Content = fields,
                IsExpanded = open,
                HorizontalAlignment = HorizontalAlignment.Stretch,
                HorizontalContentAlignment = HorizontalAlignment.Stretch,
            };
            name.TextChanged += (_, _) => row.Header = name.Text == "" ? "New device" : name.Text;
            Func<Device> read = () => new Device(name.Text,
                double.IsNaN(next.Value) ? 1 : (int)next.Value, pattern.Text, skip.Text, keep.IsOn);
            remove.Click += (_, _) => { rows.Children.Remove(row); entries.Remove(read); };
            entries.Add(read);
            rows.Children.Add(row);
        }

        foreach (var d in config.devices) Add(d, false);
        var more = new Button { Content = "Add device" };
        more.Click += (_, _) => Add(new Device("", 1), true);
        var common = new Button { Content = "Add common devices" };
        common.Click += (_, _) =>
        {
            var have = rows.Children.OfType<Expander>().Select(x => x.Header?.ToString()?.ToLowerInvariant()).ToList();
            foreach (var template in templates)
                if (!have.Contains(template.name.ToLowerInvariant())) Add(template, false);
        };
        var marker = new TextBox { Header = "Tag added to a folder while it is copying", Text = config.marker.Trim() };
        var cardNames = new TextBox { Header = "Always treat drives named like this as cards", Text = config.card_names };
        var ignoreNames = new TextBox { Header = "Never list drives named like this", Text = config.ignore_names };
        string found = "";
        try { found = (await engine.Send<Found>("found")).text; }
        catch (EngineException problem) { error.Text = problem.Message; }

        var checkUpdates = new ToggleSwitch { Header = "Check for updates when Payload starts", IsOn = config.check_updates };
        var checkNow = new Button { Content = "Check now" };
        var checkNote = new TextBlock { Text = updateNote == "" ? Version.Text.Replace("Payload ", "You have ") : updateNote, Opacity = 0.7, VerticalAlignment = VerticalAlignment.Center };
        checkNow.Click += async (_, _) =>
        {
            checkNote.Text = "Checking…";
            try { await engine.Send("update_check", new() { ["manual"] = true }); }
            catch (EngineException problem) { checkNote.Text = problem.Message; return; }
            for (int i = 0; i < 40; i++)
            {
                await Task.Delay(500);
                var update = (await engine.Send<EngineState>("state")).update;
                if (update is null || update.state == "checking") continue;
                checkNote.Text = update.message ?? (update.version is null ? "" : $"Payload {update.version} is available");
                break;
            }
        };
        var delete = new ToggleSwitch { Header = "Delete from card after verifying", IsOn = config.delete_after };
        var once = new TextBox { PlaceholderText = "Automatic", Text = folder };

        var panel = new StackPanel { Spacing = 8, MinWidth = 420 };
        panel.Children.Add(Heading("Locations"));
        panel.Children.Add(Note("Cards and drives are found automatically. Pick a folder here to use somewhere else."));
        panel.Children.Add(Place("SD card folder", card, p => card = p));
        panel.Children.Add(Place("External drive folder", drive, p => drive = p));
        panel.Children.Add(Heading("Updates"));
        panel.Children.Add(Note("Payload only goes online to look for a new version, and never while copying. Nothing about you or your files is sent."));
        panel.Children.Add(checkUpdates);
        var checkRow = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 12 };
        checkRow.Children.Add(checkNow);
        checkRow.Children.Add(checkNote);
        panel.Children.Add(checkRow);
        panel.Children.Add(Heading("After copying"));
        panel.Children.Add(delete);
        panel.Children.Add(Heading("Next offload"));
        panel.Children.Add(Note("Name the folder yourself, just this once. Leave blank for automatic."));
        panel.Children.Add(once);
        panel.Children.Add(Heading("Advanced"));
        panel.Children.Add(Note("Words are matched against the drive's name. Separate them with spaces."));
        panel.Children.Add(marker);
        panel.Children.Add(cardNames);
        panel.Children.Add(ignoreNames);
        panel.Children.Add(Heading("Devices and folder names"));
        panel.Children.Add(Note("Leave the pattern blank to follow how the drive is already organised. Or write your own with {device} {n} {n:03} {date} {year} {month} {day}; use / for folders inside folders."));
        panel.Children.Add(new TextBlock { Text = found, TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true });
        panel.Children.Add(rows);
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        buttons.Children.Add(more);
        buttons.Children.Add(common);
        panel.Children.Add(buttons);
        panel.Children.Add(error);

        var dialog = new ContentDialog
        {
            XamlRoot = Root.XamlRoot,
            Title = "Settings",
            Content = new ScrollViewer { Content = panel },
            PrimaryButtonText = "Save",
            CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary,
        };
        dialog.PrimaryButtonClick += async (sender, args) =>
        {
            var deferral = args.GetDeferral();
            var devices = entries.Select(read => read()).ToList();
            try
            {
                config = config with { destination = drive, delete_after = delete.IsOn, marker = marker.Text, card_names = cardNames.Text, ignore_names = ignoreNames.Text, check_updates = checkUpdates.IsOn };
                await Save(devices);
                SetSource(card);
                folder = once.Text.Trim();
                FillBoxes();
                DrawDevices();
                _ = UpdatePreview();
            }
            catch (EngineException problem)
            {
                error.Text = problem.Message;
                args.Cancel = true;
            }
            deferral.Complete();
        };
        await dialog.ShowAsync();
    }

    private async void OnClosing(AppWindow sender, AppWindowClosingEventArgs args)
    {
        if (closing) return;
        if (running)
        {
            args.Cancel = true;
            var ask = new ContentDialog
            {
                XamlRoot = Root.XamlRoot,
                Title = "Stop the copy?",
                Content = "Nothing will be deleted from the card unless it has already been verified.",
                PrimaryButtonText = "Stop and close",
                CloseButtonText = "Keep copying",
            };
            try { if (await ask.ShowAsync() != ContentDialogResult.Primary) return; }
            catch (COMException) { return; } // another dialog is already open
            closing = true;
            engine.Shutdown();
            Close();
            return;
        }
        closing = true;
        engine.Shutdown();
    }
}
