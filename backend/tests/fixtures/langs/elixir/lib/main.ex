defmodule Acme.Main do
  alias Acme.Shape

  def area(side) do
    side
    |> Shape.scale(side)
  end

  def total_area(sides) do
    total = Enum.reduce(sides, 0, fn side, total -> total + area(side) end)
    if total > 100, do: IO.puts("large")
    total
  end
end
