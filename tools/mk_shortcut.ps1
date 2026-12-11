$ErrorActionPreference = "Stop"
$desk = "C:\Users\贾孟儒\Desktop"
$proj = "C:\Users\贾孟儒\WorkBuddy\2026-12-11-19-47-56\sprout-valley"

$ws = New-Object -ComObject WScript.Shell

# 1. 启动游戏
$l1 = $ws.CreateShortcut("$desk\穗谷镇 · Sprout Valley.lnk")
$l1.TargetPath = "$proj\run_game.bat"
$l1.WorkingDirectory = $proj
$l1.Description = "启动穗谷镇游戏"
$l1.IconLocation = "$env:SystemRoot\System32\imageres.dll,15"
$l1.Save()

# 2. 项目文件夹
$l2 = $ws.CreateShortcut("$desk\穗谷镇 · 项目文件夹.lnk")
$l2.TargetPath = $proj
$l2.WorkingDirectory = $proj
$l2.Description = "打开穗谷镇源码目录（本地修改后运行同步脚本即可上云）"
$l2.Save()

# 3. 同步到 GitHub
$l3 = $ws.CreateShortcut("$desk\穗谷镇 · 同步到 GitHub.lnk")
$l3.TargetPath = "$proj\sync.bat"
$l3.WorkingDirectory = $proj
$l3.Description = "提交本地改动并推送到云端仓库"
$l3.Save()

Write-Output "CREATED_OK"
Get-ChildItem $desk -Filter "穗谷镇*" | ForEach-Object {
    Write-Output ("  {0}  {1} bytes" -f $_.Name, $_.Length)
}
