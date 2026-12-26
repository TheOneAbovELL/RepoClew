#!/usr/bin/env bash
source ./lib.sh

total_area() {
  local total=0
  for side in "$@"; do
    area=$(scale "$side" "$side")
    total=$((total + area))
  done
  echo "$total"
}

if [ "$#" -gt 0 ]; then
  total_area "$@"
fi
