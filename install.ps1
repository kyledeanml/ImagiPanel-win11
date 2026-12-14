<#
.SYNOPSIS
    Installs or uninstalls ImagiPanel on Windows 11 (per-user, no administrator rights required).

.DESCRIPTION
    Sets up the local Python virtual environment, installs dependencies, generates the
    multi-resolution imagipanel.ico icon, creates a Windows 11 Start Menu shortcut (and
    optional Desktop shortcut), adds the `imagipanel` CLI shim to the user PATH, and
    registers ImagiPanel in Windows 11 "Open With" and "Settings -> Default apps".
#>
param(
    [switch]$CreateDesktopShortcut,
    [bool]$RegisterFileAssociations = $true,
    [switch]$SkipVenv,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BinDir    = Join-Path $env:LOCALAPPDATA "ImagiPanel\bin"
$CmdShim   = Join-Path $BinDir "imagipanel.cmd"
$StartMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\ImagiPanel.lnk"
$DesktopDir = [Environment]::GetFolderPath("Desktop")
if (-not $DesktopDir -and $env:USERPROFILE) {
    $DesktopDir = Join-Path $env:USERPROFILE "Desktop"
}
$DesktopLk = if ($DesktopDir) { Join-Path $DesktopDir "ImagiPanel.lnk" } else { "" }
$IcoPath   = Join-Path $ScriptDir "imagipanel.ico"
$SvgPath   = Join-Path $ScriptDir "imagipanel.svg"
$EntryPyw  = Join-Path $ScriptDir "imagipanel.pyw"

$MediaExtensions = @(
    ".svg", ".svgz",
    ".png", ".jpg", ".jpeg", ".jpe", ".jfif",
    ".gif", ".webp", ".bmp", ".tif", ".tiff",
    ".ico", ".cur", ".pbm", ".pgm", ".ppm", ".pnm",
    ".xpm", ".xbm", ".avif", ".heic", ".heif",
    ".tga", ".icns",
    ".mp4", ".m4v", ".mkv", ".webm", ".avi", ".mov", ".qt",
    ".flv", ".wmv", ".asf", ".mpg", ".mpeg", ".mpe",
    ".ogv", ".ogg", ".ts", ".m2ts", ".mts", ".3gp", ".3g2", ".vob"
)

function Notify-ShellAssociationsChanged {
    try {
        Add-Type -Namespace Win32Shell -Name Notify -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("shell32.dll", CharSet = System.Runtime.InteropServices.CharSet.Auto, SetLastError = true)]
public static extern void SHChangeNotify(uint wEventId, uint uFlags, System.IntPtr dwItem1, System.IntPtr dwItem2);
"@ -ErrorAction SilentlyContinue
        [Win32Shell.Notify]::SHChangeNotify(0x08000000, 0x0000, [System.IntPtr]::Zero, [System.IntPtr]::Zero)
    } catch {
        # Best effort only
    }
}

function Remove-UserPathEntry([string]$EntryToRemove) {
    $current = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $current) { return }
    $parts = $current.Split(";") | Where-Object { $_ -and ($_.TrimEnd("\") -ine $EntryToRemove.TrimEnd("\")) }
    [Environment]::SetEnvironmentVariable("Path", ($parts -join ";"), "User")
}

function Add-UserPathEntry([string]$EntryToAdd) {
    $current = [Environment]::GetEnvironmentVariable("Path", "User")
    $parts = @()
    if ($current) {
        $parts = $current.Split(";") | Where-Object { $_ }
    }
    $exists = $parts | Where-Object { $_.TrimEnd("\") -ieq $EntryToAdd.TrimEnd("\") }
    if (-not $exists) {
        $newPath = ($parts + $EntryToAdd) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
        Write-Host "[+] Added $EntryToAdd to user PATH"
    }
}

if ($Uninstall) {
    Write-Host "=========================================================="
    Write-Host " Uninstalling ImagiPanel from Windows 11"
    Write-Host "=========================================================="

    foreach ($p in @($StartMenu, $DesktopLk, $CmdShim)) {
        if ($p -and (Test-Path $p)) {
            Remove-Item -Force $p
            Write-Host "[-] Removed $p"
        }
    }
    Remove-UserPathEntry $BinDir

    $regKeys = @(
        "HKCU:\Software\Classes\ImagiPanel.Media",
        "HKCU:\Software\Classes\Applications\ImagiPanel",
        "HKCU:\Software\ImagiPanel"
    )
    foreach ($rk in $regKeys) {
        if (Test-Path $rk) {
            Remove-Item -Path $rk -Recurse -Force
            Write-Host "[-] Removed registry key $rk"
        }
    }
    if (Test-Path "HKCU:\Software\RegisteredApplications") {
        Remove-ItemProperty -Path "HKCU:\Software\RegisteredApplications" -Name "ImagiPanel" -ErrorAction SilentlyContinue
    }
    foreach ($ext in $MediaExtensions) {
        $owp = "HKCU:\Software\Classes\$ext\OpenWithProgids"
        if (Test-Path $owp) {
            Remove-ItemProperty -Path $owp -Name "ImagiPanel.Media" -ErrorAction SilentlyContinue
        }
    }

    Notify-ShellAssociationsChanged
    Write-Host "[+] ImagiPanel uninstalled cleanly."
    exit 0
}

Write-Host "=========================================================="
Write-Host " Installing ImagiPanel for Windows 11"
Write-Host " (Retina Image, Vector, & Video Viewer)"
Write-Host "=========================================================="

# 1. Create virtual environment & install dependencies
$VenvDir     = Join-Path $ScriptDir ".venv"
$VenvPython  = Join-Path $VenvDir "Scripts\python.exe"
$VenvPythonW = Join-Path $VenvDir "Scripts\pythonw.exe"
$VenvPip     = Join-Path $VenvDir "Scripts\pip.exe"
$ReqFile     = Join-Path $ScriptDir "requirements.txt"

if (-not $SkipVenv) {
    if (-not (Test-Path $VenvPython)) {
        Write-Host "[*] Creating Python virtual environment at $VenvDir..."
        & python.exe -m venv $VenvDir
    }
    Write-Host "[*] Installing Python dependencies..."
    if (Test-Path $ReqFile) {
        & $VenvPip install -r $ReqFile
    } else {
        & $VenvPip install PySide6 Pillow pillow-heif
    }
}

if (-not (Test-Path $VenvPythonW)) {
    throw "Expected virtual environment pythonw.exe at $VenvPythonW"
}

# 2. Generate crisp multi-resolution Windows .ico from imagipanel.svg
Write-Host "[*] Generating Windows 11 multi-resolution icon ($IcoPath)..."
& $VenvPython -B -c "from win11_integration import generate_ico_from_svg; generate_ico_from_svg(r'$SvgPath', r'$IcoPath')"
Write-Host "[+] Generated icon: $IcoPath"

# 3. Create CLI command shim & add to user PATH
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$ShimContent = "@echo off`r`nset PYTHONDONTWRITEBYTECODE=1`r`nstart `"`" `"$VenvPythonW`" -B `"$EntryPyw`" %*`r`n"
Set-Content -Path $CmdShim -Value $ShimContent -Encoding ASCII
Add-UserPathEntry $BinDir
Write-Host "[+] Installed CLI launcher: $CmdShim"

function Set-ShortcutAppUserModelId([string]$LnkPath, [string]$AppId) {
    if (-not (Test-Path $LnkPath)) { return }
    try {
        if (-not ("Win32Shell.ShortcutAppId" -as [type])) {
            Add-Type -Namespace Win32Shell -Name ShortcutAppId -MemberDefinition @"
[System.Runtime.InteropServices.ComImport]
[System.Runtime.InteropServices.Guid("00021401-0000-0000-C000-000000000046")]
public class ShellLink {}

[System.Runtime.InteropServices.ComImport]
[System.Runtime.InteropServices.InterfaceType(System.Runtime.InteropServices.ComInterfaceType.InterfaceIsIUnknown)]
[System.Runtime.InteropServices.Guid("000214F9-0000-0000-C000-000000000046")]
public interface IShellLinkW {
    void GetPath([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder pszFile, int cchMaxPath, System.IntPtr pfd, int fFlags);
    void GetIDList(out System.IntPtr ppidl);
    void SetIDList(System.IntPtr pidl);
    void GetDescription([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder pszName, int cchMaxName);
    void SetDescription([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszName);
    void GetWorkingDirectory([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder pszDir, int cchMaxPath);
    void SetWorkingDirectory([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszDir);
    void GetArguments([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder pszArgs, int cchMaxPath);
    void SetArguments([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszArgs);
    void GetHotkey(out short pwHotkey);
    void SetHotkey(short wHotkey);
    void GetShowCmd(out int piShowCmd);
    void SetShowCmd(int iShowCmd);
    void GetIconLocation([System.Runtime.InteropServices.Out, System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] System.Text.StringBuilder pszIconPath, int cchIconPath, out int piIcon);
    void SetIconLocation([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszIconPath, int iIcon);
    void SetRelativePath([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszPathRel, int dwReserved);
    void Resolve(System.IntPtr hwnd, int fFlags);
    void SetPath([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszFile);
}

[System.Runtime.InteropServices.ComImport]
[System.Runtime.InteropServices.InterfaceType(System.Runtime.InteropServices.ComInterfaceType.InterfaceIsIUnknown)]
[System.Runtime.InteropServices.Guid("0000010b-0000-0000-C000-000000000046")]
public interface IPersistFile {
    void GetClassID(out System.Guid pClassID);
    void IsDirty();
    void Load([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszFileName, uint dwMode);
    void Save([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszFileName, [System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.Bool)] bool fRemember);
    void SaveCompleted([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] string pszFileName);
    void GetCurFile([System.Runtime.InteropServices.MarshalAs(System.Runtime.InteropServices.UnmanagedType.LPWStr)] out string ppszFileName);
}

[System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Sequential, Pack = 4)]
public struct PROPERTYKEY {
    public System.Guid fmtid;
    public uint pid;
}

[System.Runtime.InteropServices.StructLayout(System.Runtime.InteropServices.LayoutKind.Explicit)]
public struct PROPVARIANT {
    [System.Runtime.InteropServices.FieldOffset(0)] public ushort vt;
    [System.Runtime.InteropServices.FieldOffset(8)] public System.IntPtr pwszVal;
}

[System.Runtime.InteropServices.ComImport]
[System.Runtime.InteropServices.InterfaceType(System.Runtime.InteropServices.ComInterfaceType.InterfaceIsIUnknown)]
[System.Runtime.InteropServices.Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
public interface IPropertyStore {
    void GetCount(out uint cProps);
    void GetAt(uint iProp, out PROPERTYKEY pkey);
    void GetValue(ref PROPERTYKEY key, out PROPVARIANT pv);
    void SetValue(ref PROPERTYKEY key, ref PROPVARIANT pv);
    void Commit();
}

public static void SetAppId(string lnkPath, string appId) {
    var link = (IShellLinkW)new ShellLink();
    ((IPersistFile)link).Load(lnkPath, 2); // STGM_READWRITE
    var store = (IPropertyStore)link;
    var key = new PROPERTYKEY { fmtid = new System.Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), pid = 5 };
    var pv = new PROPVARIANT { vt = 31, pwszVal = System.Runtime.InteropServices.Marshal.StringToCoTaskMemUni(appId) }; // VT_LPWSTR
    try {
        store.SetValue(ref key, ref pv);
        store.Commit();
        ((IPersistFile)link).Save(lnkPath, true);
    } finally {
        System.Runtime.InteropServices.Marshal.FreeCoTaskMem(pv.pwszVal);
    }
}
"@
        }
        [Win32Shell.ShortcutAppId]::SetAppId($LnkPath, $AppId)
    } catch {
        Write-Warning "Could not set AppUserModelID on $LnkPath : $_"
    }
}

# 4. Create Start Menu (and optional Desktop) shortcuts
$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($StartMenu)
$Shortcut.TargetPath = $VenvPythonW
$Shortcut.Arguments = "-B `"$EntryPyw`""
$Shortcut.WorkingDirectory = $ScriptDir
$Shortcut.IconLocation = "$IcoPath,0"
$Shortcut.Description = "ImagiPanel - Retina Image, Vector, & Video Viewer"
$Shortcut.Save()
Set-ShortcutAppUserModelId $StartMenu "KyleDean.ImagiPanel.Win11"
Write-Host "[+] Installed Start Menu shortcut: $StartMenu"

if ($CreateDesktopShortcut -and $DesktopLk) {
    $Desk = $WshShell.CreateShortcut($DesktopLk)
    $Desk.TargetPath = $VenvPythonW
    $Desk.Arguments = "-B `"$EntryPyw`""
    $Desk.WorkingDirectory = $ScriptDir
    $Desk.IconLocation = "$IcoPath,0"
    $Desk.Description = "ImagiPanel - Retina Image, Vector, & Video Viewer"
    $Desk.Save()
    Set-ShortcutAppUserModelId $DesktopLk "KyleDean.ImagiPanel.Win11"
    Write-Host "[+] Installed Desktop shortcut: $DesktopLk"
}

# 5. Register Open With & Windows 11 Default Apps Capabilities in HKCU
if ($RegisterFileAssociations) {
    $OpenCmd = "`"$VenvPythonW`" -B `"$EntryPyw`" `"%1`""

    # ProgID
    New-Item -Path "HKCU:\Software\Classes\ImagiPanel.Media\DefaultIcon" -Force | Out-Null
    Set-ItemProperty -Path "HKCU:\Software\Classes\ImagiPanel.Media" -Name "(Default)" -Value "ImagiPanel Media File"
    Set-ItemProperty -Path "HKCU:\Software\Classes\ImagiPanel.Media\DefaultIcon" -Name "(Default)" -Value "`"$IcoPath`",0"
    New-Item -Path "HKCU:\Software\Classes\ImagiPanel.Media\shell\open\command" -Force | Out-Null
    Set-ItemProperty -Path "HKCU:\Software\Classes\ImagiPanel.Media\shell\open" -Name "FriendlyAppName" -Value "ImagiPanel"
    Set-ItemProperty -Path "HKCU:\Software\Classes\ImagiPanel.Media\shell\open\command" -Name "(Default)" -Value $OpenCmd

    # Application & SupportedTypes
    New-Item -Path "HKCU:\Software\Classes\Applications\ImagiPanel\shell\open\command" -Force | Out-Null
    Set-ItemProperty -Path "HKCU:\Software\Classes\Applications\ImagiPanel" -Name "FriendlyAppName" -Value "ImagiPanel"
    Set-ItemProperty -Path "HKCU:\Software\Classes\Applications\ImagiPanel\shell\open\command" -Name "(Default)" -Value $OpenCmd
    New-Item -Path "HKCU:\Software\Classes\Applications\ImagiPanel\DefaultIcon" -Force | Out-Null
    Set-ItemProperty -Path "HKCU:\Software\Classes\Applications\ImagiPanel\DefaultIcon" -Name "(Default)" -Value "`"$IcoPath`",0"
    New-Item -Path "HKCU:\Software\Classes\Applications\ImagiPanel\SupportedTypes" -Force | Out-Null

    # RegisteredApplications Capabilities (appears in Windows 11 Settings -> Apps -> Default apps)
    New-Item -Path "HKCU:\Software\ImagiPanel\Capabilities\FileAssociations" -Force | Out-Null
    Set-ItemProperty -Path "HKCU:\Software\ImagiPanel\Capabilities" -Name "ApplicationName" -Value "ImagiPanel"
    Set-ItemProperty -Path "HKCU:\Software\ImagiPanel\Capabilities" -Name "ApplicationDescription" -Value "Retina Image, Vector, & Video Viewer with Ctrl+Wheel zooming, interactive cropping, and native video playback."
    Set-ItemProperty -Path "HKCU:\Software\ImagiPanel\Capabilities" -Name "ApplicationIcon" -Value "`"$IcoPath`",0"

    foreach ($ext in $MediaExtensions) {
        Set-ItemProperty -Path "HKCU:\Software\Classes\Applications\ImagiPanel\SupportedTypes" -Name $ext -Value ""
        Set-ItemProperty -Path "HKCU:\Software\ImagiPanel\Capabilities\FileAssociations" -Name $ext -Value "ImagiPanel.Media"
        $owp = "HKCU:\Software\Classes\$ext\OpenWithProgids"
        New-Item -Path $owp -Force | Out-Null
        Set-ItemProperty -Path $owp -Name "ImagiPanel.Media" -Value "" -Type String
    }

    New-Item -Path "HKCU:\Software\RegisteredApplications" -Force | Out-Null
    Set-ItemProperty -Path "HKCU:\Software\RegisteredApplications" -Name "ImagiPanel" -Value "Software\ImagiPanel\Capabilities"

    Notify-ShellAssociationsChanged
    Write-Host "[+] Registered ImagiPanel for Windows 11 'Open With' and 'Settings -> Apps -> Default apps'"
}

Write-Host ""
Write-Host "=========================================================="
Write-Host " ImagiPanel Installation Complete!"
Write-Host "=========================================================="
Write-Host "Launch ImagiPanel anytime from the Windows 11 Start Menu,"
Write-Host "right-click any image/video -> Open with -> ImagiPanel,"
Write-Host "or run from Windows Terminal / PowerShell:"
Write-Host "  imagipanel path\to\media.png"
Write-Host ""
Write-Host "To set ImagiPanel as default for all media types:"
Write-Host "  Windows Settings -> Apps -> Default apps -> ImagiPanel"
Write-Host "=========================================================="
