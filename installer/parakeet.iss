// Parakeet v3, the speech model, goes into the models folder Abdoh and Codoh share
// (%LOCALAPPDATA%\AbdohSuite\models): one copy for both apps. The installers don't carry it. Setup
// downloads it once, only when it isn't there yet (the other app, or an earlier install, may have
// put it there), and checks every file's checksum. If the download fails, the app still installs
// and downloads it from Settings. Included by both installers' [Code] sections;
// tests/test_packaging_split.py keeps it in step with abdoh_core/audio/models.py.

const
  ParakeetUrl = 'https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/12905fe4f1766394867ef901b8ef4673a1f4fe2b/';

var
  ParakeetPage: TDownloadWizardPage;

function ParakeetFolder: String;
begin
  Result := ExpandConstant('{localappdata}\AbdohSuite\models\parakeet-tdt-0.6b-v3');
end;

function HaveParakeetFile(Name: String; Size: Int64): Boolean;
var
  Found: Int64;
begin
  Result := FileSize64(ParakeetFolder + '\' + Name, Found) and (Found = Size);
end;

function ParakeetComplete: Boolean;
begin
  Result :=
    HaveParakeetFile('config.json', 221) and
    HaveParakeetFile('vocab.txt', 93939) and
    HaveParakeetFile('nemo128.onnx', 138778) and
    HaveParakeetFile('decoder_joint-model.int8.onnx', 30045854) and
    HaveParakeetFile('encoder-model.int8.onnx', 636386400);
end;

procedure AddParakeetFile(Name: String; Size: Int64; Sha256: String);
begin
  if not HaveParakeetFile(Name, Size) then
    ParakeetPage.Add(ParakeetUrl + Name, Name, Sha256);
end;

// Moves a downloaded file from setup's temporary folder into the shared models folder.
function KeepParakeetFile(Name: String): Boolean;
var
  Source: String;
begin
  Source := ExpandConstant('{tmp}\' + Name);
  Result := True;
  if FileExists(Source) then
  begin
    Result := FileCopy(Source, ParakeetFolder + '\' + Name, False);
    if Result then
      DeleteFile(Source);
  end;
end;

function ParakeetProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  Result := True;
end;

procedure InitializeWizard;
begin
  ParakeetPage := CreateDownloadPage('Downloading the speech model',
    'Parakeet v3, 670 MB, once for Abdoh and Codoh. It is only downloaded when it is not on this computer yet.',
    @ParakeetProgress);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Saved: Boolean;
begin
  Result := True;
  if (CurPageID <> wpReady) or ParakeetComplete then
    Exit;
  ParakeetPage.Clear;
  AddParakeetFile('config.json', 221, 'eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c');
  AddParakeetFile('vocab.txt', 93939, 'd58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d');
  AddParakeetFile('nemo128.onnx', 138778, '52a876971ab68a567d3654ae5790234601146ca2808381204e00fdc5b99a3c07');
  AddParakeetFile('decoder_joint-model.int8.onnx', 30045854, 'f47653b884df8e3ff8fb8153140398c2e3cbc76ef90d1265e2051041e6822c2c');
  AddParakeetFile('encoder-model.int8.onnx', 636386400, 'e8d4ad9e39f32d3fa75d7b688bd125fb9e4e471f84ef633254d8407982c80642');
  ParakeetPage.Show;
  try
    try
      ParakeetPage.Download;
      ForceDirectories(ParakeetFolder);
      Saved := KeepParakeetFile('config.json');
      Saved := KeepParakeetFile('vocab.txt') and Saved;
      Saved := KeepParakeetFile('nemo128.onnx') and Saved;
      Saved := KeepParakeetFile('decoder_joint-model.int8.onnx') and Saved;
      Saved := KeepParakeetFile('encoder-model.int8.onnx') and Saved;
      if not Saved then
        MsgBox('The speech model could not be saved. The app will install anyway: download it in its Settings.', mbInformation, MB_OK);
    except
      MsgBox('The speech model could not be downloaded (' + GetExceptionMessage + '). The app will install anyway: download it in its Settings.', mbInformation, MB_OK);
    end;
  finally
    ParakeetPage.Hide;
  end;
end;
