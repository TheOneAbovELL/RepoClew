. ./Shape.ps1

function Get-TotalArea {
    param([double[]]$Sides)
    $total = 0
    foreach ($side in $Sides) {
        $total += Get-Scaled -Value $side -Factor $side
    }
    return $total
}

Get-TotalArea -Sides 2
