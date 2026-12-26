local shape = require("shape")

local function total_area(sides)
  local total = 0
  for _, side in ipairs(sides) do
    total = total + shape.scale(side, side)
  end
  return total
end

print(total_area({ 2 }))
