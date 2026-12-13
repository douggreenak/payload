using System;
using System.Runtime.InteropServices;
using System.Threading;
using Microsoft.UI.Xaml;

namespace Payload;

public partial class App : Application
{
    private Window? window;
    private Mutex? single;

    public App() => InitializeComponent();

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr FindWindow(string? className, string title);

    [DllImport("user32.dll")]
    private static extern bool SetForegroundWindow(IntPtr hwnd);

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        // One Payload at a time: a second launch brings the first one forward.
        single = new Mutex(true, "Local\\io.github.douggreenak.payload", out bool first);
        if (!first)
        {
            SetForegroundWindow(FindWindow(null, "Payload"));
            Exit();
            return;
        }
        window = new MainWindow();
        window.Activate();
    }
}
