# Opens a workbook read-only in a separate hidden Excel and prints one line: OK or REFUSED <message>.
# With its alerts off Excel refuses a file it would otherwise offer to repair. Called by xlsx_check.py --excel.
# Stops only the Excel process it started.
param([Parameter(Mandatory=$true)][string]$Path, [string]$PidFile)
$ErrorActionPreference='Stop'
$full=(Resolve-Path -LiteralPath $Path).ProviderPath
Add-Type -Namespace XlsxCheck -Name Win -MemberDefinition '[DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(System.IntPtr hWnd, out uint processId);'

function Invoke-WhenReady([scriptblock]$Call) {
  #Excel rejects calls while it is busy, e.g. refreshing pivot tables after the open
  for ($i=0; $i -lt 240; $i++) {
    try { return & $Call } catch {
      if ($_.Exception.Message -notmatch '0x80010001|0x8001010A') { throw }
      Start-Sleep -Milliseconds 500
    }
  }
  throw 'Excel stayed busy for two minutes'
}

$xl=New-Object -ComObject Excel.Application
$excelPid=[uint32]0
[void][XlsxCheck.Win]::GetWindowThreadProcessId([IntPtr][long]$xl.Hwnd,[ref]$excelPid)
if ($PidFile) { Set-Content -LiteralPath $PidFile -Value $excelPid -Encoding ascii }
$result='OK'
try {
  Invoke-WhenReady { $xl.Visible=$false; $xl.DisplayAlerts=$false; $xl.AskToUpdateLinks=$false; $xl.EnableEvents=$false; $xl.AutomationSecurity=3 }
  try {
    $wb=Invoke-WhenReady { $xl.Workbooks.Open($full,0,$true) }
  } catch {
    $result='REFUSED '+$_.Exception.Message
  }
  if ($wb) {
    Invoke-WhenReady { $wb.Close($false) }
    [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($wb)
  }
} finally {
  try { Invoke-WhenReady { $xl.Quit() } } catch {}
  [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($xl)
  [GC]::Collect()
  [GC]::WaitForPendingFinalizers()
  if ($excelPid -gt 0) {
    $p=Get-Process -Id $excelPid -ErrorAction SilentlyContinue
    if ($p -and -not $p.WaitForExit(15000)) { Stop-Process -Id $excelPid -Force }
  }
}
Write-Output $result
