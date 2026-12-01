# 在 Windows 计划任务里注册 3 个定时任务（以当前用户身份，电脑开机且登录时运行）。
# 用法（PowerShell）：  powershell -ExecutionPolicy Bypass -File .\install_tasks.ps1
# 卸载：               Get-ScheduledTask -TaskName "FinDash-*" | Unregister-ScheduledTask -Confirm:$false
#
# 推送前先把密钥存进“用户环境变量”（只需一次，计划任务会读到）：
#   [Environment]::SetEnvironmentVariable("TELEGRAM_BOT_TOKEN", "<你的 bot token>", "User")
#   [Environment]::SetEnvironmentVariable("TELEGRAM_CHAT_ID",   "<你的 chat id>",   "User")
#   [Environment]::SetEnvironmentVariable("SEC_USER_AGENT",     "<名字> <邮箱>",     "User")

$Py   = "C:\Users\yuanl\python-3.15.0rc2-embed-amd64\python.exe"
$Dir  = $PSScriptRoot
$Run  = Join-Path $Dir "run.py"
$Log  = Join-Path $Dir "data\task.log"

function New-FinTask($Name, $CmdArgs, $Triggers) {
    $action = New-ScheduledTaskAction -Execute "cmd.exe" `
        -Argument "/c `"`"$Py`" `"$Run`" $CmdArgs >> `"$Log`" 2>&1`"" -WorkingDirectory $Dir
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 20)
    Register-ScheduledTask -TaskName $Name -Action $action -Trigger $Triggers -Settings $settings -Force | Out-Null
    Write-Host "已注册 $Name"
}

# 1) 快讯：每 10 分钟抓一轮，新 P0 即时推送
$t1 = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 10)
New-FinTask "FinDash-News" "news --telegram" $t1

# 时间按市场所在时区设定，自动换算成本机时区（你的电脑不在北京时区也没问题）
$Days = "Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"
function New-MarketTrigger($TzId, $HHmm, [string[]]$MarketDays) {
    $tz  = [TimeZoneInfo]::FindSystemTimeZoneById($TzId)
    $ref = [datetime]::ParseExact("2026-12-07 $HHmm", "yyyy-MM-dd HH:mm", $null)   # 2026-12-07 是周一
    $loc = [TimeZoneInfo]::ConvertTime($ref, $tz, [TimeZoneInfo]::Local)
    $shift = ($loc.Date - $ref.Date).Days
    $localDays = $MarketDays | ForEach-Object { $Days[(([array]::IndexOf($Days, $_) + $shift) % 7 + 7) % 7] }
    Write-Host ("  {0} {1} -> 本机 {2:HH:mm} {3}" -f $TzId, $HHmm, $loc, ($localDays -join ","))
    New-ScheduledTaskTrigger -Weekly -DaysOfWeek $localDays -At $loc.ToString("HH:mm")
}
$Weekdays = "Monday","Tuesday","Wednesday","Thursday","Friday"

# 2) A 股收盘日报：北京时间工作日 15:45
New-FinTask "FinDash-CN-Close" "daily --telegram" (New-MarketTrigger "China Standard Time" "15:45" $Weekdays)

# 3) 美股收盘后刷新看板：纽约时间工作日 16:30
New-FinTask "FinDash-US-Close" "dashboard --telegram" (New-MarketTrigger "Eastern Standard Time" "16:30" $Weekdays)
