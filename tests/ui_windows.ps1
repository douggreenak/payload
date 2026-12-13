# Clicks through the running Payload window with Windows UI Automation.
param([int]$AppId, [string]$Out)
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
Add-Type @"
using System; using System.Runtime.InteropServices;
public static class Win {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
[Win]::SetProcessDPIAware() | Out-Null
$ui = [System.Windows.Automation.AutomationElement]
$all = [System.Windows.Automation.TreeScope]::Descendants

function Wait-For($what, [scriptblock]$test) {
  for ($i = 0; $i -lt 300; $i++) { $v = & $test; if ($v) { return $v }; Start-Sleep -Milliseconds 200 }
  throw "timed out waiting for $what"
}
$process = Get-Process -Id $AppId
$window = Wait-For "the window" { $process.Refresh(); if ($process.MainWindowHandle -ne 0) { $ui::FromHandle($process.MainWindowHandle) } }
function Find($property, $value) {
  $window.FindFirst($all, (New-Object System.Windows.Automation.PropertyCondition($property, $value)))
}
function ById($id) { Wait-For $id { Find $ui::AutomationIdProperty $id } }
function Text($id) { $e = Find $ui::AutomationIdProperty $id; if ($e) { $e.Current.Name } else { "" } }
function Shot($name) {
  Start-Sleep -Seconds 2
  $r = New-Object Win+RECT
  [Win]::GetWindowRect($process.MainWindowHandle, [ref]$r) | Out-Null
  $bitmap = New-Object System.Drawing.Bitmap(($r.Right - $r.Left), ($r.Bottom - $r.Top))
  $g = [System.Drawing.Graphics]::FromImage($bitmap)
  $dc = $g.GetHdc()
  [Win]::PrintWindow($process.MainWindowHandle, $dc, 2) | Out-Null
  $g.ReleaseHdc($dc); $g.Dispose()
  $bitmap.Save((Join-Path $Out $name), [System.Drawing.Imaging.ImageFormat]::Png)
}

$device = ById "Device0"
Wait-For "the card to be detected" { (Text "CardPath") -ne "Nothing chosen" } | Out-Null
$device.GetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern).Toggle()
$go = ById "OffloadButton"
Wait-For "the Offload button" { $go.Current.IsEnabled } | Out-Null
"summary: $(Text 'Summary')"
Shot "windows-ready.png"
$go.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
Wait-For "the copy to finish" { (Text "Message") -like "Done.*" } | Out-Null
"message: $(Text 'Message')"
Shot "windows-done.png"
(ById "DevicesButton").GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
$cancel = Wait-For "the dialog" { Find $ui::NameProperty "Cancel" }
Shot "windows-devices.png"
$cancel.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
Start-Sleep -Seconds 1
$ids = @($AppId) + @(Get-CimInstance Win32_Process -Filter "ParentProcessId=$AppId" | ForEach-Object ProcessId)
$sockets = @(Get-NetTCPConnection -ErrorAction SilentlyContinue | Where-Object { $ids -contains $_.OwningProcess })
"network connections: $($sockets.Count)"
$window.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close()
