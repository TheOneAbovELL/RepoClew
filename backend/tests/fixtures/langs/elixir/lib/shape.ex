defmodule Acme.Shape do
  @moduledoc "A shape with a side."

  @doc "Makes a size larger."
  def scale(size, by), do: size * by
end
