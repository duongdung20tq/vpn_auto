<#
Đổi mật khẩu mọi tài khoản local đang bật trên máy thành cùng một mật khẩu.
Bỏ qua tài khoản hệ thống (Guest, DefaultAccount, WDAGUtilityAccount) và tài khoản đang bị tắt.
Chạy được cả hai cách: chạy file, hoặc dán toàn bộ nội dung vào PowerShell (Run as administrator).

  powershell -ExecutionPolicy Bypass -File .\doi_mat_khau.ps1 -WhatIf              # chỉ liệt kê, không đổi
  powershell -ExecutionPolicy Bypass -File .\doi_mat_khau.ps1                      # đổi thật
  powershell -ExecutionPolicy Bypass -File .\doi_mat_khau.ps1 -Exclude Administrator,ketoan1
#>
param(
    [string]$Password = '123456a@',
    [string[]]$Exclude = @(),
    [switch]$WhatIf
)

& {
    if (-not $Password) { $Password = '123456a@' }

    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $admin) {
        Write-Host 'Cần mở PowerShell bằng quyền Administrator (Run as administrator).' -ForegroundColor Red
        return
    }

    $skip = @('Guest', 'DefaultAccount', 'WDAGUtilityAccount') + $Exclude
    $users = @(Get-LocalUser | Where-Object { $_.Enabled -and $skip -notcontains $_.Name })
    if ($users.Count -eq 0) {
        Write-Host 'Không có tài khoản nào cần đổi.'
        return
    }

    if ($WhatIf) {
        Write-Host 'Sẽ đổi mật khẩu các tài khoản sau (chưa đổi gì):'
        $users | ForEach-Object { Write-Host "  $($_.Name)" }
        return
    }

    $secure = ConvertTo-SecureString $Password -AsPlainText -Force
    $ok = 0
    $fail = 0
    foreach ($u in $users) {
        try {
            Set-LocalUser -Name $u.Name -Password $secure -ErrorAction Stop
            Write-Host "OK   $($u.Name)" -ForegroundColor Green
            $ok++
        } catch {
            Write-Host "LỖI  $($u.Name): $($_.Exception.Message)" -ForegroundColor Red
            $fail++
        }
    }
    Write-Host "Xong: $ok tài khoản đổi thành công, $fail lỗi."
}
