# LightPhotoLibrary agent installer for Windows
# Double-click install-windows.cmd (it runs this file past PowerShell's script policy and keeps the window open).
# Or: right-click > "Run with PowerShell", or: powershell -ExecutionPolicy Bypass -File install-windows.ps1
#
# What it does:
#   1. copies the agent to %LOCALAPPDATA%\LightPhotoLibrary\agent
#   2. asks for the NAS address and finds darktable (setup)
#   3. installs the darktable bridge script (lpl_bridge.lua + a line in luarc)
#   4. starts the agent now and at every login (shortcut in the Startup folder, no console window)
#   5. when this PC hosts its library (no NAS): asks once to add a Windows firewall rule for its port
#      (LAN and Tailscale addresses only; docs/host-from-pc.md)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$dest = Join-Path $env:LOCALAPPDATA "LightPhotoLibrary\agent"

# Everything this window says also goes to install.log, and the window never closes by itself on an error
# (Tom, 19 Dec 2026: it sometimes opened and closed at once, with no way to read why).
$logDir = Join-Path $env:LOCALAPPDATA "LightPhotoLibrary"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$installLog = Join-Path $logDir "install.log"
try { Start-Transcript -Path $installLog -Force | Out-Null } catch { }

function Stop-WithError([string]$msg) {
    Write-Host ""
    Write-Host "Setup stopped: $msg" -ForegroundColor Red
    Write-Host "This is also written in $installLog"
    try { Stop-Transcript | Out-Null } catch { }
    Read-Host "Press Enter to close"
    exit 1
}

trap {
    $where = if ($_.InvocationInfo) { " (line $($_.InvocationInfo.ScriptLineNumber): $($_.InvocationInfo.Line.Trim()))" } else { "" }
    Stop-WithError ("$($_.Exception.Message)$where")
}

Write-Host "LightPhotoLibrary agent - Windows setup" -ForegroundColor Yellow

# files from a downloaded zip carry Windows' "from the internet" mark: Windows then refuses to run them
Get-ChildItem -Path $here -Recurse -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue

# --- the agent: standalone .exe files if present (from GitHub or build-windows-exe.ps1), otherwise Python
#     lpl-agent.exe  = with a console window, used for setup
#     lpl-agentw.exe = no window, runs in the background
$exe = Join-Path $here "dist\lpl-agent.exe"
$exew = Join-Path $here "dist\lpl-agentw.exe"
$usePython = -not ((Test-Path $exe) -and (Test-Path $exew))
$pythonw = $null
if ($usePython) {
    $py = Get-Command py -ErrorAction SilentlyContinue
    if (-not $py) { $py = Get-Command python -ErrorAction SilentlyContinue }
    if (-not $py) {
        Stop-WithError "Python 3 is needed (or build lpl-agent.exe with build-windows-exe.ps1). Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run this again."
    }
    $pyexe = & $py.Source -c "import sys; print(sys.executable)"
    $pythonw = Join-Path (Split-Path $pyexe) "pythonw.exe"
    if (-not (Test-Path $pythonw)) { $pythonw = $pyexe }
}

New-Item -ItemType Directory -Force -Path $dest | Out-Null
New-Item -ItemType Directory -Force -Path (Join-Path $dest "darktable") | Out-Null
Copy-Item (Join-Path $here "darktable\lpl_bridge.lua") (Join-Path $dest "darktable\lpl_bridge.lua") -Force
Copy-Item (Join-Path $here "darktable\module-names.json") (Join-Path $dest "darktable\module-names.json") -Force  # which presets are shared (R11)
Copy-Item (Join-Path $here "darktable\R11-excluded-names.json") (Join-Path $dest "darktable\R11-excluded-names.json") -Force  # names not shared (R11)
if ($usePython) {
    Copy-Item (Join-Path $here "lpl_agent.py") (Join-Path $dest "lpl_agent.py") -Force
}

# stop a running copy before setup (and before overwriting the .exe files). Windows keeps a stopped program's .exe
# locked for a moment: wait until it is gone, and try the copy a few times (a copy into a locked .exe stopped setup)
$old = @(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "lpl_agent.py|lpl-agentw?\.exe" -and $_.ProcessId -ne $PID })
$old | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
foreach ($p in $old) { try { Wait-Process -Id $p.ProcessId -Timeout 15 -ErrorAction SilentlyContinue } catch { } }
function Copy-WithRetry([string]$from, [string]$to) {
    for ($i = 1; $i -le 10; $i++) {
        try { Copy-Item $from $to -Force -ErrorAction Stop; return }
        catch {
            if ($i -eq 10) { throw "could not replace $to (still in use? close the LightPhotoLibrary agent and darktable, then run this again): $($_.Exception.Message)" }
            Start-Sleep -Seconds 1
        }
    }
}
if (-not $usePython) {
    Copy-WithRetry $exe (Join-Path $dest "lpl-agent.exe")
    Copy-WithRetry $exew (Join-Path $dest "lpl-agentw.exe")
}
# exiftool (reads camera metadata for the local library)
if (Test-Path (Join-Path $here "exiftool\exiftool.exe")) {
    $et = Join-Path $dest "exiftool"
    if (Test-Path $et) { Remove-Item $et -Recurse -Force }
    Copy-Item (Join-Path $here "exiftool") $et -Recurse -Force
}

# --- interactive setup (server address, darktable, bridge script)
if ($usePython) {
    & $pyexe (Join-Path $dest "lpl_agent.py") --setup
} else {
    & (Join-Path $dest "lpl-agent.exe") --setup
}
if ($LASTEXITCODE -ne 0) { Stop-WithError "the agent's setup ended with an error (exit code $LASTEXITCODE): see above, and the agent log $env:LOCALAPPDATA\LightPhotoLibrary\agent.log" }

# --- start at login, hidden
$startup = [Environment]::GetFolderPath("Startup")
$lnk = Join-Path $startup "LightPhotoLibrary agent.lnk"
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnk)
if ($usePython) {
    $sc.TargetPath = $pythonw
    $sc.Arguments = '"' + (Join-Path $dest "lpl_agent.py") + '"'
} else {
    $sc.TargetPath = Join-Path $dest "lpl-agentw.exe"
}
$sc.WorkingDirectory = $dest
if ($usePython -and (Test-Path (Join-Path $here "lpl.ico"))) {
    Copy-Item (Join-Path $here "lpl.ico") (Join-Path $dest "lpl.ico") -Force
    $sc.IconLocation = (Join-Path $dest "lpl.ico")
}
$sc.WindowStyle = 7
$sc.Description = "LightPhotoLibrary agent (hands photos to darktable)"
$sc.Save()

if ($sc.Arguments) {
    Start-Process -FilePath $sc.TargetPath -ArgumentList $sc.Arguments -WorkingDirectory $dest -WindowStyle Hidden
} else {
    Start-Process -FilePath $sc.TargetPath -WorkingDirectory $dest -WindowStyle Hidden
}
# Start menu + desktop shortcut to this PC's local library (if the exe build includes it)
if (-not $usePython) {
    $cfgFile = Join-Path $env:APPDATA "LightPhotoLibrary\agent.json"
    $port = 8090; $local = $true
    if (Test-Path $cfgFile) {
        $c = Get-Content $cfgFile -Raw | ConvertFrom-Json
        if ($c.local_port) { $port = $c.local_port }
        if ($c.PSObject.Properties.Name -contains "local_library") { $local = [bool]$c.local_library }
        if ($c.host) { $local = $true; $port = 8080; if ($c.host_port) { $port = $c.host_port } }  # the hosted library is this PC's
    }
    $urlText = "[InternetShortcut]`r`nURL=http://localhost:$port/`r`nIconFile=$(Join-Path $dest 'lpl-agent.exe')`r`nIconIndex=0`r`n"
    $places = @([Environment]::GetFolderPath("Programs"), [Environment]::GetFolderPath("Desktop"))
    foreach ($pl in $places) {
        $u = Join-Path $pl "LightPhotoLibrary (this PC).url"
        if ($local) { Set-Content -Path $u -Value $urlText -Encoding ASCII } elseif (Test-Path $u) { Remove-Item $u }
    }
}

# --- hosting: let the phone and other PCs reach the port (asked once: skipped when the rule exists)
$hostCfg = Join-Path $env:APPDATA "LightPhotoLibrary\agent.json"
if (Test-Path $hostCfg) {
    $hc = Get-Content $hostCfg -Raw | ConvertFrom-Json
    if ($hc.host) {
        $hp = 8080; if ($hc.host_port) { $hp = $hc.host_port }
        $rule = "LightPhotoLibrary host"
        & netsh advfirewall firewall show rule name="$rule" | Out-Null
        if ($LASTEXITCODE -ne 0) {
            $a = Read-Host "Allow your phone and other PCs to reach this PC's library through the Windows firewall (port $hp, home network and Tailscale only)? [Y/n]"
            if (-not $a -or $a -match '^[yY]') {
                $fwArgs = "advfirewall firewall add rule name=`"$rule`" dir=in action=allow protocol=TCP localport=$hp profile=any remoteip=LocalSubnet,100.64.0.0/10"
                try {
                    Start-Process -FilePath netsh -ArgumentList $fwArgs -Verb RunAs -Wait -WindowStyle Hidden
                    Write-Host "Firewall rule '$rule' added."
                } catch { Write-Host "Firewall rule not added (administrator permission refused). See docs/host-from-pc.md." -ForegroundColor Yellow }
            }
        }
    }
}

Write-Host ""
Write-Host "Done. The agent runs now and at every login." -ForegroundColor Green
if (-not $usePython -and $local) { Write-Host "Library on this PC: http://localhost:$port  (shortcut on the desktop)" }
Write-Host "Log file: $env:LOCALAPPDATA\LightPhotoLibrary\agent.log"
Write-Host "Restart darktable once so it loads the bridge script."
try { Stop-Transcript | Out-Null } catch { }
Read-Host "Press Enter to close"
