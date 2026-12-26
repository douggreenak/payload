using System;
using System.Collections.Generic;
using System.Diagnostics;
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
    private Config config = new("", false, new List<Device>());
    private List<Device> templates = new();
    private int updateSeen;
    private bool asking;
    private string updateNote = "";
    private List<Volume> volumes = new();
    private List<Volume> drives = new();
    private string device = "", source = "";
    private bool loading = true, filling, running, ready, closing;
    private int sequence;
    private bool finished; // showing what the last copy did, until the user moves on
    private Preview? info; // the plan on screen
    private string closingNote = "", resultFolder = "";
    private string folder = ""; // typed in Settings, for the next offload only
    private readonly Dictionary<string, string> assign = new(); // file group -> device ("" = leave on card)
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
            (int)Math.Min(640 * scale, area.Width), (int)Math.Min(920 * scale, area.Height)));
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
            AfterChoice.SelectedIndex = config.delete_after ? 1 : 0;
            loading = false;
            FillBoxes(); // says so when nothing is plugged in
            ShowFate();
            _ = UpdatePreview();
        }
        if (!state.volumes.SequenceEqual(volumes))
        {
            var old = volumes;
            bool replugged = !state.volumes.Select(v => v.path).SequenceEqual(old.Select(v => v.path));
            volumes = state.volumes;
            drives = volumes.Where(v => !v.card).ToList();
            var cards = volumes.Where(v => v.card).ToList();
            var path = source;
            if (replugged && !running)
            {
                if (old.Any(v => v.path == path) && !volumes.Any(v => v.path == path)) path = ""; // the card was taken out
                if (cards.Count == 1) path = cards[0].path;
            }
            if (path != source)
            {
                source = path;
                ClearFolder();
                assign.Clear();
                if (path != "") { finished = false; Say("", true); } // the result was the last card's
            }
            FillBoxes();
            // A different card can turn up under the same drive letter.
            if (replugged || old.Find(v => v.path == path)?.free != volumes.Find(v => v.path == path)?.free)
                _ = UpdatePreview();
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
        Fill(CardBox, cardPaths, volumes.Where(v => !v.drive).ToList(), source, "No card found yet");
        Fill(DriveBox, drivePaths, drives, config.destination, "No drive found yet");
    }

    private void DrawDevices()
    {
        if (device != "" && !config.devices.Any(d => d.name == device)) device = "";
        bool any = config.devices.Count > 0;
        Welcome.Visibility = any ? Visibility.Collapsed : Visibility.Visible;
        DeviceTitle.Visibility = DeviceGrid.Visibility = any ? Visibility.Visible : Visibility.Collapsed;
        DeviceGrid.Children.Clear();
        DeviceGrid.ColumnDefinitions.Clear();
        DeviceGrid.RowDefinitions.Clear();
        for (int i = 0; i < 4; i++) DeviceGrid.ColumnDefinitions.Add(new ColumnDefinition());
        var names = new List<string> { "" };
        names.AddRange(config.devices.Select(d => d.name));
        for (int i = 0; i < names.Count; i++)
        {
            if (i % 4 == 0) DeviceGrid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var name = names[i];
            var button = new ToggleButton
            {
                Content = name == "" ? "Auto-detect" : name,
                IsChecked = name == device,
                HorizontalAlignment = HorizontalAlignment.Stretch,
                Height = 40,
            };
            AutomationProperties.SetAutomationId(button, name == "" ? "DeviceAuto" : "Device" + (i - 1));
            button.Checked += (sender, e) =>
            {
                device = name;
                foreach (var other in DeviceGrid.Children.OfType<ToggleButton>())
                    if (other != sender) other.IsChecked = false;
                MoveOn(keepName: true);
            };
            // Clicking the chosen device again keeps it chosen.
            button.Click += (sender, _) => ((ToggleButton)sender).IsChecked = true;
            Grid.SetRow(button, i / 4);
            Grid.SetColumn(button, i % 4);
            DeviceGrid.Children.Add(button);
        }
    }

    private void ClearFolder() => folder = "";

    private static readonly Windows.UI.Color[] Palette =
    {
        ColorHelper.FromArgb(255, 53, 132, 228), ColorHelper.FromArgb(255, 230, 97, 0),
        ColorHelper.FromArgb(255, 38, 162, 105), ColorHelper.FromArgb(255, 145, 65, 172),
        ColorHelper.FromArgb(255, 192, 28, 40), ColorHelper.FromArgb(255, 28, 113, 216),
        ColorHelper.FromArgb(255, 134, 94, 60), ColorHelper.FromArgb(255, 97, 53, 131),
    };

    private Brush Accent(string? deviceName, bool warn = false)
    {
        if (warn) return new SolidColorBrush(Colors.Goldenrod);
        int i = config.devices.FindIndex(d => d.name == deviceName);
        return new SolidColorBrush(i < 0 ? Colors.Gray : Palette[i % Palette.Length]);
    }

    private static string SizeText(double bytes) => bytes >= 1e12 ? $"{bytes / 1e12:0.00} TB" : bytes >= 1e9 ? $"{bytes / 1e9:0.0} GB" : $"{bytes / 1e6:0.0} MB";
    private static string FilesText(int n) => n == 1 ? "1 file" : $"{n:N0} files";

    private static Border Node(Brush accent, string title, IEnumerable<string> lines, double height, bool compact, FrameworkElement? extra = null)
    {
        var texts = new StackPanel { VerticalAlignment = VerticalAlignment.Center, Spacing = 2 };
        ToolTipService.SetToolTip(texts, string.Join("\n", lines.Prepend(title)));
        texts.Children.Add(new TextBlock { Text = title, FontWeight = Microsoft.UI.Text.FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });
        foreach (var line in compact ? new[] { string.Join(" · ", lines.Where(l => l != "")) } : lines)
            texts.Children.Add(new TextBlock { Text = line, Opacity = 0.7, FontSize = 12, TextTrimming = TextTrimming.CharacterEllipsis });
        var grid = new Grid { ColumnSpacing = 8 };
        grid.ColumnDefinitions.Add(new ColumnDefinition());
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.Children.Add(texts);
        if (extra != null)
        {
            extra.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(extra, 1);
            grid.Children.Add(extra);
        }
        return new Border
        {
            Height = height,
            CornerRadius = new CornerRadius(8),
            Background = new SolidColorBrush(ColorHelper.FromArgb(24, 128, 128, 128)),
            BorderBrush = accent,
            BorderThickness = new Thickness(6, 0, 0, 0),
            Padding = new Thickness(10, 0, 8, 0),
            Child = grid,
        };
    }

    // Which files go to which device, and which new folder each device gets.
    private void ShowFlow(FlowInfo flow)
    {
        double scrolled = FlowHost.Children.OfType<ScrollViewer>().FirstOrDefault()?.VerticalOffset ?? 0;
        FlowHost.Children.Clear();
        FlowHost.Visibility = flow.groups.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
        if (flow.groups.Count == 0) return;
        bool compact = flow.groups.Count > 6;
        double row = compact ? 46 : 64;
        const double gap = 10;
        bool showsStay = flow.groups.Any(g => g.device == null && g.how == "skipped");
        int rows = Math.Max(flow.groups.Count, flow.folders.Count + (showsStay ? 1 : 0));
        var left = new StackPanel { Spacing = gap };
        var right = new StackPanel { Spacing = gap };
        var canvas = new Canvas { Width = 60, Height = rows * (row + gap) };

        for (int i = 0; i < flow.groups.Count; i++)
        {
            var g = flow.groups[i];
            bool unassigned = g.device == null && g.how != "skipped";
            var options = new List<string>();
            if (unassigned) options.Add("Choose a device…");
            options.AddRange(config.devices.Select(d => d.name));
            options.Add("Leave on card");
            options.Add("New device…");
            var drop = new ComboBox { ItemsSource = options, MinWidth = 130 };
            drop.SelectedIndex = options.IndexOf(g.device ?? (g.how == "skipped" ? "Leave on card" : "Choose a device…"));
            drop.SelectionChanged += (_, _) =>
            {
                if (drop.SelectedItem is not string pick || pick == "Choose a device…") return;
                if (pick == "New device…") { _ = NewDevice(g.key); return; }
                string value = pick == "Leave on card" ? "" : pick;
                if (assign.TryGetValue(g.key, out var old) && old == value) return;
                assign[g.key] = value;
                _ = UpdatePreview();
            };
            left.Children.Add(Node(Accent(g.device, unassigned), g.label,
                new[] { $"{FilesText(g.count)} · {SizeText(g.bytes)}", g.why }, row, compact, drop));

            int target = g.device != null ? flow.folders.FindIndex(f => f.device == g.device)
                         : g.how == "skipped" ? flow.folders.Count : -1;
            if (target < 0) continue;
            double y1 = i * (row + gap) + row / 2, y2 = target * (row + gap) + row / 2;
            var figure = new PathFigure { StartPoint = new Windows.Foundation.Point(0, y1) };
            figure.Segments.Add(new BezierSegment
            {
                Point1 = new Windows.Foundation.Point(33, y1),
                Point2 = new Windows.Foundation.Point(27, y2),
                Point3 = new Windows.Foundation.Point(60, y2),
            });
            var geometry = new PathGeometry();
            geometry.Figures.Add(figure);
            var line = new Microsoft.UI.Xaml.Shapes.Path
            {
                Data = geometry,
                Stroke = g.device != null ? Accent(g.device) : new SolidColorBrush(Colors.Gray),
                StrokeThickness = 3,
            };
            if (g.device == null) line.StrokeDashArray = new DoubleCollection { 2, 2 };
            canvas.Children.Add(line);
        }
        foreach (var f in flow.folders)
        {
            string more = f.skipped > 0 ? $" · {FilesText(f.skipped)} stay on the card" : "";
            right.Children.Add(Node(Accent(f.device), f.device,
                new[] { "New folder: " + f.folder, $"{FilesText(f.count)} · {SizeText(f.bytes)}{more}" }, row, compact));
        }
        if (showsStay) right.Children.Add(Node(new SolidColorBrush(Colors.Gray), "Stays on the card", new[] { FilesText(flow.left) }, row, compact));

        var grid = new Grid();
        // Wider on the left, so the file type at the end of the name is not cut off.
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1.45, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        Grid.SetColumn(canvas, 1);
        Grid.SetColumn(right, 2);
        grid.Children.Add(left);
        grid.Children.Add(canvas);
        grid.Children.Add(right);
        FlowHost.Children.Add(new TextBlock { Text = "Where the files go", Style = (Style)Application.Current.Resources["BodyStrongTextBlockStyle"] });
        string counts = flow.groups.Count > 1 ? $"{flow.groups.Count} kinds of file · {FilesText(flow.groups.Sum(g => g.count))} · " : "";
        FlowHost.Children.Add(new TextBlock { Text = counts + "# is any digit", Opacity = 0.7 });
        // A card can have dozens of groups: the map scrolls rather than pushing Offload away.
        var map = new ScrollViewer { Content = grid, MaxHeight = 380, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Padding = new Thickness(0, 0, 12, 0) };
        map.Loaded += (_, _) => map.ChangeView(null, scrolled, null, true); // stay where the user was
        FlowHost.Children.Add(map);
    }

    // Ask for the name of a device that is not listed yet, and give it these files.
    private async Task NewDevice(string key)
    {
        var name = new TextBox { PlaceholderText = "For example DJI Mini 2" };
        var error = new TextBlock { TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Colors.IndianRed) };
        var panel = new StackPanel { Spacing = 10 };
        panel.Children.Add(new TextBlock { Text = "Payload will add it as a device and remember how it names files.", TextWrapping = TextWrapping.Wrap });
        panel.Children.Add(name);
        panel.Children.Add(error);
        var dialog = new ContentDialog
        {
            XamlRoot = Root.XamlRoot,
            Title = "What recorded these files?",
            Content = panel,
            PrimaryButtonText = "Add device",
            CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary,
        };
        dialog.PrimaryButtonClick += async (sender, args) =>
        {
            var deferral = args.GetDeferral();
            try
            {
                var added = await engine.Send<Added>("add_device", new() { ["name"] = name.Text });
                config = (await engine.Send<EngineState>("state")).config;
                assign[key] = added.name;
                DrawDevices();
            }
            catch (EngineException problem)
            {
                error.Text = problem.Message;
                args.Cancel = true;
            }
            deferral.Complete();
        };
        try { await dialog.ShowAsync(); }
        catch (COMException) { } // another dialog is already open
        await UpdatePreview(); // also puts the drop-down back if nothing was added
    }

    // Something else is being worked on now, so what the last copy did can go.
    private void MoveOn(bool keepName = false)
    {
        if (!keepName) ClearFolder();
        assign.Clear();
        finished = false;
        Say("", true);
        ShowPanels();
        _ = UpdatePreview();
    }

    private void Another(object sender, RoutedEventArgs e) => MoveOn();

    private void OpenResult(object sender, RoutedEventArgs e)
    {
        try { Process.Start(new ProcessStartInfo(resultFolder) { UseShellExecute = true })?.Dispose(); }
        catch (Exception problem) when (problem is System.ComponentModel.Win32Exception or IOException) { Say(problem.Message, false); }
    }

    private bool Deleting => AfterChoice.SelectedIndex == 1;

    private void AfterChosen(object sender, SelectionChangedEventArgs e)
    {
        if (loading || AfterChoice.SelectedIndex < 0) return;
        ShowFate();
        if (Deleting == config.delete_after) return;
        config = config with { delete_after = Deleting };
        _ = RememberChoice();
    }

    private async Task RememberChoice()
    {
        try { await Save(config.devices); }
        catch (EngineException e) { Say(e.Message, false); }
    }

    // Say what this copy does to the card, and put it on the button too.
    private void ShowFate()
    {
        var words = Deleting ? info?.delete : info?.keep;
        FateText.Text = words?.fate ?? "";
        FateText.Foreground = Deleting && ready ? new SolidColorBrush(Colors.IndianRed) : Summary.Foreground;
        OffloadButton.Content = words?.button ?? "Copy";
    }

    private void ShowPanels()
    {
        static Visibility When(bool shown) => shown ? Visibility.Visible : Visibility.Collapsed;
        JobPanel.Visibility = When(running);
        DonePanel.Visibility = When(finished && !running);
        Summary.Visibility = AfterPanel.Visibility = OffloadButton.Visibility = When(!running && !finished);
        if (running || finished) Warning.Visibility = Visibility.Collapsed;
    }

    private void CardPicked(object sender, SelectionChangedEventArgs e)
    {
        if (filling || CardBox.SelectedIndex < 0) return;
        source = cardPaths[CardBox.SelectedIndex];
        MoveOn();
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
        finished = false;
        ShowPanels();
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
        catch (EngineException e)
        {
            await PutBack();
            Say(e.Message, false);
        }
        await UpdatePreview();
    }

    // Show what is really saved, after a save that failed.
    private async Task PutBack()
    {
        try { config = (await engine.Send<EngineState>("state")).config; }
        catch (EngineException) { return; }
        FillBoxes();
    }

    private async Task UpdatePreview()
    {
        int mine = ++sequence;
        ready = false;
        OffloadButton.IsEnabled = false;
        if (running) return;
        if (finished) // do not offer the same card again right beside "Done"
        {
            FlowHost.Visibility = Warning.Visibility = Visibility.Collapsed;
            Summary.Text = "";
            return;
        }
        Summary.Text = source == "" ? "" : "Reading the card…";
        try
        {
            var preview = await engine.Send<Preview>("preview",
                new() { ["source"] = source, ["device"] = device, ["folder"] = folder, ["assign"] = new Dictionary<string, string>(assign) });
            if (mine != sequence || running) return;
            info = preview;
            Summary.Text = preview.text;
            ShowFlow(preview.flow);
            ready = preview.ready;
            OffloadButton.IsEnabled = ready;
        }
        catch (EngineException e)
        {
            if (mine != sequence) return;
            info = null;
            Summary.Text = e.Message;
            FlowHost.Visibility = Visibility.Collapsed;
        }
        Warning.Text = info?.warning ?? "";
        Warning.Visibility = Warning.Text == "" ? Visibility.Collapsed : Visibility.Visible;
        ShowFate();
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
        if (was && !running) finished = job.state == "done";
        ShowPanels();
        FlowHost.IsHitTestVisible = Welcome.IsHitTestVisible = !running;
        foreach (var control in new Control[] { CardBox, DriveBox, LearnButton, SettingsButton }
                     .Concat(DeviceGrid.Children.OfType<Control>()))
            control.IsEnabled = !running;
        if (running)
        {
            JobNote.Text = job.note ?? "";
            closingNote = job.closing ?? "";
            CancelButton.IsEnabled = job.phase != "Stopping…";
            Status.Text = $"{job.phase} {job.file}";
            Progress.Value = (job.done ?? 0) / Math.Max(job.total ?? 1, 1);
            Say("", true);
        }
        else if (was)
        {
            Say(job.message ?? "", job.state == "done" && (job.result?.problems.Count ?? 0) == 0);
            resultFolder = job.result?.open ?? "";
            if (job.state == "done") { ClearFolder(); assign.Clear(); }
            _ = Reload();
        }
    }

    private async Task Reload()
    {
        try { config = (await engine.Send<EngineState>("state")).config; }
        catch (EngineException e) { Say(e.Message, false); }
        await UpdatePreview();
    }

    private async void Offload(object sender, RoutedEventArgs e)
    {
        if (!ready || info is null) return;
        var plan = info;
        bool delete = false;
        if (Deleting)
        {
            // Files would be deleted: say so first, and offer to keep them.
            var ask = new ContentDialog
            {
                XamlRoot = Root.XamlRoot,
                Title = new TextBlock { Text = plan.confirm?.title ?? "", TextWrapping = TextWrapping.Wrap },
                Content = new ScrollViewer { Content = new TextBlock { Text = plan.confirm?.body ?? "", TextWrapping = TextWrapping.Wrap } },
                PrimaryButtonText = "Copy, then delete",
                SecondaryButtonText = "Copy only",
                CloseButtonText = "Cancel",
                DefaultButton = ContentDialogButton.Secondary,
            };
            try
            {
                var answer = await ask.ShowAsync();
                if (answer == ContentDialogResult.None) return;
                delete = answer == ContentDialogResult.Primary;
            }
            catch (COMException) { return; } // another dialog is already open
        }
        OffloadButton.IsEnabled = false;
        try
        {
            await engine.Send("start", new()
            {
                ["source"] = source, ["device"] = device, ["folder"] = folder, ["assign"] = new Dictionary<string, string>(assign),
                ["delete"] = delete, ["token"] = plan.token,
            });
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

    private async void Learn(object sender, RoutedEventArgs e)
    {
        // Say what Learn does before a bare folder picker appears.
        var intro = new ContentDialog
        {
            XamlRoot = Root.XamlRoot,
            Title = "Learn from your footage",
            Content = new TextBlock
            {
                Text = "Choose a folder of footage you have already sorted, such as your whole external drive. Payload looks at the file names to learn which device each kind came from, then shows you what it found.\n\nIt only looks. Nothing is copied, moved or deleted.",
                TextWrapping = TextWrapping.Wrap,
            },
            PrimaryButtonText = "Choose folder…",
            CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary,
        };
        try { if (await intro.ShowAsync() != ContentDialogResult.Primary) return; }
        catch (COMException) { return; } // another dialog is already open
        // Automated tests cannot work the system folder picker.
        var chosen = Environment.GetEnvironmentVariable("PAYLOAD_UITEST_LEARN") ?? await ChooseFolder();
        if (chosen is null) return;
        Say("Looking through the folder…", true);
        LearnScan scan;
        try { scan = await engine.Send<LearnScan>("learn_scan", new() { ["folder"] = chosen }); }
        catch (EngineException problem) { Say(problem.Message, false); return; }
        Say("", true);

        // One row for each kind of file name, with the device it seems to belong to.
        var panel = new StackPanel { Spacing = 8, MinWidth = 440 };
        panel.Children.Add(new TextBlock { Text = scan.text, TextWrapping = TextWrapping.Wrap, Opacity = 0.7 });
        var boxes = new List<(TextBox box, LearnRow row)>();
        foreach (var row in scan.rows)
        {
            var box = new TextBox { Text = row.device, Width = 140, PlaceholderText = "Ignore" };
            AutomationProperties.SetAutomationId(box, "Learn" + boxes.Count);
            var menu = new MenuFlyout();
            foreach (var name in scan.names.Prepend(""))
            {
                var item = new MenuFlyoutItem { Text = name == "" ? "Ignore" : name };
                item.Click += (_, _) => box.Text = name;
                menu.Items.Add(item);
            }
            var pick = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 4, VerticalAlignment = VerticalAlignment.Center };
            pick.Children.Add(box);
            pick.Children.Add(new DropDownButton { Flyout = menu });
            var texts = new StackPanel { Spacing = 2 };
            texts.Children.Add(new TextBlock { Text = row.label, FontWeight = Microsoft.UI.Text.FontWeights.SemiBold, TextTrimming = TextTrimming.CharacterEllipsis });
            texts.Children.Add(new TextBlock { Text = $"{FilesText(row.count)} · {row.types} · in {row.folders}", FontSize = 12, Opacity = 0.7, TextWrapping = TextWrapping.Wrap });
            if (row.also != "")
                texts.Children.Add(new TextBlock { Text = $"Also used by {row.also}, so Payload will ask when both are possible.", FontSize = 12, TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Colors.Goldenrod) });
            var grid = new Grid { ColumnSpacing = 8 };
            grid.ColumnDefinitions.Add(new ColumnDefinition());
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            Grid.SetColumn(pick, 1);
            grid.Children.Add(texts);
            grid.Children.Add(pick);
            panel.Children.Add(grid);
            boxes.Add((box, row));
        }
        var error = new TextBlock { TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Colors.IndianRed) };

        var layout = new Grid { RowSpacing = 8 };
        layout.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        layout.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        Grid.SetRow(error, 1);
        layout.Children.Add(new ScrollViewer { Content = panel, Padding = new Thickness(0, 0, 12, 0) });
        layout.Children.Add(error);
        var dialog = new ContentDialog
        {
            XamlRoot = Root.XamlRoot,
            Title = "What recorded these?",
            Content = layout,
            PrimaryButtonText = "Remember these",
            IsPrimaryButtonEnabled = scan.rows.Count > 0,
            CloseButtonText = "Cancel",
            DefaultButton = ContentDialogButton.Primary,
        };
        dialog.PrimaryButtonClick += async (sender, args) =>
        {
            var deferral = args.GetDeferral();
            var answers = boxes.Select(b => new Dictionary<string, object>
            {
                ["keys"] = b.row.keys,
                ["device"] = b.box.Text,
                ["suggested"] = b.row.device,
            }).ToList();
            try
            {
                var reply = await engine.Send<Learned>("learn_apply", new() { ["folder"] = chosen, ["rows"] = answers });
                config = (await engine.Send<EngineState>("state")).config;
                assign.Clear();
                finished = false;
                ShowPanels();
                FillBoxes();
                DrawDevices();
                Say(reply.message, true);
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

        void Add(Device d, bool open, bool known = false)
        {
            var name = new TextBox { Header = "Device name", Text = d.name };
            var next = new NumberBox { Header = "Next folder number (at least)", Value = d.next, Minimum = 1 };
            var pattern = new TextBox { Header = "Folder pattern", Text = d.pattern, PlaceholderText = "Follow the drive" };
            var skip = new TextBox { Header = "File types to leave on the card", Text = d.skip, PlaceholderText = "e.g. LRF THM" };
            var recognise = new TextBox { Header = "Always recognise files named", Text = d.recognise, PlaceholderText = "e.g. DJI_* *.CR3" };
            var keep = new ToggleSwitch { Header = "Keep the card's folder layout", IsOn = d.keep_folders };
            var remove = new Button { Content = "Remove device" };
            var fields = new StackPanel { Spacing = 8 };
            foreach (var field in new FrameworkElement[] { name, next, recognise, pattern, skip, keep, remove })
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
                double.IsNaN(next.Value) ? 1 : (int)next.Value, pattern.Text, skip.Text, keep.IsOn, recognise.Text, known ? d.name : null);
            remove.Click += (_, _) => { rows.Children.Remove(row); entries.Remove(read); };
            entries.Add(read);
            rows.Children.Add(row);
        }

        foreach (var d in config.devices) Add(d, false, known: true);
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
        var once = new TextBox { PlaceholderText = "Automatic", Text = folder };

        var panel = new StackPanel { Spacing = 8, MinWidth = 420 };
        panel.Children.Add(Heading("Devices and folder names"));
        panel.Children.Add(Note("Open a device to change its folder names or the files it is recognised by. Folder names follow how the drive is already organised. For your own style, type a pattern such as {device} {n}. You can use {n:03} {date} {year} {month} {day}, and / for folders inside folders."));
        panel.Children.Add(new TextBlock { Text = found, TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true });
        panel.Children.Add(rows);
        var buttons = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 8 };
        buttons.Children.Add(more);
        buttons.Children.Add(common);
        panel.Children.Add(buttons);
        panel.Children.Add(Heading("Next copy only"));
        panel.Children.Add(Note("Name the folder yourself, just this once. Leave blank for automatic."));
        panel.Children.Add(once);
        panel.Children.Add(Heading("Locations"));
        panel.Children.Add(Note("Cards and drives are found automatically. Pick a folder here to use somewhere else."));
        panel.Children.Add(Place("Copy from (SD card)", card, p => card = p));
        panel.Children.Add(Place("Copy to (external drive)", drive, p => drive = p));
        panel.Children.Add(Heading("Updates"));
        panel.Children.Add(Note("Payload only goes online to look for a new version, and never while copying. Nothing about you or your files is sent."));
        panel.Children.Add(checkUpdates);
        var checkRow = new StackPanel { Orientation = Orientation.Horizontal, Spacing = 12 };
        checkRow.Children.Add(checkNow);
        checkRow.Children.Add(checkNote);
        panel.Children.Add(checkRow);
        panel.Children.Add(Heading("Advanced"));
        panel.Children.Add(Note("For drives, type words from the drive's name, separated by spaces."));
        panel.Children.Add(marker);
        panel.Children.Add(cardNames);
        panel.Children.Add(ignoreNames);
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
                config = config with { destination = drive, marker = marker.Text, card_names = cardNames.Text, ignore_names = ignoreNames.Text, check_updates = checkUpdates.IsOn };
                await Save(devices);
                if (card != source) assign.Clear();
                source = card;
                folder = once.Text.Trim();
                finished = false;
                ShowPanels();
                FillBoxes();
                DrawDevices();
                _ = UpdatePreview();
            }
            catch (EngineException problem)
            {
                await PutBack(); // nothing was saved, so nothing on screen may change either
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
                Content = closingNote,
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
