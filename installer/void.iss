; The Windows setup program of V.O.I.D. Built by scripts\package.ps1, which hands over Source, Version and OutDir.
;
; It copies the program for this user alone, without administrator rights, and then starts "Install VOID.cmd", which
; fetches what was agreed to on the pages before. Uninstalling removes the program and keeps what belongs to the owner: chats,
; settings, models and made files.

#ifndef Source
  #error Run scripts\package.ps1 instead of this file.
#endif
#ifndef Table
  #error Table is the list that "python -m void.models.table" prints.
#endif
; For tests: " -Card 8 -Memory 16" shows the pages as on such a PC.
#ifndef PretendedPc
  #define PretendedPc ""
#endif
#define Name "V.O.I.D."
#define Home "https://github.com/SP4C3GH0ST/V.O.I.D.-AI"

[Setup]
AppId={{7C0B6E1F-3E0D-4B3A-9C57-0D1F5A7E2B64}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=SP4C3GH0ST
AppPublisherURL={#Home}
AppSupportURL={#Home}/issues
AppUpdatesURL={#Home}/releases
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\VOID
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0.19045
LicenseFile={#Source}\LICENSE.md
OutputDir={#OutDir}
OutputBaseFilename=VOID-Setup-{#Version}
SetupIconFile={#Source}\apps\desktop\assets\void.ico
UninstallDisplayIcon={app}\apps\desktop\assets\void.ico
UninstallDisplayName={#Name}
; What setup.ps1 puts beside the files afterwards: Python, the window and the browser it runs in.
ExtraDiskSpaceRequired=2900000000
WizardStyle=modern dark
WizardSmallImageFile={#Source}\apps\desktop\assets\icon-taskbar.png
Compression=lzma2/max
SolidCompression=yes
SetupLogging=yes

[Messages]
WelcomeLabel2=This puts [name/ver] on your PC.%n%nV.O.I.D. runs on your own graphics card. It needs Node.js, uv, Docker Desktop and Ollama, and a language model that suits your graphics card. What is missing is fetched from its makers after the files are copied.%n%nThe next pages show the licence and whether this PC is strong enough, and let you choose the folders and the models. Nothing is changed before the last of them.
FinishedLabel=The files are in place. One step is left: fetching the programs and models you agreed to. A window opens for that and shows how far it is. It can take a while, and if the PC has to restart in between, start it again and it goes on from there.%n%nYou can do it later too: "V.O.I.D. setup and repair" in the Start menu.

[InstallDelete]
; Parts of an older version that are no longer there must not be found by the new one.
Type: filesandordirs; Name: "{app}\void"
Type: filesandordirs; Name: "{app}\services"
Type: filesandordirs; Name: "{app}\migrations"
Type: filesandordirs; Name: "{app}\apps\desktop\src"
Type: filesandordirs; Name: "{app}\apps\desktop\electron"

[Files]
Source: "{#Source}\scripts\check-pc.ps1"; Flags: dontcopy
Source: "{#Table}"; DestName: "models.tsv"; Flags: dontcopy
Source: "{#Source}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\V.O.I.D. setup and repair"; Filename: "{app}\Install VOID.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\apps\desktop\assets\void.ico"

[Run]
Filename: "{app}\Install VOID.cmd"; WorkingDir: "{app}"; Description: "Fetch what is missing and set V.O.I.D. up now"; Flags: postinstall shellexec skipifsilent nowait

[UninstallRun]
Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy RemoteSigned -File ""{app}\scripts\uninstall.ps1"""; RunOnceId: "VoidUninstall"; Flags: runhidden waituntilterminated

[UninstallDelete]
; Made on this PC by setup.ps1, all of it inside the program's own folder.
Type: filesandordirs; Name: "{app}\.before-update"
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\node_modules"
Type: filesandordirs; Name: "{app}\apps\desktop\node_modules"
Type: filesandordirs; Name: "{app}\apps\desktop\dist"
Type: filesandordirs; Name: "{app}\apps\desktop\dist-electron"
Type: filesandordirs; Name: "{app}\packages\contracts\node_modules"
Type: filesandordirs; Name: "{app}\packages\contracts\openapi.json"
Type: filesandordirs; Name: "{app}\runtime\openclaw\node_modules"
Type: filesandordirs; Name: "{app}\void"
Type: filesandordirs; Name: "{app}\services"
Type: filesandordirs; Name: "{app}\migrations"
Type: filesandordirs; Name: "{app}\scripts\__pycache__"
Type: dirifempty; Name: "{app}\scripts"
Type: dirifempty; Name: "{app}"

[Code]
const
  { The fields of the page with the folders. }
  Language = 0;
  Pictures = 1;
  Voice = 2;
  Files = 3;
  VoiceGB = 2.5;

type
  TSuggestion = record
    Key, Title, Why, Terms: String;
    Size: Double;
    Needed: Boolean;
  end;

var
  PcPage: TOutputMsgMemoWizardPage;
  FolderPage: TInputDirWizardPage;
  ModelPage: TWizardPage;
  ModelList: TNewCheckListBox;
  ModelAbout, ModelSum: TNewStaticText;
  Suggested: array of TSuggestion;
  Checked: Boolean;
  PcLevel: Integer;
  Card, Missing, OllamaFolder: String;
  CardGB, MemoryGB: Integer;

function PowerShell(const Parameters: String; var Code: Integer): Boolean;
begin
  Result := Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NoProfile -ExecutionPolicy RemoteSigned ' + Parameters, '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

{ V.O.I.D. answers on this port while it is open. }
function IsOpen(): Boolean;
var
  Code: Integer;
begin
  Result := PowerShell('-Command "exit [int][bool](Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue)"', Code)
    and (Code = 1);
end;

function GetDriveType(Root: String): Cardinal;
external 'GetDriveTypeW@kernel32.dll stdcall';

function GB(const Size: Double): String;
begin
  Result := Format('%.1f GB', [Size]);
end;

function FreeOn(const Folder: String): Double;
var
  Free, Total: Int64;
begin
  Result := -1;
  if GetSpaceOnDisk64(ExtractFileDrive(Folder) + '\', Free, Total) then
    Result := Free / 1000000000.0;
end;

{ The built-in drive with the most room. C: stays when it has plenty, since it is usually the fastest. }
function RoomiestDrive(): String;
var
  Letter: Integer;
  Drive: String;
begin
  Result := ExpandConstant('{sd}');
  if FreeOn(Result) > 60 then
    exit;
  for Letter := Ord('C') to Ord('Z') do begin
    Drive := Chr(Letter) + ':';
    if (GetDriveType(Drive + '\') = 3) and (FreeOn(Drive) > FreeOn(Result)) then
      Result := Drive;
  end;
end;

{ What is measured once: the graphics card, the memory, the programs that are missing. }
procedure CheckPc();
var
  Told: AnsiString;
  Text, Facts: String;
begin
  if Checked then
    exit;
  Checked := True;
  Text := ExpandConstant('{tmp}\pc.txt');
  Facts := ExpandConstant('{tmp}\pc.ini');
  ExtractTemporaryFile('check-pc.ps1');
  ExtractTemporaryFile('models.tsv');
  if PowerShell('-File "' + ExpandConstant('{tmp}\check-pc.ps1') + '" -Out "' + Text + '" -Facts "' + Facts + '"{#PretendedPc}', PcLevel) and LoadStringFromFile(Text, Told) then
    PcPage.RichEditViewer.Text := String(Told)
  else begin
    PcLevel := 0;
    PcPage.RichEditViewer.Text := 'The PC could not be checked. What V.O.I.D. needs: {#Home}#what-you-need';
  end;
  Card := GetIniString('pc', 'card', '', Facts);
  CardGB := GetIniInt('pc', 'card_gb', 0, 0, 0, Facts);
  MemoryGB := GetIniInt('pc', 'memory_gb', 16, 0, 0, Facts);
  Missing := GetIniString('pc', 'missing', '', Facts);
  OllamaFolder := GetIniString('pc', 'ollama', '', Facts);
end;

{ The country Windows is set to. Some licences leave countries out. }
function Country(): String;
begin
  if not RegQueryStringValue(HKCU, 'Control Panel\International\Geo', 'Name', Result) then
    Result := '';
end;

{ The table was made by the program's own advice. The row for this PC is the largest one that is not larger than it. }
procedure ReadSuggestions();
var
  Lines: TArrayOfString;
  Cell: TStringList;
  I, N, BestCard, BestMemory, RowCard, RowMemory: Integer;
begin
  SetArrayLength(Suggested, 0);
  if not LoadStringsFromFile(ExpandConstant('{tmp}\models.tsv'), Lines) then
    exit;
  Cell := TStringList.Create;
  try
    Cell.StrictDelimiter := True;
    Cell.Delimiter := #9;
    BestCard := 0;
    BestMemory := 8;
    for I := 1 to GetArrayLength(Lines) - 1 do begin
      Cell.DelimitedText := Lines[I];
      if Cell.Count < 10 then continue;
      RowCard := StrToIntDef(Cell[0], 0);
      RowMemory := StrToIntDef(Cell[1], 0);
      if (RowCard <= CardGB) and (RowCard > BestCard) then BestCard := RowCard;
      { Windows reports a little less than what is built in. }
      if (RowMemory <= MemoryGB + 1) and (RowMemory > BestMemory) then BestMemory := RowMemory;
    end;
    for I := 1 to GetArrayLength(Lines) - 1 do begin
      Cell.DelimitedText := Lines[I];
      if Cell.Count < 10 then continue;
      if (StrToIntDef(Cell[0], -1) <> BestCard) or (StrToIntDef(Cell[1], -1) <> BestMemory) then continue;
      if (Country <> '') and (Pos(Country, Cell[9]) > 0) then continue;
      N := GetArrayLength(Suggested);
      SetArrayLength(Suggested, N + 1);
      Suggested[N].Key := Cell[2] + ':' + Cell[3];
      Suggested[N].Title := Cell[4];
      { One digit behind the point, always. Read without it, because some countries write a comma there. }
      Suggested[N].Size := StrToIntDef(Copy(Cell[5], 1, Length(Cell[5]) - 2) + Copy(Cell[5], Length(Cell[5]), 1), 0) / 10.0;
      Suggested[N].Needed := Cell[6] = 'yes';
      Suggested[N].Why := Cell[7];
      Suggested[N].Terms := Cell[8];
    end;
  finally
    Cell.Free;
  end;
end;

{ Language models go where Ollama keeps them already, if it does. }
function LanguageFolder(): String;
begin
  if OllamaFolder <> '' then
    Result := OllamaFolder
  else
    Result := FolderPage.Values[Language];
end;

function FolderOf(const Key: String): String;
begin
  if Pos('language:', Key) = 1 then
    Result := LanguageFolder
  else
    Result := FolderPage.Values[Pictures];
end;

function SameDrive(const Folder, Drive: String): Boolean;
begin
  Result := CompareText(ExtractFileDrive(Folder), Drive) = 0;
end;

{ What a drive has to take, in GB: V.O.I.D. itself, the programs that are missing, and the chosen models with the ones
  for hearing and speaking. }
function NeededOn(const Drive: String): Double;
var
  I: Integer;
begin
  Result := 0;
  if SameDrive(WizardDirValue, Drive) then
    Result := Result + 3;
  if SameDrive(ExpandConstant('{sd}\'), Drive) then begin
    if Pos('Docker', Missing) > 0 then Result := Result + 8;
    if Pos('Ollama', Missing) > 0 then Result := Result + 4;
  end;
  if SameDrive(FolderPage.Values[Voice], Drive) then
    Result := Result + VoiceGB;
  for I := 0 to GetArrayLength(Suggested) - 1 do
    if ModelList.Checked[I + 1] and SameDrive(FolderOf(Suggested[I].Key), Drive) then
      Result := Result + Suggested[I].Size;
end;

{ Every drive that gets something, once, with what it has to take. }
function DriveList(): TArrayOfString;
var
  Folders: array[0..4] of String;
  Drive: String;
  I, J, N: Integer;
  Known: Boolean;
begin
  Folders[0] := WizardDirValue;
  Folders[1] := LanguageFolder;
  Folders[2] := FolderPage.Values[Pictures];
  Folders[3] := FolderPage.Values[Voice];
  Folders[4] := ExpandConstant('{sd}\');
  N := 0;
  for I := 0 to 4 do begin
    Drive := ExtractFileDrive(Folders[I]);
    Known := (Drive = '') or (NeededOn(Drive) = 0);
    for J := 0 to N - 1 do
      if CompareText(Result[J], Drive) = 0 then Known := True;
    if not Known then begin
      SetArrayLength(Result, N + 1);
      Result[N] := Drive;
      N := N + 1;
    end;
  end;
end;

{ Asks when a drive is too full, and says what to do about it. }
function HasRoom(const Drive: String): Boolean;
var
  Free: Double;
begin
  Free := FreeOn(Drive);
  Result := (Free < 0) or (Free > NeededOn(Drive) + 1);
  if not Result then
    Result := SuppressibleMsgBox('Drive ' + Drive + ' has ' + GB(Free) + ' free, and this needs about ' + GB(NeededOn(Drive))
      + ' there. Go back to choose a folder on another drive, choose fewer models, or make room first.' + #13#10#13#10 + 'Go on all the same?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDYES) = IDYES;
end;

procedure ShowSum(Sender: TObject);
var
  Drives: TArrayOfString;
  Told: String;
  I: Integer;
begin
  Drives := DriveList;
  for I := 0 to GetArrayLength(Drives) - 1 do begin
    if Told <> '' then Told := Told + '    ';
    Told := Told + Drives[I] + ' needs ' + GB(NeededOn(Drives[I])) + ' of ' + GB(FreeOn(Drives[I])) + ' free';
  end;
  ModelSum.Caption := Told;
  I := ModelList.ItemIndex - 1;
  if (I >= 0) and (I < GetArrayLength(Suggested)) then
    ModelAbout.Caption := Suggested[I].Title + ', licence: ' + Suggested[I].Terms
  else
    ModelAbout.Caption := 'The ticked one is needed for talking. The others are better at one kind of work. Click on one to read its licence.';
end;

procedure FillModels();
var
  I: Integer;
  For_: String;
begin
  ReadSuggestions;
  ModelList.Items.Clear;
  if CardGB >= 4 then
    For_ := Card + ', ' + IntToStr(CardGB) + ' GB'
  else
    For_ := 'this PC without a strong graphics card';
  ModelList.AddGroup('Best for ' + For_, '', 0, nil);
  for I := 0 to GetArrayLength(Suggested) - 1 do
    ModelList.AddCheckBox(Suggested[I].Title + ' (' + Suggested[I].Why + ')', GB(Suggested[I].Size), 1,
      Suggested[I].Needed, not Suggested[I].Needed, False, True, nil);
  ModelList.ItemIndex := -1;
  ShowSum(nil);
end;

procedure InitializeWizard();
var
  Roomy: String;
begin
  PcPage := CreateOutputMsgMemoPage(wpLicense, 'Your PC', 'Is it strong enough for V.O.I.D.?',
    'This is what was found. Nothing was changed.', '');
  { As plain text it takes the colours of the window. With formatting it would be black on black. }
  PcPage.RichEditViewer.UseRichEdit := False;

  FolderPage := CreateInputDirPage(wpSelectDir, 'Folders', 'Where shall everything go?',
    'Each of them can be on a drive of its own. A fast drive (SSD) with much room is best for models.', False, 'VOID');
  FolderPage.Add('Language models (5 to 40 GB):');
  FolderPage.Add('Models for pictures and videos (11 to 50 GB, only if you choose them):');
  FolderPage.Add('Hearing and speaking (2.5 GB):');
  FolderPage.Add('What V.O.I.D. makes for you: documents, pages, pictures, videos');
  Roomy := RoomiestDrive + '\VOID models';
  FolderPage.Values[Language] := GetPreviousData('Language', Roomy + '\language');
  FolderPage.Values[Pictures] := GetPreviousData('Pictures', Roomy + '\pictures');
  FolderPage.Values[Voice] := GetPreviousData('Voice', Roomy + '\voice');
  FolderPage.Values[Files] := GetPreviousData('Files', ExpandConstant('{%USERPROFILE}\Downloads\VOID'));

  ModelPage := CreateCustomPage(FolderPage.ID, 'Models', 'Which ones shall be fetched? You can add and remove them later in Settings.');
  ModelList := TNewCheckListBox.Create(ModelPage);
  ModelList.Parent := ModelPage.Surface;
  ModelList.SetBounds(0, 0, ModelPage.SurfaceWidth, ModelPage.SurfaceHeight - ScaleY(74));
  ModelList.Anchors := [akLeft, akTop, akRight, akBottom];
  ModelList.ShowLines := False;
  ModelList.OnClickCheck := @ShowSum;
  ModelList.OnClick := @ShowSum;
  ModelAbout := TNewStaticText.Create(ModelPage);
  ModelAbout.Parent := ModelPage.Surface;
  ModelAbout.AutoSize := False;
  ModelAbout.WordWrap := True;
  ModelAbout.SetBounds(0, ModelPage.SurfaceHeight - ScaleY(68), ModelPage.SurfaceWidth, ScaleY(44));
  ModelAbout.Anchors := [akLeft, akRight, akBottom];
  ModelSum := TNewStaticText.Create(ModelPage);
  ModelSum.Parent := ModelPage.Surface;
  ModelSum.AutoSize := False;
  ModelSum.SetBounds(0, ModelPage.SurfaceHeight - ScaleY(18), ModelPage.SurfaceWidth, ScaleY(18));
  ModelSum.Anchors := [akLeft, akRight, akBottom];
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'Language', FolderPage.Values[Language]);
  SetPreviousData(PreviousDataKey, 'Pictures', FolderPage.Values[Pictures]);
  SetPreviousData(PreviousDataKey, 'Voice', FolderPage.Values[Voice]);
  SetPreviousData(PreviousDataKey, 'Files', FolderPage.Values[Files]);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = PcPage.ID then
    CheckPc;
  if CurPageID = FolderPage.ID then begin
    CheckPc;
    if OllamaFolder <> '' then begin
      FolderPage.PromptLabels[Language].Caption := 'Language models: Ollama is here already and keeps them in this folder';
      FolderPage.Values[Language] := OllamaFolder;
      FolderPage.Edits[Language].Enabled := False;
      FolderPage.Buttons[Language].Enabled := False;
    end;
  end;
  if CurPageID = ModelPage.ID then begin
    CheckPc;
    if GetArrayLength(Suggested) = 0 then
      FillModels
    else
      ShowSum(nil);
  end;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Drives: TArrayOfString;
  I: Integer;
begin
  Result := True;
  if (CurPageID = PcPage.ID) and (PcLevel = 3) then
    Result := SuppressibleMsgBox('This PC is below the minimum. V.O.I.D. would be very slow here, or make more mistakes. Go on all the same?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDYES) = IDYES;
  if CurPageID = ModelPage.ID then begin
    Drives := DriveList;
    for I := 0 to GetArrayLength(Drives) - 1 do
      if Result then
        Result := HasRoom(Drives[I]);
  end;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
var
  I: Integer;
begin
  Result := MemoDirInfo + NewLine + NewLine + 'Other folders:' + NewLine + Space + 'Language models: ' + LanguageFolder + NewLine
    + Space + 'Pictures and videos: ' + FolderPage.Values[Pictures] + NewLine + Space + 'Hearing and speaking: ' + FolderPage.Values[Voice] + NewLine
    + Space + 'What V.O.I.D. makes: ' + FolderPage.Values[Files] + NewLine + NewLine + 'Fetched afterwards, from their makers:' + NewLine;
  if Missing <> '' then
    Result := Result + Space + 'Programs: ' + Missing + NewLine;
  Result := Result + Space + 'Hearing and speaking: 2.5 GB' + NewLine;
  for I := 0 to GetArrayLength(Suggested) - 1 do
    if ModelList.Checked[I + 1] then
      Result := Result + Space + Suggested[I].Title + ': ' + GB(Suggested[I].Size) + NewLine;
  if Pos('Docker', Missing) > 0 then
    Result := Result + NewLine + 'Docker Desktop is free for private use and small companies. Larger ones need a paid plan from Docker.' + NewLine;
end;

function Quoted(const Text: String): String;
begin
  Result := Text;
  StringChangeEx(Result, '\', '\\', True);
  StringChangeEx(Result, '"', '\"', True);
  Result := '"' + Result + '"';
end;

{ The answers, for install.ps1. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Lines: TArrayOfString;
  Fetch: String;
  I: Integer;
begin
  if (CurStep <> ssPostInstall) or (ExpandConstant('{param:NoChoices|0}') = '1') then
    exit;
  CheckPc;
  if GetArrayLength(Suggested) = 0 then
    FillModels;
  for I := 0 to GetArrayLength(Suggested) - 1 do
    if ModelList.Checked[I + 1] then begin
      if Fetch <> '' then Fetch := Fetch + ', ';
      Fetch := Fetch + Quoted(Suggested[I].Key);
    end;
  SetArrayLength(Lines, 1);
  Lines[0] := '{ "language": ' + Quoted(LanguageFolder) + ', "pictures": ' + Quoted(FolderPage.Values[Pictures])
    + ', "voice": ' + Quoted(FolderPage.Values[Voice]) + ', "files": ' + Quoted(FolderPage.Values[Files])
    + ', "programs": true, "fetch": [' + Fetch + '] }';
  ForceDirectories(ExpandConstant('{param:ChoicesDir|{localappdata}\VOID}'));
  SaveStringsToUTF8FileWithoutBOM(ExpandConstant('{param:ChoicesDir|{localappdata}\VOID}\setup.json'), Lines, False);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if IsOpen() then
    Result := 'V.O.I.D. is open. Close its window first, then press Back and try again.';
end;

function InitializeUninstall(): Boolean;
begin
  Result := not IsOpen();
  if not Result then
    SuppressibleMsgBox('V.O.I.D. is open. Close its window first, then uninstall it.', mbError, MB_OK, IDOK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    SuppressibleMsgBox('V.O.I.D. is removed. What is yours was kept:' + #13#10#13#10
      + '- settings and the voice: ' + ExpandConstant('{localappdata}\VOID') + #13#10
      + '- files it made: ' + GetPreviousData('Files', 'Downloads\VOID') + #13#10
      + '- chats: in Docker, volume void_void-pgdata' + #13#10
      + '- language models: in Ollama' + #13#10
      + '- other models: ' + GetPreviousData('Pictures', '-') + ' and ' + GetPreviousData('Voice', '-') + #13#10#13#10
      + 'Delete these yourself if you do not want them any more. Docker Desktop, Ollama, Node.js and uv are still there too.',
      mbInformation, MB_OK, IDOK);
end;
