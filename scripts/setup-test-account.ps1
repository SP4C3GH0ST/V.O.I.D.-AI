<#
.SYNOPSIS
  Create the separate STANDARD Windows account used for VOID's safe-control testing (spec Phase 3).
.DESCRIPTION
  Must be run from an ELEVATED PowerShell (right-click -> Run as administrator). The current VOID owner
  account on the dev PC is not an administrator, so the agent cannot create this account; the owner runs
  this script once. It prompts for a password with Get-Credential (masked input, never written to disk,
  never stored in this repo) and creates a standard local user named "voidtest" with no admin rights.

  The account exists so broader desktop automation (UFO-style UI control) can be evaluated in an isolated
  sandbox session without touching the owner's real session. Until the owner creates it, UFO/desktop
  control stays disabled and VOID uses only its narrow allowlisted tools (see docs\SECURITY.md).

  To remove the account later (elevated):  Remove-LocalUser -Name voidtest
#>
[CmdletBinding()]
param([string]$UserName = 'voidtest')

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host 'This script must run ELEVATED. Right-click the file and choose "Run with PowerShell" as administrator,' -ForegroundColor Red
    Write-Host 'or open an Administrator PowerShell and run:  powershell -ExecutionPolicy RemoteSigned -File scripts\setup-test-account.ps1' -ForegroundColor Red
    exit 1
}

if (Get-LocalUser -Name $UserName -ErrorAction SilentlyContinue) {
    Write-Host "Local user '$UserName' already exists; nothing to do. Remove it first with: Remove-LocalUser -Name $UserName" -ForegroundColor Yellow
    exit 1
}

Write-Host "Creating STANDARD (non-admin) local account '$UserName'."
Write-Host 'You will be prompted for its password. Type it only into the prompt; it is not saved anywhere by this script.'
$cred = Get-Credential -UserName $UserName -Message "Password for the VOID test account '$UserName' (must meet Windows password rules)"

if ($cred.UserName -ne $UserName) {
    Write-Host "Username changed to '$($cred.UserName)'; aborting to avoid creating the wrong account." -ForegroundColor Red
    exit 1
}

New-LocalUser -Name $UserName -Password $cred.Password -FullName 'VOID test account' `
    -Description 'Isolated standard account for VOID Phase 3 safe-control testing. Not for daily use.' | Out-Null
# Standard users only: make sure the account is NOT in Administrators.
if ((Get-LocalGroupMember -Group 'Administrators' -ErrorAction SilentlyContinue | Where-Object Name -like "*\$UserName")) {
    Write-Host "WARNING: '$UserName' is in Administrators; removing it." -ForegroundColor Yellow
    Remove-LocalGroupMember -Group 'Administrators' -Member $UserName -ErrorAction SilentlyContinue
}

Write-Host ''
Write-Host "Done. Standard account '$UserName' created (the password exists only in what you typed - write it down somewhere safe yourself)." -ForegroundColor Green
Write-Host 'Next steps: sign out, sign in as voidtest, and run VOID there when testing broader desktop control.'
Write-Host 'Remove it any time (elevated):  Remove-LocalUser -Name voidtest'
