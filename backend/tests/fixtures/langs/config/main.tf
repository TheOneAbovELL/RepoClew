variable "region" {
  default = "eu-west-1"
}

resource "aws_s3_bucket" "assets" {
  bucket = "assets-${var.region}"
}
