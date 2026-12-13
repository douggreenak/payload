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
    private List<Volume> volumes = new();
    private List<Volume> drives = new();
    private string device = "", source = "";
    private bool loading = true, filling, running, ready, closing;
    private int sequence, typing;
    private string folder = "";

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
            (int)Math.Min(640 * scale, area.Width), (int)Math.Min(960 * scale, area.Height)));
        AppWindow.Move(new Windows.Graphics.PointInt32(area.X + 40, area.Y));
        AppWindow.SetIcon(Path.Combine(AppContext.BaseDirectory, "icon.ico"));
        AppWindow.Closing += OnClosing;
        _ = Poll();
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
        if (loading)
        {
            config = state.config;
            DeleteSwitch.IsOn = config.delete_after;
            DrivePath.Text = config.destination == "" ? "Nothing chosen" : config.destination;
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
            Fill(CardBox, volumes, source, "No card detected yet");
            Fill(DriveBox, drives, config.destination, "No drive detected");
            if (replugged) _ = UpdatePreview();
        }
        ShowJob(state.job);
    }

    private void Fill(ComboBox box, List<Volume> list, string selected, string empty)
    {
        filling = true;
        box.ItemsSource = list.Select(v => v.label).ToList();
        box.PlaceholderText = list.Count > 0 ? "Choose a drive…" : empty;
        box.SelectedIndex = list.FindIndex(v => v.path == selected);
        filling = false;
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

    private void ClearFolder()
    {
        folder = "";
        FolderBox.Text = "";
    }

    // Wait for a pause in typing before reading the card again.
    private async void FolderTyped(object sender, TextChangedEventArgs e)
    {
        if (FolderBox.Text == folder) return; // cleared by the app
        folder = FolderBox.Text;
        sequence++;
        ready = false;
        OffloadButton.IsEnabled = false;
        int mine = ++typing;
        await Task.Delay(400);
        if (mine == typing) await UpdatePreview();
    }

    private void SetSource(string path)
    {
        source = path;
        CardPath.Text = path;
    }

    private void CardPicked(object sender, SelectionChangedEventArgs e)
    {
        if (filling || CardBox.SelectedIndex < 0) return;
        SetSource(volumes[CardBox.SelectedIndex].path);
        _ = UpdatePreview();
    }

    private void DrivePicked(object sender, SelectionChangedEventArgs e)
    {
        if (filling || DriveBox.SelectedIndex < 0) return;
        SetDestination(drives[DriveBox.SelectedIndex].path);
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

    private async void BrowseCard(object sender, RoutedEventArgs e)
    {
        if (await ChooseFolder() is not { } path) return;
        SetSource(path);
        Fill(CardBox, volumes, source, "No card detected yet");
        await UpdatePreview();
    }

    private async void BrowseDrive(object sender, RoutedEventArgs e)
    {
        if (await ChooseFolder() is not { } path) return;
        SetDestination(path);
        Fill(DriveBox, drives, path, "No drive detected");
    }

    private void SetDestination(string path)
    {
        config = config with { destination = path };
        DrivePath.Text = path;
        _ = SaveSettings();
    }

    private void DeleteToggled(object sender, RoutedEventArgs e)
    {
        if (loading) return;
        config = config with { delete_after = DeleteSwitch.IsOn };
        _ = SaveSettings();
    }

    private async Task Save(List<Device> devices)
    {
        await engine.Send("save", new()
        {
            ["destination"] = config.destination,
            ["delete_after"] = config.delete_after,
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
        if (device == "" || source == "" || config.destination == "")
        {
            Summary.Text = "Pick a device, a card and a folder on the external drive.";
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
        foreach (var control in new Control[] { CardBox, DriveBox, CardBrowse, DriveBrowse, DeleteSwitch, DevicesButton, FolderBox }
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

    private async void EditDevices(object sender, RoutedEventArgs e)
    {
        var rows = new StackPanel { Spacing = 8 };
        var error = new TextBlock { TextWrapping = TextWrapping.Wrap, Foreground = new SolidColorBrush(Colors.IndianRed) };

        var entries = new List<Func<Device>>();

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
        string found = "";
        try { found = (await engine.Send<Found>("found")).text; }
        catch (EngineException problem) { error.Text = problem.Message; }
        var panel = new StackPanel { Spacing = 12, MinWidth = 420 };
        panel.Children.Add(new TextBlock
        {
            Text = "Leave the pattern blank to follow how the drive is already organised. Or write your own with {device} {n} {n:03} {date} {year} {month} {day}; use / for folders inside folders.",
            TextWrapping = TextWrapping.Wrap,
        });
        panel.Children.Add(new TextBlock { Text = found, TextWrapping = TextWrapping.Wrap, IsTextSelectionEnabled = true });
        panel.Children.Add(rows);
        panel.Children.Add(more);
        panel.Children.Add(error);

        var dialog = new ContentDialog
        {
            XamlRoot = Root.XamlRoot,
            Title = "Devices and folder names",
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
                await Save(devices);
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
