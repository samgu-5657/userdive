# Reads text in pictures with Windows' own recogniser. It is part of Windows and works without a network.
# One line in: a picture (BMP or PNG) in base64. One line out: for every language the words with their boxes. Ends with its input.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
[void][Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Operation($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.Wait()
    $task.Result
}
# Chinese also reads Latin letters; without it whatever the user has installed.
$languages = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages)
$chosen = @($languages | Where-Object { $_.LanguageTag -like 'zh-Hans*' })[0]
$engine = if ($chosen) { [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($chosen) } else { [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if ($null -eq $engine) { [Console]::Out.WriteLine('none'); exit }
[Console]::Out.WriteLine('ready')
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $words = @()
    try {
        $memory = [IO.MemoryStream]::new([Convert]::FromBase64String($line))
        $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memory)
        $decoder = Wait-Operation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Wait-Operation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Wait-Operation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $n = 0
        $words = @(foreach ($l in $result.Lines) {
            foreach ($w in $l.Words) { $b = $w.BoundingRect; , @($n, $w.Text, [int]$b.X, [int]$b.Y, [int]$b.Width, [int]$b.Height) }
            $n++
        })
        $bitmap.Dispose(); $stream.Dispose()
    } catch { $words = @() }
    [Console]::Out.WriteLine((ConvertTo-Json -Compress -Depth 4 -InputObject $words))
}
