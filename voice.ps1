param([switch]$List,[string]$WavePath)
$ErrorActionPreference='Stop'
[Console]::InputEncoding=[Text.Encoding]::UTF8
[Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.SpeechSynthesis.SpeechSynthesizer,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
$null=[Windows.Media.SpeechSynthesis.SpeechSynthesisStream,Windows.Media.SpeechSynthesis,ContentType=WindowsRuntime]
if($List){
    $s=New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        $names=@($s.GetInstalledVoices() | Where-Object Enabled | ForEach-Object {$_.VoiceInfo.Name})
        $names+=@([Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | ForEach-Object {"Windows : "+$_.DisplayName+" ("+$_.Language+")"})
        ConvertTo-Json -InputObject @($names) -Compress
    } finally {$s.Dispose()}
    exit
}
$r=([Console]::In.ReadToEnd() | ConvertFrom-Json)
if(!$WavePath){throw 'WavePath required'}
if($r.voice -like 'Windows : *'){
    $s=New-Object Windows.Media.SpeechSynthesis.SpeechSynthesizer
    try {
        $v=[Windows.Media.SpeechSynthesis.SpeechSynthesizer]::AllVoices | Where-Object {("Windows : "+$_.DisplayName+" ("+$_.Language+")") -eq $r.voice} | Select-Object -First 1
        if(!$v){throw 'Voice unavailable'}
        $s.Voice=$v
        $s.Options.SpeakingRate=[Math]::Max(0.5,[Math]::Min(2.0,1.0+([double]$r.rate/10)))
        $op=$s.SynthesizeTextToStreamAsync([string]$r.text)
        $method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'} | Select-Object -First 1
        if(!$method){throw 'AsTask unavailable'}
        $task=$method.MakeGenericMethod([Windows.Media.SpeechSynthesis.SpeechSynthesisStream]).Invoke($null,@($op))
        $task.GetAwaiter().GetResult() | Out-Null
        $stream=$task.Result
        try {
            $net=[System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($stream)
            $out=[IO.File]::Create($WavePath)
            try {$net.CopyTo($out)} finally {$out.Dispose();$net.Dispose()}
        } finally {$stream.Dispose()}
    } finally {$s.Dispose()}
}else{
    $s=New-Object System.Speech.Synthesis.SpeechSynthesizer
    try {
        if($r.voice){$s.SelectVoice([string]$r.voice)}
        $s.Rate=[int]$r.rate
        $s.Volume=100
        $s.SetOutputToWaveFile($WavePath)
        $s.Speak([string]$r.text)
        $s.SetOutputToNull()
    } finally {$s.Dispose()}
}
