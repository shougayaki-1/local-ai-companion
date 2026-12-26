param([int]$OwnerId, [switch]$SelfTest)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$owner = [Diagnostics.Process]::GetProcessById($OwnerId)
$icon = [Windows.Forms.NotifyIcon]::new()
$menu = [Windows.Forms.ContextMenuStrip]::new()
$timer = [Windows.Forms.Timer]::new()
$script:result = 1
try {
    $icon.Icon = [Drawing.SystemIcons]::Information
    $icon.Text = 'Local AI Companion | Stopped'
    $icon.ContextMenuStrip = $menu
    $open = $menu.Items.Add('Local AI Companion を開く')
    $quit = $menu.Items.Add('終了')
    $restore = { $script:result = 10; [Windows.Forms.Application]::ExitThread() }
    $open.add_Click($restore)
    $icon.add_DoubleClick($restore)
    $quit.add_Click({ $script:result = 11; [Windows.Forms.Application]::ExitThread() })
    $timer.Interval = 500
    $timer.add_Tick({
        if ($owner.HasExited) { [Windows.Forms.Application]::ExitThread() }
        elseif ($SelfTest) { $open.PerformClick() }
        else { [Console]::WriteLine('ALIVE'); [Console]::Out.Flush() }
    })
    $icon.Visible = $true
    $timer.Start()
    [Console]::WriteLine('READY')
    [Console]::Out.Flush()
    [Windows.Forms.Application]::Run()
} finally {
    $timer.Dispose()
    $icon.Visible = $false
    $icon.Dispose()
    $menu.Dispose()
    $owner.Dispose()
}
exit $script:result
