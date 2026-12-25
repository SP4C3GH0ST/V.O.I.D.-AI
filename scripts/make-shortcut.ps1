<#
.SYNOPSIS
  Put the V.O.I.D. icon on this user's desktop and Start menu. Safe to run again.
.DESCRIPTION
  Shortcuts launch launch.ps1 (API + desktop). AppUserModelID matches the running VOID.exe
  so pinning the taskbar button relaunches V.O.I.D., not a bare Electron shell.
#>
[CmdletBinding()]
param()
. "$PSScriptRoot\lib.ps1"

$voidExe = Get-VoidDesktopExe
$aumid = 'VOID.Desktop'
$icon = Join-Path $script:Root 'apps\desktop\assets\void.ico'
$launch = Join-Path $PSScriptRoot 'launch.ps1'
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$args = "-NoProfile -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File `"$launch`""

# IShellLink + IPropertyStore so the pinned button shares AUMID with VOID.exe.
$setter = @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

public static class VoidShortcut {
  [ComImport, Guid("00021401-0000-0000-C000-000000000046")]
  class ShellLinkCoClass { }

  [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
  interface IShellLinkW {
    void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszFile, int cch, IntPtr pfd, uint fFlags);
    void GetIDList(out IntPtr ppidl);
    void SetIDList(IntPtr pidl);
    void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszName, int cch);
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string pszName);
    void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszDir, int cch);
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string pszDir);
    void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszArgs, int cch);
    void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string pszArgs);
    void GetHotkey(out short pwHotkey);
    void SetHotkey(short wHotkey);
    void GetShowCmd(out int piShowCmd);
    void SetShowCmd(int iShowCmd);
    void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszIconPath, int cch, out int piIcon);
    void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string pszIconPath, int iIcon);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string pszPathRel, uint dwReserved);
    void Resolve(IntPtr hwnd, uint fFlags);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string pszFile);
  }

  [ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")]
  interface IPropertyStore {
    void GetCount(out uint cProps);
    void GetAt(uint iProp, out PropertyKey pkey);
    void GetValue(ref PropertyKey key, out PropVariant pv);
    void SetValue(ref PropertyKey key, ref PropVariant pv);
    void Commit();
  }

  [StructLayout(LayoutKind.Sequential, Pack = 4)]
  struct PropertyKey {
    public Guid fmtid;
    public uint pid;
  }

  [StructLayout(LayoutKind.Sequential)]
  struct PropVariant {
    public ushort vt;
    public ushort wReserved1;
    public ushort wReserved2;
    public ushort wReserved3;
    public IntPtr pointerValue;
  }

  public static void Write(string path, string target, string arguments, string workDir, string iconPath, string appUserModelId, string description) {
    var link = (IShellLinkW)new ShellLinkCoClass();
    link.SetPath(target);
    link.SetArguments(arguments);
    link.SetWorkingDirectory(workDir);
    link.SetIconLocation(iconPath, 0);
    link.SetDescription(description);
    var store = (IPropertyStore)link;
    var key = new PropertyKey {
      fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"),
      pid = 5
    };
    var pv = new PropVariant {
      vt = 31,
      pointerValue = Marshal.StringToCoTaskMemUni(appUserModelId)
    };
    try {
      store.SetValue(ref key, ref pv);
      store.Commit();
    } finally {
      Marshal.FreeCoTaskMem(pv.pointerValue);
    }
    ((IPersistFile)link).Save(path, true);
  }
}
'@

if (-not ('VoidShortcut' -as [type])) {
    Add-Type -TypeDefinition $setter -ErrorAction Stop
}

foreach ($folder in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    $path = Join-Path $folder 'V.O.I.D.lnk'
    [VoidShortcut]::Write($path, $ps, $args, $script:Root, $icon, $aumid, 'Start V.O.I.D.')
    Write-Ok $path
}

Write-Ok "host exe: $voidExe (AppUserModelID $aumid)"
Write-Ok "Unpin any old Electron pin, then pin V.O.I.D. from the desktop shortcut or the running taskbar button."
