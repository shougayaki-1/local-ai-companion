param([ValidateSet('make','asr')] [string]$Stage)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$culture = [Globalization.CultureInfo]::GetCultureInfo('ja-JP')
$stream = [IO.MemoryStream]::new()
try {
    if ($Stage -eq 'make') {
        $engine = [System.Speech.Synthesis.SpeechSynthesizer]::new()
        $voice = $engine.GetInstalledVoices($culture) | Where-Object Enabled | Select-Object -First 1
        if (!$voice) { throw 'Japanese voice unavailable' }
        $engine.SelectVoice($voice.VoiceInfo.Name)
        $engine.SetOutputToWaveStream($stream)
        $engine.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::ReadLine())))
        $engine.SetOutputToNull()
        [Console]::WriteLine([Convert]::ToBase64String($stream.ToArray()))
    } else {
        $bytes = [Convert]::FromBase64String([Console]::ReadLine())
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Position = 0
        $engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($culture)
        $engine.SetInputToWaveStream($stream)
        $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
        $result = $engine.Recognize()
        if (!$result) { throw 'No speech recognized' }
        [Console]::WriteLine([Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($result.Text)))
    }
} finally {
    if ($engine) { $engine.Dispose() }
    $stream.Dispose()
}
