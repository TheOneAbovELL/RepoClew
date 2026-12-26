library(stats)
source("shape.R")

total_area <- function(sides) {
  total <- 0
  for (side in sides) {
    total <- total + scale_value(side, side)
  }
  return(total)
}

print(total_area(c(2)))
