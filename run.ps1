# ImagiPanel Launcher for Windows 11
param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Files
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:PYTHONDONTWRITEBYTECODE = "1"

$VenvPythonW = Join-Path $ScriptDir ".venv\Scripts\pythonw.exe"
$VenvPython  = Join-Path $ScriptDir ".venv\Scripts\python.exe"
$EntryPyw    = Join-Path $ScriptDir "imagipanel.pyw"
$EntryPy     = Join-Path $ScriptDir "imagipanel.py"

$ArgList = @("-B", $EntryPyw)
if ($Files) {
    $ArgList += $Files
}

if (Test-Path $VenvPythonW) {
    Start-Process -FilePath $VenvPythonW -ArgumentList $ArgList -WorkingDirectory $ScriptDir
    exit 0
}

if (Test-Path $VenvPython) {
    & $VenvPython -B $EntryPy @Files
    exit $LASTEXITCODE
}

$SysPythonW = Get-Command pythonw.exe -ErrorAction SilentlyContinue
if ($SysPythonW) {
    Start-Process -FilePath $SysPythonW.Source -ArgumentList $ArgList -WorkingDirectory $ScriptDir
    exit 0
}

& python.exe -B $EntryPy @Files
exit $LASTEXITCODE
