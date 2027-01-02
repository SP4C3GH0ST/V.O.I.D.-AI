<#
.SYNOPSIS
  Looks in the library of Ollama for language models that are newer than the ones V.O.I.D. was tried with, and fit this PC.
.DESCRIPTION
  For the setup program, install.ps1 and Settings, Models. Needs nothing but Windows itself. It reads one public page and,
  for the few models it picks, their size and licence. Nothing about the PC or its owner is sent, and nothing is fetched.

  A model is picked when it can use tools, is used by many people, is no specialist for something else, came out after the
  model that V.O.I.D. was tried with for the same work, and fits on the graphics card as a whole. That says nothing about
  how well it does in V.O.I.D., so it is shown as "not tried yet" and never chosen by itself.
.PARAMETER Table
  The advice of V.O.I.D. (python -m void.models.table). What is found is written in the same columns.
.PARAMETER Out
  The file to write. Without it the lines are printed.
.PARAMETER Card
  Graphics memory in GB, and -Memory the PC's memory.
.PARAMETER Library
  Where to look. A folder holds saved answers instead, for tests: library.html and <model>.<tag>.json.
#>
[CmdletBinding()]
param([Parameter(Mandatory)][string]$Table, [string]$Out = '', [double]$Card = 0, [double]$Memory = 16,
    [string]$Library = 'https://ollama.com/library?sort=newest')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$registry = 'https://registry.ollama.ai/v2/library'
$saved = if ($Library -notmatch '^https://') { $Library }

# The same sum as in void/models: what Windows, the work itself and a conversation take beside the model. A test compares it.
$desktop = 1.5; $scratch = 0.7; $window = 12288; $perToken = 60000
$room = if ($Card -ge 4) { ($Card - $desktop - $scratch - $window * $perToken / 1GB) * 1GB / 1e9 } else { [math]::Min(5.0, $Memory / 4) }
$many = 250000          # So many downloads that faults would have been noticed.
$young = 270            # Changed within so many days.
$most = 3               # New ones for each kind of work, and four in all.
$special = 'guard|safety|medic|clinic|health|translat|\bocr\b|embed|speech|audio model|roleplay|preview|experimental|arabic|function calling only|ternary'
$code = '\bcod(e|ing)\b|software|developer|agentic'

function Get-Text([string]$Url, [string]$Name) {
    if ($saved) { return [IO.File]::ReadAllText((Join-Path $saved $Name)) }
    $answer = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 12 -UserAgent 'VOID'
    if ($answer.Content -is [byte[]]) { return [Text.Encoding]::UTF8.GetString($answer.Content) }
    return $answer.Content
}

function ConvertTo-Plain([string]$Text, [int]$Longest = 240) {
    $plain = [Net.WebUtility]::HtmlDecode($Text) -replace '[\u2018\u2019]', "'" -replace '[\u2013\u2014]', '-' -replace '[^\x20-\x7e]', ' ' -replace '\s+', ' '
    $plain = $plain.Trim()
    if ($plain.Length -le $Longest) { return $plain }
    $cut = $plain.Substring(0, $Longest)
    return $cut.Substring(0, [math]::Max(1, $cut.LastIndexOf(' '))) + ' ...'
}

function ConvertTo-Count([string]$Text) {
    $number = [double]::Parse(($Text -replace '[KMB,]', ''), [Globalization.CultureInfo]::InvariantCulture)
    return $number * $(switch -Regex ($Text) { 'K$' { 1e3 } 'M$' { 1e6 } 'B$' { 1e9 } default { 1 } })
}

function ConvertTo-Name([string]$Id, [string]$Tag) {
    $words = ($Id -split '-' | ForEach-Object { if ($_ -match '^(gpt|lfm|glm|oss|vl)') { $_.ToUpperInvariant() } elseif ($_) { $_.Substring(0, 1).ToUpperInvariant() + $_.Substring(1) } }) -join ' '
    return "$words $($Tag.ToUpperInvariant())"
}

function Get-Licence([string]$Name, $Layers) {
    $layer = $Layers | Where-Object { $_.mediaType -like '*license*' } | Select-Object -First 1
    if (-not $layer) { return 'not named' }
    $text = try { Get-Text "$registry/$Name/blobs/$($layer.digest)" "$Name.licence.txt" } catch { '' }
    $head = $text.Substring(0, [math]::Min(4000, $text.Length))
    if ($head -match 'Apache License|^\s*apache-2\.0\s*$') { return 'Apache 2.0' }
    if ($head -match '(?i)^\s*MIT License|permission is hereby granted, free of charge') { return 'MIT' }
    return 'its own'
}

# ---- what is in the library, newest first
$page = Get-Text $Library 'library.html'
$entries = @(foreach ($part in ($page -split '<li\s+class="flex items-baseline' | Select-Object -Skip 1)) {
    if ($part -notmatch 'href="/library/([a-z0-9][a-z0-9._-]{0,60})"') { continue }
    $name = $Matches[1]
    $labels = @([regex]::Matches($part, '<span\s+class="inline-flex[^>]*>\s*([^<\s]+)\s*</span>') | ForEach-Object { $_.Groups[1].Value })
    [pscustomobject]@{
        Name = $name
        Labels = $labels
        Sizes = @($labels | Where-Object { $_ -match '^(e?)(\d+(\.\d+)?)b$' })
        Downloads = if ($part -match '<span\s*>\s*([\d.,]+[KMB]?)\s*</span>\s*<span[^>]*>&nbsp;Pulls') { ConvertTo-Count $Matches[1] } else { 0 }
        Changed = if ($part -match 'title="([A-Z][a-z]{2} \d{1,2}, \d{4})') { $Matches[1] } else { '' }
        About = if ($part -match '(?s)<p class="max-w-lg[^>]*>(.*?)</p>') { ConvertTo-Plain $Matches[1] } else { '' }
    }
})
if ($entries.Count -lt 20) { throw "The library could not be read: $($entries.Count) models found." }
$place = @{}
for ($i = 0; $i -lt $entries.Count; $i++) { $place[$entries[$i].Name] = $i }

# ---- what V.O.I.D. was tried with, for a PC like this one
$columns = (Get-Content -LiteralPath $Table -TotalCount 1) -split "`t"
$known = @(Import-Csv -LiteralPath $Table -Delimiter "`t" | Where-Object { $_.kind -eq 'language' })
$cardRow = ($known.card | ForEach-Object { [int]$_ } | Where-Object { $_ -le $Card } | Measure-Object -Maximum).Maximum
$memoryRow = [math]::Max(8, ($known.memory | ForEach-Object { [int]$_ } | Where-Object { $_ -le $Memory + 1 } | Measure-Object -Maximum).Maximum)
$tried = @($known | Where-Object { [int]$_.card -eq $cardRow -and [int]$_.memory -eq $memoryRow })
$listed = @($known.id | Sort-Object -Unique)

# ---- what is newer, fits and is used by many
$found = New-Object Collections.Generic.List[object]
$limit = (Get-Date).AddDays(-$young)
function Test-Young([string]$Date) {
    $day = [datetime]::MinValue
    return [datetime]::TryParseExact($Date, 'MMM d, yyyy', [Globalization.CultureInfo]::InvariantCulture, 'None', [ref]$day) -and $day -ge $limit
}
foreach ($work in @(@{ Why = 'talking'; Title = 'talking, documents, looking at the screen' }, @{ Why = 'pages and code'; Title = 'pages and code' })) {
    $now = $tried | Where-Object { $_.why -like "*$($work.Why)*" } | Select-Object -First 1
    if (-not $now) { continue }
    $family = ($now.id -split ':')[0]
    if (-not $place.ContainsKey($family)) { continue }
    $least = [double]::Parse($now.gb, [Globalization.CultureInfo]::InvariantCulture) * 0.5
    $newer = @(foreach ($e in $entries[0..$place[$family]]) {
        if ($e.Name -eq $family -or $e.Downloads -lt $many -or $e.Labels -notcontains 'tools' -or -not (Test-Young $e.Changed)) { continue }
        if ($e.Labels -contains 'embedding' -or $e.Labels -contains 'decision' -or "$($e.Name) $($e.About)" -match $special) { continue }
        if ($work.Why -eq 'talking' -and $e.Labels -notcontains 'vision') { continue }
        if ($work.Why -ne 'talking' -and $e.About -notmatch $code) { continue }
        # A model of N billion numbers takes about 0.62 N GB in the usual size.
        $best = $e.Sizes | Sort-Object { [double]($_ -replace '[eb]') } -Descending | Where-Object { [double]($_ -replace '[eb]') * 0.6 + 0.2 -le $room } | Select-Object -First 1
        if (-not $best -or $listed -contains "$($e.Name):$best") { continue }
        $gb = [double]($best -replace '[eb]') * 0.62 + 0.3
        if ($gb -lt [math]::Min($least, $room * 0.5)) { continue }
        # Used by many, young, and making good use of the card.
        $worth = [math]::Log10($e.Downloads) + 2 * (1 - $place[$e.Name] / [math]::Max(1, $place[$family])) + 1.5 * $gb / $room
        [pscustomobject]@{ Entry = $e; Tag = $best; Worth = $worth; Place = $place[$e.Name]; Kin = $e.Name -replace '[\d.]+' }
    })
    # Of two versions of the same model only the newer one.
    $newer = @($newer | Group-Object Kin | ForEach-Object { $_.Group | Sort-Object Place | Select-Object -First 1 })
    $taken = 0
    foreach ($n in ($newer | Sort-Object Worth -Descending | Select-Object -First 6)) {
        if ($taken -ge $most) { break }
        $id = "$($n.Entry.Name):$($n.Tag)"
        if ($twice = $found | Where-Object { $_.id -eq $id }) { $twice.why += ", $($work.Title)"; $taken++; continue }
        if ($found.Count -ge 4) { break }
        $layers = try { (Get-Text "$registry/$($n.Entry.Name)/manifests/$($n.Tag)" "$($n.Entry.Name).$($n.Tag).json" | ConvertFrom-Json).layers } catch { $null }
        $bytes = ($layers | Where-Object { $_.mediaType -match 'image\.(model|projector)$' } | Measure-Object size -Sum).Sum
        if (-not $bytes -or $bytes / 1e9 -gt $room) { continue }
        $taken++
        $row = [ordered]@{}
        foreach ($c in $columns) { $row[$c] = '' }
        $row.card = $cardRow; $row.memory = $memoryRow; $row.kind = 'language'; $row.id = $id
        $row.name = ConvertTo-Name $n.Entry.Name $n.Tag
        $row.gb = ($bytes / 1e9).ToString('0.0', [Globalization.CultureInfo]::InvariantCulture)
        $row.level = 4
        $row.why = $work.Title
        $row.terms = Get-Licence $n.Entry.Name $layers
        $times = if ($n.Entry.Downloads -ge 1e6) { '{0:0.#} million' -f ($n.Entry.Downloads / 1e6) } else { '{0:0} thousand' -f ($n.Entry.Downloads / 1e3) }
        $row.about = "$($n.Entry.About.TrimEnd('.', ' ')). Fetched $($times -replace ',', '.') times, last changed $($n.Entry.Changed)."
        $found.Add([pscustomobject]$row)
    }
}
$lines = @($columns -join "`t") + @($found | ForEach-Object { $r = $_; ($columns | ForEach-Object { "$($r.$_)" -replace "`t", ' ' }) -join "`t" })
if ($Out) { [IO.File]::WriteAllLines($Out, $lines, (New-Object Text.ASCIIEncoding)) } else { $lines }
